# Boot / sign-on transition - CRT power-on and ship computer cold start (10 s, one-shot)
#
# 0.0 s  dark screen
# 0.3 s  display fades in (frame and title), cursor blinks
# 1.9 s  cold start: memory test with memory map, processors, system image load
# 5.2 s  subsystem check (communications needs a retry), ship configuration
#        drawn edge by edge
# 8.6 s  ALL SYSTEMS READY, channel prompt with blinking cursor
#
#   python boot.py --at 6          -> preview.png
#   python boot.py                 -> boot.mp4
# Needs crtlib.py in the same folder.

from crtlib import *

SECONDS = 10
SHIP_V, SHIP_E = ship_model()
SUBSYSTEMS = ["POWER DISTRIBUTION", "PROPULSION", "ATTITUDE CONTROL", "NAVIGATION", "THERMAL CONTROL",
              "LIFE SUPPORT", "COMMUNICATIONS", "DATA HANDLING", "CRYO / CREW STATUS", "HULL SENSORS"]
RETRY = 6                                     # COMMUNICATIONS: no response, then retry
T_SUB, DT_SUB, RETRY_EXTRA = 0.535, 0.022, 0.035
X0, Y0, DY = 70, 150, 30                      # text block origin and line height
FS = 21                                       # text size
LEAD = 34                                     # leader width (characters)
COL = 560                                     # column for results


def sub_time(i):
    return T_SUB + DT_SUB * i + (RETRY_EXTRA if i > RETRY else 0)


T_READY = sub_time(len(SUBSYSTEMS)) + 0.02


# ---------------------------------------------------------------- tube power-on
def tube(u, pen):
    """Plain display fade-in: dark screen, picture fades up over ~0.8 s with two small
    brightness dips while it settles. No flash, no roll."""
    g = float(step(0.03, 0.11, u))
    g -= 0.25 * float(exp(-((u - 0.085) / 0.006) ** 2))
    g -= 0.12 * float(exp(-((u - 0.125) / 0.005) ** 2))
    return {"gain": max(g, 0.0), "power": float(step(0.02, 0.08, u))}


# ---------------------------------------------------------------- text
def typed(pen, x, y, s, t0, u, c="green", lvl=1.0, speed=0.010):
    """Type s starting at loop time t0, speed = loop fraction per 10 characters."""
    if u < t0:
        return 0
    k = min(len(s), int((u - t0) / speed * 10))
    if k:
        pen.text(x, y, s[:k], c, FS, lvl, kind="mono")
    return k


def boot_text(pen, u):
    y = Y0
    typed(pen, X0, y, "SYSTEMS EXECUTIVE 4.12   COLD START", 0.19, u)
    y += DY
    typed(pen, X0, y, "REACTOR BUS POWER APPLIED : 400 V", 0.215, u, "green", 0.8)
    y += DY * 1.5

    # memory test
    if u >= 0.25:
        typed(pen, X0, y, "MEMORY TEST", 0.25, u)
        words = int(262144 * step(0.26, 0.36, u))
        pen.text(COL - 210, y, f"{words:6d} WORDS", "green", FS, 0.9, kind="mono")
        if u >= 0.36:
            pen.text(COL, y, "OK", "green", FS, 1.0, kind="mono")
    y += DY
    if u >= 0.37:
        typed(pen, X0, y, "PROCESSORS", 0.37, u)
        for i in range(4):
            if u >= 0.38 + 0.008 * i:
                pen.text(COL - 210 + 40 * i, y, str(i + 1), "green", FS, 1.0, kind="mono")
        if u >= 0.415:
            pen.text(COL, y, "ONLINE", "green", FS, 1.0, kind="mono")
    y += DY
    if u >= 0.42:
        typed(pen, X0, y, "SYSTEM IMAGE", 0.42, u)
        p = step(0.43, 0.51, u)
        pen.rect(COL - 210, y + 2, COL - 24, y + 22, "green", 0.8, 1.6)
        pen.rect(COL - 206, y + 6, COL - 206 + 178 * p, y + 18, "green", 0.95, fill=True)
        if u >= 0.51:
            pen.text(COL, y, "LOADED", "green", FS, 1.0, kind="mono")
    y += DY * 1.5

    # subsystem check
    if u >= 0.515:
        typed(pen, X0, y, "SUBSYSTEM CHECK", 0.515, u, "amber")
    y += DY
    for i, name in enumerate(SUBSYSTEMS):
        t0 = sub_time(i)
        if u < t0:
            break
        if i == RETRY:
            k = typed(pen, X0 + 24, y, name.ljust(LEAD, "."), t0, u)
            if k >= LEAD:
                dt = u - t0 - 0.008
                if dt < 0.016:
                    pen.text(COL, y, "NO RESPONSE", "red", FS, 1.0 if blink(u, 12) else 0.3, kind="mono")
                elif dt < 0.032:
                    pen.text(COL, y, "RETRY" + "." * int((dt - 0.016) / 0.004), "amber", FS, 1.0, kind="mono")
                else:
                    pen.text(COL, y, "OK", "green", FS, 1.0, kind="mono")
                    pen.text(COL + 50, y, "(RETRY 1)", "amber", FS, 0.6, kind="mono")
        else:
            k = typed(pen, X0 + 24, y, name.ljust(LEAD, "."), t0, u)
            if k >= LEAD:
                pen.text(COL, y, "OK", "green", FS, 1.0, kind="mono")
        y += DY
    return y


# ---------------------------------------------------------------- right-hand graphics
def memory_map(pen, u):
    x0, y0, cols, rows, cs = 1240, 150, 20, 10, 30
    if u < 0.25:
        return
    lvl = 1 - 0.5 * step(0.52, 0.60, u)
    pen.text(x0, y0 - 30, "MEMORY MAP", "blue", 16, 0.9 * lvl)
    done = step(0.26, 0.36, u) * cols * rows
    for k in range(cols * rows):
        r, c = divmod(k, cols)
        x, y = x0 + c * cs, y0 + r * cs
        if k < done - 6:
            pen.rect(x + 3, y + 3, x + cs - 3, y + cs - 3, "green", 0.8 * lvl, fill=True)
        elif k < done:
            pen.rect(x + 3, y + 3, x + cs - 3, y + cs - 3, "amber", 1.0 * lvl, fill=True)
        else:
            pen.rect(x + 3, y + 3, x + cs - 3, y + cs - 3, "blue", 0.35 * lvl, 1.2)


def ship(pen, u):
    if u < 0.52:
        return
    n = int(len(SHIP_E) * step(0.52, 0.80, u))
    cam = (0.6 + 0.9 * (u - 0.52), 0.35, 1540, 780, 22.0, 1500.0)
    V = SHIP_V
    sx, sy, sz = proj(V, *cam)
    for a, b in SHIP_E[:n]:
        lvl = float(np.clip(0.8 - 0.08 * (sz[a] + sz[b]) / 2, 0.3, 1.0))
        pen.line([(sx[a], sy[a]), (sx[b], sy[b])], "green", lvl, 1.8)
    if n and n < len(SHIP_E):                    # the edge being drawn right now
        a, b = SHIP_E[n - 1]
        pen.ellipse(sx[b], sy[b], 5, 5, "amber", 1.0, fill=True)
    pen.text(1540, 500, "SHIP CONFIGURATION", "blue", 18, 0.9, anchor="ma")
    pen.text(1540, 526, f"{n:3d} / {len(SHIP_E)} ELEMENTS", "blue", 15, 0.8, kind="mono", anchor="ma")


# ---------------------------------------------------------------- frame
def draw(u):
    pen = Pen()
    fx = tube(u, pen)
    if u >= 0.03:
        lvl = 1.0
        pen.rect(30, 30, 1890, 1050, "blue", 0.9 * lvl, 3)
        pen.rect(40, 40, 900, 112, "blue", lvl, 3)
        pen.text(470, 76, "SHIP COMPUTER", "blue", 40, lvl, anchor="mm")
        pen.rect(918, 40, 1880, 112, "blue", lvl, 2)
        state = "COLD START" if u < 0.25 else ("SELF TEST" if u < T_READY else "READY")
        pen.text(1399, 64, state, "blue", 22, lvl, anchor="mm")
        pen.text(1399, 94, f"{WORLD['ship']}   EXEC 4.12   CYCLE {int(u * 600):04d}", "blue", 15, 0.8 * lvl,
                 kind="mono", anchor="mm")
        if 0.11 <= u < 0.19 and blink(u, 8):
            pen.rect(X0, Y0, X0 + 12, Y0 + FS, "green", 1.0, fill=True)
        y = boot_text(pen, u)
        memory_map(pen, u)
        ship(pen, u)
        if u >= T_READY:
            y += DY * 0.8
            on = blink(u, 4, -0.5)
            pen.rect(X0, y, X0 + 560, y + 64, "green", 1.0, 2.4)
            if on:
                pen.rect(X0 + 6, y + 6, X0 + 554, y + 58, "green", 0.9, fill=True)
            pen.text(X0 + 280, y + 32, "ALL SYSTEMS READY", "green", 30, 0.0 if on else 1.0, anchor="mm")
            y += 100
            k = typed(pen, X0, y, "SELECT DISPLAY CHANNEL", T_READY + 0.03, u, "amber")
            cw = font("mono", round(FS * SS)).getlength("X") / SS
            if k == 22 and blink(u, 6):
                pen.rect(X0 + cw * 23, y + 2, X0 + cw * 24, y + FS + 2, "amber", 1.0, fill=True)
    pen.fx = fx
    return pen


if __name__ == "__main__":
    run(draw, "boot", SECONDS, loop=False)
