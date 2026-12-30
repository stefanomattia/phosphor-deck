# Navigation panel - terrain flyover with approach corridor (seamless 10 s loop)
#
# Main box: wireframe terrain scrolling towards the viewer, amber approach
# corridor, waypoint marker and blue flight HUD (pitch ladder, heading tape,
# cross-track indicator). Sidebar: navigation telemetry and compass rose.
# Lower panels: propulsion telemetry and event log.
# Story: drift off track -> course-correction burn -> back on track.
#
#   python navigation.py --at 5        -> preview.png
#   python navigation.py               -> navigation.mp4
# Needs crtlib.py in the same folder.

from crtlib import *

SECONDS = 10
rng = np.random.default_rng(426)


# ---------------------------------------------------------------- flight state
CX, HY = 720, 300                               # view centre / horizon
F, CAM_H, ZN, ZF = 520.0, 5.5, 1.6, 40.0        # focal length, camera height, near/far
P_T = 40                                        # terrain period (rows travelled per loop)
TPH = rng.uniform(0, TAU, 4)


def path_x(zw):
    a = TAU * zw / P_T
    return 3.0 * sin(a) + 1.0 * sin(2 * a + 1.0)


def terrain_h(x, zw):
    a = TAU * zw / P_T
    px = path_x(zw)
    h = (0.6 * sin(0.35 * x + a + TPH[0]) + 0.25 * sin(0.8 * x - 2 * a + TPH[1])
         + 0.08 * sin(1.6 * x + 3 * a + TPH[2]))
    for cz, side, amp, wid in ((0.12, -10, 5.5, 4.0), (0.5, 11, 6.5, 5.0),
                               (0.78, -8, 4.5, 3.0), (0.3, 13, 4.0, 3.5)):
        dz = ((zw / P_T - cz + 0.5) % 1 - 0.5) * P_T
        h = h + amp * exp(-((x - px - side) / wid) ** 2 - (dz / 3.5) ** 2) * (0.85 + 0.15 * sin(1.9 * x + 3 * a))
    h = h - 1.2 * exp(-((x - px) / 3) ** 2)
    return h + 0.004 * (x - px) ** 2


class State:
    def __init__(self, u):
        self.u = u
        w = self.w = TAU * u
        self.dev = 2.4 * step(0.02, 0.36, u) * (1 - step(0.42, 0.62, u))
        self.burn = step(0.40, 0.44, u) * step(0.62, 0.58, u)
        self.armed = (0.33 < u < 0.42) and self.burn < 0.1
        self.window = 0.36 < u < 0.66
        self.roll = 0.05 * sin(w) + 0.04 * self.dev - 0.16 * step(0.38, 0.45, u) * step(0.64, 0.55, u)
        self.pitch_px = 10 * sin(2 * w)
        self.off = u * P_T
        self.camx = path_x(self.off + 4) + self.dev
        self.hdg = 42.0 + 1.5 * sin(w) + 3.0 * self.dev - 7.0 * self.burn
        self.alt = 1850 + 60 * sin(w)
        self.vs = 37.7 * cos(w)
        self.gs = 412 + 3 * sin(2 * w) + 6 * self.burn
        self.pitch = 2.0 + 0.5 * sin(w)
        self.yaw = 1.2 * cos(w) + 6 * self.burn
        self.wp_z = (38 - self.off) % P_T
        self.prog = step(0.42, 0.60, u)
        cr, sr = cos(self.roll), sin(self.roll)
        self.cr, self.sr = cr, sr

    def proj(self, x, zw, h):
        z = zw - self.off
        X = F * (x - self.camx) / z
        Y = F * (CAM_H - h) / z + self.pitch_px
        return CX + X * self.cr - Y * self.sr, HY + X * self.sr + Y * self.cr

    def rot(self, x, y):
        """Rotate a screen offset around the view centre by the roll angle."""
        return CX + x * self.cr - y * self.sr, HY + x * self.sr + y * self.cr


def fade_z(z):
    return float(np.clip(1.15 - z / ZF, 0.12, 1.0))


# ---------------------------------------------------------------- main view
def draw_view(pen, st):
    off, camx = st.off, st.camx
    xs = np.arange(np.floor(camx) - 46, np.ceil(camx) + 47, 1.0)

    # terrain rows (constant world z)
    first = int(np.ceil((off + ZN) / 2)) * 2
    for zw in range(first, int(off + ZF) + 1, 2):
        z = zw - off
        X, Y = st.proj(xs, zw, terrain_h(xs, zw))
        pen.line(list(zip(X, Y)), "green", fade_z(z), 2.0 if z < 10 else 1.5)

    # terrain columns (constant world x), drawn in depth bands for the fade
    zs = np.arange(ZN, ZF, 0.5)
    for x in xs[xs % 2 == 0]:
        zw = off + zs
        X, Y = st.proj(x, zw, terrain_h(x, zw))
        for k in range(0, len(zs) - 1, 8):
            sl = slice(k, min(k + 9, len(zs)))
            pen.line(list(zip(X[sl], Y[sl])), "green", fade_z(zs[k]), 2.0 if zs[k] < 10 else 1.5)

    # approach corridor: rectangles along the planned path
    first4 = int(np.ceil((off + 4.5) / 4)) * 4
    for zw in range(first4, int(off + 34) + 1, 4):
        z = zw - off
        pxw = path_x(zw)
        hc = CAM_H - 0.4 + 0.3 * sin(2 * TAU * zw / P_T)
        cx_ = np.array([-1.6, 1.6, 1.6, -1.6, -1.6]) + pxw
        cy_ = np.array([-0.9, -0.9, 0.9, 0.9, -0.9]) + hc
        X, Y = st.proj(cx_, zw, cy_)
        pen.line(list(zip(X, Y)), "amber", fade_z(z) * 0.95, 2.4 if z < 8 else 1.6)

    # next waypoint marker
    z = st.wp_z
    if 3 < z < 36:
        zw = off + z
        X, Y = st.proj(np.array([path_x(zw)]), zw, np.array([CAM_H + 1.6]))
        x, y = float(X[0]), float(Y[0])
        s = 10
        pen.line([(x, y - s), (x + s, y), (x, y + s), (x - s, y), (x, y - s)], "red", 1.0, 2.2)
        pen.text(x + 16, y - 8, "WP 3", "red", 14, 0.95)

    clip_view(pen)                                  # erase everything outside the main box

    # ---- HUD (blue)
    pen.ellipse(CX, HY, 11, 11, "blue", 1.0, 2.2)
    pen.line([(CX - 38, HY), (CX - 11, HY)], "blue", 1.0, 2.2)
    pen.line([(CX + 11, HY), (CX + 38, HY)], "blue", 1.0, 2.2)
    pen.line([(CX, HY - 11), (CX, HY - 22)], "blue", 1.0, 2.2)

    for deg in (-10, -5, 5, 10):
        y = -deg * 9 + st.pitch_px
        for sgn in (-1, 1):
            a = st.rot(sgn * 50, y)
            b = st.rot(sgn * 120, y)
            pen.line([a, b], "blue", 0.6, 1.6)
            tip = st.rot(sgn * 120, y + (6 if deg > 0 else -6))
            pen.line([b, tip], "blue", 0.6, 1.6)
        lx, ly = st.rot(132, y)
        pen.text(lx, ly, f"{abs(deg)}", "blue", 12, 0.6, anchor="lm")

    # heading tape
    hdg = st.hdg
    pen.line([(CX - 300, 166), (CX + 300, 166)], "blue", 0.7, 1.6)
    for d in range(int(hdg) - 31, int(hdg) + 32):
        if d % 5:
            continue
        x = CX + (d - hdg) * 10
        if abs(x - CX) > 300:
            continue
        pen.line([(x, 166), (x, 156 if d % 10 == 0 else 161)], "blue", 0.85, 1.6)
        if d % 10 == 0:
            pen.text(x, 136, f"{d % 360:03d}", "blue", 13, 0.85, kind="mono", anchor="ma")
    pen.line([(CX - 8, 180), (CX, 170), (CX + 8, 180), (CX - 8, 180)], "blue", 1.0, 1.8)

    # cross-track indicator
    y = 612
    bad = st.dev > 1.0
    pen.text(CX - 236, y, "XTRK", "blue", 13, 0.8, anchor="rm")
    pen.line([(CX - 200, y), (CX + 200, y)], "blue", 0.5, 1.4)
    for k in range(-4, 5):
        pen.ellipse(CX + 50 * k, y, 3, 3, "blue", 0.8, fill=True)
    dx = CX + st.dev * 60
    c = "red" if bad else "amber"
    lvl = 1.0 if not bad or sin(10 * st.w) > -0.2 else 0.3
    pen.line([(dx, y - 10), (dx + 10, y), (dx, y + 10), (dx - 10, y), (dx, y - 10)], c, lvl, 2.2)

    for x, y in ((100, 220), (1340, 220), (100, 560), (1340, 560)):
        pen.cross(x, y, 26, "blue", 0.45)


# ---------------------------------------------------------------- frame & nav sidebar
def draw_frame(pen, st):
    u = st.u
    if st.window:
        status, mode = "COURSE CORRECTION", "active"
    elif st.dev > 1.0:
        status, mode = "OFF TRACK", "alert"
    else:
        status, mode = "AUTOPILOT  :  TRACK", "normal"
    layout(pen, u, "NAVIGATION", status, mode,
           f"SYSTEM :N: 02.31   LEG :3:", crosses=False)

    clock_box(pen, "MISSION", "ELAPSED", mission_elapsed(u))

    q = np.floor(u * 20) / 20
    sq = State(q)                                   # stepped copy for readouts
    dist = sq.wp_z * 1.03
    eta = dist * 1000 / sq.gs
    field(pen, u, 156, "HEADING", [f"{sq.hdg:05.1f} DEG"])
    field(pen, u, 236, "GROUND SPEED", [f"{sq.gs:5.1f} M/S"])
    field(pen, u, 316, "ALTITUDE  /  V.SPEED", [f"{sq.alt:5.0f} M", f"{sq.vs:+05.1f}"])
    field(pen, u, 396, "ATTITUDE", [f"P{sq.pitch:+05.1f}", f"R{np.degrees(sq.roll):+05.1f}", f"Y{sq.yaw:+05.1f}"])
    field(pen, u, 476, "CROSS TRACK", [f"{st.dev * 120:+04.0f} M"], st.dev > 1.0)
    field(pen, u, 556, "NEXT WAYPOINT", [f"{dist:4.1f} KM", f"ETA {int(eta) // 60:02d}:{int(eta) % 60:02d}"])
    field(pen, u, 636, "GUIDANCE", ["INERTIAL", "STAR 3/3"])
    field(pen, u, 716, "DRIFT ANGLE", [f"{1.8 * sq.dev - 0.3 * sin(sq.w):+04.1f} DEG"])


    # compass rose
    ccx, ccy, r = 1760, 940, 78
    pen.ellipse(ccx, ccy, r, r, "blue", 0.9, 2.2)
    pen.ellipse(ccx, ccy, r - 26, r - 26, "blue", 0.35, 1.4)
    for b in range(0, 360, 10):
        th = np.radians(b - st.hdg)
        r0 = r - (12 if b % 30 == 0 else 6)
        pen.line([(ccx + r0 * sin(th), ccy - r0 * cos(th)), (ccx + r * sin(th), ccy - r * cos(th))],
                 "blue", 0.9, 1.8)
    for b, s in ((0, "N"), (90, "E"), (180, "S"), (270, "W")):
        th = np.radians(b - st.hdg)
        pen.text(ccx + (r - 24) * sin(th), ccy - (r - 24) * cos(th), s, "blue", 15, 1.0, anchor="mm")
    pen.line([(ccx - 7, ccy - r - 12), (ccx, ccy - r - 2), (ccx + 7, ccy - r - 12)], "blue", 1.0, 2)
    brg_rel = -6 * st.dev + 2 * sin(st.w)
    th = np.radians(brg_rel)
    pen.line([(ccx, ccy), (ccx + (r - 30) * sin(th), ccy - (r - 30) * cos(th))], "amber", 1.0, 2.4)
    pen.ellipse(ccx, ccy, 4, 4, "amber", 1.0, fill=True)
    pen.text(1430, 830, "TRUE HDG", "blue", 15, 0.8)
    pen.text(1430, 852, f"{sq.hdg:05.1f}", "blue", 18, 1.0, kind="mono")
    pen.text(1430, 892, "BRG WP 3", "amber", 15, 0.9)
    pen.text(1430, 914, f"{(sq.hdg + brg_rel) % 360:05.1f}", "amber", 18, 1.0, kind="mono")
    pen.text(1430, 954, "WIND", "blue", 15, 0.8)
    pen.text(1430, 976, f"{270 + 4 * sin(sq.w):03.0f}/{22 + 3 * cos(2 * sq.w):02.0f}", "blue", 18, 1.0, kind="mono")


# ---------------------------------------------------------------- propulsion panels
ENG = ["MAIN 1", "MAIN 2", "MAIN 3", "RCS QUAD A", "RCS QUAD B", "AUX TURBINE"]
EPH = rng.uniform(0, TAU, (len(ENG), 4))
LOG = [
    ("LEG 3 TRACKING ................ NOMINAL", "amber"),
    ("STAR TRACKER FIX 3 OF 3 ACQUIRED", "amber"),
    ("CROSS TRACK ERROR INCREASING", "red"),
    ("COURSE CORRECTION 2 COMPUTED", "amber"),
    ("MAIN 1-3 ARMED : IGNITION T-5", "amber"),
    ("IGNITION : THRUST 92 PCT", "amber"),
    ("MAIN ENGINE CUTOFF : RESIDUAL 0.2 M/S", "amber"),
    ("BACK ON TRACK : XTRK 0 M", "amber"),
    ("PROPELLANT REMAINING 61 PCT", "amber"),
    ("WAYPOINT 3 CAPTURE ARMED", "amber"),
]


def engine_rows(st, wq):
    rows = []
    for i, name in enumerate(ENG):
        a, b, c, d = EPH[i]
        if i < 3:
            thr = 38 + 54 * st.burn + 0.6 * sin(3 * wq + a)
            pc = 21.0 + 30 * st.burn + 0.2 * sin(2 * wq + b)
            tk = 2410 + 900 * st.burn + 6 * sin(wq + c)
            fl = 84 + 120 * st.burn + 0.8 * sin(2 * wq + d)
            status = "BURN" if st.burn > 0.1 else ("ARMED" if st.armed else "CRUISE")
        elif i < 5:
            fire = (0.36 < st.u < 0.41 or 0.62 < st.u < 0.67) and sin((31 + 7 * i) * st.w + a) > 0
            thr = 100.0 if fire else 0.0
            pc = 9.4 if fire else 0.0
            tk = 1210 if fire else 310 + 2 * sin(wq + c)
            fl = 1.8 if fire else 0.0
            status = "FIRING" if fire else "STANDBY"
        else:
            thr = 62 + 2 * sin(wq + a)
            pc = 4.1 + 0.1 * sin(2 * wq + b)
            tk = 880 + 5 * sin(wq + c)
            fl = 3.2 + 0.1 * sin(wq + d)
            status = "NOMINAL"
        rows.append((name, thr, pc, tk, fl, status))
    return rows


def draw_lower(pen, st):
    u, w = st.u, st.w
    wq = TAU * np.floor(u * 15) / 15
    erows = engine_rows(st, wq)
    rows = []
    for name, thr, pc, tk, fl, status in erows:
        hot = status in ("BURN", "FIRING")
        if status == "ARMED":
            cell = (status if blink(u) else "", "red", 1.0)
        else:
            cell = (status, "red" if hot else "amber", 1.0 if hot else 0.85)
        rows.append([name, f"{thr:6.1f}", f"{pc:6.1f}", f"{tk:6.0f}", f"{fl:6.1f}", cell])
    table(pen, (56, 250, 380, 520, 650, 780),
          ("ENGINE", "THRUST %", "CHAMB BAR", "TEMP K", "FLOW KG/S", "STATUS"), rows)
    log(pen, u, LOG)
    bits(pen, u)

    strip(pen, (960, 660, 1390, 740),
          lambda p: step(0.40, 0.44, p) * step(0.62, 0.58, p), u, "MAIN CHAMBER PRESS")
    for i in range(3):
        thr = erows[i][1]
        vbar(pen, 975 + 40 * i, 770, 960, thr / 100, f"M{i + 1}", f"{thr:3.0f}")
    rpm = 18000 + 14000 * st.burn + 300 * sin(5 * w)
    dial(pen, 1152, 848, 52, (rpm - 10000) / 30000, "TURBOPUMP", f"{rpm:5.0f} RPM")

    # Propellant can't refill at the loop point: whole-percent readouts absorb the small use of
    # each burn, and the burn's delta-v is held until the next ignition instead of a running total.
    fuel = round(61.3 - 0.6 * st.prog)
    ox = round(64.3 - 0.6 * st.prog)
    dv = 12.0 * st.prog if u >= 0.40 else 12.0
    bt = f"{(u - 0.42) / 0.18 * 18:4.1f} S" if 0.42 <= u <= 0.60 else "--.- S"
    vals = [("FUEL", f"{fuel:3d} %"), ("OXIDISER", f"{ox:3d} %"), ("MIXTURE", f"{2.10 + 0.01 * sin(wq):4.2f}"),
            ("ISP", f"{452 - 4 * st.burn:3.0f} S"), ("BURN DV", f"{dv:4.1f}"), ("BURN T", bt)]
    for i, (k_, v) in enumerate(vals):
        pen.text(1300, 770 + 24 * i, f"{k_}:", "green", 16, 0.95, kind="mono", anchor="ra")
        pen.text(1310, 770 + 24 * i, v, "green", 16, 1.0, kind="mono")
    hbar(pen, 994, fuel / 100, "FUEL")
    hbar(pen, 1016, ox / 100, "OX")


def draw(u):
    pen = Pen()
    st = State(u)
    draw_view(pen, st)
    draw_frame(pen, st)
    draw_lower(pen, st)
    return pen


if __name__ == "__main__":
    run(draw, "navigation", SECONDS)
