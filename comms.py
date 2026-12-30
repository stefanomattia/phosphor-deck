# Communications panel - high-gain antenna, deep-space link and message reception (seamless 10 s loop)
#
# Main box: wireframe parabolic dish on its mast, spiral search pattern, beam to
# a distant relay station (wireframe globe), downlink wavefronts (blue) and
# uplink acknowledgement (amber), decoded message window.
# Sidebar: link state, received power, Eb/N0, Doppler, range and light time,
# data rate, antenna pointing, packet counters.
# Lower panels: channel table, event log, received-signal chart, QPSK
# constellation, AGC dial and SNR bar.
# Story: search -> carrier acquired -> bit and frame sync -> downlink with a
#        brief signal fade -> priority message decoded -> acknowledgement sent
#        -> station sets, loss of signal -> search again.
#
#   python comms.py --at 6.0        -> preview.png
#   python comms.py                 -> comms.mp4
# Needs crtlib.py in the same folder.

from crtlib import *

SECONDS = 10
rng = np.random.default_rng(4413)
DISH_C = (450, 370)                         # screen position of the dish centre
CAM = (0.0, 0.0, *DISH_C, 22.0, 1850.0)
STATION = (1150, 250)
TGT_AZ, TGT_EL = 0.42, 0.30                 # dish pointing (rad) when locked on the station
NOISE = rng.normal(size=(300, 80, 2)).astype("f")
SYM = rng.integers(0, 4, size=(300, 80))
HEX = ["".join(rng.choice(list("0123456789ABCDEF"), 4)) for _ in range(120)]

MESSAGE = ["MSG 7731   PRIORITY 1",
           "FROM : GATEWAY CONTROL",
           "COURSE CHANGE APPROVED",
           "PROCEED VIA WAYPOINT 3",
           "NEXT CONTACT  +06:00 H"]

LOG = [
    ("HGA SPIRAL SEARCH : STATION GW-2", "amber"),
    ("CARRIER ACQUIRED : -131 DBM", "amber"),
    ("BIT SYNC / FRAME SYNC LOCKED", "amber"),
    ("DOWNLINK 2.0 MBPS : MSG 7731", "amber"),
    ("SIGNAL FADE : EB/N0 2.1 DB", "red"),
    ("RETRANSMIT 14 FRAMES : RECOVERED", "amber"),
    ("MSG 7731 DECODED : PRIORITY 1", "amber"),
    ("UPLINK ACK SENT : 64 KBPS", "amber"),
    ("STATION SETTING : ELEV 4 DEG", "amber"),
    ("LOSS OF SIGNAL : NEXT AOS +06:00", "amber"),
]

PHASES = [("SEARCH", 0.00, 0.16), ("ACQUISITION", 0.16, 0.28), ("DOWNLINK", 0.28, 0.68),
          ("DECODE", 0.68, 0.74), ("UPLINK ACK", 0.74, 0.86), ("STATION SET", 0.86, 0.94),
          ("LOS", 0.94, 1.0)]

CHANNELS = [("X-BAND DOWNLINK", "X", "2.0 MBPS"), ("X-BAND UPLINK", "X", "64 KBPS"),
            ("S-BAND TT&C", "S", "4 KBPS"), ("KA-BAND HIGH RATE", "KA", "150 MBPS"),
            ("UHF PROXIMITY", "UHF", "256 KBPS"), ("EMERGENCY BEACON", "L", "10 BPS")]


# ---------------------------------------------------------------- state
def search_of(u):
    """1 while the dish is scanning, 0 when tracking (smooth both ways)."""
    return 1 - step(0.14, 0.24, u) * step(0.99, 0.95, u)


def snr_of(u):
    """Eb/N0 in dB (0 when no signal)."""
    lock = step(0.15, 0.25, u) * step(0.94, 0.86, u)
    fade = 1 - 0.75 * step(0.50, 0.53, u) * step(0.58, 0.55, u)
    return 9.5 * lock * fade + 0.25 * lock * sin(17 * TAU * u)


class St:
    def __init__(s, u):
        s.u, s.w = u, TAU * u
        s.phase = next(n for n, a, b in PHASES if a <= u < b)
        s.search = search_of(u)
        r = 0.20 * s.search * (0.3 + 0.7 * frac(3 * u))       # spiral radius
        a = 6 * TAU * u
        s.az = TGT_AZ + r * cos(a) + 0.004 * sin(5 * s.w)
        s.el = TGT_EL + r * sin(a) + 0.003 * cos(7 * s.w)
        s.snr = snr_of(u)
        s.locked = s.snr > 3.0
        s.fade = 0.50 <= u < 0.58
        s.rx = -150 + 2.0 * s.snr if s.snr > 0.2 else -158 + 1.5 * sin(13 * s.w)
        s.rate = 2.0 if 0.28 <= u < 0.68 else (0.064 if 0.74 <= u < 0.86 else 0.0)
        s.prog = step(0.28, 0.68, u) * 0.97 - 0.03 * step(0.53, 0.58, u) + 0.06 * step(0.62, 0.68, u)
        s.prog = min(1.0, s.prog) if u < 0.94 else 0.0
        s.frames = int(4096 * s.prog)
        s.retx = int(14 * step(0.53, 0.60, u)) if u < 0.94 else 0
        s.ack = step(0.74, 0.86, u) if u < 0.94 else 0.0
        s.decoded = 0.68 <= u < 0.94
        s.doppler = -3930 - 190 * cos(s.w) + 25 * sin(s.w)
        s.elev = 31 - 27 * step(0.80, 0.97, u) + 27 * step(0.97, 1.0, u)


# ---------------------------------------------------------------- dish geometry
def dish_model(az, el):
    """Paraboloid rings + ribs and feed struts, pointing along (az, el); returns list of polylines."""
    F = 1.1
    lines = []
    def orient(P):
        return rotate(P, -az, el, 0.0)               # local +x = boresight
    for r in (0.5, 1.0, 1.5, 2.0):
        t = np.linspace(0, TAU, 49)
        P = np.stack([r * r / (4 * F) * np.ones_like(t), r * cos(t), r * sin(t)], 1)
        lines.append((orient(P), 0.9 if r == 2.0 else 0.6))
    for k in range(12):
        a = TAU * k / 12
        r = np.linspace(0.12, 2.0, 12)
        P = np.stack([r * r / (4 * F), r * cos(a), r * sin(a)], 1)
        lines.append((orient(P), 0.55))
    feed = np.array([F, 0, 0], "f")
    for k in range(3):
        a = TAU * k / 3 + 0.5
        rim = np.array([4.0 / (4 * F), 2.0 * cos(a), 2.0 * sin(a)], "f")
        lines.append((orient(np.array([rim, feed])), 0.7))
    lines.append((orient(circle3((F, 0, 0), 0.14, "x", 16)), 1.0))
    return lines, orient(feed[None])[0]


def wavefront(pen, a, b, t, c, lvl):
    """Curved wavefront at fraction t along the screen segment a -> b."""
    a, b = np.array(a, "f"), np.array(b, "f")
    d = b - a
    L = np.hypot(*d)
    d /= L
    n = np.array([-d[1], d[0]])
    p = a + d * L * t
    half = 18 + 50 * (1 - t) if c == "blue" else 18 + 50 * t
    s_ = np.linspace(-half, half, 15)[:, None]
    pts = p + n * s_ - d * (s_ ** 2) / (2.4 * half) * (1 if c == "blue" else -1)
    pen.line([tuple(q) for q in pts], c, lvl, 2.0)


# ---------------------------------------------------------------- main view
def draw_view(pen, s):
    u, w = s.u, s.w
    # mast and equipment box below the dish
    mast = [(-0.1, -2.3, 0), (-0.1, -0.05, 0)]
    for dz in (-0.15, 0.15):
        pen.line([tuple(p) for p in np.stack(proj(np.array([(x, y, dz) for x, y, _ in mast], "f"), *CAM)[:2], 1)],
                 "green", 0.7, 1.8)
    V, E = box((-0.1, -2.6, 0), (1.4, 0.6, 1.0))
    draw_edges(pen, np.array(V, "f"), E, CAM, "green", 0.8, 0.05, 1.8)

    # dish
    lines, feed = dish_model(s.az, s.el)
    for P, lvl in lines:
        wire(pen, P, CAM, "green", lvl, 1.6, fade=0.04, chunk=48)

    # station: small wireframe globe with a ground antenna marker
    gx, gy = STATION
    sR = 60
    pen.ellipse(gx, gy, sR, sR, "blue", 0.9, 2.0)
    for k in range(1, 4):
        ry = sR * cos(k * pi / 8)
        pen.ellipse(gx, gy - sR * sin(k * pi / 8) * 0 + 0, sR, sR * k / 4, "blue", 0.45, 1.2)
    rot = w
    for k in range(4):
        a = rot + k * pi / 4
        pen.ellipse(gx, gy, abs(sR * cos(a)) + 0.5, sR, "blue", 0.4, 1.2)
    sx_, sy_ = gx - 34, gy + 30
    pen.rect(sx_ - 7, sy_ - 7, sx_ + 7, sy_ + 7, "red" if s.locked else "blue", 1.0, 2.0)
    pen.text(gx, gy + sR + 16, "RELAY STATION GW-2", "blue", 14, 0.9, anchor="ma")
    pen.text(gx, gy + sR + 36, f"ELEV {s.elev:4.1f} DEG", "blue", 12, 0.8, kind="mono", anchor="ma")

    # beam and wavefronts
    fx, fy, _ = proj(feed[None], *CAM)
    dish_pt = (float(fx[0]), float(fy[0]))
    st_pt = (sx_, sy_)
    if s.locked or s.snr > 0.5:
        k = min(1.0, s.snr / 9.5)
        dashes(pen, [dish_pt, st_pt], -8 * u * 10 if s.ack == 0 else 8 * u * 10, "blue", 0.35 * k, 1.4, period=16)
        if s.ack == 0 or s.ack >= 1:
            for j in range(6):
                t = frac(-3 * u + j / 6)                 # downlink: station -> dish
                wavefront(pen, st_pt, dish_pt, t, "blue", k * (0.3 + 0.7 * (1 - abs(2 * t - 1))))
    if 0 < s.ack < 1:
        for j in range(5):
            t = frac(3 * u + j / 5)                      # uplink: dish -> station
            wavefront(pen, dish_pt, st_pt, t, "amber", 0.3 + 0.7 * (1 - abs(2 * t - 1)))

    # search pattern inset (spiral trace in az/el around the predicted station position)
    ix, iy, R = 160, 240, 56
    pen.rect(ix - R - 10, iy - R - 10, ix + R + 10, iy + R + 10, "blue", 0.6, 1.4)
    pen.line([(ix - R, iy), (ix + R, iy)], "blue", 0.35, 1.0)
    pen.line([(ix, iy - R), (ix, iy + R)], "blue", 0.35, 1.0)
    pen.ellipse(ix, iy, R * 0.5, R * 0.5, "blue", 0.3, 1.0)
    hist = [St(p) for p in (u - np.linspace(0, 0.12, 30)) % 1]
    pts = [(ix + (h.az - TGT_AZ) / 0.2 * R, iy - (h.el - TGT_EL) / 0.2 * R) for h in hist]
    pen.line(pts, "green", 0.7, 1.6)
    pen.ellipse(pts[0][0], pts[0][1], 4, 4, "green", 1.0, fill=True)
    pen.text(ix - R - 10, iy - R - 28, "POINTING AZ / EL", "blue", 12, 0.85)

    # decoded message window
    if s.decoded:
        x0, y0 = 860, 400
        pen.rect(x0, y0, 1290, y0 + 150, "amber", 0.9, 2.0)
        pen.rect(x0, y0, 1290, y0 + 26, "amber", 0.85, fill=True)
        pen.text(x0 + 10, y0 + 13, "DECODED MESSAGE", "amber", 14, 0.0, anchor="lm")
        chars = int((u - 0.68) / 0.08 * sum(len(m) for m in MESSAGE))
        for i, line in enumerate(MESSAGE):
            shown = line[:max(0, chars)]
            chars -= len(line)
            if shown:
                pen.text(x0 + 12, y0 + 36 + 22 * i, shown, "red" if i == 0 else "amber", 15, 1.0, kind="mono")
    elif 0.28 <= u < 0.68:
        x0, y0 = 860, 400
        pen.text(x0, y0, "INCOMING FRAMES", "blue", 13, 0.8)
        top = int(u * 300)
        for i in range(5):
            line = " ".join(HEX[(top + i * 7 + k) % len(HEX)] for k in range(6))
            lvl = 0.35 if s.fade and (i + top) % 3 == 0 else 0.85
            pen.text(x0, y0 + 24 + 22 * i, line, "green", 15, lvl, kind="mono")

    clip_view(pen)


# ---------------------------------------------------------------- sidebar
def sidebar(pen, s):
    u = s.u
    q = St(np.floor(u * 20) / 20)
    clock_box(pen, "LINK STATE", "", s.phase)
    field(pen, u, 156, "RECEIVED POWER", [f"{q.rx:6.1f} DBM" if q.snr > 0.2 else "NO CARRIER"])
    field(pen, u, 236, "EB/N0  /  BER", [f"{q.snr:4.1f} DB", f"{10 ** -(1 + 0.6 * q.snr):.0E}" if q.snr > 0.2 else "-----"],
          s.fade)
    field(pen, u, 316, "DOPPLER", [f"{q.doppler:+6.0f} HZ", f"{38 + 2 * sin(q.w):+3.0f} HZ/S"])
    rng_au = 0.6125 + 0.0005 * sin(q.w)
    field(pen, u, 396, "RANGE  /  LIGHT TIME", [f"{rng_au:5.3f} AU", f"{rng_au * 499:5.1f} S"])
    field(pen, u, 476, "DATA RATE", [f"{q.rate:5.3f} MBPS" if q.rate else "IDLE"])
    field(pen, u, 556, "HGA  AZ / EL", [f"{np.degrees(q.az):+06.2f}", f"{np.degrees(q.el):+06.2f}"])
    field(pen, u, 636, "FRAMES  RX / RETX", [f"{q.frames:4d}", f"{q.retx:3d}"])
    pen.text(1430, 740, "MESSAGE BUFFER", "blue", 18)
    pen.line([(1430, 766), (1860, 766)], "blue", 0.5, 1.4)
    block_gauge(pen, 782, "RX", s.prog)
    block_gauge(pen, 822, "ACK", s.ack)
    block_gauge(pen, 862, "BUF", 0.2 + 0.5 * s.prog * (1 - s.ack))
    block_gauge(pen, 902, "QUEUE", 0.35 - 0.2 * s.ack)
    block_gauge(pen, 942, "SNR", s.snr / 12, bad=s.fade and blink(u))


# ---------------------------------------------------------------- lower panels
def constellation(pen, s, box_=(960, 770, 1130, 940)):
    x0, y0, x1, y1 = box_
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    R = (x1 - x0) / 2 - 12
    pen.rect(x0, y0, x1, y1, "green", 0.8, 1.6)
    pen.line([(x0 + 6, cy), (x1 - 6, cy)], "green", 0.35, 1.0)
    pen.line([(cx, y0 + 6), (cx, y1 - 6)], "green", 0.35, 1.0)
    idx = int(s.u * 300) % 300
    nz, sym = NOISE[idx], SYM[idx]
    sig = 0.6 / max(1.0, s.snr) ** 1.1 + 0.03
    for k in range(80):
        if s.snr > 3.0:
            a = pi / 4 + sym[k] * pi / 2
            px, py = 0.6 * cos(a) + sig * nz[k, 0], 0.6 * sin(a) + sig * nz[k, 1]
        else:                                     # unlocked carrier: rotating ring / noise cloud
            a = sym[k] * pi / 2 + pi / 4 + 9 * s.w
            g = min(1.0, s.snr / 3.0)
            px = g * 0.6 * cos(a) + 0.35 * nz[k, 0]
            py = g * 0.6 * sin(a) + 0.35 * nz[k, 1]
        if abs(px) < 1 and abs(py) < 1:
            pen.ellipse(cx + px * R, cy - py * R, 1.8, 1.8, "green", 0.95, fill=True)
    pen.text(cx, y1 + 6, "QPSK CONSTELLATION", "green", 12, 0.85, anchor="ma")


def lower(pen, s):
    u = s.u
    q = St(np.floor(u * 15) / 15)
    rows = []
    for i, (name, band, rate) in enumerate(CHANNELS):
        if i == 0:
            snr = f"{q.snr:4.1f}" if q.snr > 0.2 else "--"
            if s.fade:
                st = ("FADE" if blink(u) else "", "red", 1.0)
            elif 0.28 <= u < 0.68:
                st = ("RECEIVING", "amber", 1.0)
            elif s.locked:
                st = ("LOCKED", "amber", 0.9)
            else:
                st = ("SEARCH", "amber", 0.6)
        elif i == 1:
            snr = "--"
            st = ("TRANSMIT", "red", 1.0) if 0 < s.ack < 1 else ("STANDBY", "amber", 0.6)
        elif i == 2:
            snr = f"{max(0.0, q.snr - 1.5):4.1f}" if q.snr > 2 else "--"
            st = ("LOCKED", "amber", 0.9) if s.locked else ("SEARCH", "amber", 0.6)
        elif i == 5:
            snr, st = "--", ("ARMED", "amber", 0.8)
        else:
            snr, st = "--", ("STANDBY", "amber", 0.6)
        rows.append([name, band, rate, snr, st])
    table(pen, (56, 320, 400, 540, 640), ("CHANNEL", "BAND", "RATE", "SNR DB", "STATUS"), rows)
    log(pen, u, LOG)
    bits(pen, u)

    strip(pen, (960, 660, 1390, 740), lambda p: snr_of(p) / 11, u, "RECEIVED SIGNAL  EB/N0")
    constellation(pen, s)
    agc = 0.15 + 0.7 * min(1.0, s.snr / 9.5)
    dial(pen, 1210, 836, 46, agc, "AGC", f"{-60 + 40 * agc:5.1f} DB")
    vbar(pen, 1332, 780, 950, s.snr / 12, "SNR", f"{s.snr:3.1f}", "red" if s.fade else "green")
    hbar(pen, 994, min(1.0, s.snr / 9.5), "RX")
    hbar(pen, 1016, 1.0 if 0 < s.ack < 1 else 0.05, "TX", "red" if 0 < s.ack < 1 else "green")


# ---------------------------------------------------------------- frame
def draw(u):
    pen = Pen()
    s = St(u)
    draw_view(pen, s)
    if s.fade:
        status, mode = "SIGNAL FADE : RETRANSMIT", "alert"
    elif s.phase in ("DOWNLINK", "UPLINK ACK", "ACQUISITION"):
        status, mode = s.phase, "active"
    elif s.decoded and s.phase == "DECODE":
        status, mode = "PRIORITY MESSAGE RECEIVED", "alert"
    else:
        status, mode = s.phase, "normal"
    layout(pen, u, "COMMUNICATIONS", status, mode,
           f"HGA :1:   STATION :GW-2:   {'LOCK' if s.locked else 'NO LOCK'}", crosses=False)
    sidebar(pen, s)
    lower(pen, s)
    return pen


if __name__ == "__main__":
    run(draw, "comms", SECONDS)
