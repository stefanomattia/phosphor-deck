# AOCS panel - attitude and orbit control (seamless 10 s loop)
#
# Main box: the ship inside a celestial reference sphere. Body axes, star-tracker
# boresights, target attitude marker and slew path; RCS jets fire during the
# momentum unload. Sidebar: attitude quaternion, Euler angles, rates, pointing
# error, trackers, momentum and an attitude ball. Lower panels: reaction wheels,
# event log, pointing-error chart, wheel momentum bars.
# Story: slew to target -> fine pointing -> wheel 3 momentum high -> RCS unload
#        -> slew back to home attitude.
#
#   python aocs.py --at 2.5         -> preview.png
#   python aocs.py                  -> aocs.mp4
# Needs crtlib.py in the same folder.

from crtlib import *

SECONDS = 10
rng = np.random.default_rng(73)

R_SKY = 5.0                                   # celestial sphere radius (model units)
SHIP_SCALE = 0.5
CAM_C = (700, 392, 22.0, 1080.0)
MODEL_V, MODEL_E = ship_model()
MODEL_V = MODEL_V * SHIP_SCALE

HOME = np.radians([0.0, 0.0, 0.0])            # yaw, pitch, roll
SLEW = np.radians([48.0, 18.0, 14.0])         # target 7 offset
STR_A = np.array([0.25, 0.80, 0.55]) / np.linalg.norm([0.25, 0.80, 0.55])
STR_B = np.array([0.25, 0.80, -0.55]) / np.linalg.norm([0.25, 0.80, -0.55])

# stars on the sphere (fixed in inertial space)
_d = rng.normal(size=(70, 3))
STARS = _d / np.linalg.norm(_d, axis=1, keepdims=True) * R_SKY
STAR_B = rng.random(70)

# name, base rpm, drift over the loop (disturbance torque), coupling to yaw / pitch rate (rpm per deg/s)
WHEELS = [("RW-1", 3100, 600, 1300, -700), ("RW-2", -2900, -500, -1100, 900),
          ("RW-3", 3800, 2400, 1500, 1100), ("RW-4", -3300, 700, -900, -1000)]
H_CAP = 14.4                                  # system momentum capacity (Nms)
TIME_SCALE = 0.031                            # the 10 s loop represents a much slower real manoeuvre
RW_LIMIT = 6000.0
RW_HIGH = 4800.0
JETS = [(-1.9, 0.6, 1.4), (-1.9, 0.6, -1.4), (2.3, 0.35, 0.9), (2.3, 0.35, -0.9)]

LOG = [
    ("INERTIAL HOLD : ERROR 2 ARCSEC", "amber"),
    ("SLEW TO TARGET 7 COMMANDED", "amber"),
    ("SLEW RATE 0.8 DEG/S : RW 1-4 ACTIVE", "amber"),
    ("STR-A STR-B RATE LIMIT : GYRO ONLY", "amber"),
    ("TARGET 7 ACQUIRED : TRACKERS LOCKED", "amber"),
    ("RW-3 MOMENTUM 81 PCT : HIGH", "red"),
    ("MOMENTUM UNLOAD : RCS PULSE TRAIN", "amber"),
    ("UNLOAD COMPLETE : RW-3 53 PCT", "amber"),
    ("SLEW TO HOME ATTITUDE", "amber"),
    ("HOME ATTITUDE : INERTIAL HOLD", "amber"),
]


# ---------------------------------------------------------------- state
def ring(u, t0, amp=1.0):
    if u <= t0:
        return 0.0
    d = u - t0
    return amp * exp(-d / 0.016) * sin(TAU * d / 0.035) * step(0.07, 0.05, d)   # dies out fully


def cmd_profile(u):
    return step(0.10, 0.36, u) - step(0.75, 0.93, u)


def attitude(u):
    """Actual attitude (yaw, pitch, roll) in radians, with settling overshoot."""
    k = cmd_profile(u) + 0.03 * ring(u, 0.36) - 0.03 * ring(u, 0.93)
    jitter = np.radians(0.004) * np.array([sin(7 * TAU * u), cos(5 * TAU * u), sin(3 * TAU * u)])
    return HOME + SLEW * k + jitter


def dump_of(u):
    return step(0.55, 0.58, u) * step(0.72, 0.69, u)


class St:
    def __init__(s, u):
        s.u, s.w = u, TAU * u
        s.att = attitude(u)
        e = 1e-3
        s.rate = np.degrees(attitude((u + e) % 1) - attitude((u - e) % 1)) / (2 * e * SECONDS) * TIME_SCALE
        s.slewing = 0.10 <= u < 0.36 or 0.75 <= u < 0.93
        s.dump = dump_of(u)
        s.err = (3600 * float(np.abs(np.degrees(SLEW) * (cmd_profile(min(u + 0.02, 0.999)) - cmd_profile(u))).max())
                 + 400 * abs(ring(u, 0.36)) + 400 * abs(ring(u, 0.93)) + 2.0 + 1.2 * abs(sin(11 * s.w))
                 + 25 * s.dump * abs(sin(40 * s.w)))
        s.str_lock = float(np.abs(s.rate).max()) < 0.15
        s.rw = []
        for name, base, drift, ky, kp in WHEELS:
            sp = base + drift * (u - step(0.55, 0.70, u)) + ky * s.rate[0] + kp * s.rate[1]
            s.rw.append(sp)
        name, base, drift, *_ = WHEELS[2]
        stored = base + drift * (u - step(0.55, 0.70, u))      # momentum from disturbance torque
        s.rw_hi = stored > RW_HIGH - 10 and s.dump < 0.05 and not s.slewing
        s.h_tot = float(np.sqrt(sum((0.0012 * v) ** 2 for v in s.rw)))


def quat(att):
    y, p, r = att
    cy, sy, cp, sp, cr, sr = cos(y / 2), sin(y / 2), cos(p / 2), sin(p / 2), cos(r / 2), sin(r / 2)
    return (cr * cp * cy + sr * sp * sy, sr * cp * cy - cr * sp * sy,
            cr * sp * cy + sr * cp * sy, cr * cp * sy - sr * sp * cy)


# ---------------------------------------------------------------- main view
def draw_view(pen, s):
    cam = (0.62 + 0.08 * sin(s.w), 0.30 + 0.03 * sin(2 * s.w), *CAM_C)

    # celestial sphere: latitude/longitude circles, depth-cued (front brighter)
    for la in np.radians([-60, -30, 0, 30, 60]):
        ring_ = circle3((0, R_SKY * sin(la), 0), R_SKY * cos(la), "y", 96)
        wire(pen, ring_, cam, "blue", 0.75 if la == 0 else 0.5, 1.4, fade=0.06, chunk=4)
    for lo in np.radians(range(0, 180, 30)):
        t = np.linspace(0, TAU, 97)
        P = np.stack([R_SKY * cos(t) * cos(lo), R_SKY * sin(t), R_SKY * cos(t) * sin(lo)], 1)
        wire(pen, P, cam, "blue", 0.5, 1.4, fade=0.06, chunk=4)

    sx, sy, sz = proj(STARS, *cam)
    for x, y, z, b in zip(sx, sy, sz, STAR_B):
        lvl = float(np.clip(0.9 - 0.08 * z, 0.15, 1.0)) * (0.5 + 0.5 * b)
        pen.ellipse(x, y, 1.6 + 1.2 * b, 1.6 + 1.2 * b, "green", lvl, fill=True)

    yaw, pitch, roll = s.att
    # target marker and slew path (great circle from current bow direction to target)
    tgt = rotate([R_SKY, 0, 0], *(HOME + SLEW))
    home = rotate([R_SKY, 0, 0], *HOME)
    bow = rotate([R_SKY, 0, 0], yaw, pitch, roll)
    for mark, label, show in ((tgt, "TGT 7", s.u < 0.80), (home, "HOME", s.u >= 0.62)):
        if not show:
            continue
        mx, my, _ = proj(mark[None], *cam)
        x, y = float(mx[0]), float(my[0])
        k = 11
        pen.line([(x, y - k), (x + k, y), (x, y + k), (x - k, y), (x, y - k)], "red", 1.0, 2.2)
        pen.text(x + 16, y - 9, label, "red", 14, 0.95)
    if s.slewing:
        dest = tgt if s.u < 0.5 else home
        a, b = bow / R_SKY, dest / R_SKY
        ang = np.arccos(np.clip(np.dot(a, b), -1, 1))
        if ang > 1e-3:
            t = np.linspace(0, 1, 40)[:, None]
            P = (np.sin((1 - t) * ang) * a + np.sin(t * ang) * b) / np.sin(ang) * R_SKY
            px, py, _ = proj(P, *cam)
            dashes(pen, np.stack([px, py], 1), 3 * s.u * 10, "red", 0.9, 2.0, period=18)

    # ship
    V = rotate(MODEL_V, yaw, pitch, roll)
    draw_edges(pen, V, MODEL_E, cam, "green", 0.85, 0.08, 1.8)

    # body axes
    for axis, name, c, L in (((1, 0, 0), "+X", "amber", R_SKY), ((0, 1, 0), "+Y", "amber", 2.6),
                             ((0, 0, 1), "+Z", "amber", 2.6)):
        P = rotate(np.outer(np.linspace(0, 1, 16), np.array(axis) * L), yaw, pitch, roll)
        wire(pen, P, cam, c, 1.0 if name == "+X" else 0.7, 2.2 if name == "+X" else 1.6, chunk=15)
        ex, ey, _ = proj(P[-1:], *cam)
        pen.text(float(ex[0]) + 8, float(ey[0]) - 8, name, c, 15, 0.95, anchor="ld")

    # star tracker boresights and fields of view
    lock_c = "green" if s.str_lock else "amber"
    for bs, name in ((STR_A, "STR-A"), (STR_B, "STR-B")):
        d = rotate(bs, yaw, pitch, roll)
        P = np.outer(np.linspace(0.12, 1, 12), d * R_SKY)
        wire(pen, P, cam, lock_c, 0.6, 1.4, chunk=11)
        n1 = np.cross(d, [0, 0, 1.0]); n1 /= np.linalg.norm(n1)
        n2 = np.cross(d, n1)
        t = np.linspace(0, TAU, 33)[:, None]
        fov = (d * R_SKY * 0.985) + 0.45 * (np.cos(t) * n1 + np.sin(t) * n2)
        wire(pen, fov, cam, lock_c, 0.95 if (s.str_lock or blink(s.u, 6)) else 0.3, 1.8, chunk=32)
        fx, fy, _ = proj(fov[8:9], *cam)
        pen.text(float(fx[0]) + 10, float(fy[0]), name, lock_c, 13, 0.9, anchor="lm")

    # RCS jets during the momentum unload
    if s.dump > 0.05:
        for j, (x, y, z) in enumerate(JETS):
            if sin((40 + 6 * j) * s.w + j) < 0.1:
                continue
            base_ = np.array([x, y, z]) * SHIP_SCALE * 1.6
            out = np.array([0.0, np.sign(y), np.sign(z)]) * 0.9
            P = rotate(np.array([base_ + out * k for k in np.linspace(0, 1, 6)]), yaw, pitch, roll)
            wire(pen, P, cam, "amber", s.dump, 3.0, chunk=5)

    clip_view(pen)

    # orientation glyphs in the corners of the box
    for x, y in ((100, 230), (1340, 230), (100, 560), (1340, 560)):
        pen.cross(x, y)


# ---------------------------------------------------------------- sidebar
def fdai(pen, s, cx=1760, cy=895, r=82):
    """Attitude ball: horizon rotated by roll, shifted by pitch; yaw tape underneath."""
    yaw, pitch, roll = np.degrees(s.att)
    pen.ellipse(cx, cy, r, r, "blue", 1.0, 2.4)
    cr, sr = cos(np.radians(roll)), sin(np.radians(roll))
    for deg in range(-60, 61, 10):
        d = (deg - pitch) * 3.2                    # px per degree
        if abs(d) >= r - 4:
            continue
        half = np.sqrt(r * r - d * d) * (1.0 if deg == 0 else 0.35 if deg % 30 else 0.55)
        p0 = (cx + (-half) * cr - d * sr, cy + (-half) * sr + d * cr)
        p1 = (cx + half * cr - d * sr, cy + half * sr + d * cr)
        pen.line([p0, p1], "blue", 1.0 if deg == 0 else 0.6, 2.2 if deg == 0 else 1.4)
    pen.line([(cx - 40, cy), (cx - 12, cy), (cx - 6, cy + 8)], "amber", 1.0, 2.4)
    pen.line([(cx + 40, cy), (cx + 12, cy), (cx + 6, cy + 8)], "amber", 1.0, 2.4)
    pen.ellipse(cx, cy, 3, 3, "amber", 1.0, fill=True)
    for k in range(-3, 4):                         # yaw tape
        hd = (round(yaw / 10) + k) * 10
        x = cx + (hd - yaw) * 2.6
        if abs(x - cx) < 70:
            pen.line([(x, cy + r + 10), (x, cy + r + 18)], "blue", 0.9, 1.6)
            pen.text(x, cy + r + 22, f"{hd % 360:03d}", "blue", 11, 0.8, kind="mono", anchor="ma")


def sidebar(pen, s):
    u = s.u
    q = St(np.floor(u * 20) / 20)
    if s.dump > 0.05:
        mode = "MOMENTUM UNLOAD"
    elif s.slewing:
        mode = "SLEW"
    elif 0.36 <= u < 0.75:
        mode = "FINE POINTING"
    else:
        mode = "INERTIAL HOLD"
    clock_box(pen, "CONTROL MODE", "", mode)
    field(pen, u, 156, "ATTITUDE QUATERNION", [f"{v:+.4f}".replace("0.", ".", 1) for v in quat(q.att)])
    y_, p_, r_ = np.degrees(q.att)
    field(pen, u, 236, "YAW / PITCH / ROLL  DEG", [f"{y_:+06.2f}", f"{p_:+06.2f}", f"{r_:+06.2f}"])
    field(pen, u, 316, "BODY RATES  DEG/S", [f"{v:+5.3f}" for v in q.rate])
    field(pen, u, 396, "POINTING ERROR", [f"{min(q.err, 99999):7.1f} ARCSEC"])
    field(pen, u, 476, "STAR TRACKERS",
          ["A LOCK" if s.str_lock else "A RATE", "B LOCK" if s.str_lock else "B RATE"])
    field(pen, u, 556, "SYSTEM MOMENTUM", [f"{q.h_tot:5.2f} NMS", f"{q.h_tot / H_CAP * 100:3.0f} PCT"], s.rw_hi)
    field(pen, u, 636, "GYRO BIAS", [f"{0.0021 + 0.0002 * sin(q.w):.4f} DEG/H"])
    pen.text(1430, 760, "ATTITUDE", "blue", 18)
    pen.text(1430, 782, "INDICATOR", "blue", 18)
    pen.text(1430, 830, "TGT", "red", 15, 0.9)
    pen.text(1430, 852, "007  +18 / +14", "red", 16, 1.0, kind="mono")
    pen.text(1430, 892, "SETTLE", "blue", 15, 0.8)
    pen.text(1430, 914, "< 5 ARCSEC" if q.err < 5 else "IN PROGRESS", "blue", 16, 1.0, kind="mono")
    fdai(pen, s)


# ---------------------------------------------------------------- lower panels
def lower(pen, s):
    u = s.u
    q = St(np.floor(u * 15) / 15)
    e = 1e-3
    s2 = St((u + e) % 1)
    rows = []
    for i, (name, *_rest) in enumerate(WHEELS):
        sp = q.rw[i]
        torque = (s2.rw[i] - s.rw[i]) / (e * SECONDS) * TIME_SCALE * 0.0012 * 1000 / 60 * TAU
        h = 0.0012 * sp
        if i == 2 and s.rw_hi:
            st = ("HIGH" if blink(u) else "", "red", 1.0)
        elif s.dump > 0.05:
            st = ("UNLOADING", "amber", 1.0)
        else:
            st = ("NOMINAL", "amber", 0.85)
        rows.append([name, f"{sp:+6.0f}", f"{torque:+6.1f}", f"{h:+5.2f}",
                     f"{24.0 + 0.6 * i + 0.003 * abs(sp) / 10:4.1f}", st])
    rows.append(["RCS QUAD A", "--", "--", "--", f"{18.5 + 6 * s.dump:4.1f}",
                 ("FIRING", "red", 1.0) if s.dump > 0.05 else ("STANDBY", "amber", 0.85)])
    rows.append(["GYRO UNIT 1", "--", "--", "--", "31.2", ("NOMINAL", "amber", 0.85)])
    table(pen, (56, 240, 370, 500, 610, 720),
          ("WHEEL", "SPEED RPM", "TORQ MNM", "H NMS", "TEMP C", "STATUS"), rows)
    log(pen, u, LOG)
    bits(pen, u)

    strip(pen, (960, 660, 1390, 740), lambda p: np.log10(St(p).err + 1) / 5.2, u, "POINTING ERROR  LOG")
    for i, (name, *_r) in enumerate(WHEELS):
        frac_ = abs(s.rw[i]) / RW_LIMIT
        bad = i == 2 and s.rw_hi
        vbar(pen, 970 + 38 * i, 780, 950, frac_, name[-1], f"{frac_ * 100:3.0f}", "red" if bad else "green")
        pen.line([(966 + 38 * i, 950 - 166 * RW_HIGH / RW_LIMIT), (998 + 38 * i, 950 - 166 * RW_HIGH / RW_LIMIT)],
                 "red", 0.6, 1.4)
    dial(pen, 1168, 846, 44, s.h_tot / H_CAP, "MOMENTUM", f"{s.h_tot:4.2f}", "red" if s.rw_hi else "green")
    pulses = int(240 * step(0.56, 0.71, u)) if u >= 0.10 else 240     # held until the next slew
    vals = [("SLEW", f"{float(np.abs(q.rate).max()):5.3f}"),
            ("TGT", f"{np.degrees(np.arccos(np.clip(np.dot(rotate([1, 0, 0], *q.att), rotate([1, 0, 0], *(HOME + SLEW))), -1, 1))):5.2f}"),
            ("PULSES", f"{pulses:5d}"), ("PROP", f"{0.62 * pulses / 240:5.2f} KG")]
    for i, (k_, v) in enumerate(vals):
        pen.text(1300, 776 + 24 * i, f"{k_}:", "green", 16, 0.95, kind="mono", anchor="ra")
        pen.text(1310, 776 + 24 * i, v, "green", 16, 1.0, kind="mono")
    hbar(pen, 994, s.dump * (0.5 + 0.5 * (sin(40 * s.w) > 0.1)), "RCS")
    hbar(pen, 1016, 0.42 + 0.04 * sin(s.w), "GYRO")


# ---------------------------------------------------------------- frame
def draw(u):
    pen = Pen()
    s = St(u)
    draw_view(pen, s)
    if s.rw_hi:
        status, mode = "RW-3 MOMENTUM HIGH", "alert"
    elif s.dump > 0.05:
        status, mode = "MOMENTUM UNLOAD", "active"
    elif s.slewing:
        status, mode = "SLEW IN PROGRESS", "active"
    else:
        status, mode = "ATTITUDE HOLD", "normal"
    layout(pen, u, "ATTITUDE CONTROL", status, mode,
           f"AOCS :1:   TGT :{'007' if 0.10 <= u < 0.75 else 'HOME'}:", crosses=False)
    sidebar(pen, s)
    lower(pen, s)
    return pen


if __name__ == "__main__":
    run(draw, "aocs", SECONDS)
