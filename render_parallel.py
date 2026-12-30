# render_parallel.py - renders one clip on all CPU cores
#
#   python render_parallel.py thermal.py                         -> thermal.mp4
#   python render_parallel.py thermal.py --jobs 4 --out t.mp4
#   python render_parallel.py channel_switch.py --from power --to thermal --out sw.mp4
#   python render_parallel.py navigation.py --draft              -> navigation_draft.mp4
#
# The clip is split into one frame range per worker. Each worker is a normal render
# of its range (script.py --frames A:B), started with its own afterglow warm-up, so the
# pieces join without a visible seam. The pieces are then joined without re-encoding.
# Any option the script itself understands (--from, --to, --source, --day, --time,
# --draft, --length ...) is passed through unchanged.
#
# Options of this script: --jobs N (default: number of CPU cores), --out FILE,
# --frames A:B, --fps N, --preset NAME, --keep-parts. --crf is passed through.
# Needs ffmpeg and ffprobe on the PATH, and the scripts in the same folder.

import argparse
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path


def frame_count(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-count_packets", "-select_streams", "v:0",
                        "-show_entries", "stream=nb_read_packets", "-of", "csv=p=0", str(path)],
                       capture_output=True, text=True)
    return int(r.stdout.strip() or 0)


def main():
    ap = argparse.ArgumentParser(description="Render one clip using all CPU cores.",
                                 usage="python render_parallel.py SCRIPT.py [script options] [--jobs N] [--out FILE]")
    ap.add_argument("script", help="panel or transition script, e.g. thermal.py")
    ap.add_argument("--jobs", type=int, default=os.cpu_count() or 1, help="worker processes (default: CPU cores)")
    ap.add_argument("--out", type=Path)
    ap.add_argument("--frames", help="render only frames A:B")
    ap.add_argument("--fps", type=int, default=30)
    ap.add_argument("--preset", default="veryfast", help="x264 preset")
    ap.add_argument("--keep-parts", action="store_true", help="keep the rendered pieces")
    args, passthru = ap.parse_known_args()

    script = Path(args.script)
    if not script.exists():
        ap.error(f"{script} not found")
    name = script.stem
    draft = "--draft" in passthru
    common = [sys.executable, str(script), *passthru, "--fps", str(args.fps)]

    info = subprocess.run(common + ["--info"], capture_output=True, text=True)
    if info.returncode:
        sys.exit(info.stderr or info.stdout)
    total = int(info.stdout.split()[1])
    a, b = 0, total
    if args.frames:
        a, b = (int(v) for v in args.frames.split(":"))
    n = b - a
    out = args.out or Path(f"{name}{'_draft' if draft else ''}.mp4")
    if out.exists():
        ap.error(f"{out} exists. Choose another name with --out.")

    # each worker needs at least ~15 frames, or the warm-up costs more than it saves
    jobs = max(1, min(args.jobs, n // 15))
    cuts = [a + round(n * i / jobs) for i in range(jobs + 1)]
    parts_dir = out.with_name(f".{out.stem}.parts")
    if parts_dir.exists():
        shutil.rmtree(parts_dir)
    parts_dir.mkdir()
    env = dict(os.environ, PHOSPHOR_THREADS="1", OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1",
               MKL_NUM_THREADS="1", VECLIB_MAXIMUM_THREADS="1")

    print(f"{out}: {n} frames, {jobs} worker{'s' if jobs > 1 else ''}", flush=True)
    t0 = time.time()
    done = [0] * jobs
    procs, parts, logs = [], [], []
    for i in range(jobs):
        part = parts_dir / f"part_{i:03d}.mp4"
        log = open(parts_dir / f"part_{i:03d}.log", "w")
        cmd = common + ["--frames", f"{cuts[i]}:{cuts[i + 1]}", "--preset", args.preset, "--out", str(part)]
        p = subprocess.Popen(cmd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        procs.append(p)
        parts.append(part)
        logs.append(log)

    def follow(i):
        for line in procs[i].stdout:
            logs[i].write(line)
            logs[i].flush()
            head = line.split("/")[0]
            if head.isdigit():
                done[i] = int(head)

    readers = [threading.Thread(target=follow, args=(i,), daemon=True) for i in range(jobs)]
    for r in readers:
        r.start()
    try:
        while any(p.poll() is None for p in procs):
            time.sleep(2)
            print(f"\r  {sum(done):5d}/{n} frames  {time.time() - t0:6.0f} s", end="", flush=True)
    except KeyboardInterrupt:
        for p in procs:
            p.terminate()
        print("\ninterrupted - nothing written")
        shutil.rmtree(parts_dir, ignore_errors=True)
        sys.exit(1)
    for r in readers:
        r.join()
    for lg in logs:
        lg.close()
    print(f"\r  {n:5d}/{n} frames  {time.time() - t0:6.0f} s", flush=True)

    failed = [i for i, p in enumerate(procs) if p.returncode]
    for i, part in enumerate(parts):
        expect = cuts[i + 1] - cuts[i]
        if i not in failed and (not part.exists() or frame_count(part) != expect):
            failed.append(i)
    if failed:
        for i in failed:
            tail = (parts_dir / f"part_{i:03d}.log").read_text().strip().splitlines()[-5:]
            print(f"worker {i} (frames {cuts[i]}:{cuts[i + 1]}) failed:\n    " + "\n    ".join(tail))
        sys.exit(f"pieces kept in {parts_dir} for inspection")

    listing = parts_dir / "list.txt"
    listing.write_text("".join(f"file '{p.resolve()}'\n" for p in parts))
    tmp = out.with_name(f".{out.stem}.partial{out.suffix}")
    r = subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(listing),
                        "-c", "copy", "-movflags", "+faststart", str(tmp)])
    if r.returncode or frame_count(tmp) != n:
        tmp.unlink(missing_ok=True)
        sys.exit(f"joining the pieces failed; pieces kept in {parts_dir}")
    os.replace(tmp, out)
    if not args.keep_parts:
        shutil.rmtree(parts_dir)
    print(f"{out}  ({time.time() - t0:.0f} s)")


if __name__ == "__main__":
    main()
