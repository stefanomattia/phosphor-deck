# Data handling panel - ship computer core, memory banks and task scheduler (seamless 10 s loop)
#
# Main box: wireframe card cage with 12 modules (power, I/O, four processors, four
# memory banks and a spare) on a backplane with moving bus traffic and blinking
# status lights; memory map of all banks with the scrub cursor sweeping through.
# Sidebar: processor load, memory, error correction, upset rate, bus, storage.
# Lower panels: task table, event log, upset-rate chart, bus / CPU dials.
# Story: particle event raises the upset rate -> memory bank MM-3 collects
#        corrected errors, then an uncorrectable one -> MM-3 bypassed and its
#        contents copied to the spare -> MM-3 power-cycled and march-tested ->
#        test passed, data copied back -> spare idle again.
#
#   python data_handling.py --at 3.2       -> preview.png
#   python data_handling.py                -> data_handling.mp4
# Needs crtlib.py in the same folder.

from crtlib import *

SECONDS = 10
rng = np.random.default_rng(1311)

BOARDS = ["PWR", "IO-1", "IO-2", "CPU-A", "CPU-B", "CPU-C", "CPU-D", "MM-1", "MM-2", "MM-3", "MM-4", "MM-SP"]
BX = [-4.4 + 0.8 * i for i in range(len(BOARDS))]
MM3, SPARE = 9, 11
B_T, B_H, B_D = 0.10, 2.0, 2.4                     # board thickness, height, depth
FRONT = -1.2                                       # z of the board front edge (towards the viewer)
CAGE_C = (462, 396)
LED_PH = rng.uniform(0, TAU, (len(BOARDS), 3))
LED_K = rng.integers(2, 9, (len(BOARDS), 3))

# memory map: banks MM-1..MM-4 + spare, ROWS x COLS cells each
ROWS, COLS, PITCH = 28, 6, 12
MAP_X0, MAP_Y0, BANK_W = 962, 196, 84
USED = rng.random((5, ROWS, COLS)) < np.array([0.72, 0.64, 0.70, 0.58, 0.0])[:, None, None]
USED[4] = USED[2]                                   # the spare receives MM-3's contents
CELL_G = rng.random((5, ROWS, COLS))
_err = np.argwhere(USED[2])
ERR = _err[rng.choice(len(_err), 14, replace=False)]   # cells hit by single-bit upsets
DBE = ERR[-1]                                          # the uncorrectable (double-bit) one

TASKS = [("EXEC KERNEL", "A", 6, 12, 1.0), ("GNC LOOP 10HZ", "B", 18, 34, 100.0),
         ("THERMAL CTRL", "C", 7, 20, 500.0), ("LIFE SUPPORT", "C", 9, 26, 250.0),
         ("TELEMETRY", "A", 11, 40, 50.0), ("COMMS STACK", "B", 8, 30, 20.0),
         ("EDAC SCRUB", "D", 5, 8, 10.0)]

LOG = [
    ("SCRUB PASS 1 : BANKS MM-1 TO MM-4", "amber"),
    ("VOTER 4 / 4 AGREE : LOAD 41 PCT", "amber"),
    ("PARTICLE EVENT : SEU RATE 14 /MIN", "red"),
    ("MM-3 DOUBLE BIT ERROR : ADDR 4F2A", "red"),
    ("MM-3 BYPASSED : COPY TO SPARE", "amber"),
    ("RELOCATION COMPLETE : 168 PAGES", "amber"),
    ("MM-3 POWER CYCLE : MARCH TEST", "amber"),
    ("MM-3 MARCH TEST PASSED : 0 FAULTS", "amber"),
    ("RESTORING MM-3 FROM SPARE", "amber"),
    ("SCRUB PASS 2 : ALL BANKS NOMINAL", "amber"),
]


# ---------------------------------------------------------------- state
def seu_of(u):
    return 0.2 + 14 * step(0.16, 0.20, u) * step(0.40, 0.30, u)        # upsets per minute


_G = np.linspace(0, 1, 2001)
_C = np.concatenate([[0], np.cumsum([(seu_of(a) + seu_of(b)) / 2 * (b - a) for a, b in zip(_G[:-1], _G[1:])])])


def corrected_of(u):
    """Single-bit errors corrected during the current scrub pass (two passes per loop)."""
    start = np.floor(2 * u) / 2
    return int((np.interp(u, _G, _C) - np.interp(start, _G, _C)) * 12)


def busy_of(u):
    return step(0.36, 0.38, u) * step(0.52, 0.50, u) + step(0.72, 0.74, u) * step(0.86, 0.84, u)


class St:
    def __init__(s, u):
        s.u, s.w = u, TAU * u
        s.seu = seu_of(u)
        s.n_err = int(len(ERR) * step(0.18, 0.30, u)) if u < 0.36 else 0
        s.fault = 0.30 <= u < 0.36
        s.uncorr = 1 if 0.30 <= u < 0.72 else 0
        s.bypass = 0.36 <= u < 0.72
        s.reloc = step(0.36, 0.52, u) if u < 0.72 else 1 - step(0.72, 0.86, u)
        s.reloc = s.reloc if 0.36 <= u < 0.86 else 0.0
        s.march = step(0.52, 0.70, u) if 0.52 <= u < 0.70 else 0.0
        s.passed = 0.70 <= u < 0.72
        s.restore = step(0.72, 0.86, u) if 0.72 <= u < 0.86 else 0.0
        s.busy = busy_of(u)
        s.restart = 0.31 <= u < 0.38                     # life support task restarted from checkpoint
        s.cpu = [34 + 22 * s.busy + 3 * sin(3 * s.w), 41 + 18 * s.busy + 3 * sin(2 * s.w + 1),
                 38 + 4 * s.restart + 3 * sin(4 * s.w + 2), 12 + 30 * s.busy + 2 * sin(5 * s.w)]
        s.bus = 31 + 46 * s.busy + 4 * sin(3 * s.w)
        s.corr = corrected_of(u)
        if 0.36 <= u < 0.52:
            s.phase = "RELOCATE"
        elif 0.52 <= u < 0.70:
            s.phase = "MARCH TEST"
        elif 0.72 <= u < 0.86:
            s.phase = "RESTORE"
        else:
            s.phase = "SCRUBBING"


# ---------------------------------------------------------------- card cage
def board_style(i, s):
    """Colour and level of board i."""
    if i == MM3:
        if s.fault:
            return "red", 1.0 if blink(s.u) else 0.3
        if s.bypass and s.march > 0:
            return "amber", 0.9
        if s.passed:
            return "green", 1.0
        if s.bypass:
            return "red", 0.4
        if s.n_err > 0:
            return "amber", 0.9
    if i == SPARE and s.reloc == 0:
        return "blue", 0.55
    return "green", 0.85


def board_text(i, s):
    if i == MM3:
        if s.fault:
            return "FAULT", "red"
        if s.march > 0:
            return "TEST", "amber"
        if s.bypass:
            return "BYPASS", "red"
        if s.restore > 0:
            return "RESTORE", "amber"
    if i == SPARE:
        return ("ACTIVE", "green") if s.reloc > 0 else ("IDLE", "blue")
    if i == 6:
        return "VOTER", "green"
    return "OK", "green"


def draw_cage(pen, s):
    cam = (0.40 + 0.06 * sin(s.w), 0.30 + 0.02 * sin(2 * s.w), *CAGE_C, 32.0, 2560.0)
    V, E = box((0, 0, 0), (9.6, 2.5, 2.8))
    draw_edges(pen, np.array(V, "f"), E, cam, "green", 0.55, 0.05, 1.6)
    for x in (-4.8, 4.8):                                       # card guides
        for y in (-1.05, 1.05):
            wire(pen, np.array([(x * 0.98, y, -1.3), (x * 0.98, y, 1.3)], "f"), cam, "green", 0.35, 1.2, chunk=1)

    # backplane bus traces with traffic
    ph = flow_phase("bus", lambda u: 0.35 + 0.9 * busy_of(u), s.u, 30)
    for k, y in enumerate((-0.55, -0.15, 0.25)):
        P = np.array([(x, y, 1.35) for x in np.linspace(-4.6, 4.6, 40)], "f")
        sx, sy, _ = proj(P, *cam)
        pen.line(list(zip(sx, sy)), "blue", 0.3, 1.2)
        dashes(pen, list(zip(sx, sy)), ph * (1 if k % 2 == 0 else -1) + k * 0.3, "blue",
               0.45 + 0.4 * s.busy, 2.0, period=18, duty=0.3)

    # boards
    for i, name in enumerate(BOARDS):
        c, lvl = board_style(i, s)
        bx = BX[i]
        V, E = box((bx, 0, 0.0), (B_T, B_H, B_D))
        draw_edges(pen, np.array(V, "f"), E, cam, c, lvl, 0.05, 1.8)
        for cy_, cz in ((0.45, -0.35), (-0.35, 0.45)):         # chips on the board face
            chip = np.array([(bx + B_T / 2, cy_ - 0.22, cz - 0.3), (bx + B_T / 2, cy_ + 0.22, cz - 0.3),
                             (bx + B_T / 2, cy_ + 0.22, cz + 0.3), (bx + B_T / 2, cy_ - 0.22, cz + 0.3),
                             (bx + B_T / 2, cy_ - 0.22, cz - 0.3)], "f")
            wire(pen, chip, cam, c, 0.5 * lvl, 1.2, chunk=4)
        # status lights on the front edge
        lx, ly, _ = proj(np.array([(bx, 0.85 - 0.18 * k, FRONT) for k in range(3)], "f"), *cam)
        for k in range(3):
            on = sin(LED_K[i, k] * s.w + LED_PH[i, k]) > 0.2
            if i == MM3 and s.bypass:
                on, lc = (k == 0 and blink(s.u, 4)), "red"
            elif i == SPARE and s.reloc == 0:
                on, lc = k == 0, "blue"
            else:
                lc = "amber" if k == 0 else "green"
            pen.rect(lx[k] - 3, ly[k] - 3, lx[k] + 3, ly[k] + 3, lc, 1.0 if on else 0.2, fill=True)
        tx, ty, _ = proj(np.array([(bx, 1.05, FRONT)], "f"), *cam)
        pen.text(float(tx[0]), float(ty[0]) - 10, name, c, 13, max(lvl, 0.7), anchor="md")
        txt, tc = board_text(i, s)
        bx_, by_, _ = proj(np.array([(bx, -1.05, FRONT)], "f"), *cam)
        pen.text(float(bx_[0]), float(by_[0]) + 10, txt, tc, 11, 0.9, kind="mono", anchor="ma")

    # bulk transfer between MM-3 and the spare
    if 0.36 <= s.u < 0.52 or 0.72 <= s.u < 0.86:
        P = np.array([(x, 0.65, 1.30) for x in np.linspace(BX[MM3], BX[SPARE], 20)], "f")
        sx, sy, _ = proj(P, *cam)
        d = 1 if s.u < 0.6 else -1
        pen.line(list(zip(sx, sy)), "amber", 0.4, 1.4)
        dashes(pen, list(zip(sx, sy)), -d * 30 * s.u, "amber", 1.0, 3.0, period=14, duty=0.5)


# ---------------------------------------------------------------- memory map
def cell_xy(b, r, c):
    return MAP_X0 + b * BANK_W + c * PITCH, MAP_Y0 + r * PITCH


def draw_map(pen, s):
    u = s.u
    names = ["MM-1", "MM-2", "MM-3", "MM-4", "SPARE"]
    pen.text(MAP_X0, MAP_Y0 - 50, "MEMORY MAP", "blue", 15, 0.9)
    addr = frac(2 * u) * 4 * ROWS * COLS                     # scrub cursor, two passes per loop
    for b in range(5):
        x0, y0 = cell_xy(b, 0, 0)
        bad = b == 2 and (s.fault or s.bypass)
        hc = "red" if bad else ("blue" if b == 4 and s.reloc == 0 else "green")
        pen.text(x0 + COLS * PITCH / 2, y0 - 12, names[b], hc, 13, 0.95, anchor="md")
        pen.rect(x0 - 3, y0 - 3, x0 + COLS * PITCH + 1, y0 + ROWS * PITCH + 1, hc, 0.5, 1.2)
        for r in range(ROWS):
            for c in range(COLS):
                x, y = cell_xy(b, r, c)
                used = USED[b, r, c]
                g = CELL_G[b, r, c]
                if b == 4:                                    # spare: filled up to the copy front
                    used = used and r < s.reloc * ROWS
                if b == 2:
                    if s.bypass and s.march == 0 and not s.passed:
                        if r < s.reloc * ROWS:                # already copied out
                            pen.rect(x + 1, y + 1, x + PITCH - 2, y + PITCH - 2, "red", 0.25, 1.0)
                            continue
                    if s.march > 0:                           # march test: two sweeps over every cell
                        sweep = s.march * 2
                        front = frac(sweep) * ROWS
                        col = "blue" if sweep < 1 else "green"
                        if r < front:
                            pen.rect(x + 1, y + 1, x + PITCH - 2, y + PITCH - 2, col, 0.75, fill=True)
                        elif sweep >= 1:
                            pen.rect(x + 1, y + 1, x + PITCH - 2, y + PITCH - 2, "blue", 0.75, fill=True)
                        else:
                            pen.rect(x + 1, y + 1, x + PITCH - 2, y + PITCH - 2, "amber", 0.25, 1.0)
                        continue
                    if s.restore > 0:
                        used = used and r < s.restore * ROWS
                    if s.passed:
                        pen.rect(x + 1, y + 1, x + PITCH - 2, y + PITCH - 2, "green", 0.9, 1.4)
                        continue
                if used:
                    pen.rect(x + 1, y + 1, x + PITCH - 2, y + PITCH - 2, "green", 0.45 + 0.35 * g, fill=True)
                else:
                    pen.rect(x + 1, y + 1, x + PITCH - 2, y + PITCH - 2, "blue", 0.22, 1.0)

    # corrected upsets and the uncorrectable cell in MM-3
    for k in range(s.n_err):
        r, c = ERR[k]
        x, y = cell_xy(2, r, c)
        if k == len(ERR) - 1 and s.fault:
            lvl = 1.0 if blink(u) else 0.35
            pen.rect(x - 2, y - 2, x + PITCH + 1, y + PITCH + 1, "red", lvl, 2.0)
            pen.rect(x + 1, y + 1, x + PITCH - 2, y + PITCH - 2, "red", lvl, fill=True)
        else:
            pen.rect(x + 1, y + 1, x + PITCH - 2, y + PITCH - 2, "amber", 1.0, fill=True)

    # scrub cursor with a short fading trail (skips nothing; dim while passing a bypassed bank)
    if s.phase == "SCRUBBING" or s.phase == "MARCH TEST":
        for t in range(8):
            a = int(addr) - t
            if a < 0:
                continue
            b, rem = divmod(a, ROWS * COLS)
            r, c = divmod(rem, COLS)
            x, y = cell_xy(b, r, c)
            dim = 0.35 if (b == 2 and s.bypass) else 1.0
            pen.rect(x, y, x + PITCH - 1, y + PITCH - 1, "amber", dim * (1 - t / 8), 1.6 if t else 2.4)
        a = int(addr)
        pen.text(MAP_X0 + 5 * BANK_W - 12, MAP_Y0 - 50, f"ADDR {a * 97 % 65536:04X}", "amber", 14, 0.95,
                 kind="mono", anchor="ra")

    # copy front between MM-3 and the spare
    if 0.36 <= u < 0.52 or 0.72 <= u < 0.86:
        r = min(ROWS - 1, int((s.reloc if u < 0.6 else s.restore) * ROWS))
        x1, y1 = cell_xy(2, r, COLS)
        x2, _ = cell_xy(4, r, 0)
        y = y1 + PITCH / 2
        pen.line([(x1, y), (x2 - 4, y)], "amber", 0.4, 1.2)
        dashes(pen, [(x1, y), (x2 - 4, y)], (-30 if u < 0.6 else 30) * u, "amber", 1.0, 2.4, period=12)

    # legend
    ly = MAP_Y0 + ROWS * PITCH + 22
    for k, (c, t, fill) in enumerate((("green", "USED", True), ("blue", "FREE", False),
                                      ("amber", "CORRECTED", True), ("red", "FAULT", True))):
        x = MAP_X0 + k * 104
        if fill:
            pen.rect(x, ly, x + 10, ly + 10, c, 0.9, fill=True)
        else:
            pen.rect(x, ly, x + 10, ly + 10, c, 0.6, 1.2)
        pen.text(x + 16, ly + 5, t, c, 11, 0.9, anchor="lm")


# ---------------------------------------------------------------- sidebar
def sidebar(pen, s):
    u = s.u
    q = St(np.floor(u * 20) / 20)
    secs = 211 * 86400 + 14 * 3600 + 27 * 60 + 3 + int(u * SECONDS)
    clock_box(pen, "SYSTEM UPTIME", "", f"{secs // 86400:04d}:{secs % 86400 // 3600:02d}:"
                                        f"{secs % 3600 // 60:02d}:{secs % 60:02d}")
    field(pen, u, 156, "PROCESSOR LOAD  A / B / C / D", [f"{v:2.0f}%" for v in q.cpu])
    used = 168 + (40 if 0.36 <= u < 0.86 else 0)
    field(pen, u, 236, "MEMORY  USED / FREE", [f"{used:3d} KW", f"{256 - used:3d} KW"])
    field(pen, u, 316, "EDAC  CORRECTED / UNCORR", [f"{s.corr:4d}", f"{s.uncorr:2d}"], s.fault)
    field(pen, u, 396, "SINGLE EVENT UPSETS", [f"{q.seu:4.1f} /MIN"], q.seu > 5)
    field(pen, u, 476, "BUS LOAD  /  RETRIES", [f"{q.bus:3.0f} PCT", f"{int(3 * s.busy):2d}"])
    field(pen, u, 556, "MASS STORAGE", [f"{61.2 + 0.4 * s.busy:5.1f} PCT"])
    field(pen, u, 636, "VOTER  /  WATCHDOG", ["4 / 4", "OK"])
    pen.text(1430, 740, "MEMORY BANKS", "blue", 18)
    pen.line([(1430, 766), (1860, 766)], "blue", 0.5, 1.4)
    fills = [USED[b].mean() for b in range(4)]
    for b in range(4):
        v = fills[b]
        if b == 2:
            v = v * (1 - s.reloc) if s.bypass else v * (s.restore if s.restore > 0 else 1)
            if s.restore == 0 and 0.36 <= u < 0.72:
                v = 0.0
        block_gauge(pen, 782 + 40 * b, f"MM-{b + 1}", v, bad=(b == 2 and (s.fault or s.bypass)) and blink(u))
    block_gauge(pen, 942, "SPARE", fills[2] * s.reloc)
    block_gauge(pen, 982, "STOR", 0.612)


# ---------------------------------------------------------------- lower panels
def lower(pen, s):
    u = s.u
    q = St(np.floor(u * 15) / 15)
    rows = []
    for i, (name, cpu, load, mem, cyc) in enumerate(TASKS):
        ld = load * (1 + 0.15 * sin(3 * q.w + i))
        if name == "EDAC SCRUB":
            ld += 25 * s.busy
            st = (s.phase, "amber", 1.0 if s.phase != "SCRUBBING" else 0.85)
        elif name == "LIFE SUPPORT" and s.restart:
            st = ("RESTART" if blink(u) else "", "red", 1.0)
        elif name == "TELEMETRY" and s.busy > 0.5:
            st = ("DEFERRED", "amber", 1.0)
        else:
            st = ("RUNNING", "amber", 0.85)
        rows.append([name, cpu, f"{ld:4.1f}", f"{mem:3d}", f"{cyc:6.1f}", st])
    table(pen, (56, 270, 340, 440, 540, 660), ("TASK", "CPU", "LOAD %", "MEM KW", "CYCLE MS", "STATUS"),
          rows, dy=23)
    log(pen, u, LOG)
    bits(pen, u)

    strip(pen, (960, 660, 1390, 740), lambda p: seu_of(p) / 15, u, "SINGLE EVENT UPSETS")
    dial(pen, 1035, 840, 50, s.bus / 100, "BUS LOAD", f"{s.bus:3.0f} PCT")
    cpu_avg = float(np.mean(s.cpu))
    dial(pen, 1165, 840, 50, cpu_avg / 100, "CPU AVERAGE", f"{cpu_avg:3.0f} PCT")
    vbar(pen, 1262, 780, 950, s.reloc, "COPY", f"{s.reloc * 100:3.0f}")
    vbar(pen, 1332, 780, 950, s.march, "TEST", f"{s.march * 100:3.0f}", "amber" if s.march > 0 else "green")
    hbar(pen, 994, frac(2 * u), "SCRUB")
    hbar(pen, 1016, 0.612, "STOR")


# ---------------------------------------------------------------- frame
def draw(u):
    pen = Pen()
    s = St(u)
    draw_cage(pen, s)
    draw_map(pen, s)
    clip_view(pen)
    if s.fault:
        status, mode = "MM-3 UNCORRECTABLE ERROR", "alert"
    elif 0.18 <= u < 0.30:
        status, mode = "PARTICLE EVENT : SEU HIGH", "alert"
    elif s.phase == "RELOCATE":
        status, mode = "RELOCATING MM-3 TO SPARE", "active"
    elif s.phase == "MARCH TEST":
        status, mode = "MM-3 MARCH TEST", "active"
    elif s.passed:
        status, mode = "MM-3 TEST PASSED", "normal"
    elif s.phase == "RESTORE":
        status, mode = "RESTORING MM-3", "active"
    else:
        status, mode = "SCRUB CYCLE NOMINAL", "normal"
    layout(pen, u, "DATA HANDLING", status, mode,
           f"DMS :1:   PASS :{1 if u < 0.5 else 2}:   VOTER :4/4:", crosses=False)
    sidebar(pen, s)
    lower(pen, s)
    return pen


if __name__ == "__main__":
    run(draw, "data_handling", SECONDS)
