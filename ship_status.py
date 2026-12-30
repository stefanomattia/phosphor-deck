# Device status panel - ship wireframe with diagnostic scan (seamless 10 s loop)
#
# Main box: green wireframe of the ship (no hidden lines, depth-cued) with an
# amber scan plane sweeping along the hull and callouts for six devices.
# Sidebar: ship telemetry. Lower panels: device table, event log, instruments.
# Story: coolant loop B pressure drop -> flow rerouted -> recovery.
#
#   python ship_status.py --at 4       -> preview.png
#   python ship_status.py              -> ship_status.mp4
# Needs crtlib.py in the same folder.

from crtlib import *

SECONDS = 10
rng = np.random.default_rng(426)
CAM = (680, 415, 22.0, 1350.0)                 # screen centre x/y, camera distance, focal length


# ---------------------------------------------------------------- ship model
MODEL_V, MODEL_E = ship_model()          # shared freighter model from crtlib

# devices: name, anchor (object space), label side, label y
DEVICES = [
    ("REACTOR CORE", (-3.6, 1.2, 0.0), "L", 190),
    ("ENGINE 2", (-5.3, 0.0, 0.85), "L", 330),
    ("COOLANT LOOP B", (-1.6, 0.0, 2.5), "L", 470),
    ("COMMS ARRAY", (2.2, 2.9, 0.0), "R", 190),
    ("NAV / BRIDGE", (4.75, 0.9, 0.0), "R", 330),
    ("O2 SCRUBBER", (0.4, -1.3, -0.85), "R", 470),
]
FAULT = 2                                              # COOLANT LOOP B


def fault_on(u):
    return 0.3 <= u < 0.7


def project(P, yaw, pitch):
    return proj(P, yaw, pitch, *CAM)


def draw_ship(pen, u):
    w = TAU * u
    yaw = 0.55 + 0.35 * sin(w)
    pitch = 0.36 + 0.05 * sin(2 * w)
    sx, sy, sz = project(MODEL_V, yaw, pitch)
    for a, b in MODEL_E:
        depth = (sz[a] + sz[b]) / 2
        lvl = float(np.clip(0.75 - 0.09 * depth, 0.3, 1.0))
        pen.line([(sx[a], sy[a]), (sx[b], sy[b])], "green", lvl, 2.0)

    # diagnostic scan plane sweeping along the hull, two passes per loop
    xs = -5.6 + 11.0 * frac(2 * u)
    plane = np.array([[xs, -1.8, -2.8], [xs, 2.0, -2.8], [xs, 2.0, 2.8], [xs, -1.8, 2.8], [xs, -1.8, -2.8]], "f")
    px, py, _ = project(plane, yaw, pitch)
    fade = float(step(0.0, 0.04, frac(2 * u)) * step(1.0, 0.94, frac(2 * u)))
    pen.line(list(zip(px, py)), "amber", 0.85 * fade, 2.0)
    for k in range(1, 4):
        g = plane[0] + (plane[1] - plane[0]) * k / 4
        q = np.array([g, g + (plane[3] - plane[0])])
        gx, gy, _ = project(q, yaw, pitch)
        pen.line(list(zip(gx, gy)), "amber", 0.4 * fade, 1.4)

    anchors = np.array([d[1] for d in DEVICES], "f")
    ax, ay, _ = project(anchors, yaw, pitch)
    for i, (name, P, side, ly) in enumerate(DEVICES):
        bad = i == FAULT and fault_on(u)
        hit = float(exp(-((P[0] - xs) / 0.5) ** 2)) * fade
        c = "red" if bad else "green"
        lvl = 1.0 if not bad or blink(u) else 0.25
        s = 7 + 5 * hit
        pen.rect(ax[i] - s, ay[i] - s, ax[i] + s, ay[i] + s, c, lvl, 2.0)
        if hit > 0.3:
            pen.rect(ax[i] - 3, ay[i] - 3, ax[i] + 3, ay[i] + 3, "amber", hit, fill=True)
        lx = 70 if side == "L" else 1370
        edge = lx + 200 if side == "L" else lx - 200
        elbow = edge + (30 if side == "L" else -30)
        pen.line([(ax[i], ay[i]), (elbow, ly + 10), (edge, ly + 10)], c, 0.6 * lvl, 1.4)
        anchor = "la" if side == "L" else "ra"
        pen.text(lx, ly - 12, name, c, 17, lvl, anchor=anchor)
        status = "CHECK" if bad else ("SCANNING" if hit > 0.3 else "NOMINAL")
        pen.text(lx, ly + 16, status, "red" if bad else "amber", 14, lvl if bad else 0.9,
                 kind="mono", anchor=anchor)


# ---------------------------------------------------------------- frame & sidebar
def draw_frame(pen, u):
    scanning = frac(2 * u) < 0.94
    layout(pen, u, "DEVICE  STATUS", "DIAGNOSTIC SCAN", "active" if scanning else "normal",
           f"SYSTEM :A: {4.12 + 0.01 * int(u * 10):05.2f}   PASS :{1 if u < 0.5 else 2}:", crosses=False)
    for x, y in ((120, 200), (1320, 200), (120, 580), (1320, 580)):
        pen.cross(x, y, 30, "blue", 0.55)

    secs = 19 * 3600 + 18 * 60 + 23 + int(u * SECONDS)
    clock_box(pen, "TIME FROM", "SLEEP CYCLE",
              f"{secs // 3600:02d}:{secs % 3600 // 60:02d}:{secs % 60:02d}:{int(u * 300) % 30:02d}")

    q = np.floor(u * 20) / 20
    wq = TAU * q
    bad = fault_on(u)
    field(pen, u, 168, "REACTOR OUTPUT", [f"{78.26 + 1.4 * sin(wq):5.2f} PCT"])
    field(pen, u, 252, "HULL TEMP", [f"{-112.4 + 3 * sin(2 * wq):6.1f} C"])
    field(pen, u, 336, "CABIN PRESSURE", [f"{1.012 + 0.004 * sin(3 * wq):5.3f} BAR"])
    field(pen, u, 420, "HEADING", [f"N .{36 + int(2 * sin(wq)):02d}", f"E .{18 + int(2 * cos(wq)):02d}"])
    # red/blue alternation while the fault is active (as in the original version)
    field(pen, u, 504, "COOLANT PRESS", [f"{(0.62 + 0.22 * step(0.45, 0.68, u)) if bad else 0.96:4.2f} BAR"],
          bad and blink(u))
    field(pen, u, 588, "GRAVITY", [f"{0.98 + 0.01 * sin(wq):4.2f} G"])
    pen.rect(1430, 690, 1640, 722, "blue", 1.0, 2)
    pen.text(1440, 706, "SYSTEM # 4", "blue", 19, 1.0, kind="mono", anchor="lm")
    pen.text(1430, 760, "AUTODECOUNT", "blue", 18)
    pen.rect(1430, 786, 1680, 818, "blue", 1.0, 2)
    pen.text(1555, 802, f"{3434.94 - 61.7 * u:8.2f}", "blue", 20, 1.0, kind="mono", anchor="mm")

    for i, (lab, ph) in enumerate((("O2", 0.1), ("N2", 1.7), ("H2", 3.1), ("CO2", 4.4))):
        block_gauge(pen, 860 + 40 * i, lab, 0.55 + 0.35 * (0.5 + 0.5 * sin((i % 3 + 1) * wq + ph)))


# ---------------------------------------------------------------- lower panels
TABLE = [("REACTOR CORE", 522, .7662, 806.8), ("COOLANT LOOP B", 410, .8947, -226.1),
         ("O2 SCRUBBER", 36, .3273, 32.9), ("NITROGEN TANK", 1027, .9600, -195.8),
         ("HYDROGEN FEED", 470, .4213, -252.7), ("AUX GENERATOR", 96, .6120, 141.5)]
TPH = rng.uniform(0, TAU, (len(TABLE), 3))

LOG = [
    ("SCAN PASS 1 INITIATED", "amber"),
    ("REACTOR CORE ................ NOMINAL", "amber"),
    ("ENGINE 2 THRUST VECTOR WITHIN LIMITS", "amber"),
    ("COOLANT LOOP B : PRESSURE DROP DETECTED", "red"),
    ("REROUTING FLOW TO AUX PUMP 2", "amber"),
    ("SCAN PASS 2 INITIATED", "amber"),
    ("LOOP B PRESSURE RECOVERING : 0.84 BAR", "amber"),
    ("COOLANT LOOP B .............. NOMINAL", "amber"),
    ("O2 SCRUBBER CARTRIDGE AT 61 PCT", "amber"),
    ("COMMS LINK QUALITY ............ 97 PCT", "amber"),
]
rng.choice(["0", "1"], 400)                            # keep the random sequence of the original version
SPEC = rng.uniform(0, TAU, (2, 32)), rng.integers(1, 5, (2, 32))


def draw_lower(pen, u):
    w = TAU * u
    wq = TAU * np.floor(u * 15) / 15
    rows = []
    for i, (name, p, cap, temp) in enumerate(TABLE):
        a, b, c = TPH[i]
        bad = i == 1 and fault_on(u)
        pr = p * (1 - 0.35 * bad * step(0.3, 0.36, u) * (1 - step(0.45, 0.68, u))) + 4 * sin(wq + a)
        if bad:
            st = ("CHECK" if blink(u) else "", "red", 1.0)
        else:
            st = ("STANDBY" if i == 5 else "NOMINAL", "amber", 0.9)
        rows.append([name, (f"{pr:6.0f}", "red" if bad else "amber", 1.0),
                     f"{cap + 0.004 * sin(2 * wq + b):.4f}", f"{temp + 0.6 * sin(wq + c):+7.1f}", st])
    table(pen, (56, 330, 470, 610, 790), ("DEVICE", "PRESSURE", "CAPACITY", "TEMPERATURE", "STATUS"), rows)
    log(pen, u, LOG)
    bits(pen, u)

    # spectrum
    gx = 960
    pen.rect(gx, 660, 1390, 740, "green", 0.9, 2)
    ph, kk = SPEC
    for i in range(32):
        h = 8 + 56 * (0.5 + 0.5 * sin(kk[0, i] * w + ph[0, i])) * (0.4 + 0.6 * (0.5 + 0.5 * sin(kk[1, i] * w + ph[1, i])))
        x = gx + 12 + i * 13
        pen.line([(x, 734), (x, 734 - h)], "green", 0.95, 2.0)

    # tilted globe gauge
    ex, ey = 1070, 880
    tilt = 0.5 + 0.15 * sin(w)
    pen.ellipse(ex, ey, 92, 92, "green", 0.95, 2.4)
    rot = u * TAU
    for k in range(8):
        a = rot + k * TAU / 8
        r0, r1 = (92, 108) if k % 2 == 0 else (92, 100)
        pen.line([(ex + r0 * cos(a), ey + r0 * sin(a)), (ex + r1 * cos(a), ey + r1 * sin(a))], "green", 0.95, 2.4)
    t = np.linspace(0, TAU, 73)
    for la in (0.0, 0.9):
        pts = [(ex + 92 * cos(la) * cos(tt) * cos(tilt),
                ey + 92 * sin(tt) * cos(la) * sin(tilt) + 92 * sin(la) * cos(tilt)) for tt in t]
        pen.line(pts, "green", 0.7, 1.8)
    ma = -2 * rot
    pen.line([(ex + 92 * sin(tt) * cos(ma), ey + 92 * cos(tt)) for tt in t], "green", 0.7, 1.8)
    pen.line([(ex - 12, ey), (ex + 12, ey)], "green", 1, 2)
    pen.line([(ex, ey - 12), (ex, ey + 12)], "green", 1, 2)
    pen.line([(ex + 70, ey + 112), (ex + 120, ey + 112), (ex + 120, ey + 60)], "green", 0.8, 2)

    vals = [("L.A.V.", f"{56998 + int(40 * sin(wq)):5d}"), ("SED RATE", f"{6.8 + 0.2 * sin(2 * wq):.1f}"),
            ("SECT.", "77 A"), ("FFS-N", f"{1233 + int(6 * sin(wq)):4d}"),
            ("CO 2", "GOOD"), ("INSERT", "NO")]
    for i, (k_, v) in enumerate(vals):
        pen.text(1300, 776 + 24 * i, f"{k_}:", "green", 16, 0.95, kind="mono", anchor="ra")
        pen.text(1312, 776 + 24 * i, v, "green", 16, 1.0, kind="mono")
    for i in range(2):
        y = 1000 + 20 * i
        val = 0.5 + 0.4 * sin((i + 1) * w + i)
        pen.rect(1180, y, 1390, y + 12, "green", 0.8, 1.6)
        pen.rect(1184, y + 3, 1184 + 202 * val, y + 9, "green", 0.95, fill=True)


def draw(u):
    pen = Pen()
    draw_frame(pen, u)
    draw_ship(pen, u)
    draw_lower(pen, u)
    return pen


if __name__ == "__main__":
    run(draw, "ship_status", SECONDS)
