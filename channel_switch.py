# Screen switch transition - subtle display refresh between two panels (0.8 s, one-shot)
#
#   python channel_switch.py --from power --to thermal
#       -> channel_switch_power_thermal.mp4
#
# Timeline (fractions of the clip):
#   0.00-0.22  outgoing panel, two short brightness dips (the display is being re-addressed)
#   0.22-0.36  screen blank; the phosphor afterglow of the old panel fades out
#   0.36-0.80  incoming panel is painted top to bottom behind a faint scan line
#   0.80-1.00  incoming panel steady, one last small flicker
#
# The outgoing panel continues from the START of its loop and the incoming panel ends
# exactly at the END of its loop, so the clip joins both panels without a jump:
#     ...power.mp4 | channel_switch_power_thermal.mp4 | thermal.mp4...
# Needs crtlib.py and both panel scripts in the same folder.

import argparse
import importlib

from crtlib import *

ap = argparse.ArgumentParser(add_help=False)
ap.add_argument("--from", dest="src", default="power")
ap.add_argument("--to", dest="dst", default="thermal")
ap.add_argument("--length", type=float, default=0.8, help="clip length in seconds")
OPT, _ = ap.parse_known_args()
SRC = importlib.import_module(OPT.src)
DST = importlib.import_module(OPT.dst)
SECONDS = OPT.length

DIPS = [(0.06, 0.55), (0.15, 0.35)]          # (centre, depth) of the brightness dips on the old panel


def draw(u):
    t = u * SECONDS
    if u < 0.22:
        pen = SRC.draw((t / SRC.SECONDS) % 1)
        gain = 1.0
        for c, d in DIPS:
            gain -= d * float(exp(-((u - c) / 0.018) ** 2))
    elif u < 0.36:
        pen = Pen()                              # blank: only the afterglow is left
        gain = 1.0
    else:
        pen = DST.draw((1 - (SECONDS - t) / DST.SECONDS) % 1)
        k = float(smooth((u - 0.36) / 0.44))
        y = 30 + k * (H - 30)                    # paint front
        if k < 1:
            for c in LAYERS:
                pen.rect(0, y, W, H, c, 0.0, fill=True)
            pen.line([(40, y), (W - 40, y)], "green", 0.35, 2.0)
            pen.line([(40, y), (W - 40, y)], "blue", 0.25, 2.0)
        gain = 0.92 + 0.08 * k
        gain -= 0.18 * float(exp(-((u - 0.88) / 0.015) ** 2))
    pen.fx = {"gain": gain}
    return pen


if __name__ == "__main__":
    run(draw, f"channel_switch_{OPT.src}_{OPT.dst}", SECONDS, loop=False)
