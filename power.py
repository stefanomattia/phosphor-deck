# Power panel - reactor, turbo-generators, two main buses, battery and loads (seamless loop)
#
# Main box: wireframe reactor vessel (fuel rods, moving control rods, core glow)
# feeding a one-line distribution diagram with breakers and moving current flow.
# Story: drive-preheat load overloads bus A -> generator breaker G1 trips ->
# bus tie closes, refinery load shed, battery supports -> reactor output raised ->
# TG-1 resynchronised, tie opens, loads restored -> battery recharges.
#
#   python power.py --at 4.5       -> preview.png
#   python power.py                -> power.mp4
# Needs crtlib.py in the same folder.

from crtlib import *

SECONDS = 10
V_NOM = 400.0
REACTOR_C = (290, 410)

LOADS = [("PROPULSION", "A", 95), ("LIFE SUPPORT", "A", 140), ("DRIVE PREHEAT", "A", 20),
         ("NAV / AOCS", "B", 60), ("THERMAL CTRL", "B", 110), ("COMMS ARRAY", "B", 35),
         ("REFINERY LINK", "B", 120)]
LOAD_Y = [180, 238, 296, 418, 476, 534, 592]
BUS_X = 800

LOG = [
    ("POWER DISTRIBUTION NOMINAL", "amber"),
    ("BUS A 255 KW : TG-1 AT 58 PCT", "amber"),
    ("DRIVE PREHEAT ON : BUS A LOAD RISING", "amber"),
    ("TG-1 OVERCURRENT : BKR G1 TRIPPED", "red"),
    ("BUS TIE CLOSED : REFINERY LOAD SHED", "amber"),
    ("REACTOR OUTPUT RAISED : 88 PCT", "amber"),
    ("TG-1 RESYNCHRONISED : BKR G1 CLOSED", "amber"),
    ("BUS TIE OPEN : REFINERY RESTORED", "amber"),
    ("BATTERY RECHARGING : 180 KW", "amber"),
    ("REACTOR OUTPUT TRIMMED : 72 PCT", "amber"),
]


# ---------------------------------------------------------------- state
class St:
    def __init__(s, u):
        s.u, s.w = u, TAU * u
        s.heat = step(0.20, 0.28, u) * step(0.72, 0.66, u)
        s.g1_open = 0.30 <= u < 0.60
        s.dead_a = 0.30 <= u < 0.31
        s.tie = 0.31 <= u < 0.66
        s.shed = 0.32 <= u < 0.66
        s.react = 0.72 + 0.16 * step(0.40, 0.50, u) * step(0.92, 0.82, u)
        s.batt = (0.9 * step(0.31, 0.32, u) * step(0.52, 0.44, u)
                  - 0.6 * step(0.66, 0.70, u) * step(0.95, 0.86, u))       # + = discharging
        s.soc = 0.86 - 0.05 * step(0.31, 0.48, u) + 0.05 * step(0.68, 0.94, u)
        s.ins = 0.62 - 0.30 * (s.react - 0.72) / 0.16                       # control rod insertion
        s.core_t = 905 + 260 * (s.react - 0.72) / 0.16 + 4 * sin(3 * s.w)
        s.kw = []
        for i, (name, bus, base) in enumerate(LOADS):
            kw = base + 3 * sin((i + 1) * s.w + i)
            if name == "DRIVE PREHEAT":
                kw = 20 + 260 * s.heat
            if name == "REFINERY LINK" and s.shed:
                kw = 0.0
            if bus == "A" and s.dead_a:
                kw = 0.0
            s.kw.append(kw)
        s.load_a = sum(k for k, (_, b, _) in zip(s.kw, LOADS) if b == "A")
        s.load_b = sum(k for k, (_, b, _) in zip(s.kw, LOADS) if b == "B")
        s.tie_kw = s.load_a if (s.tie and s.g1_open) else 0.0
        s.batt_kw = 200 * s.batt
        s.tg1 = 0.0 if s.g1_open else s.load_a
        s.tg2 = s.load_b + s.tie_kw - max(0.0, s.batt_kw) + max(0.0, -s.batt_kw)
        s.v_a = 0.0 if s.dead_a else V_NOM - 0.08 * (s.load_a - 250) - (6 if s.tie and s.g1_open else 0)
        s.v_b = V_NOM - 0.05 * (s.tg2 - 330)
        s.over_a = s.load_a > 440 and not s.g1_open
        s.rpm1 = 3000 - 380 * step(0.30, 0.40, u) * step(0.60, 0.52, u) + 4 * sin(5 * s.w)
        s.rpm2 = 3000 - 25 * s.batt + 4 * cos(5 * s.w)


def kw_rate(i):
    return lambda u: St(u).kw[i] / 220


RATES = {
    "steam1": lambda u: St(u).react * (0.15 if St(u).g1_open else 1.0),
    "steam2": lambda u: St(u).react,
    "g1": lambda u: St(u).tg1 / 220,
    "g2": lambda u: St(u).tg2 / 220,
    "tie": lambda u: -St(u).tie_kw / 220,          # flows from bus B up to bus A
    "batt": lambda u: St(u).batt_kw / 120,
}
for _i in range(len(LOADS)):
    RATES[f"load{_i}"] = kw_rate(_i)


def phase(key, u):
    return flow_phase(key, RATES[key], u, 25)


def flow(pen, pts, key, rate, u, c="amber"):
    pen.line(pts, "green", 0.45, 1.6)
    if abs(rate) > 0.02:
        dashes(pen, pts, phase(key, u), c, min(1.0, 0.35 + abs(rate)), 2.6)


def breaker(pen, x, y, state, u):
    """state: 'closed' | 'open' | 'trip'."""
    pen.rect(x - 9, y - 9, x + 9, y + 9, "green", 0.0, fill=True)
    pen.rect(x - 9, y - 9, x + 9, y + 9, "amber", 0.0, fill=True)
    if state == "closed":
        pen.rect(x - 8, y - 8, x + 8, y + 8, "green", 0.95, fill=True)
    elif state == "open":
        pen.rect(x - 8, y - 8, x + 8, y + 8, "green", 0.8, 2.0)
    else:
        lvl = 1.0 if blink(u) else 0.3
        pen.rect(x - 8, y - 8, x + 8, y + 8, "red", lvl, 2.0)
        pen.line([(x - 8, y - 8), (x + 8, y + 8)], "red", lvl, 2.0)
        pen.line([(x - 8, y + 8), (x + 8, y - 8)], "red", lvl, 2.0)


# ---------------------------------------------------------------- reactor
def draw_reactor(pen, s):
    cam = (s.w, 0.33, *REACTOR_C, 22.0, 1500.0)
    for y in (-1.6, -0.8, 0.0, 0.8, 1.6):
        wire(pen, circle3((0, y, 0), 1.5, "y", 48), cam, "green", 0.8, 2.0 if abs(y) == 1.6 else 1.5)
    for k in range(12):
        a = TAU * k / 12
        wire(pen, np.array([(1.5 * cos(a), -1.6, 1.5 * sin(a)), (1.5 * cos(a), 1.6, 1.5 * sin(a))]),
             cam, "green", 0.6, 1.4, chunk=1)
    for t in (0.45, 0.9, 1.25):                    # domes
        for sgn in (1, -1):
            wire(pen, circle3((0, sgn * (1.6 + 0.55 * sin(t)), 0), 1.5 * cos(t), "y", 36), cam, "green", 0.7, 1.5)
    # fuel rods
    for ring_r, n in ((0.45, 6), (0.95, 12)):
        for k in range(n):
            a = TAU * k / n + (0.2 if n == 12 else 0)
            wire(pen, np.array([(ring_r * cos(a), -1.25, ring_r * sin(a)), (ring_r * cos(a), 1.05, ring_r * sin(a))]),
                 cam, "green", 0.5, 1.2, chunk=1)
    # core glow
    glow = 0.45 + 0.55 * (s.react - 0.72) / 0.16
    for y in (-0.7, -0.1, 0.5):
        fl = 0.8 + 0.2 * sin(17 * s.w + 3 * y)
        wire(pen, circle3((0, y, 0), 1.15, "y", 36), cam, "red", 0.75 * glow * fl, 1.8)
    # control rods (drive mechanisms above the head)
    bottom = 1.05 - 2.2 * s.ins
    for k in range(4):
        a = TAU * k / 4 + pi / 4
        x, z = 0.7 * cos(a), 0.7 * sin(a)
        wire(pen, np.array([(x, 3.0, z), (x, bottom, z)]), cam, "amber", 0.95, 2.6, chunk=1)
        wire(pen, circle3((x, 2.55, z), 0.14, "y", 12), cam, "amber", 0.8, 1.6)
    # coolant loop to the turbo-generators (fixed in screen space)
    pen.text(REACTOR_C[0], 600, "REACTOR  R-1", "green", 15, 0.9, anchor="ma")


# ---------------------------------------------------------------- one-line diagram
def draw_grid(pen, s):
    u = s.u
    # steam lines reactor -> generators
    flow(pen, [(405, 330), (560, 330), (560, 235), (600, 235)], "steam1", RATES["steam1"](u), u, "blue")
    flow(pen, [(405, 480), (560, 480), (560, 445), (600, 445)], "steam2", RATES["steam2"](u), u, "blue")
    for y0, name, rpm, bad in ((210, "TG-1", s.rpm1, s.g1_open), (420, "TG-2", s.rpm2, False)):
        c = "red" if bad and blink(u) else "green"
        pen.rect(600, y0, 700, y0 + 50, c, 0.95, 2.2)
        pen.text(650, y0 + 16, name, c, 16, 1.0, anchor="mm")
        pen.text(650, y0 + 36, f"{rpm:4.0f} RPM", c, 12, 0.9, kind="mono", anchor="mm")
    pen.rect(600, 540, 700, 590, "green", 0.95, 2.2)
    pen.text(650, 556, "BATT", "green", 16, 1.0, anchor="mm")
    pen.text(650, 576, f"{s.soc * 100:4.1f} %", "green", 12, 0.9, kind="mono", anchor="mm")

    # generator / battery feeders
    flow(pen, [(700, 235), (BUS_X, 235)], "g1", RATES["g1"](u), u)
    flow(pen, [(700, 445), (BUS_X, 445)], "g2", RATES["g2"](u), u)
    flow(pen, [(700, 565), (BUS_X, 565)], "batt", RATES["batt"](u), u)
    flow(pen, [(BUS_X, 395), (BUS_X, 305)], "tie", -RATES["tie"](u), u)

    # buses
    a_c = "red" if (s.over_a or s.dead_a) and blink(u) else "green"
    pen.line([(BUS_X, 165), (BUS_X, 305)], a_c, 1.0, 6.0)
    pen.line([(BUS_X, 395), (BUS_X, 610)], "green", 1.0, 6.0)
    pen.text(BUS_X - 14, 150, "BUS A", a_c, 15, 0.95, anchor="rm")
    pen.text(BUS_X - 14, 612, "BUS B", "green", 15, 0.95, anchor="rm")

    breaker(pen, 750, 235, "trip" if s.g1_open else "closed", u)
    breaker(pen, 750, 445, "closed", u)
    breaker(pen, 750, 565, "closed" if abs(s.batt) > 0.02 else "open", u)
    breaker(pen, BUS_X, 350, "closed" if s.tie else "open", u)
    pen.text(BUS_X + 16, 350, "TIE", "green", 13, 0.85, anchor="lm")
    for x, y, t in ((750, 212, "G1"), (750, 422, "G2"), (750, 542, "DC")):
        pen.text(x, y, t, "green", 12, 0.8, anchor="mm")

    # loads
    for i, ((name, bus, _), y) in enumerate(zip(LOADS, LOAD_Y)):
        kw = s.kw[i]
        shed = name == "REFINERY LINK" and s.shed
        hot = name == "DRIVE PREHEAT" and s.heat > 0.5
        flow(pen, [(BUS_X, y), (1150, y)], f"load{i}", RATES[f"load{i}"](u), u)
        breaker(pen, 880, y, "open" if shed else "closed", u)
        c = "red" if hot and s.over_a else "green"
        pen.rect(1150, y - 20, 1380, y + 20, c, 0.9, 2.0)
        pen.text(1160, y - 8, name, c, 14, 1.0, anchor="lm")
        pen.text(1370, y + 8, "SHED" if shed else f"{kw:5.1f} KW", "amber", 13, 1.0, kind="mono", anchor="rm")


# ---------------------------------------------------------------- sidebar
def sidebar(pen, s):
    q = St(np.floor(s.u * 20) / 20)
    clock_box(pen, "GRID MONITOR", "SHIP TIME", f"D{WORLD['day']} {ship_time(s.u)}")
    field(pen, s.u, 156, "REACTOR OUTPUT", [f"{3.2 * q.react:4.2f} MW", f"{q.react * 100:3.0f} PCT"])
    field(pen, s.u, 236, "CORE TEMP  /  ROD INSERTION", [f"{q.core_t:4.0f} K", f"{q.ins * 100:3.0f} PCT"])
    field(pen, s.u, 316, "BUS A", [f"{q.v_a:5.1f} V", f"{q.load_a * 1000 / max(q.v_a, 1):5.0f} A"],
          s.over_a or s.dead_a)
    field(pen, s.u, 396, "BUS B", [f"{q.v_b:5.1f} V", f"{q.tg2 * 1000 / q.v_b:5.0f} A"])
    field(pen, s.u, 476, "BATTERY  SOC / FLOW", [f"{q.soc * 100:4.1f} %", f"{(0.0 if abs(q.batt_kw) < 0.5 else -q.batt_kw):+5.0f} KW"])
    field(pen, s.u, 556, "BREAKER G1  /  TIE", ["TRIPPED" if s.g1_open else "CLOSED", "CLOSED" if s.tie else "OPEN"],
          s.g1_open)
    field(pen, s.u, 636, "TOTAL LOAD", [f"{q.load_a + q.load_b:5.1f} KW"])
    pen.text(1430, 740, "GENERATION", "blue", 18)
    pen.line([(1430, 766), (1860, 766)], "blue", 0.5, 1.4)
    block_gauge(pen, 790, "TG-1", s.tg1 / 600, bad=s.g1_open and blink(s.u))
    block_gauge(pen, 830, "TG-2", s.tg2 / 600)
    block_gauge(pen, 870, "BATT", max(0.0, s.batt_kw) / 300)
    block_gauge(pen, 910, "R-1", s.react)
    block_gauge(pen, 950, "SOC", s.soc)


# ---------------------------------------------------------------- lower panels
def lower(pen, s):
    rows = []
    for i, (name, bus, _) in enumerate(LOADS):
        kw = s.kw[i]
        on_tie = bus == "A" and s.tie and s.g1_open
        shed = name == "REFINERY LINK" and s.shed
        hot = name == "DRIVE PREHEAT" and s.heat > 0.5
        src = "B*" if on_tie else bus
        v = s.v_a if bus == "A" else s.v_b
        amps = kw * 1000 / v if v > 1 else 0.0
        if s.dead_a and bus == "A":
            st = ("NO POWER", "red", 1.0 if blink(s.u) else 0.3)
        elif shed:
            st = ("SHED", "red", 1.0)
        elif hot and s.over_a:
            st = ("OVERLOAD", "red", 1.0 if blink(s.u) else 0.3)
        elif on_tie:
            st = ("ON TIE", "amber", 1.0)
        else:
            st = ("NOMINAL", "amber", 0.85)
        rows.append([name, src, "OPEN" if shed else "CLSD", f"{kw:6.1f}", f"{amps:6.0f}", st])
    table(pen, (56, 270, 340, 440, 560, 680), ("LOAD", "BUS", "BKR", "KW", "AMPS", "STATUS"), rows, dy=23)
    log(pen, s.u, LOG)
    bits(pen, s.u)

    strip(pen, (960, 660, 1390, 740), lambda p: St(p).load_a / 560, s.u, "BUS A LOAD")
    dial(pen, 1035, 840, 50, (s.core_t - 800) / 500, "CORE TEMP", f"{s.core_t:4.0f} K")
    dial(pen, 1165, 840, 50, (s.rpm1 - 2400) / 800, "TG-1 SPEED", f"{s.rpm1:4.0f}",
         "red" if s.g1_open else "green")
    vbar(pen, 1262, 780, 950, s.soc, "SOC", f"{s.soc * 100:3.0f}")
    vbar(pen, 1332, 780, 950, s.react, "R-1", f"{s.react * 100:3.0f}")
    hbar(pen, 994, (s.v_a - 300) / 120, "BUS A", "red" if s.over_a or s.dead_a else "green")
    hbar(pen, 1016, (s.v_b - 300) / 120, "BUS B")


# ---------------------------------------------------------------- frame
def draw(u):
    pen = Pen()
    s = St(u)
    draw_reactor(pen, s)
    draw_grid(pen, s)
    clip_view(pen)
    if s.over_a:
        status, mode = "BUS A OVERCURRENT", "alert"
    elif s.g1_open:
        status, mode = "BUS TRANSFER : TIE CLOSED", "active"
    elif s.batt < -0.05:
        status, mode = "BATTERY RECHARGE", "normal"
    else:
        status, mode = "DISTRIBUTION NOMINAL", "normal"
    layout(pen, u, "POWER", status, mode, f"REACTOR :R1:   BUSES :{'TIED' if s.tie else 'SPLIT'}:", crosses=False)
    sidebar(pen, s)
    lower(pen, s)
    return pen


if __name__ == "__main__":
    run(draw, "power", SECONDS)
