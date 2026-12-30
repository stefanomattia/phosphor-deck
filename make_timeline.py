# make_timeline.py - builds an edit timeline of any length from the panel clips
#
#   python make_timeline.py                 -> 40 minute plan (default)
#   python make_timeline.py --minutes 5     -> 5 minute plan
#   python make_timeline.py --minutes 12.5 --name short
#   python make_timeline.py --minutes 5 --min-loops 1     (allow 10 s visits: more panels, faster pace)
#   python make_timeline.py --minutes 5 --draft           (half-size clips for a quick rough cut)
#
# Writes three files (NN = minutes, or the --name you give):
#   timeline_NNmin.csv          edit list: start, end, clip, repeats, duration, note
#   render_NNmin.sh             renders every clip the plan needs on all CPU cores (skips existing files)
#   timeline_NNmin_concat.txt   ffmpeg concat list for a rough cut
#
# How the length is reached:
#   1. every segment gets at least --min-loops loops (default 2, i.e. 20 s per visit);
#   2. if the plan is still too long, optional segments are dropped (priority 3 first,
#      then 2), and neighbours that become the same panel are merged;
#   3. the remaining time is shared out in proportion to each segment's weight.
# The result is within one loop (10 s) of the target. Shortest possible: about 25 s.

import argparse

SW = 0.8                      # screen switch length (s)
LOOP = 10.0                   # panel loop length (s)
BOOT = 10.0
POWER_OFF = 2.5

# (clip, weight, priority, note)   weight = relative share of screen time
# priority 1 = always kept, 2 = dropped for short videos, 3 = dropped first
# clip is a panel script name, or no_signal:<SOURCE shown on screen>
PLAN = [
    ("ship_status", 9, 1, "Overview: diagnostic scan, coolant fault and recovery"),
    ("navigation", 13, 1, "Cruise on leg 3, course correction"),
    ("propulsion", 9, 2, "Engine start, burn, shutdown"),
    ("power", 12, 1, "Bus A overload, transfer, recovery"),
    ("aocs", 12, 2, "Slew to target, momentum unload"),
    ("thermal", 12, 2, "Eclipse, sunrise, radiators rotate"),
    ("data_handling", 12, 1, "Particle event, MM-3 fault"),
    ("no_signal:DATA HANDLING", 4, 3, "Display drops out after the memory fault"),
    ("ship_status", 6, 3, "Back to the overview"),
    ("life_support", 15, 1, "Watch crew in the mess, scrubber swap"),
    ("crew_status", 15, 1, "Hypersleep bay, pod 5 arrhythmia"),
    ("comms", 12, 1, "Search, lock, priority message"),
    ("no_signal:COMMUNICATIONS", 3, 2, "Link lost"),
    ("comms", 6, 3, "Link re-acquired"),
    ("navigation", 12, 3, "Following the new course"),
    ("collision", 15, 1, "Conjunction and avoidance burn (climax)"),
    ("propulsion", 6, 3, "Engine status after the burn"),
    ("aocs", 6, 3, "Attitude restored"),
    ("thermal", 9, 3, ""),
    ("power", 9, 3, ""),
    ("no_signal:POWER", 2, 3, "Brief dropout"),
    ("ship_status", 9, 3, "Overview"),
    ("crew_status", 9, 3, "Check on the sleepers"),
    ("life_support", 6, 3, ""),
    ("data_handling", 6, 3, "Memory restored"),
    ("ship_status", 8, 1, "Final overview"),
]


# ---------------------------------------------------------------- naming helpers
DRAFT = False                 # set by --draft: half-size clips, names end in _draft


def base(c):
    return c.split(":")[0]


def src(c):
    return c.split(":", 1)[1] if c.startswith("no_signal:") else None


def stem(c):
    if c.startswith("no_signal:"):
        return "no_signal_" + src(c).lower().replace(" ", "_")
    return c


def fname(c):
    return stem(c) + ("_draft" if DRAFT else "") + ".mp4"


def sw_name(a, b):
    return f"switch_{stem(a)}__{stem(b)}{'_draft' if DRAFT else ''}.mp4"


def fmt(t):
    return f"{int(t) // 60:02d}:{t % 60:04.1f}"


# ---------------------------------------------------------------- planning
def merge(segs):
    """Merge neighbours that show the same clip; never start or end on NO SIGNAL."""
    out = []
    for s in segs:
        if out and out[-1][0] == s[0]:
            c, w, p, n = out[-1]
            out[-1] = (c, w + s[1], min(p, s[2]), n or s[3])
        else:
            out.append(s)
    while out and out[0][0].startswith("no_signal"):
        out.pop(0)
    while out and out[-1][0].startswith("no_signal"):
        out.pop()
    return out


MIN_LOOPS = 2


def min_loops(clip):
    return 1 if clip.startswith("no_signal") else MIN_LOOPS


def min_length(segs):
    return BOOT + POWER_OFF + sum(min_loops(s[0]) for s in segs) * LOOP + (len(segs) - 1) * SW


def build(target):
    segs = merge(list(PLAN))
    for prio in (3, 2):                                   # drop optional segments until it fits
        while min_length(segs) > target:
            idx = [i for i, s in enumerate(segs) if s[2] == prio]
            if not idx:
                break
            i = idx[-1] if prio == 3 else idx[len(idx) // 2]
            segs = merge(segs[:i] + segs[i + 1:])
    while min_length(segs) > target and len(segs) > 1:    # last resort: keep the first panels only
        segs = merge(segs[:-2] + segs[-1:]) if len(segs) > 2 else segs[:1]

    avail = target - BOOT - POWER_OFF - (len(segs) - 1) * SW
    base_n = [min_loops(s[0]) for s in segs]
    loops = max(sum(base_n), round(avail / LOOP))
    extra = loops - sum(base_n)
    wsum = sum(s[1] for s in segs)
    share = [extra * s[1] / wsum for s in segs]
    n = [b + int(x) for b, x in zip(base_n, share)]
    for i in sorted(range(len(segs)), key=lambda i: share[i] - int(share[i]), reverse=True)[:loops - sum(n)]:
        n[i] += 1
    return [(c, k, note) for (c, w, p, note), k in zip(segs, n)]


# ---------------------------------------------------------------- outputs
def write(segs, tag):
    last = segs[-1][0]
    rows = [(0.0, fname("boot"), 1, BOOT, "Cold start; cut straight to the first panel")]
    t, prev = BOOT, None
    for clip, k, note in segs:
        if prev is not None:
            rows.append((t, sw_name(prev, clip), 1, SW, "screen switch"))
            t += SW
        rows.append((t, fname(clip), k, k * LOOP, note))
        t += k * LOOP
        prev = clip
    rows.append((t, fname(f"power_off_{last}"), 1, POWER_OFF, "Display fades out"))
    total = t + POWER_OFF

    with open(f"timeline_{tag}.csv", "w") as f:
        f.write("start,end,clip,repeats,duration_s,note\n")
        for s, c, k, d, note in rows:
            f.write(f"{fmt(s)},{fmt(s + d)},{c},{k},{d:.1f},{note}\n")
    with open(f"timeline_{tag}_concat.txt", "w") as f:
        for s, c, k, d, note in rows:
            f.write(f"file '{c}'\n" * k)

    opt = " --draft" if DRAFT else ""
    cmds = ["#!/bin/bash", f"# Renders every clip used in timeline_{tag}.csv. Run it from the folder with",
            "# crtlib.py and the panel scripts. Existing files are skipped, so you can re-run it.",
            "# Each clip uses all CPU cores (render_parallel.py); use fewer with e.g.: JOBS=4 bash " + f"render_{tag}.sh",
            "set -e", "",
            'r() { out=$1; shift; [ -f "$out" ] && { echo "skip $out"; return; }; '
            'echo "render $out"; python render_parallel.py "$@" ${JOBS:+--jobs $JOBS} --out "$out"; }', ""]
    seen = set()

    def add(out, cmd):
        if out not in seen:
            seen.add(out)
            cmds.append(f"r {out} {cmd}")

    add(fname("boot"), "boot.py" + opt)
    for clip, k, note in segs:
        if src(clip):
            add(fname(clip), f'no_signal.py --source "{src(clip)}"' + opt)
        else:
            add(fname(clip), f"{clip}.py" + opt)
    for a, b in zip([s[0] for s in segs[:-1]], [s[0] for s in segs[1:]]):
        extra = f' --source "{src(a) or src(b)}"' if (src(a) or src(b)) else ""
        add(sw_name(a, b), f"channel_switch.py --from {base(a)} --to {base(b)}{extra}" + opt)
    add(fname(f"power_off_{last}"), f"power_off.py --from {last}" + opt)
    cmds += ["", "echo done", "# Rough cut of the whole timeline:",
             f"# ffmpeg -f concat -safe 0 -i timeline_{tag}_concat.txt -c copy rough_cut_{tag}.mp4"]
    with open(f"render_{tag}.sh", "w") as f:
        f.write("\n".join(cmds) + "\n")
    return rows, total, len(seen)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Build an edit timeline of a given length.")
    ap.add_argument("--minutes", type=float, default=40.0, help="target length in minutes (default 40)")
    ap.add_argument("--name", help="tag for the output files (default: e.g. 05min)")
    ap.add_argument("--min-loops", type=int, default=2, help="minimum 10 s loops per panel visit (default 2)")
    ap.add_argument("--draft", action="store_true", help="half-size clips (names end in _draft) for a quick rough cut")
    a = ap.parse_args()
    MIN_LOOPS = max(1, a.min_loops)
    DRAFT = a.draft
    target = max(a.minutes, 0.1) * 60
    tag = a.name or (f"{a.minutes:g}min" if a.minutes >= 10 else f"0{a.minutes:g}min")
    if DRAFT:
        tag += "_draft"
    segs = build(target)
    rows, total, nclips = write(segs, tag)
    print(f"target {fmt(target)}  ->  plan {fmt(total)}   segments {len(segs)}   "
          f"switches {len(segs) - 1}   clips to render {nclips}")
    for s, c, k, d, note in rows:
        if not c.startswith("switch_"):
            print(f"  {fmt(s)}  {c:36s} x{k:<3d} {note}")
    print(f"wrote timeline_{tag}.csv, render_{tag}.sh, timeline_{tag}_concat.txt")
