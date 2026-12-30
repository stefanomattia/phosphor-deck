# NO SIGNAL screen - calm "source not responding" display (seamless 10 s loop)
#
# Dark screen with the usual blue outer frame, a framed message that blinks slowly,
# and a quiet retry cycle (5 attempts per loop, each one timing out). The tube's
# scanlines, glow and slow rolling bar stay on, so it matches the other panels.
#
#   python no_signal.py --at 3                          -> preview.png
#   python no_signal.py                                 -> no_signal.mp4
#   python no_signal.py --source "DATA HANDLING"        (name of the panel that dropped out)
# Needs crtlib.py in the same folder.

import argparse

from crtlib import *

SECONDS = 10
ap = argparse.ArgumentParser(add_help=False)
ap.add_argument("--source", default="DISPLAY CHANNEL")
OPT, _ = ap.parse_known_args()

ATTEMPTS = 5                                   # retries per loop
CX, CY = W // 2, H // 2


def draw(u):
    pen = Pen()
    w = TAU * u

    # dim outer frame, as on every panel
    pen.rect(30, 30, 1890, 1050, "blue", 0.35, 3)

    # message box
    bx0, by0, bx1, by1 = CX - 420, CY - 150, CX + 420, CY + 150
    pen.rect(bx0, by0, bx1, by1, "blue", 0.9, 3)
    pen.rect(bx0 + 10, by0 + 10, bx1 - 10, by1 - 10, "blue", 0.45, 1.5)

    # slow blink: 1 s on, 0.25 s dimmed (8 cycles per loop)
    on = frac(8 * u) < 0.8
    pen.text(CX, CY - 70, "NO SIGNAL", "amber", 64, 1.0 if on else 0.25, anchor="mm")
    pen.text(CX, CY - 10, f"SOURCE : {OPT.source}", "blue", 22, 0.9, anchor="mm")

    # retry cycle: each attempt waits, then times out
    k = int(u * ATTEMPTS)
    p = frac(u * ATTEMPTS)
    attempt = 3 + k                                # counter keeps rising, wraps at the loop
    if p < 0.8:
        dots = "." * (1 + int(p / 0.8 * 3))
        pen.text(bx0 + 40, CY + 50, f"RETRYING LINK{dots}", "green", 20, 0.95, kind="mono", anchor="lm")
        pen.text(bx1 - 40, CY + 50, f"ATTEMPT {attempt:02d}", "green", 20, 0.95, kind="mono", anchor="rm")
        x1 = bx0 + 40 + (bx1 - bx0 - 80) * p / 0.8
        pen.line([(bx0 + 40, CY + 92), (bx1 - 40, CY + 92)], "green", 0.3, 2.0)
        pen.line([(bx0 + 40, CY + 92), (x1, CY + 92)], "green", 0.95, 4.0)
    else:
        pen.text(bx0 + 40, CY + 50, "NO RESPONSE : TIMEOUT", "red", 20, 0.9, kind="mono", anchor="lm")
        pen.text(bx1 - 40, CY + 50, f"ATTEMPT {attempt:02d}", "green", 20, 0.95, kind="mono", anchor="rm")
        pen.line([(bx0 + 40, CY + 92), (bx1 - 40, CY + 92)], "red", 0.5, 2.0)

    # blinking cursor in the corner
    if blink(u, 12):
        pen.rect(70, 1000, 84, 1022, "green", 0.9, fill=True)

    # very occasional, very small brightness dip (twice per loop)
    gain = 1.0 - 0.12 * float(exp(-((u - 0.27) / 0.008) ** 2)) - 0.08 * float(exp(-((u - 0.74) / 0.008) ** 2))
    pen.fx = {"gain": gain}
    return pen


if __name__ == "__main__":
    run(draw, "no_signal", SECONDS)
