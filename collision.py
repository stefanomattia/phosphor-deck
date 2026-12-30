# Collision avoidance panel - conjunction with an uncatalogued fragment (seamless 10 s loop)
#
# Main box, left: ship-centred tracking volume (3 km range rings, rotating radar
# sweep, red keep-out sphere), three catalogued objects drifting on their relative
# motion ellipses, and the threat object with its covariance ellipsoid and predicted
# path. Main box, right: the encounter plane (B-plane) - the plane perpendicular to
# the relative velocity - with the keep-out circle, the predicted miss point and its
# 1-sigma / 3-sigma uncertainty ellipses.
# Sidebar: time to closest approach, range, miss distance, collision probability.
# Lower panels: object table, event log, threat range chart, dials and bars.
# Story: new radar contact -> conjunction predicted inside the keep-out sphere
#        (miss 0.15 km, Pc 1:290) -> ship turns and burns 8.2 m/s -> miss point slides
#        out of the keep-out circle (1.36 km) -> closest approach -> object recedes.
# The 10 s loop represents 10 minutes; 1 model unit = 600 m.
#
#   python collision.py --at 3.0        -> preview.png
#   python collision.py                 -> collision.mp4
# Needs crtlib.py in the same folder.

from crtlib import *

SECONDS = 10
UNIT_KM = 0.6                                 # 1 model unit = 600 m
R_VIEW = 5.0                                  # 3 km tracking volume
R_KO = 0.5 / UNIT_KM                          # 500 m keep-out sphere
LOOP_S = 600.0                                # the loop represents 10 minutes
CAM_C = (482, 400, 22.0, 1850.0)
SHIP_SC = 0.12
SHIP_V, SHIP_E = ship_model()
SHIP_V = SHIP_V * SHIP_SC

# threat geometry (relative frame, ship at the origin)
VHAT = np.array([-0.85, -0.20, -0.50]); VHAT /= np.linalg.norm(VHAT)
E1 = np.cross(VHAT, [0, 1.0, 0]); E1 /= np.linalg.norm(E1)
E2 = np.cross(VHAT, E1)
U_TCA = 0.58
SPEED = 12.0 * LOOP_S / 600.0 / UNIT_KM / 1000 * 600   # 12 m/s -> model units per loop (= 12)
M0 = np.array([0.15, 0.20])                   # miss point in the encounter plane before the burn
M1 = np.array([2.25, 0.20])                   # after the burn
BURN_DIR = -E1                                # the ship moves away from the miss point
BURN_YAW = float(np.arctan2(-BURN_DIR[2], BURN_DIR[0]))
BURN_PITCH = float(np.arcsin(BURN_DIR[1]))

rng = np.random.default_rng(417)
OBJS = [  # id, type, centre, ellipse size, phase, shape
    ("SAT-1123", "SATELLITE", np.array([2.5, 0.8, -2.2]), 0.55, 0.3, "sat"),
    ("RB-0782", "ROCKET BODY", np.array([-3.0, -0.6, 1.5]), 0.45, 2.1, "rb"),
    ("DEB-0090", "DEBRIS", np.array([1.2, -1.0, 3.2]), 0.40, 4.0, "deb"),
]

LOG = [
    ("TRACKING 3 CATALOGUED OBJECTS", "amber"),
    ("RADAR CONTACT : UNCATALOGUED OBJECT", "amber"),
    ("DEB-0417 : FRAGMENT 0.4 M : TUMBLING", "amber"),
    ("CONJUNCTION : MISS 0.15 KM  PC 1:290", "red"),
    ("AVOIDANCE BURN : DELTA-V 8.2 M/S", "amber"),
    ("BURN COMPLETE : PREDICTED MISS 1.36 KM", "amber"),
    ("CLOSEST APPROACH : 1.36 KM", "amber"),
    ("DEB-0417 RECEDING : RANGE 1.9 KM", "amber"),
    ("CATALOGUE UPDATED : DEB-0417 ADDED", "amber"),
    ("THREAT CLEARED : TRACKING 4 OBJECTS", "amber"),
]


# ---------------------------------------------------------------- state
def burn_k(u):
    return float(step(0.37, 0.43, u))


def miss_b(u):
    """Miss point in the encounter plane (model units)."""
    return M0 + (M1 - M0) * burn_k(u)


def threat_pos(u):
    m = miss_b(u)
    return m[0] * E1 + m[1] * E2 + VHAT * 12.0 * (u - U_TCA)


def obj_pos(i, u):
    _, _, c, a, ph, _ = OBJS[i]
    w = TAU * u + ph
    return c + a * np.array([2 * cos(w), 0.35 * sin(w), sin(w)])


def log_pc(u):
    track = float(step(0.17, 0.33, u))
    return (-2.9 + 0.44 * track) * (1 - burn_k(u)) - 6.6 * burn_k(u)


def pc_text(lp):
    d = 10 ** -lp
    return f"1 : {d:.0f}" if d < 1e4 else f"1 : {d:.1E}".replace("E+0", "E")


class St:
    def __init__(s, u):
        s.u, s.w = u, TAU * u
        s.pos = threat_pos(u)
        s.rng = float(np.linalg.norm(s.pos))
        s.vis = float(step(R_VIEW, R_VIEW - 0.4, s.rng))
        s.det = s.rng < R_VIEW
        e = 1e-3
        s.rate = 12.0 * float(np.dot(s.pos, VHAT)) / max(s.rng, 1e-6)      # along-track motion only (m/s)
        s.miss = miss_b(u)
        s.miss_km = float(np.linalg.norm(s.miss)) * UNIT_KM
        s.inside = s.miss_km < 0.5
        s.burn = burn_k(u)
        s.dv = 8.2 * (s.burn if u >= 0.17 else 1.0)        # last burn shown until the next contact
        s.firing = 0.37 <= u < 0.43
        s.turn = float(step(0.30, 0.36, u) * step(0.52, 0.46, u))
        s.att = (BURN_YAW * s.turn, BURN_PITCH * s.turn, 0.0)
        s.lpc = log_pc(u)
        s.t_tca = (U_TCA - u) * LOOP_S
        s.sig = 1 - 0.6 * float(step(0.17, 0.35, u))       # uncertainty shrinks as tracking improves
        if not s.det:
            s.phase = "SEARCH"
        elif u < 0.24:
            s.phase = "NEW"
        elif u < 0.37:
            s.phase = "THREAT"
        elif u < 0.43:
            s.phase = "BURN"
        elif u < U_TCA + 0.03:
            s.phase = "MONITOR"
        else:
            s.phase = "CLEAR"


# ---------------------------------------------------------------- 3D view
def small_obj(pen, kind, p, u, cam, c, lvl, k):
    tumble = (TAU * u * (2 + k), TAU * u * (1 + k) + k, TAU * u * 3 + 2 * k)
    if kind == "sat":
        V, E = box((0, 0, 0), (0.16, 0.16, 0.16))
        V2, E2 = box((0, 0, 0), (0.06, 0.02, 0.5))
        V = list(V) + list(V2)
        E = list(E) + [(a + 8, b + 8) for a, b in E2]
        tumble = (0.3 * sin(TAU * u), 0.0, 0.0)
    elif kind == "rb":
        V, E = cyl((0, 0, 0), 0.08, 0.36, 8)
    else:
        V, E = box((0, 0, 0), (0.14, 0.06, 0.20))
    V = rotate(np.array(V, "f"), *tumble) + p
    draw_edges(pen, V, E, cam, c, lvl, 0.03, 1.6)


def draw_view(pen, s):
    u = s.u
    cam = (0.5 + 0.10 * sin(s.w), 0.38 + 0.03 * sin(2 * s.w), *CAM_C)

    # tracking volume: range rings, two meridians, ticks
    for k in (1, 2, 3):
        r = R_VIEW * k / 3
        wire(pen, circle3((0, 0, 0), r, "y", 96), cam, "blue", 0.55 if k == 3 else 0.35, 1.4, fade=0.04, chunk=4)
        lx, ly, _ = proj(np.array([[r * cos(-2.4), 0, r * sin(-2.4)]], "f"), *cam)
        pen.text(float(lx[0]) + 6, float(ly[0]), f"{k} KM", "blue", 11, 0.7, anchor="lm")
    for a in np.linspace(0, TAU, 12, endpoint=False):              # bearing ticks on the outer ring
        P = np.array([(R_VIEW * cos(a), 0, R_VIEW * sin(a)), (R_VIEW * 1.04 * cos(a), 0, R_VIEW * 1.04 * sin(a))], "f")
        wire(pen, P, cam, "blue", 0.5, 1.4, chunk=1)
    wire(pen, np.array([(0, -1.6, 0), (0, 1.6, 0)], "f"), cam, "blue", 0.3, 1.0, chunk=1)

    # radar sweep with a short fading trail (4 turns per loop)
    for j in range(6):
        a = 4 * s.w - 0.07 * j
        P = np.array([(R_KO * 1.2 * cos(a), 0, R_KO * 1.2 * sin(a)), (R_VIEW * cos(a), 0, R_VIEW * sin(a))], "f")
        wire(pen, P, cam, "green", 0.55 * (1 - j / 6), 2.0 if j == 0 else 1.4, chunk=1)

    # keep-out sphere
    ko_lvl = 0.95 if (s.phase == "THREAT" and blink(u)) else (0.7 if s.inside and s.det else 0.4)
    for la in (-0.6, 0.0, 0.6):
        wire(pen, circle3((0, R_KO * sin(la), 0), R_KO * cos(la), "y", 36), cam, "red", ko_lvl, 1.4, fade=0.03)
    for lo in range(4):
        t = np.linspace(0, TAU, 37)
        P = np.stack([R_KO * cos(t) * cos(lo * pi / 4), R_KO * sin(t), R_KO * cos(t) * sin(lo * pi / 4)], 1)
        wire(pen, P, cam, "red", ko_lvl * 0.7, 1.2, fade=0.03)

    # ship (turns to the burn attitude, fires the main engine)
    V = rotate(SHIP_V, *s.att)
    draw_edges(pen, V, SHIP_E, cam, "green", 0.95, 0.04, 1.6)
    if s.firing:
        fl = 0.8 + 0.2 * sin(53 * s.w)
        for z in (-0.85, 0.85):
            n0 = np.array([-4.85 * SHIP_SC - 0.06, 0, z * SHIP_SC])
            for dy, dz in ((0.05, 0), (-0.05, 0), (0, 0.05), (0, -0.05)):
                P = rotate(np.array([n0 + (0, dy * 0.5, dz * 0.5), n0 + (-0.75 * fl, dy, dz)], "f"), *s.att)
                wire(pen, P, cam, "amber", 0.95, 2.0, chunk=1)

    # catalogued objects
    for i, (oid, typ, *_r, shape) in enumerate(OBJS):
        p = obj_pos(i, u)
        small_obj(pen, shape, p, u, cam, "green", 0.85, i)
        px, py, _ = proj(p[None], *cam)
        pen.text(float(px[0]) + 14, float(py[0]) - 4, oid, "green", 12, 0.85, anchor="ld")
        pen.text(float(px[0]) + 14, float(py[0]) + 12, f"{np.linalg.norm(p) * UNIT_KM:4.2f} KM", "amber", 11, 0.8,
                 kind="mono", anchor="ld")

    if not s.det:
        return

    # predicted path(s) of the threat: straight line through the current miss point
    def path(miss, c, lvl, ph):
        P = np.array([miss[0] * E1 + miss[1] * E2 + VHAT * t for t in np.linspace(-7, 7, 120)], "f")
        P = P[np.linalg.norm(P, axis=1) < R_VIEW]
        if len(P) > 1:
            sx, sy, _ = proj(P, *cam)
            dashes(pen, list(zip(sx, sy)), ph, c, lvl, 1.8, period=16, duty=0.5)
    if 0.37 <= u < 0.52:
        path(M0, "red", 0.5 * (1 - step(0.43, 0.52, u)), 0.0)
    pc = "red" if s.inside else "green"
    path(s.miss, pc, 0.85 * s.vis * (1 - 0.6 * step(U_TCA + 0.05, U_TCA + 0.15, u)), -20 * u)

    # closest-approach marker
    if u < U_TCA + 0.02:
        m3 = s.miss[0] * E1 + s.miss[1] * E2
        mx, my, _ = proj(m3[None], *cam)
        x, y = float(mx[0]), float(my[0])
        c = "red" if s.inside else "green"
        pen.line([(x - 7, y - 7), (x + 7, y + 7)], c, 1.0, 2.0)
        pen.line([(x - 7, y + 7), (x + 7, y - 7)], c, 1.0, 2.0)
        pen.text(x - 12, y + 10, f"TCA  {s.miss_km:4.2f} KM", c, 12, 0.95, kind="mono", anchor="ra")

    # threat object with its covariance ellipsoid
    c = "red" if s.phase == "THREAT" else ("amber" if s.phase in ("NEW", "BURN", "MONITOR") else "green")
    lvl = s.vis * (1.0 if not (s.phase == "THREAT") or blink(u) else 0.4)
    small_obj(pen, "deb", s.pos, u, cam, c, lvl, 3)
    a_, b_ = 0.9 * s.sig, 0.35 * s.sig
    t = np.linspace(0, TAU, 49)[:, None]
    for P in (s.pos + a_ * cos(t) * VHAT + b_ * sin(t) * E1, s.pos + a_ * cos(t) * VHAT + b_ * sin(t) * E2,
              s.pos + b_ * cos(t) * E1 + b_ * sin(t) * E2):
        wire(pen, P, cam, c, 0.6 * s.vis, 1.2, chunk=48)
    px, py, _ = proj(s.pos[None], *cam)
    pen.text(float(px[0]) + 16, float(py[0]) - 6, "DEB-0417", c, 14, lvl, anchor="ld")
    pen.text(float(px[0]) + 16, float(py[0]) + 12, f"{s.rng * UNIT_KM:4.2f} KM  {s.rate:+5.1f} M/S", "amber", 11,
             s.vis, kind="mono", anchor="ld")


# ---------------------------------------------------------------- encounter plane
BP_C = (1170, 396)
BP_H = 196                                    # half size in px
BP_S = BP_H / 2.7                             # px per model unit (+-2.7 units = +-1.6 km)
BP_OFF = 0.9                                  # plot centre shifted towards +R so the final miss stays inside
GRID_KM = (-1.0, -0.5, 0.0, 0.5, 1.0, 1.5, 2.0)


def bp(x, y):
    return BP_C[0] + (x - BP_OFF) * BP_S, BP_C[1] - y * BP_S


def draw_bplane(pen, s):
    u = s.u
    x0, y0 = BP_C[0] - BP_H, BP_C[1] - BP_H
    x1, y1 = BP_C[0] + BP_H, BP_C[1] + BP_H
    pen.text(x0, y0 - 30, "ENCOUNTER PLANE", "blue", 15, 0.9)
    pen.text(x1, y0 - 30, "DEB-0417" if s.det else "--------", "red" if s.phase == "THREAT" else "blue", 15, 0.9,
             anchor="ra")
    pen.rect(x0, y0, x1, y1, "blue", 0.7, 1.6)
    L = 2.7
    for km in GRID_KM:                           # 0.5 km grid
        k = km / UNIT_KM
        if abs(k - BP_OFF) <= L:
            pen.line([bp(k, -L), bp(k, L)], "blue", 0.5 if km == 0 else 0.18, 1.2)
            if km:
                pen.text(bp(k, -L)[0], y1 + 6, f"{km:+.1f}", "blue", 11, 0.7, kind="mono", anchor="ma")
        if abs(k) <= L:
            pen.line([(x0, bp(0, k)[1]), (x1, bp(0, k)[1])], "blue", 0.5 if km == 0 else 0.18, 1.2)
    pen.text(x1 - 6, BP_C[1] - 6, "R KM", "blue", 11, 0.7, anchor="rd")
    pen.text(bp(0, 0)[0] + 6, y0 + 6, "N KM", "blue", 11, 0.7, anchor="la")

    # keep-out circle and the ship at the centre
    t = np.linspace(0, TAU, 73)
    ring = [bp(R_KO * cos(a), R_KO * sin(a)) for a in t]
    pen.line(ring, "red", (0.95 if (s.phase == "THREAT" and blink(u)) else 0.7) if s.det else 0.45, 2.0)
    cx_, cy_ = bp(0, 0)
    pen.rect(cx_ - 3, cy_ - 3, cx_ + 3, cy_ + 3, "green", 1.0, fill=True)
    pen.text(cx_, cy_ + R_KO * BP_S + 8, "KEEP-OUT", "red", 11, 0.8, anchor="ma")

    if not s.det:
        pen.text(BP_C[0], BP_C[1] + BP_H * 0.6, "NO CONJUNCTION", "blue", 16, 0.6, anchor="mm")
        return

    m = s.miss
    c = "red" if s.inside else "green"
    # history of the miss point (moves only during the burn)
    if s.burn > 0:
        pen.line([bp(*M0), bp(*m)], "amber", 0.5, 1.4)
        pen.ellipse(*bp(*M0), 3, 3, "amber", 0.6, fill=True)
    # 1-sigma and 3-sigma uncertainty ellipses
    ang = 0.5
    for k, (lvl, solid) in enumerate(((0.95, True), (0.5, False))):
        sa, sb = 0.55 * s.sig * (1 + 2 * k), 0.25 * s.sig * (1 + 2 * k)
        pts = [bp(m[0] + sa * cos(a) * cos(ang) - sb * sin(a) * sin(ang),
                  m[1] + sa * cos(a) * sin(ang) + sb * sin(a) * cos(ang)) for a in t]
        pen.line(pts, c, lvl, 1.8 if solid else 1.2)
    x, y = bp(*m)
    lvl = 1.0 if not (s.phase == "THREAT") or blink(u) else 0.35
    pen.line([(x - 9, y), (x + 9, y)], c, lvl, 2.4)
    pen.line([(x, y - 9), (x, y + 9)], c, lvl, 2.4)
    pen.text(x + 12, y - 12, "MISS", c, 12, lvl, anchor="ld")

    pen.text(x0, y1 + 28, f"MISS {s.miss_km:4.2f} KM", c, 15, 1.0, kind="mono")
    pen.text(x1, y1 + 28, f"PC {pc_text(s.lpc)}", c, 15, 1.0, kind="mono", anchor="ra")


# ---------------------------------------------------------------- sidebar
def sidebar(pen, s):
    u = s.u
    q = St(np.floor(u * 20) / 20)
    if s.det and u < U_TCA:
        t = q.t_tca
        clock = f"T-{int(t) // 60:02d}:{int(t) % 60:02d}"
    elif s.det:
        t = -q.t_tca
        clock = f"T+{int(t) // 60:02d}:{int(t) % 60:02d}"
    else:
        clock = "--:--"
    clock_box(pen, "TIME TO CLOSEST", "APPROACH", clock)
    n = 3 + (1 if s.det else 0)
    field(pen, u, 156, "TRACKED OBJECTS", [f"{n}", "1 NEW" if s.phase == "NEW" else "0 NEW"])
    field(pen, u, 236, "THREAT  ID / TYPE", ["DEB-0417", "FRAGMENT"] if s.det else ["NONE"])
    field(pen, u, 316, "RANGE  /  RANGE RATE",
          [f"{q.rng * UNIT_KM:4.2f} KM", f"{q.rate:+5.1f} M/S"] if s.det else ["--", "--"])
    field(pen, u, 396, "PREDICTED MISS DISTANCE", [f"{q.miss_km:4.2f} KM"] if s.det else ["--"],
          s.det and s.inside)
    field(pen, u, 476, "COLLISION PROBABILITY", [pc_text(q.lpc)] if s.det else ["--"],
          s.det and s.inside)
    shown = u >= 0.37 or u < 0.17
    field(pen, u, 556, "AVOIDANCE  DELTA-V", [f"{s.dv:3.1f} M/S" if shown else "--",
                                            "FIRING" if s.firing else ("DONE" if (u >= 0.43 or u < 0.17)
                                                                       else "ARMED" if u >= 0.33 else "SAFE")])
    field(pen, u, 636, "KEEP-OUT RADIUS", ["0.50 KM"])
    pen.text(1430, 740, "SENSORS", "blue", 18)
    pen.line([(1430, 766), (1860, 766)], "blue", 0.5, 1.4)
    block_gauge(pen, 782, "RADAR", 0.78 + 0.04 * sin(4 * s.w))
    block_gauge(pen, 822, "OPTIC", 0.55 if s.det else 0.2)
    block_gauge(pen, 862, "TRACK", (0.35 + 0.6 * (1 - s.sig) / 0.6) if s.det else 0.0)
    block_gauge(pen, 902, "FUEL", 0.71 - 0.02 * s.burn)
    block_gauge(pen, 942, "RISK", max(0.0, (s.lpc + 7) / 5) if s.det else 0.0, bad=s.det and s.inside and blink(u))


# ---------------------------------------------------------------- lower panels
def lower(pen, s):
    u = s.u
    q = St(np.floor(u * 15) / 15)
    rows = []
    if s.det:
        st = {"NEW": ("NEW", "amber", 1.0), "THREAT": ("THREAT" if blink(u) else "", "red", 1.0),
              "BURN": ("AVOIDING", "amber", 1.0), "MONITOR": ("MONITOR", "amber", 1.0),
              "CLEAR": ("CLEAR", "amber", 0.85)}[s.phase]
        rows.append(["DEB-0417", "FRAGMENT", f"{q.rng * UNIT_KM:5.2f}", f"{q.rate:+6.1f}",
                     (f"{q.miss_km:5.2f}", "red" if s.inside else "amber", 1.0), pc_text(q.lpc), st])
    else:
        rows.append([("--------", "amber", 0.4), ("SEARCH", "amber", 0.4), "", "", "", "", ("--", "amber", 0.4)])
    for i, (oid, typ, *_r) in enumerate(OBJS):
        p = obj_pos(i, q.u)
        e = 1e-3
        rr = (np.linalg.norm(obj_pos(i, q.u + e)) - np.linalg.norm(obj_pos(i, q.u - e))) / (2 * e) \
            * UNIT_KM * 1000 / LOOP_S
        rows.append([oid, typ, f"{np.linalg.norm(p) * UNIT_KM:5.2f}", f"{rr:+6.1f}",
                     f"{(2.4 + 0.3 * i):5.2f}", "< 1E-8", ("TRACKING", "amber", 0.85)])
    rows.append(["SAT-0981", "SATELLITE", " 8.41", "  -0.4", " 7.90", "< 1E-9", ("DISTANT", "amber", 0.6)])
    table(pen, (56, 180, 330, 430, 530, 630, 790),
          ("OBJECT", "TYPE", "RNG KM", "RATE M/S", "MISS KM", "PC", "STATUS"), rows, dy=23)
    log(pen, u, LOG)
    bits(pen, u)

    def rng_fn(p):
        r = float(np.linalg.norm(threat_pos(p))) * UNIT_KM
        return r / 3.0 if r < 3.0 else 0.0
    strip(pen, (960, 660, 1390, 740), rng_fn, u, "THREAT RANGE")
    dial(pen, 1035, 840, 50, 0.78 + 0.04 * sin(4 * s.w), "RADAR POWER", f"{78 + 4 * sin(4 * s.w):3.0f} PCT")
    trk = (0.35 + 0.6 * (1 - s.sig) / 0.6) if s.det else 0.0
    dial(pen, 1165, 840, 50, trk, "TRACK QUALITY", f"{trk * 100:3.0f} PCT")
    vbar(pen, 1262, 780, 950, s.dv / 8.2, "DELTA-V", f"{s.dv:3.1f}", "amber" if s.firing else "green")
    risk = max(0.0, (s.lpc + 7) / 5) if s.det else 0.0
    vbar(pen, 1332, 780, 950, risk, "RISK", f"{risk * 100:3.0f}", "red" if s.det and s.inside else "green")
    hbar(pen, 994, frac(4 * u), "SWEEP")
    hbar(pen, 1016, s.turn, "ATTITUDE")


# ---------------------------------------------------------------- frame
def draw(u):
    pen = Pen()
    s = St(u)
    draw_view(pen, s)
    draw_bplane(pen, s)
    clip_view(pen)
    pen.text(56, 620, "SHIP NOT TO SCALE", "blue", 11, 0.6)
    status, mode = {
        "SEARCH": ("TRACKING 3 OBJECTS", "normal"),
        "NEW": ("NEW CONTACT : DEB-0417", "active"),
        "THREAT": ("COLLISION RISK : DEB-0417", "alert"),
        "BURN": ("AVOIDANCE BURN", "active"),
        "MONITOR": ("CLOSEST APPROACH PENDING", "active"),
        "CLEAR": ("THREAT CLEARED", "normal"),
    }[s.phase]
    layout(pen, u, "COLLISION AVOIDANCE", status, mode,
           f"CAS :1:   OBJ :{3 + (1 if s.det else 0)}:   KO :0.50 KM:", crosses=False)
    sidebar(pen, s)
    lower(pen, s)
    return pen


if __name__ == "__main__":
    run(draw, "collision", SECONDS)
