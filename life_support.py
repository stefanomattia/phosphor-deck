# Life support panel - habitat deck plan, air revitalisation and consumables (seamless 10 s loop)
#
# Main box: perspective deck plan of the habitat module. Rooms coloured by CO2
# level (green / amber / red), crew position markers, ceiling air ducts with
# moving airflow, and the two CO2 scrubber beds in the ECLSS bay.
# Sidebar: cabin atmosphere, scrubber state, O2 generation, consumables.
# Lower panels: room table, event log, mess CO2 chart, fan / O2 generator dials.
# Crew: the watch crew from WORLD["awake"] in crtlib.py (by default HALVORSEN, OKAFOR,
#        LINDQVIST); the others are in hypersleep in the CRYO room (see crew_status.py).
# Story: watch crew meets in the mess -> CO2 rises -> scrubber bed A saturates ->
#        swap to bed B, bed A regenerates (vented to space) -> CO2 recovers ->
#        crew disperses -> bed A back online.
#
#   python life_support.py --at 4.4      -> preview.png
#   python life_support.py               -> life_support.mp4
# Needs crtlib.py in the same folder.

from crtlib import *

SECONDS = 10
rng = np.random.default_rng(902)
CAM = (0.0, -1.18, 700, 366, 22.0, 1880.0)    # yaw, pitch, centre x/y, distance, focal length
WALL = 0.45

# name, x0, z0, x1, z1 (deck plan units, +x towards the bow)
ROOMS = [
    ("BRIDGE", 4.0, -1.6, 6.2, 1.6),
    ("CORRIDOR", -5.0, -0.5, 4.0, 0.5),
    ("MESS", 0.0, 0.5, 4.0, 2.6),
    ("QUARTERS", -3.0, 0.5, 0.0, 2.6),
    ("ECLSS BAY", -5.0, 0.5, -3.0, 2.6),
    ("MED BAY", -3.0, -2.6, 0.0, -0.5),
    ("CRYO", 0.0, -2.6, 4.0, -0.5),
    ("STORES", -5.0, -2.6, -3.0, -0.5),
    ("AIRLOCK", -6.6, -1.0, -5.0, 1.0),
]
# watch crew from the shared WORLD: each one starts in the room that fits their role
HOME_ROOM = {"CAPTAIN": 0, "EXEC OFFICER": 0, "NAVIGATOR": 0, "ENGINEER": 4, "MEDICAL": 5, "SCIENCE": 3}
HOME_OFF = [(-0.4, 0.5), (0.5, -0.6), (0.2, -0.3), (0.9, -0.3), (0.0, 0.0), (0.8, 0.3), (-0.8, 0.2)]
MESS_OFF = [(-0.7, -0.3), (0.6, 0.4), (0.1, -0.5), (1.3, -0.2), (-1.3, 0.5), (0.3, 0.6), (-0.2, 0.6)]
WATCH = [WORLD["crew"][i] for i in WORLD["awake"]]
CREW = [(HOME_ROOM.get(role, 3), HOME_OFF[k % 7], MESS_OFF[k % 7]) for k, (name, role) in enumerate(WATCH)]
N_AWAKE, N_ASLEEP = len(WATCH), len(WORLD["crew"]) - len(WATCH)
BED = {"A": (-4.4, 2.0), "B": (-3.6, 2.0)}

LOG = [
    ("CABIN ATMOSPHERE NOMINAL : CO2 0.38 PCT", "amber"),
    (f"WATCH CREW IN MESS : OCCUPANCY {N_AWAKE}", "amber"),
    ("MESS CO2 0.72 PCT : FANS TO HIGH", "amber"),
    ("SCRUBBER BED A EFFICIENCY 44 PCT", "red"),
    ("CO2 HIGH : MESS 0.95 PCT", "red"),
    ("BED SWAP : B ONLINE / A REGENERATING", "amber"),
    ("BED A VENTING TO SPACE : 180 C", "amber"),
    ("MESS CO2 0.51 PCT : RECOVERING", "amber"),
    ("WATCH CREW BACK ON STATION : FANS NORMAL", "amber"),
    ("BED A REGENERATED : SWAP TO A", "amber"),
]


# ---------------------------------------------------------------- state
def gather_of(u):
    return step(0.10, 0.20, u) * step(0.66, 0.56, u)


def co2_mess_of(u):
    return 0.38 + 0.58 * step(0.16, 0.45, u) * step(0.70, 0.49, u)


def fan_of(u):
    return 0.55 + 0.45 * step(0.28, 0.33, u) * step(0.78, 0.72, u)


class St:
    def __init__(s, u):
        s.u, s.w = u, TAU * u
        s.gather = gather_of(u)
        s.co2_mess = co2_mess_of(u) + 0.01 * sin(5 * s.w)
        spill = (s.co2_mess - 0.38)
        s.co2 = []
        for i, (name, *_r) in enumerate(ROOMS):
            k = {"MESS": 1.0, "CORRIDOR": 0.45, "QUARTERS": 0.25, "CRYO": 0.15, "BRIDGE": 0.1}.get(name, 0.05)
            s.co2.append(0.36 + 0.02 * ((i * 7) % 3) + k * spill + 0.004 * sin(3 * s.w + i))
        s.fan = fan_of(u)
        s.a_on = u < 0.48 or u >= 0.97
        s.a_eff = 0.95 - 0.53 * step(0.14, 0.46, u) if u < 0.48 else (0.95 if u >= 0.97 else 0.0)
        s.b_eff = 0.94 if 0.48 <= u < 0.97 else 0.0
        s.regen = step(0.48, 0.55, u) * step(0.92, 0.86, u)        # bed A heating / venting
        s.a_temp = 24 + 156 * s.regen
        s.sat = s.a_on and s.a_eff < 0.55 and u < 0.48
        s.high = s.co2_mess > 0.85
        s.o2_gen = 0.55 + 0.3 * s.gather
        s.ppo2 = 21.2 - 0.25 * s.gather + 0.2 * step(0.5, 0.7, u) * step(0.95, 0.8, u)
        s.press = 101.3 - 0.4 * s.regen * 0.1 + 0.05 * sin(2 * s.w)
        s.hum = 42 + 9 * s.gather
        s.temp = 21.5 + 1.2 * s.gather
        s.water = 0.78 - 0.01 * step(0.2, 0.6, u) + 0.01 * step(0.7, 0.95, u)


def crew_pos(i, s):
    home, off_h, off_m = CREW[i]
    r = ROOMS[home]
    m = ROOMS[2]
    hx, hz = (r[1] + r[3]) / 2 + off_h[0], (r[2] + r[4]) / 2 + off_h[1]
    mx, mz = (m[1] + m[3]) / 2 + off_m[0], (m[2] + m[4]) / 2 + off_m[1]
    g = float(step(0.0, 1.0, (s.gather - 0.08 * (i % 3)) / 0.84))
    wx = 0.15 * sin(2 * s.w + 1.3 * i)
    wz = 0.12 * cos(3 * s.w + 0.7 * i)
    return hx + (mx - hx) * g + wx, hz + (mz - hz) * g + wz


def co2_layer(c):
    return "green" if c < 0.6 else ("amber" if c < 0.85 else "red")


# ---------------------------------------------------------------- main view
def P3(x, y, z):
    return np.array([[x, y, z]], "f")


def to2d(pts):
    sx, sy, _ = proj(np.asarray(pts, "f"), *CAM)
    return list(zip(sx, sy))


def draw_view(pen, s):
    # rooms: floor outline, wall tops and corner posts
    for i, (name, x0, z0, x1, z1) in enumerate(ROOMS):
        c = co2_layer(s.co2[i])
        bad = c == "red"
        lvl = 1.0 if not bad or blink(s.u) else 0.35
        floor = [(x0, 0, z0), (x1, 0, z0), (x1, 0, z1), (x0, 0, z1), (x0, 0, z0)]
        top = [(x, WALL, z) for x, _, z in floor]
        pen.line(to2d(floor), c, 0.55 * lvl, 1.6)
        pen.line(to2d(top), c, 0.95 * lvl, 2.0)
        for x, _, z in floor[:4]:
            pen.line(to2d([(x, 0, z), (x, WALL, z)]), c, 0.6 * lvl, 1.4)
        if name not in ("CORRIDOR",):
            (tx, ty), = to2d([((x0 + x1) / 2, 0, z0 + 0.32)])
            pen.text(tx, ty, name, c, 13, 0.9 * lvl, anchor="mm")
            (vx, vy), = to2d([((x0 + x1) / 2, 0, z0 + 0.72)])
            pen.text(vx, vy, f"CO2 {s.co2[i]:4.2f}", c, 11, 0.8 * lvl, kind="mono", anchor="mm")
            if name == "CRYO":
                (kx, ky), = to2d([((x0 + x1) / 2, 0, (z0 + z1) / 2 + 0.35)])
                pen.text(kx, ky, f"{N_ASLEEP} IN HYPERSLEEP", "blue", 11, 0.85 * lvl, kind="mono", anchor="mm")
    # doors (gaps marked on the corridor)
    for x in (-5.0, -4.0, -1.5, 2.0, 4.0):
        for z in (-0.5, 0.5):
            pen.line(to2d([(x - 0.25, WALL, z), (x + 0.25, WALL, z)]), "blue", 0.9, 3.0)

    # ceiling air ducts with moving airflow (supply from ECLSS bay, return along the corridor)
    ph = flow_phase("air", fan_of, s.u, 30)
    supply = [(-4.0, 0.9, 1.6), (-4.0, 0.9, 0.0), (5.0, 0.9, 0.0)]
    branches = [[(x, 0.9, 0.0), (x, 0.9, z)] for x, z in ((-1.5, 1.6), (2.0, 1.6), (-1.5, -1.6), (2.0, -1.6), (-4.0, -1.6))]
    ret = [(5.4, 0.9, -1.0), (5.4, 0.9, -0.25), (-4.6, 0.9, -0.25), (-4.6, 0.9, 1.0)]
    pen.line(to2d(supply), "blue", 0.35, 1.2)
    dashes(pen, to2d(supply), ph, "blue", 0.5 + 0.5 * s.fan, 2.2, period=22)
    for b in branches:
        pen.line(to2d(b), "blue", 0.3, 1.2)
        dashes(pen, to2d(b), ph, "blue", 0.4 + 0.5 * s.fan, 2.0, period=22)
    pen.line(to2d(ret), "amber", 0.3, 1.2)
    dashes(pen, to2d(ret), ph, "amber", 0.35 + 0.45 * s.fan, 1.8, period=22)

    # scrubber beds in the ECLSS bay (vertical canisters)
    for bed, (bx, bz) in BED.items():
        on = s.a_on if bed == "A" else not s.a_on
        if bed == "A" and s.sat:
            c, lvl = "red", 1.0 if blink(s.u) else 0.3
        elif bed == "A" and s.regen > 0.05:
            c, lvl = "amber", 0.6 + 0.4 * s.regen
        else:
            c, lvl = ("green", 1.0) if on else ("green", 0.4)
        for y in (0.0, 0.25, 0.5):
            pen.line(to2d(circle3((bx, y, bz), 0.22, "y", 24)), c, lvl, 1.8)
        for k in range(6):
            a = TAU * k / 6
            pen.line(to2d([(bx + 0.22 * cos(a), 0, bz + 0.22 * sin(a)), (bx + 0.22 * cos(a), 0.5, bz + 0.22 * sin(a))]),
                     c, 0.6 * lvl, 1.2)
        (lx, ly), = to2d([(bx, 0.9, bz)])
        pen.text(lx, ly - 4, bed, c, 13, lvl, anchor="md")
    if s.regen > 0.05:                                   # venting puffs out of the hull
        for k in range(4):
            f_ = frac(4 * s.u + k / 4)
            pen.line(to2d(circle3((-4.4, 0.3, 2.6 + 1.2 * f_), 0.1 + 0.35 * f_, "y", 20)), "amber",
                     s.regen * (1 - f_), 1.6)

    # crew markers
    for i in range(len(CREW)):
        x, z = crew_pos(i, s)
        (cx, cy), = to2d([(x, 0.0, z)])
        pen.ellipse(cx, cy, 6, 6, "amber", 1.0, fill=True)
        pen.ellipse(cx, cy, 11, 11, "amber", 0.5, 1.4)

    clip_view(pen)

    # legend
    pen.text(70, 590, "CO2", "blue", 14, 0.85)
    for k, (c, t) in enumerate((("green", "< 0.60"), ("amber", "< 0.85"), ("red", ">= 0.85"))):
        pen.rect(120 + 110 * k, 584, 140 + 110 * k, 598, c, 0.9, fill=True)
        pen.text(148 + 110 * k, 591, t, c, 12, 0.9, kind="mono", anchor="lm")
    pen.ellipse(470, 591, 6, 6, "amber", 1.0, fill=True)
    pen.text(484, 591, "CREW", "amber", 12, 0.9, anchor="lm")
    pen.line([(560, 591), (600, 591)], "blue", 0.9, 2.2)
    pen.text(610, 591, "SUPPLY AIR", "blue", 12, 0.9, anchor="lm")
    pen.line([(720, 591), (760, 591)], "amber", 0.7, 2.0)
    pen.text(770, 591, "RETURN AIR", "amber", 12, 0.9, anchor="lm")


# ---------------------------------------------------------------- sidebar
def sidebar(pen, s):
    u = s.u
    q = St(np.floor(u * 20) / 20)
    clock_box(pen, f"MISSION DAY {WORLD['day']}", "SHIP TIME", ship_time(u))
    field(pen, u, 156, "CABIN PRESSURE  /  TEMP", [f"{q.press:5.1f} KPA", f"{q.temp:4.1f} C"])
    field(pen, u, 236, "O2 PARTIAL PRESSURE", [f"{q.ppo2:4.1f} KPA"])
    field(pen, u, 316, "CO2  MAX ROOM", [f"{max(q.co2):4.2f} PCT", "MESS"], s.high)
    field(pen, u, 396, "HUMIDITY", [f"{q.hum:4.1f} PCT"])
    bed = "A" if s.a_on else "B"
    eff = q.a_eff if s.a_on else q.b_eff
    field(pen, u, 476, "SCRUBBER  BED / EFF", [bed, f"{eff * 100:3.0f} PCT"], s.sat)
    field(pen, u, 556, "O2 GENERATION", [f"{q.o2_gen * 6.2:4.2f} KG/DAY"])
    field(pen, u, 636, "WATER RECOVERY", [f"{93.4 + 0.3 * sin(q.w):4.1f} PCT"])
    pen.text(1430, 740, "CONSUMABLES", "blue", 18)
    pen.line([(1430, 766), (1860, 766)], "blue", 0.5, 1.4)
    for i, (lab, v) in enumerate((("O2", 0.71), ("N2", 0.83), ("H2O", s.water), ("FOOD", 0.64),
                                  ("LIOH", 0.92), ("FILT", 0.47))):
        block_gauge(pen, 782 + 40 * i, lab, v)


# ---------------------------------------------------------------- lower panels
def lower(pen, s):
    u = s.u
    q = St(np.floor(u * 15) / 15)
    occ = [0] * len(ROOMS)
    for i in range(len(CREW)):
        x, z = crew_pos(i, s)
        for k, (_, x0, z0, x1, z1) in enumerate(ROOMS):
            if x0 <= x <= x1 and z0 <= z <= z1:
                occ[k] += 1
                break
    rows = []
    for k in (0, 2, 3, 6, 5, 4, 8):
        name = ROOMS[k][0]
        c = q.co2[k]
        if c >= 0.85:
            st = ("CO2 HIGH" if blink(u) else "", "red", 1.0)
        elif c >= 0.6:
            st = ("ELEVATED", "amber", 1.0)
        else:
            st = ("NOMINAL", "amber", 0.85)
        rows.append([name, f"{occ[k]:2d}", f"{q.ppo2 - 0.1 * (k % 3):5.1f}", f"{c:5.2f}",
                     f"{q.temp - 0.4 * (k % 4) + (1.0 if name == 'MESS' else 0) * q.gather:5.1f}",
                     f"{q.hum - 3 * (k % 3):4.0f}", st])
    table(pen, (56, 230, 310, 410, 500, 600, 680), ("ROOM", "CREW", "O2 KPA", "CO2 %", "TEMP C", "HUM %", "STATUS"),
          rows, dy=23)
    log(pen, u, LOG)
    bits(pen, u)

    strip(pen, (960, 660, 1390, 740), lambda p: (co2_mess_of(p) - 0.2) / 0.9, u, "MESS CO2")
    dial(pen, 1035, 840, 50, s.fan, "CABIN FANS", f"{int(3200 * s.fan):4d} RPM")
    dial(pen, 1165, 840, 50, s.o2_gen, "O2 GENERATOR", f"{s.o2_gen * 6.2:4.2f} KG/D")
    vbar(pen, 1262, 780, 950, s.a_eff if s.a_on else s.regen, "BED A", f"{s.a_temp:3.0f}C",
         "red" if s.sat else ("amber" if s.regen > 0.05 else "green"))
    vbar(pen, 1332, 780, 950, s.b_eff, "BED B", f"{s.b_eff * 100:3.0f}")
    hbar(pen, 994, s.water, "WATER")
    hbar(pen, 1016, (s.ppo2 - 19) / 4, "PPO2")


# ---------------------------------------------------------------- frame
def draw(u):
    pen = Pen()
    s = St(u)
    draw_view(pen, s)
    if s.high:
        status, mode = "CO2 HIGH : MESS", "alert"
    elif s.sat:
        status, mode = "SCRUBBER A SATURATED", "alert"
    elif s.regen > 0.05:
        status, mode = "BED A REGENERATING", "active"
    else:
        status, mode = "ATMOSPHERE NOMINAL", "normal"
    layout(pen, u, "LIFE SUPPORT", status, mode,
           f"ECLSS :1:   BED :{'A' if s.a_on else 'B'}:   CREW :{N_AWAKE}+{N_ASLEEP}:", crosses=False)
    sidebar(pen, s)
    lower(pen, s)
    return pen


if __name__ == "__main__":
    run(draw, "life_support", SECONDS)
