# Power-off transition - simple display fade-out (2.5 s, one-shot)
#
# The panel continues from the START of its loop, so it joins seamlessly after a loop:
#     ...thermal.mp4 | power_off_thermal.mp4
#   python power_off.py --from thermal          -> power_off_thermal.mp4
#
# Timeline (fractions of the clip):
#   0.00-0.30  panel running normally, two small brightness dips
#   0.30-0.75  picture fades out (the phosphor afterglow softens the last frames)
#   0.75-1.00  dark screen, only the glass reflection left
# Needs crtlib.py and the panel script in the same folder.

import argparse
import importlib

from crtlib import *

ap = argparse.ArgumentParser(add_help=False)
ap.add_argument("--from", dest="src", default="thermal")
ap.add_argument("--length", type=float, default=2.5, help="clip length in seconds")
OPT, _ = ap.parse_known_args()
SRC = importlib.import_module(OPT.src)
SECONDS = OPT.length


def draw(u):
    t = u * SECONDS
    pen = SRC.draw((t / SRC.SECONDS) % 1) if u < 0.75 else Pen()
    g = 1.0 - float(smooth((u - 0.30) / 0.45))                    # fade-out
    g -= 0.20 * float(exp(-((u - 0.12) / 0.012) ** 2))            # small flickers before the fade
    g -= 0.12 * float(exp(-((u - 0.22) / 0.010) ** 2))
    pen.fx = {"gain": max(g, 0.0), "power": 1.0 - float(step(0.55, 0.85, u))}
    return pen


if __name__ == "__main__":
    run(draw, f"power_off_{OPT.src}", SECONDS, loop=False)
