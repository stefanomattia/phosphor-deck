# check_seams.py - finds readouts that jump at the loop point
#
#   python check_seams.py                  -> checks every looping panel
#   python check_seams.py thermal comms    -> checks only these
#
# How it works: every text the panel draws is recorded for each frame of the loop
# (300 frames for a 10 s loop at 30 fps). Each readout is matched with the same
# readout in the next frame (same anchor, same text pattern, nearby position) and
# its numbers are compared. The change across the loop point (last frame -> first
# frame) must not be larger than the largest change the same readout makes inside
# the loop; otherwise it is reported. Exit code 1 if anything is reported.
#
# Story events that restart with the loop (a sequence going from DONE back to
# PENDING) change text rather than numbers, so they are not flagged. Bounded
# cycles that may legitimately restart at the seam are listed in ALLOW.
# Needs crtlib.py and the panel scripts in the same folder.

import argparse
import importlib
import re
import sys

import crtlib

PANELS = ["ship_status", "navigation", "propulsion", "power", "aocs", "thermal",
          "life_support", "comms", "data_handling", "collision", "crew_status", "no_signal"]

# readout patterns (digits replaced by #) that may restart at the seam, with the reason
ALLOW = {
    "no_signal": {"ATTEMPT #/#": "retry cycle of 5 attempts restarts (5/5 -> 1/5)"},
}

NUM = re.compile(r"[-+]?\d+(?:\.\d+)?")
RADIUS = 15.0                  # px: how far a readout may move between frames and still match
MARGIN = 2.0                   # seam change may be up to 2x the largest change inside the loop


class Item:
    __slots__ = ("x", "y", "anchor", "text", "tpl", "nums")

    def __init__(self, x, y, anchor, text):
        self.x, self.y, self.anchor, self.text = x, y, anchor, text
        self.tpl = NUM.sub("#", text)
        self.nums = [float(v) for v in NUM.findall(text)]


def capture(mod, n):
    """Run draw(u) for every frame and record the texts it draws."""
    frames, current = [], []
    orig = crtlib.Pen.text

    def text(self, x, y, s, c="blue", size=18, lvl=1.0, kind="sans", anchor="la"):
        if lvl > 0.02:
            current.append(Item(float(x), float(y), anchor, s))
        return orig(self, x, y, s, c, size, lvl, kind, anchor)

    crtlib.Pen.text = text
    try:
        for k in range(n):
            current = []
            mod.draw(k / n)
            # long runs of digits are scrolling bit / hex streams, not readouts
            frames.append([it for it in current
                           if it.nums and max(len(r) for r in re.findall(r"\d+", it.text)) <= 7])
    finally:
        crtlib.Pen.text = orig
    return frames


def match(a_items, b_items):
    """Pair each readout in frame A with the nearest readout of the same pattern in frame B."""
    by_tpl = {}
    for b in b_items:
        by_tpl.setdefault((b.tpl, b.anchor), []).append(b)
    pairs = []
    for a in a_items:
        best, best_d = None, RADIUS
        for b in by_tpl.get((a.tpl, a.anchor), ()):
            d = ((a.x - b.x) ** 2 + (a.y - b.y) ** 2) ** 0.5
            if d < best_d:
                best, best_d = b, d
        if best is not None:
            pairs.append((a, best))
    return pairs


def delta(a, b):
    """Change of every number in the readout (a clock 14:27:03 has three)."""
    return [abs(p - q) for p, q in zip(a.nums, b.nums)]


def check(name, fps):
    mod = importlib.import_module(name)
    n = round(mod.SECONDS * fps)
    frames = capture(mod, n)
    inside = []                                       # (x, y, pattern, change) for every pair inside the loop
    for k in range(n - 1):
        for a, b in match(frames[k], frames[k + 1]):
            inside.append((a.x, a.y, a.tpl, delta(a, b)))
    problems, compared = [], 0
    allow = ALLOW.get(name, {})
    for a, b in match(frames[-1], frames[0]):
        near = [c for x, y, t, c in inside
                if t == a.tpl and ((x - a.x) ** 2 + (y - a.y) ** 2) ** 0.5 < RADIUS]
        if not near:
            continue
        compared += 1
        for i, d in enumerate(delta(a, b)):            # each number separately
            base = max(c[i] for c in near)
            if d > base * MARGIN + 1e-6 and a.tpl not in allow:
                problems.append((a, b, d, base))
                break
    return n, compared, problems


def main():
    ap = argparse.ArgumentParser(description="Report readouts that jump at the loop point.")
    ap.add_argument("panels", nargs="*", help=f"panel scripts to check (default: all {len(PANELS)})")
    ap.add_argument("--fps", type=int, default=30)
    args, _ = ap.parse_known_args()
    crtlib.find_fonts()
    failed = False
    for name in args.panels or PANELS:
        n, compared, problems = check(name, args.fps)
        print(f"{name:14s} {'OK  ' if not problems else 'FAIL'}  {compared:3d} readouts compared over {n} frames",
              flush=True)
        for a, b, d, base in problems:
            print(f"    '{a.text}' -> '{b.text}'  at ({a.x:.0f}, {a.y:.0f}): "
                  f"jumps {d:g} at the seam, at most {base:g} inside the loop")
        for tpl, why in ALLOW.get(name, {}).items():
            print(f"    allowed: '{tpl}' ({why})")
        failed |= bool(problems)
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
