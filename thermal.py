# Thermal panel - hull temperature map, radiators and coolant loops (seamless 10 s loop)
#
# Main box: the ship wireframe coloured by temperature (blue cold, green nominal,
# amber warm, red hot), sun direction and rays, rotating radiator panels with
# coolant flowing to them, temperature scale and probe callouts.
# Sidebar: sun/eclipse state, heat rejection, coolant loop, radiators, heaters.
# Lower panels: thermal zones table, event log, radiator B chart, pump dials.
# Story: eclipse (heaters on) -> sunrise -> starboard side heats, radiator B
#        temperature high -> radiators rotate edge-on, pump to high speed ->
#        temperatures settle -> sunset, heaters back on.
#
#   python thermal.py --at 4.4      -> preview.png
#   python thermal.py               -> thermal.mp4
# Needs crtlib.py in the same folder.

from crtlib import *

SECONDS = 10
CAM_C = (640, 400, 22.0, 1500.0)
SHIP_V, SHIP_E = ship_model(exclude=("radiator_a", "radiator_b"))
RAD_HINGE = {"A": (-1.4, 0.0, 0.40), "B": (-1.4, 0.0, -0.40)}   # radiator roots on the spine
SUN_DIR = np.array([0.35, 0.55, -0.76]) / np.linalg.norm([0.35, 0.55, -0.76])   # from ship to sun

T_SCALE = [(250, "blue"), (320, "green"), (360, "amber"), (999, "red")]

LOG = [
    ("ECLIPSE : SURVIVAL HEATERS ON", "amber"),
    ("TANK HEATERS 1-4 : 2.4 KW", "amber"),
    ("SUNRISE : SOLAR FLUX 1290 W/M2", "amber"),
    ("STARBOARD HULL WARMING : 318 K", "amber"),
    ("RADIATOR B 372 K : ABOVE LIMIT", "red"),
    ("RADIATORS TO EDGE-ON : PUMP 2 HIGH", "amber"),
    ("RADIATOR B 334 K : RECOVERING", "amber"),
    ("HEAT REJECTION 184 KW : STABLE", "amber"),
    ("SUNSET IN 40 S : HEATERS ARMED", "amber"),
    ("ECLIPSE ENTRY : RADIATORS STOWED", "amber"),
]

ZONES = [  # name, anchor (object space), base K, sun gain, eclipse loss, has heater, label side, label y
    ("BRIDGE / CREW", (4.75, 0.9, 0.0), 293, 6, 2, False, "R", 160),
    ("COMMS TOWER", (2.2, 2.9, 0.0), 268, 70, 22, True, "R", 270),
    ("PROPELLANT TANK S", (0.4, -0.85, -1.3), 262, 62, 18, True, "R", 380),
    ("REACTOR BAY", (-3.6, 1.2, 0.0), 338, 12, 4, False, "L", 160),
    ("ENGINE BLOCK", (-4.6, -1.1, 0.0), 300, 26, 16, True, "L", 270),
    ("RADIATOR A", (-1.4, 0.0, 2.6), 305, 18, 30, False, "L", 380),
    ("RADIATOR B", (-1.4, 0.0, -2.6), 305, 74, 30, False, "R", 490),
]


# ---------------------------------------------------------------- state
def sun_of(u):
    return step(0.17, 0.22, u) * step(0.90, 0.85, u)


def heat_of(u):                               # lagged solar heating of the hull
    return step(0.19, 0.42, u) * step(0.95, 0.80, u)


def rot_of(u):                                # radiator rotation towards edge-on (0..1)
    return step(0.45, 0.56, u) * step(0.92, 0.84, u)


def pump_of(u):
    return 0.45 + 0.55 * step(0.45, 0.50, u) * step(0.88, 0.82, u)


class St:
    def __init__(s, u):
        s.u, s.w = u, TAU * u
        s.sun, s.heat, s.rot, s.pump = sun_of(u), heat_of(u), rot_of(u), pump_of(u)
        s.heater = 1 - step(0.24, 0.32, u) * step(0.92, 0.86, u)
        cool = 0.45 * s.rot + 0.25 * (s.pump - 0.45) / 0.55
        s.zone_t = []
        for name, _, base, gain, loss, has_h, *_ in ZONES:
            t = base + gain * s.heat * (1 - (cool if name.startswith("RADIATOR") else 0.6 * cool)) \
                - loss * (1 - s.heat) + (10 * s.heater if has_h else 0)
            s.zone_t.append(t + 0.8 * sin(3 * s.w + len(name)))
        s.rad_b = s.zone_t[6]
        s.hot = s.rad_b > 360
        s.q_rej = 120 + 70 * s.heat * (0.5 + 0.5 * s.rot) + 20 * (s.pump - 0.45)
        s.t_in = 318 + 32 * s.heat * (1 - 0.5 * s.rot)
        s.t_out = 276 + 14 * s.heat - 8 * s.rot
        s.flux = 1290 * s.sun


def hull_temp(p, s):
    """Temperature (K) at an object-space point: sunlit side warmer, reactor warm, eclipse cold."""
    p = np.asarray(p, "f")
    lit = max(0.0, float(np.dot(p / 3.2, SUN_DIR)))
    t = 268 + 105 * s.heat * lit - 18 * (1 - s.heat)
    t += 70 * exp(-((p[0] + 3.6) ** 2 + p[1] ** 2) / 2.0)            # reactor
    t += 12 * s.heater * (p[1] < -0.3)                                # tank heaters
    t -= 30 * s.rot * s.heat * exp(-((p[0] + 1.6) ** 2) / 2.0)        # better rejection near radiators
    return t


def layer_for(t):
    for limit, c in T_SCALE:
        if t < limit:
            return c
    return "red"


def radiator(name, s):
    """Radiator panel geometry, rotated about its root line (x axis) towards edge-on."""
    hx, hy, hz = RAD_HINGE[name]
    side = 1 if name == "A" else -1
    ang = 0.0 + 1.05 * s.rot * side
    V, E = [], []
    n = 9
    for i, x in enumerate(np.linspace(-1.3, 1.3, n)):                 # fins
        for zz in (0.25, 2.9):
            y = zz * sin(ang)
            z = zz * cos(ang) * side
            V.append((hx + x, hy + y, hz + z))
        E.append((2 * i, 2 * i + 1))
    for k in range(n - 1):
        E += [(2 * k, 2 * k + 2), (2 * k + 1, 2 * k + 3)]
    return np.array(V, "f"), E


# ---------------------------------------------------------------- main view
def draw_view(pen, s):
    cam = (0.75 + 0.12 * sin(s.w), 0.42 + 0.04 * sin(2 * s.w), *CAM_C)

    # sun and rays
    if s.sun > 0.02:
        sx, sy, _ = proj((SUN_DIR * 4.6)[None], *cam)
        cx = float(np.clip(sx[0], 120, 1180))
        cy = float(np.clip(sy[0], 190, 560))           # keep the sun icon inside the main box
        pen.ellipse(cx, cy, 26, 26, "amber", s.sun, 2.4)
        pen.ellipse(cx, cy, 12, 12, "amber", 0.9 * s.sun, fill=True)
        for k in range(12):
            a = TAU * k / 12 + 0.5 * s.w
            pen.line([(cx + 34 * cos(a), cy + 34 * sin(a)), (cx + 46 * cos(a), cy + 46 * sin(a))], "amber", s.sun, 2.0)
        pen.text(cx, cy + 56, "SUN", "amber", 14, s.sun, anchor="ma")
        n1 = np.cross(SUN_DIR, [0, 1.0, 0]); n1 /= np.linalg.norm(n1)
        n2 = np.cross(SUN_DIR, n1)
        for a in np.linspace(0, TAU, 7)[:-1]:
            off = 2.2 * (cos(a) * n1 + sin(a) * n2)
            P = np.array([off + SUN_DIR * 4.0, off + SUN_DIR * 1.2])
            px, py, _ = proj(P, *cam)
            dashes(pen, np.stack([px, py], 1), -3 * 10 * s.u, "amber", 0.55 * s.sun, 1.6, period=22)

    # hull coloured by temperature
    draw_edges(pen, SHIP_V, SHIP_E, cam, base=0.9, fade=0.08, w=2.0, color_fn=lambda p: layer_for(hull_temp(p, s)))

    # radiators and coolant flow
    ph = flow_phase("cool", lambda u: pump_of(u), s.u, 30)
    for name, zi in (("A", 5), ("B", 6)):
        V, E = radiator(name, s)
        c = layer_for(s.zone_t[zi])
        lvl = 1.0 if not (name == "B" and s.hot) or blink(s.u) else 0.35
        draw_edges(pen, V, E, cam, c, base=lvl, fade=0.03, w=2.4)
        hx, hy, hz = RAD_HINGE[name]
        supply = np.array([(-3.0, 0.45, hz * 0.4), (hx - 1.0, 0.2, hz)], "f")    # from the reactor bay
        ret = np.array([(0.4, 0.45, hz * 0.4)], "f")                           # back along the spine
        P = np.array(list(V[0::2]) + list(V[1::2][::-1]), "f")               # around the panel
        path = np.vstack([supply, P, ret])
        dense = []
        for a, b in zip(path[:-1], path[1:]):
            for t in np.linspace(0, 1, 12, endpoint=False):
                dense.append(a + (b - a) * t)
        px, py, _ = proj(np.array(dense), *cam)
        dashes(pen, np.stack([px, py], 1), ph, "blue", 0.5 + 0.5 * s.pump, 2.2, period=20)

    # probe callouts
    pts = np.array([z[1] for z in ZONES], "f")
    ax, ay, _ = proj(pts, *cam)
    for i, (name, _, _, _, _, _, side, ly) in enumerate(ZONES):
        t = s.zone_t[i]
        bad = i == 6 and s.hot
        lvl = 1.0 if not bad or blink(s.u) else 0.3
        c = layer_for(t)
        lx = 70 if side == "L" else 1250
        edge = lx + 190 if side == "L" else lx - 190
        anchor = "la" if side == "L" else "ra"
        pen.rect(ax[i] - 6, ay[i] - 6, ax[i] + 6, ay[i] + 6, c, lvl, 2.0)
        pen.line([(ax[i], ay[i]), (edge + (30 if side == "L" else -30), ly + 10), (edge, ly + 10)], c, 0.55 * lvl, 1.4)
        pen.text(lx, ly - 12, name, c, 16, lvl, anchor=anchor)
        pen.text(lx, ly + 14, f"{t:5.1f} K", "red" if bad else "amber", 14, lvl, kind="mono", anchor=anchor)

    clip_view(pen)

    # temperature scale (right edge of the main box)
    x0, y0, y1 = 1330, 150, 600
    bands = [(200, 250, "blue"), (250, 320, "green"), (320, 360, "amber"), (360, 420, "red")]
    for lo, hi, c in bands:
        ya, yb = y1 - (lo - 200) / 220 * (y1 - y0), y1 - (hi - 200) / 220 * (y1 - y0)
        pen.rect(x0, yb, x0 + 18, ya, c, 0.85, fill=True)
        pen.rect(x0 - 2, yb, x0 + 20, ya, c, 0.6, 1.2)
        pen.text(x0 + 28, ya, f"{lo}", c, 12, 0.9, kind="mono", anchor="lm")
    pen.text(x0 + 28, y0, "420", "red", 12, 0.9, kind="mono", anchor="lm")
    pen.text(x0 + 9, y0 - 20, "K", "blue", 14, 0.9, anchor="mm")
    my = y1 - (s.rad_b - 200) / 220 * (y1 - y0)
    pen.line([(x0 - 14, my - 6), (x0 - 4, my), (x0 - 14, my + 6), (x0 - 14, my - 6)], "red" if s.hot else "amber", 1.0, 2.0)


# ---------------------------------------------------------------- sidebar
def sidebar(pen, s):
    u = s.u
    q = St(np.floor(u * 20) / 20)
    if s.sun < 0.02:
        phase = "ECLIPSE"
    elif s.sun < 0.98:
        phase = "SUNRISE" if u < 0.5 else "SUNSET"
    else:
        phase = "SUNLIT"
    t_ecl = (0.875 - u) % 1 * SECONDS * 6           # minutes to next eclipse (illustrative)
    clock_box(pen, "ORBIT PHASE", "", f"{phase}  {int(t_ecl):02d}:{int(t_ecl * 60) % 60:02d}")
    field(pen, u, 156, "SOLAR FLUX  /  SUN ANGLE", [f"{q.flux:5.0f} W/M2", f"{52 + 3 * sin(q.w):3.0f} DEG"])
    field(pen, u, 236, "HEAT REJECTION", [f"{q.q_rej:5.1f} KW"])
    field(pen, u, 316, "COOLANT LOOP  IN / OUT", [f"{q.t_in:5.1f}", f"{q.t_out:5.1f} K"])
    field(pen, u, 396, "LOOP FLOW  /  PUMP", [f"{4.2 * q.pump:4.2f} KG/S", "HIGH" if q.pump > 0.8 else "LOW"])
    field(pen, u, 476, "RADIATOR ANGLE  A / B", [f"{60 * q.rot:+05.1f}", f"{-60 * q.rot:+05.1f} DEG"])
    field(pen, u, 556, "RADIATOR B TEMP", [f"{q.rad_b:5.1f} K"], s.hot)
    field(pen, u, 636, "HEATER POWER", [f"{2.4 * q.heater:4.2f} KW", "ON" if q.heater > 0.5 else "OFF"])
    pen.text(1430, 740, "ZONE TEMPERATURES", "blue", 18)
    pen.line([(1430, 766), (1860, 766)], "blue", 0.5, 1.4)
    for i, idx in enumerate((0, 1, 2, 3, 4, 6)):
        t = s.zone_t[idx]
        short = ("BRIDGE", "COMMS", "", "REACTOR", "ENGINE", "", "RAD B")[idx] or "TANK S"
        block_gauge(pen, 782 + 40 * i, "", (t - 220) / 180, bad=idx == 6 and s.hot and blink(u), x0=1540)
        pen.text(1430, 790 + 40 * i, short, "red" if idx == 6 and s.hot else "blue", 14, 0.9)


# ---------------------------------------------------------------- lower panels
def lower(pen, s):
    u = s.u
    q = St(np.floor(u * 15) / 15)
    q2 = St((np.floor(u * 15) / 15 + 0.01) % 1)
    rows = []
    for i, (name, _, base, gain, loss, has_h, *_r) in enumerate(ZONES):
        t = q.zone_t[i]
        lim = 360 if name.startswith("RADIATOR") else (380 if name == "REACTOR BAY" else 350)
        if i == 6 and s.hot:
            st = ("HIGH" if blink(u) else "", "red", 1.0)
        elif has_h and s.heater > 0.5:
            st = ("HEATER ON", "amber", 1.0)
        else:
            st = ("NOMINAL", "amber", 0.85)
        rows.append([name, f"{t:6.1f}", f"{lim:4d}", f"{(q2.zone_t[i] - t) / (0.01 * SECONDS) * 60 * 0.02:+5.1f}",
                     "ON" if has_h and s.heater > 0.5 else "--", st])
    table(pen, (56, 290, 400, 500, 610, 700), ("ZONE", "TEMP K", "LIMIT", "K/MIN", "HTR", "STATUS"),
          rows, dy=23)
    log(pen, u, LOG)
    bits(pen, u)

    strip(pen, (960, 660, 1390, 740), lambda p: (St(p).rad_b - 260) / 130, u, "RADIATOR B TEMP")
    dial(pen, 1035, 840, 50, s.pump, "PUMP 2", f"{int(2600 * s.pump):4d} RPM")
    dial(pen, 1165, 840, 50, (s.q_rej - 100) / 120, "REJECTION", f"{s.q_rej:5.1f} KW")
    vbar(pen, 1262, 780, 950, rot_of(u), "RAD A", f"{60 * s.rot:2.0f}")
    vbar(pen, 1332, 780, 950, rot_of(u), "RAD B", f"{60 * s.rot:2.0f}", "red" if s.hot else "green")
    hbar(pen, 994, s.heater, "HEATER")
    hbar(pen, 1016, s.sun, "SUN")


# ---------------------------------------------------------------- frame
def draw(u):
    pen = Pen()
    s = St(u)
    draw_view(pen, s)
    if s.hot:
        status, mode = "RADIATOR B ABOVE LIMIT", "alert"
    elif 0.45 <= u < 0.6:
        status, mode = "RADIATORS ROTATING", "active"
    elif s.sun < 0.02:
        status, mode = "ECLIPSE : HEATERS ON", "normal"
    else:
        status, mode = "THERMAL CONTROL NOMINAL", "normal"
    layout(pen, u, "THERMAL", status, mode,
           f"TCS :1:   LOOP :{'HIGH' if s.pump > 0.8 else 'LOW '}:", crosses=False)
    sidebar(pen, s)
    lower(pen, s)
    return pen


if __name__ == "__main__":
    run(draw, "thermal", SECONDS)
