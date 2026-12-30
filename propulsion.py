# Propulsion panel - main engine start-up, mainstage burn and shutdown (seamless loop)
#
# Main box: wireframe engine (chamber, bell nozzle, turbopumps, feed lines and
# regenerative coolant coil) with moving propellant flow and an exhaust plume.
# Sidebar: engine parameters and valve states. Lower panels: start sequence
# table, event log, chamber-pressure chart, turbopump dials, tank pressures.
#
#   python propulsion.py --at 4       -> preview.png
#   python propulsion.py              -> propulsion.mp4
# Needs crtlib.py in the same folder.

from crtlib import *

SECONDS = 10
CAM_C = (790, 430)

PHASES = [("PRE-START CHECKS", 0.00, 0.11), ("CHILLDOWN", 0.11, 0.22), ("IGNITION", 0.22, 0.28),
          ("THROTTLE UP", 0.28, 0.36), ("MAINSTAGE", 0.36, 0.66), ("SHUTDOWN", 0.66, 0.76),
          ("SAFING", 0.76, 1.00)]
T_IGN = 0.22

LOG = [
    ("PRE-START CHECKS COMPLETE", "amber"),
    ("CHILLDOWN : LOX 92 K  LH2 24 K", "amber"),
    ("PRE-VALVES OPEN : TANKS PRESSURISED", "amber"),
    ("IGNITION CONFIRMED : PC 46 BAR", "amber"),
    ("THROTTLE UP : 100 PCT RATED THRUST", "amber"),
    ("LOX TURBOPUMP VIBRATION 2.1 G", "red"),
    ("VIBRATION DAMPED : 0.6 G", "amber"),
    ("MAIN ENGINE CUTOFF", "amber"),
    ("HELIUM PURGE : FLOW NOMINAL", "amber"),
    ("ENGINE SAFED : STANDBY", "amber"),
]

VALVES = [("PRE-VALVES", 0.16, 0.80), ("MAIN FUEL", 0.22, 0.74), ("MAIN OXIDISER", 0.225, 0.735),
          ("GAS GENERATOR", 0.24, 0.74), ("IGNITER", 0.22, 0.30), ("HELIUM PURGE", 0.76, 0.90)]


# ---------------------------------------------------------------- state
def chill_of(u):
    return step(0.11, 0.16, u) * step(0.82, 0.77, u)


def thr_of(u):
    return (0.22 * step(0.22, 0.25, u) + 0.78 * step(0.28, 0.36, u)) * step(0.76, 0.66, u)


class St:
    def __init__(s, u):
        s.u, s.w = u, TAU * u
        s.chill = chill_of(u)
        s.thr = thr_of(u)
        s.ign = 0.22 <= u < 0.30
        s.vib = step(0.47, 0.50, u) * step(0.60, 0.55, u)
        s.purge = step(0.76, 0.78, u) * step(0.92, 0.88, u)
        s.pc = 206 * s.thr + 0.6 * s.thr * sin(9 * s.w)
        s.thrust = 2280 * s.thr
        s.rpm_l = 28000 * s.thr + 2500 * s.chill * (1 - s.thr)
        s.rpm_f = 35500 * s.thr + 3000 * s.chill * (1 - s.thr)
        s.p_lox = 2.1 + 1.3 * step(0.14, 0.20, u) * step(0.86, 0.80, u) - 0.15 * s.thr
        s.p_lh2 = 1.6 + 1.0 * step(0.14, 0.20, u) * step(0.86, 0.80, u) - 0.12 * s.thr
        s.wall = 290 + 1500 * s.thr + 60 * s.purge
        s.gim_p = 0.35 * s.thr * sin(2 * s.w)
        s.gim_y = 0.25 * s.thr * cos(3 * s.w)
        s.vib_g = 0.4 * s.thr + 1.7 * s.vib


def rate_prop(u):
    return 0.12 * chill_of(u) + thr_of(u)


def rate_cool(u):
    return 0.08 * chill_of(u) + thr_of(u)


# ---------------------------------------------------------------- engine geometry
def r_prof(x):
    x = np.asarray(x, "f")
    return np.where(x >= 3.4, 0.95 - 0.40 * np.clip((x - 3.4) / 0.5, 0, 1) ** 2,
           np.where(x >= 2.2, 0.95,
           np.where(x >= 1.6, 0.5 + 0.45 * smooth((x - 1.6) / 0.6),
                    0.5 + 1.9 * np.clip((1.6 - x) / 4.6, 0, 1) ** 0.62)))


STATIONS = [3.9, 3.7, 3.4, 3.0, 2.6, 2.2, 1.9, 1.6, 1.2, 0.5, -0.4, -1.5, -3.0]
XS = np.linspace(-3.0, 3.9, 70)
PUMPS = {"LOX": 0.85, "FUEL": -0.85}
LOX_IN = [(7.4, 3.3, 0.85), (4.9, 3.3, 0.85), (4.9, 1.8, 0.85), (4.3, 1.8, 0.85)]
LOX_OUT = [(2.5, 1.8, 0.85), (2.25, 1.8, 0.85), (2.25, 2.55, 0.35), (4.35, 2.55, 0.25),
           (4.35, 0.7, 0.15), (3.9, 0.45, 0.1)]
FUEL_IN = [(7.4, 2.9, -0.85), (5.2, 2.9, -0.85), (5.2, 1.8, -0.85), (4.3, 1.8, -0.85)]
FUEL_OUT = [(2.5, 1.8, -0.85), (2.25, 1.8, -0.85), (2.25, 2.3, -1.65), (-2.4, 2.3, -1.65),
            (-2.4, 1.9, -1.3)]


def helix():
    t = np.linspace(0, 1, 500)
    x = -2.4 + 5.6 * t
    a = 7 * TAU * t - 0.6
    r = r_prof(x) + 0.07
    return np.stack([x, r * cos(a), r * sin(a)], 1)


HELIX = helix()


def dense3(pts, n=24):
    pts = np.asarray(pts, "f")
    out = [pts[0]]
    for a, b in zip(pts[:-1], pts[1:]):
        t = np.linspace(0, 1, n + 1)[1:, None]
        out.extend(a + (b - a) * t)
    return np.array(out)


def draw_engine(pen, s):
    cam = (0.55 + 0.2 * sin(s.w), 0.24 + 0.04 * sin(2 * s.w), *CAM_C, 22.0, 1420.0)

    # plume first (behind everything else in the box)
    if s.thr > 0.02:
        L = s.thr * (0.92 + 0.08 * sin(41 * s.w))
        for k in range(10):
            a = TAU * k / 10 + 0.3
            p0 = (-3.0, 2.35 * cos(a), 2.35 * sin(a))
            p1 = (-3.0 - 6.5 * L, 1.1 * cos(a), 1.1 * sin(a))
            wire(pen, dense3([p0, p1], 12), cam, "amber", 0.75 * s.thr, 1.6)
        for k in range(6):
            x = -3.0 - (0.4 + 0.9 * k) * L
            r = 2.2 - 0.18 * k
            fl = 0.6 + 0.4 * sin((23 + 7 * k) * s.w + k)
            wire(pen, circle3((x, 0, 0), r, "x", 36), cam, "amber", 0.6 * s.thr * fl, 1.6)
            wire(pen, circle3((x, 0, 0), 0.5 + 0.25 * sin(k * 1.7 + 11 * s.w), "x", 24), cam,
                 "red", 0.9 * s.thr * fl, 2.0)

    # nozzle and chamber: rings + meridians
    for x in STATIONS:
        ring = circle3((x, 0, 0), float(r_prof(x)), "x", 48)
        wire(pen, ring, cam, "green", 0.8, 2.0 if x in (3.4, 1.6, -3.0) else 1.6)
        if 1.0 <= x <= 2.7 and s.thr > 0.02:
            wire(pen, ring, cam, "red", 0.9 * s.thr, 2.0)
    for k in range(16):
        a = TAU * k / 16
        r = r_prof(XS)
        wire(pen, np.stack([XS, r * cos(a), r * sin(a)], 1), cam, "green", 0.7, 1.4)
    wire(pen, circle3((-2.4, 0, 0), 2.35, "x", 48), cam, "green", 0.8, 2.2)      # coolant manifold

    # turbopumps
    for name, z in PUMPS.items():
        for x in (2.5, 3.0, 3.6, 4.3):
            r = 0.55 if x == 3.0 else 0.38
            wire(pen, circle3((x, 1.8, z), r, "x", 24), cam, "green", 0.85, 1.8)
        for k in range(8):
            a = TAU * k / 8
            wire(pen, np.array([(2.5, 1.8 + 0.38 * cos(a), z + 0.38 * sin(a)),
                                (4.3, 1.8 + 0.38 * cos(a), z + 0.38 * sin(a))]), cam, "green", 0.6, 1.2, chunk=1)
        if s.vib > 0.05 and name == "LOX" and blink(s.u):
            wire(pen, circle3((3.0, 1.8, z), 0.75, "x", 24), cam, "red", s.vib, 2.2)

    # feed lines: pipe + moving propellant
    ph = flow_phase("prop", rate_prop, s.u, 30)
    phc = flow_phase("cool", rate_cool, s.u, 40)
    for pts, c in ((LOX_IN, "amber"), (LOX_OUT, "amber"), (FUEL_IN, "blue"), (FUEL_OUT, "blue")):
        P = dense3(pts)
        wire(pen, P, cam, "green", 0.45, 1.4, chunk=24)
        if rate_prop(s.u) > 0.01:
            sx, sy, _ = proj(P, *cam)
            dashes(pen, np.stack([sx, sy], 1), ph, c, min(1, 0.35 + rate_prop(s.u)), 2.6)
    wire(pen, HELIX, cam, "green", 0.35, 1.0, chunk=20)
    if rate_cool(s.u) > 0.01:
        sx, sy, _ = proj(HELIX, *cam)
        dashes(pen, np.stack([sx, sy], 1), phc, "blue", min(1, 0.3 + rate_cool(s.u)), 2.0, period=34)

    # purge: helium puffs out of the nozzle
    if s.purge > 0.02:
        for k in range(5):
            x = -3.0 - 1.2 * frac(3 * s.u + k / 5) * 3
            wire(pen, circle3((x, 0, 0), 0.6 + 0.5 * frac(3 * s.u + k / 5), "x", 24), cam,
                 "blue", 0.6 * s.purge * (1 - frac(3 * s.u + k / 5)), 1.6)

    # igniter spark
    if s.ign and sin(40 * s.w) > -0.3:
        sx, sy, _ = proj(np.array([[3.7, 0, 0]]), *cam)
        x, y = float(sx[0]), float(sy[0])
        for k in range(8):
            a = TAU * k / 8 + 3 * s.w
            r = 10 + 8 * frac(k * 0.37 + 7 * s.u)
            pen.line([(x, y), (x + r * cos(a), y + r * sin(a))], "red", 1.0, 2.0)

    anchors = np.array([(3.9, 0.55, 0), (3.6, 2.2, 0.85), (3.6, 2.2, -0.85), (1.6, -0.5, 0),
                        (-1.0, -1.9, 0.6), (-2.4, -2.35, 0)], "f")
    s.ax, s.ay, _ = proj(anchors, *cam)


def callouts(pen, s):
    v = [
        ("INJECTOR", "R", 170, f"PC {s.pc:5.1f} BAR", False),
        ("LOX TURBOPUMP", "R", 300, f"{s.rpm_l:5.0f} RPM  {s.vib_g:3.1f} G", s.vib > 0.4),
        ("FUEL TURBOPUMP", "R", 430, f"{s.rpm_f:5.0f} RPM", False),
        ("THROAT", "L", 170, f"WALL {290 + 2900 * s.thr:4.0f} K", False),
        ("REGEN COOLANT", "L", 470, f"{38 * rate_cool(s.u):4.1f} KG/S", False),
        ("NOZZLE EXTENSION", "L", 580, f"WALL {s.wall:4.0f} K", False),
    ]
    for i, (name, side, ly, val, bad) in enumerate(v):
        lvl = 1.0 if not bad or blink(s.u) else 0.3
        callout(pen, s.ax[i], s.ay[i], side, ly, name, val,
                "red" if bad else "green", "red" if bad else "amber", lvl)


# ---------------------------------------------------------------- sidebar
def sidebar(pen, s):
    q = St(np.floor(s.u * 20) / 20)              # stepped readouts
    t = (s.u - T_IGN) * SECONDS
    clock = "T --.--" if s.u >= 0.90 else f"T{'+' if t >= 0 else '-'}{abs(t):05.2f}"   # blank once safed
    clock_box(pen, "SEQUENCE TIME", "FROM IGNITION", clock)
    firing = q.thr > 0.05
    field(pen, s.u, 156, "CHAMBER PRESSURE", [f"{q.pc:5.1f} BAR"])
    field(pen, s.u, 236, "THRUST", [f"{q.thrust:6.0f} KN", f"{q.thr * 100:3.0f} PCT"])
    field(pen, s.u, 316, "MIXTURE  /  ISP", [f"{6.0 + 0.02 * sin(q.w):4.2f}" if firing else "-.--",
                                            f"{452 - 2 * sin(q.w):3.0f} S" if firing else "--- S"])
    field(pen, s.u, 396, "TANK PRESSURE  LOX / LH2", [f"{q.p_lox:4.2f}", f"{q.p_lh2:4.2f} BAR"])
    field(pen, s.u, 476, "TURBOPUMP  LOX / FUEL", [f"{q.rpm_l:5.0f}", f"{q.rpm_f:5.0f} RPM"], s.vib > 0.4)
    field(pen, s.u, 556, "NOZZLE WALL TEMP", [f"{q.wall:4.0f} K"])
    field(pen, s.u, 636, "GIMBAL  PITCH / YAW", [f"{q.gim_p:+5.2f}", f"{q.gim_y:+5.2f} DEG"])

    pen.text(1430, 740, "VALVES", "blue", 18)
    pen.line([(1430, 766), (1860, 766)], "blue", 0.5, 1.4)
    for i, (name, a, b) in enumerate(VALVES):
        y = 784 + 38 * i
        is_open = a <= s.u < b
        pen.text(1430, y + 14, name, "blue", 16, 0.9, anchor="lm")
        if is_open:
            pen.rect(1700, y, 1800, y + 28, "blue", 0.9, fill=True)
            pen.text(1750, y + 14, "OPEN", "blue", 16, 0.0, kind="mono", anchor="mm")
        else:
            pen.rect(1700, y, 1800, y + 28, "blue", 0.6, 1.6)
            pen.text(1750, y + 14, "SHUT", "blue", 16, 0.6, kind="mono", anchor="mm")


# ---------------------------------------------------------------- lower panels
def lower(pen, s):
    rows = []
    for k, (name, a, b) in enumerate(PHASES):
        plan = (a - T_IGN) * SECONDS
        plan_s = f"T{'+' if plan >= 0 else '-'}{abs(plan):04.1f}"
        if s.u >= a:
            act = plan + 0.03 * ((k * 7) % 5 - 2)
            act_s = f"T{'+' if act >= 0 else '-'}{abs(act):04.1f}"
        else:
            act_s = "--.-"
        if s.u >= b:
            st = ("DONE", "amber", 0.85)
        elif s.u >= a:
            st = ("ACTIVE", "red" if k in (2, 5) else "amber", 1.0 if blink(s.u, 6) else 0.35)
        else:
            st = ("PENDING", "amber", 0.5)
        lvl = 1.0 if a <= s.u < b else 0.75
        rows.append([(name, "amber", lvl), (plan_s, "amber", lvl), (act_s, "amber", lvl), st])
    table(pen, (56, 360, 520, 700), ("SEQUENCE STEP", "T PLAN", "T ACTUAL", "STATUS"), rows, dy=23)
    log(pen, s.u, LOG)
    bits(pen, s.u)

    strip(pen, (960, 660, 1390, 740), lambda p: thr_of(p) * (0.97 + 0.03 * sin(9 * TAU * p)),
          s.u, "CHAMBER PRESSURE")
    dial(pen, 1035, 840, 50, s.rpm_l / 40000, "LOX TP", f"{s.rpm_l:5.0f}", "red" if s.vib > 0.4 else "green")
    dial(pen, 1165, 840, 50, s.rpm_f / 40000, "FUEL TP", f"{s.rpm_f:5.0f}")
    vbar(pen, 1262, 780, 950, (s.p_lox - 1.5) / 2.5, "LOX", f"{s.p_lox:3.1f}")
    vbar(pen, 1332, 780, 950, (s.p_lh2 - 1.0) / 2.0, "LH2", f"{s.p_lh2:3.1f}")
    hbar(pen, 994, s.vib_g / 2.5, "VIB", "red" if s.vib > 0.4 else "green")
    hbar(pen, 1016, 0.5 + s.gim_p, "GIMBAL")


# ---------------------------------------------------------------- frame
def draw(u):
    pen = Pen()
    s = St(u)
    draw_engine(pen, s)
    clip_view(pen)
    callouts(pen, s)
    active = next(n for n, a, b in PHASES if a <= u < b)
    if s.vib > 0.4:
        status, mode = "LOX TURBOPUMP VIBRATION", "alert"
    elif 0.22 <= u < 0.76:
        status, mode = active, "active"
    else:
        status, mode = active, "normal"
    layout(pen, u, "PROPULSION", status, mode, f"ENGINE :M1:   BURN :{'ON ' if s.thr > 0.05 else 'OFF'}:")
    sidebar(pen, s)
    lower(pen, s)
    return pen


if __name__ == "__main__":
    run(draw, "propulsion", SECONDS)
