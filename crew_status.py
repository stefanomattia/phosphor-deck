# Crew status panel - hypersleep bay with seven cryo pods (seamless 10 s loop)
#
# Main box, left: seven wireframe cryo pods with their sleeping occupants, coolant
# manifold with moving flow, heartbeat lights on every pod and an amber bracket that
# scans the pods one by one. Main box, right: vitals monitor for the scanned pod
# (ECG and respiration traces, heart rate, core temperature, oxygen saturation).
# Sidebar: crew count, bay temperature, pod 5 heart rate, consumables, next revival,
# core temperature of every pod. Lower panels: crew table, event log, pod 5 heart
# rate chart, bay temperature / coolant dials, stabiliser and warming bars.
# Crew: from WORLD in crtlib.py - by default 4 in hypersleep and a watch crew of 3 awake
#       (pods 1, 2, 4 vacant), the same crew that life_support.py shows.
# Story: pod 5 develops ectopic beats -> arrhythmia alarm, scan locks on pod 5 ->
#        stabiliser injected and core warmed by 0.6 C -> rhythm regular again ->
#        scan resumes.
#
#   python crew_status.py --at 3.2      -> preview.png
#   python crew_status.py               -> crew_status.mp4
# Needs crtlib.py in the same folder.

from crtlib import *

SECONDS = 10
rng = np.random.default_rng(2140)

CREW = WORLD["crew"]                           # name, role; pod number = index + 1
SICK = 4                                       # pod 5: the arrhythmia story
AWAKE = tuple(WORLD["awake"])                  # watch crew, out of hypersleep
ASLEEP = [i for i in range(7) if i not in AWAKE]
REVIVAL, REVIVAL_IN = WORLD["revival"]         # next to be revived, in how many days
DAY = WORLD["day"]
if len(CREW) != 7 or SICK in AWAKE or REVIVAL in AWAKE:
    raise SystemExit("crew_status.py needs 7 crew, with pod 5 and the revival pod asleep - "
                     "check WORLD['crew'], WORLD['awake'] and WORLD['revival'] in crtlib.py")
R_POD, L_POD = 0.55, 2.9
RC = 2.75                                      # distance of the pod centres from the core
ANG = [TAU * i / 7 - pi / 2 for i in range(7)] # pods radiate from the central cryo core
CAM_C = (470, 396, 22.0, 1470.0)

# heartbeats: beat times as fractions of the loop (whole numbers per loop -> seamless)
BEATS = []
for i in range(7):
    n = (3, 3, 4, 3, 3, 3, 4)[i]
    ph = rng.uniform(0, 1)
    BEATS.append(sorted(frac(ph + k / n) for k in range(n)))
BEATS[SICK] = [0.05, 0.27, 0.305, 0.36, 0.43, 0.455, 0.505, 0.70]
PVC = {0.305, 0.455}                           # premature beats with a wide, abnormal shape
RESP_N = [2, 2, 2, 2, 2, 2, 2]
RESP_PH = rng.uniform(0, 1, 7)
CORE0 = 8.6 + rng.uniform(-0.15, 0.15, 7)

LOG = [
    (f"HYPERSLEEP DAY {DAY} : {len(ASLEEP)} OF {len(ASLEEP)} STABLE", "amber"),
    ("VITALS SCAN : PODS " + " ".join(str(i + 1) for i in ASLEEP), "amber"),
    ("POD 5 : ECTOPIC BEATS DETECTED", "amber"),
    ("POD 5 ARRHYTHMIA : HR 31 IRREGULAR", "red"),
    ("STABILISER 2 ML : CORE WARMING +0.6 C", "amber"),
    ("POD 5 RHYTHM REGULAR : HR 18", "amber"),
    ("POD 5 CORE 9.2 C : RETURNING TO 8.6", "amber"),
    ("VITALS SCAN RESUMED", "amber"),
    (f"REVIVAL POD {REVIVAL + 1} SCHEDULED : DAY {DAY + REVIVAL_IN}", "amber"),
    ("CRYO BAY NOMINAL : +4.0 C", "amber"),
]


# ---------------------------------------------------------------- physiology
def ecg_shape(t, pvc):
    """ECG template, t in seconds from the R peak (slowed down for hypersleep)."""
    if pvc:
        return (1.1 * exp(-(t / 0.06) ** 2) - 0.45 * exp(-((t - 0.13) / 0.07) ** 2)
                - 0.35 * exp(-((t - 0.45) / 0.11) ** 2))
    return (0.12 * exp(-((t + 0.27) / 0.06) ** 2) - 0.10 * exp(-((t + 0.045) / 0.018) ** 2)
            + 1.00 * exp(-(t / 0.022) ** 2) - 0.25 * exp(-((t - 0.045) / 0.022) ** 2)
            + 0.30 * exp(-((t - 0.42) / 0.10) ** 2))


def ecg(i, x):
    """ECG value of pod i at loop times x (array)."""
    x = np.asarray(x, "f")
    v = np.zeros_like(x)
    for b in BEATS[i]:
        dt = ((x - b + 0.5) % 1 - 0.5) * SECONDS
        v += ecg_shape(dt, i == SICK and b in PVC)
    return v


def last_beats(i, u):
    bs = BEATS[i]
    past = [b for b in bs if b <= u] or [bs[-1] - 1]
    last = past[-1]
    idx = bs.index(last if last >= 0 else last + 1)
    prev = bs[idx - 1] - (1 if idx == 0 else 0)
    return last, prev


def heart_rate(i, u):
    """Displayed (averaged) heart rate in bpm."""
    if i != SICK:
        return 60.0 * len(BEATS[i]) / SECONDS
    q = np.floor(u * 20) / 20
    irr = float(step(0.25, 0.29, u) * step(0.50, 0.42, u))
    return 18 + 13 * irr + 4 * irr * sin(37 * TAU * q) + 3 * float(step(0.42, 0.5, u) * step(0.85, 0.6, u))


def beat_flash(i, u):
    return max(float(exp(-(((u - b) % 1) / 0.012))) for b in BEATS[i])


def resp(i, x):
    return sin(TAU * (RESP_N[i] * np.asarray(x) + RESP_PH[i]))


class St:
    def __init__(s, u):
        s.u, s.w = u, TAU * u
        s.ectopic = 0.25 <= u < 0.28
        s.alarm = 0.28 <= u < 0.36
        s.treat = 0.36 <= u < 0.52
        s.stable = 0.52 <= u < 0.62
        s.lock = 0.28 <= u < 0.62
        s.scan = SICK if s.lock else ASLEEP[int(u * 8) % len(ASLEEP)]
        s.warm = 0.6 * float(step(0.36, 0.50, u) * step(0.98, 0.70, u))
        s.core = [CORE0[i] + 0.05 * sin(s.w + i) + (s.warm if i == SICK else 0) for i in range(7)]
        s.hr = [heart_rate(i, u) for i in range(7)]
        s.irregular = 0.27 <= u < 0.52
        s.spo2 = [96 - (3 if (i == SICK and s.irregular) else 0) + int(1.5 * sin(s.w + 2 * i)) for i in range(7)]
        s.stab = float(step(0.36, 0.40, u))
        s.bay = 4.0 + 0.1 * sin(s.w)
        s.flow = 2.4 + 0.1 * sin(2 * s.w) + 0.3 * s.warm


# ---------------------------------------------------------------- pods
def pod_lines(i):
    """Wireframe of pod i (list of (points, level)); local long axis = radial direction."""
    out = []
    h = L_POD / 2
    for x in np.linspace(-h, h, 5):
        out.append((circle3((x, 0, 0), R_POD, "x", 40), 0.8 if abs(x) == h else 0.45))
    for k in range(8):
        a = TAU * k / 8
        out.append((np.array([(-h, R_POD * cos(a), R_POD * sin(a)), (h, R_POD * cos(a), R_POD * sin(a))], "f"),
                    0.9 if k in (2, 6) else 0.4))
    for sgn in (-1, 1):                                  # end domes
        for t in (0.5, 1.0):
            out.append((circle3((sgn * (h + 0.32 * sin(t)), 0, 0), R_POD * cos(t), "x", 32), 0.5))
    V, E = box((0, -0.72, 0), (3.0, 0.18, 1.0))          # plinth
    for a, b in E:
        out.append((np.array([V[a], V[b]], "f"), 0.25))
    head = circle3((-0.95, -0.05, 0), 0.19, "y", 20)     # occupant, lying on the back, head towards the core
    body = np.array([(-0.72, -0.05, -0.22), (-0.25, -0.05, -0.28), (0.6, -0.05, -0.24), (1.3, -0.05, -0.13),
                     (1.3, -0.05, 0.13), (0.6, -0.05, 0.24), (-0.25, -0.05, 0.28), (-0.72, -0.05, 0.22),
                     (-0.72, -0.05, -0.22)], "f")
    out.append((head, 0.35))
    out.append((body, 0.3))
    return [(place(P, i), l) for P, l in out]


def place(P, i, r=RC):
    P = np.asarray(P, "f") + np.array([r, 0, 0], "f")
    return rotate(P, ANG[i], 0.0, 0.0)


POD_LINES = [pod_lines(i) for i in range(7)]


def pod_style(i, s):
    if i == SICK:
        if s.alarm:
            return "red", 1.0 if blink(s.u) else 0.35
        if s.treat or s.ectopic:
            return "amber", 0.95
    return "green", 0.85


def draw_bay(pen, s):
    u = s.u
    cam = (0.12 * sin(s.w), 0.70 + 0.03 * sin(2 * s.w), *CAM_C)

    # central cryo core and floor ring
    for y in (-0.9, 0.0, 0.9):
        wire(pen, circle3((0, y, 0), 0.7, "y", 40), cam, "blue", 0.6, 1.6, fade=0.04, chunk=40)
    for k in range(6):
        a = TAU * k / 6
        wire(pen, np.array([(0.7 * cos(a), -0.9, 0.7 * sin(a)), (0.7 * cos(a), 0.9, 0.7 * sin(a))], "f"), cam,
             "blue", 0.45, 1.2, chunk=1)
    wire(pen, circle3((0, -1.0, 0), RC + L_POD / 2 + 0.6, "y", 96), cam, "blue", 0.3, 1.2, fade=0.03, chunk=8)
    cx_, cy_, _ = proj(np.array([(0, 1.7, 0)], "f"), *cam)
    pen.text(float(cx_[0]), float(cy_[0]), "CRYO CORE", "blue", 12, 0.8, anchor="md")
    for i in range(7):                                    # coolant spokes from the core to every pod
        P = place(np.array([(-RC + 0.7, -0.9, 0), (-L_POD / 2 + 0.2, -0.65, 0)], "f"), i)
        bx, by, _ = proj(P, *cam)
        pen.line(list(zip(bx, by)), "blue", 0.35, 1.4)
        dashes(pen, list(zip(bx, by)), 20 * u, "blue", 0.75, 2.2, period=12, duty=0.5)

    for i in range(7):
        c, lvl = pod_style(i, s)
        lines = POD_LINES[i]
        if i in AWAKE:                                   # vacant pod: dim, no occupant
            c, lvl, lines = "blue", 0.55, lines[:-2]
        for P, l in lines:
            wire(pen, P, cam, c, l * lvl, 1.6, fade=0.04, chunk=48)
        if i == SICK and s.treat:                        # warming ring sweeping along the pod
            x = -L_POD / 2 + L_POD * frac(4 * u)
            wire(pen, place(circle3((x, 0, 0), R_POD * 1.08, "x", 40), i), cam, "amber", 0.9, 2.2, fade=0.03, chunk=40)
        # heartbeat light, label, name
        lx, ly, _ = proj(place(np.array([(L_POD / 2 + 0.1, R_POD + 0.05, 0)], "f"), i), *cam)
        fl = beat_flash(i, u) if i not in AWAKE else 0.0
        pen.ellipse(float(lx[0]), float(ly[0]), 5, 5, "red" if (i == SICK and s.irregular) else "green",
                    0.25 + 0.75 * fl, fill=True)
        tx, ty, _ = proj(place(np.array([(L_POD / 2 + 0.85, 0.2, 0)], "f"), i), *cam)
        lc = "blue" if (i == s.scan and c == "green") else c
        pen.text(float(tx[0]), float(ty[0]), f"POD {i + 1}", lc, 15 if i == s.scan else 13, max(lvl, 0.75), anchor="md")
        nx, ny, _ = proj(place(np.array([(L_POD / 2 + 0.85, 0.2, 0)], "f"), i), *cam)
        pen.text(float(nx[0]), float(ny[0]) + 4, CREW[i][0], "green", 11, 0.8, anchor="ma")
        if i in AWAKE:
            pen.text(float(nx[0]), float(ny[0]) + 20, "ON WATCH", "blue", 10, 0.85, kind="mono", anchor="ma")
        if i == REVIVAL:
            pen.text(float(nx[0]), float(ny[0]) + 20, f"REVIVAL D{DAY + REVIVAL_IN}", "amber", 10, 0.85,
                     kind="mono", anchor="ma")

    # scan ring sweeping along the scanned pod (one sweep per pod visit)
    i = s.scan
    k = frac(u * 8) if not s.lock else frac(4 * u)
    x = -L_POD / 2 + L_POD * k
    c = "red" if s.alarm else "blue"
    lvl = 1.0 if not s.alarm or blink(u) else 0.4
    wire(pen, place(circle3((x, 0, 0), R_POD * 1.12, "x", 40), i), cam, c, lvl, 2.6, fade=0.03, chunk=40)


# ---------------------------------------------------------------- vitals monitor
MX0, MX1 = 960, 1390


def trace_box(pen, y0, y1, label, fn, i, u, c, span=0.4, scale=1.0):
    pen.rect(MX0, y0, MX1, y1, c, 0.5, 1.4)
    pen.text(MX0 + 8, y0 + 6, label, c, 12, 0.85)
    xs = np.linspace(MX0 + 8, MX1 - 8, 360)
    tt = u - span + (xs - MX0 - 8) / (MX1 - MX0 - 16) * span
    mid = (y0 + y1) / 2 + 8
    ys = mid - fn(i, tt) * (y1 - y0) * 0.32 * scale
    pen.line(list(zip(xs, ys)), c, 1.0, 2.0)
    pen.ellipse(xs[-1], ys[-1], 4, 4, c, 1.0, fill=True)


def draw_vitals(pen, s):
    u = s.u
    i = s.scan
    c_title = "red" if (i == SICK and s.alarm) else "blue"
    pen.text(MX0, 148, f"VITALS  POD {i + 1}", c_title, 16, 1.0 if not (i == SICK and s.alarm) or blink(u) else 0.4)
    pen.text(MX1, 148, "LOCKED" if s.lock else "SCANNING", "amber", 14, 0.9, kind="mono", anchor="ra")
    pen.text(MX0, 172, f"{CREW[i][0]}  /  {CREW[i][1]}", "blue", 13, 0.8)
    bad = i == SICK and s.irregular
    trace_box(pen, 196, 330, "ECG  II", ecg, i, u, "red" if bad else "green")
    trace_box(pen, 342, 420, "RESPIRATION", resp, i, u, "blue", span=0.6, scale=0.8)

    hr, core, spo2 = s.hr[i], s.core[i], s.spo2[i]
    rr = RESP_N[i] * 6
    vals = [("HEART RATE", f"{hr:3.0f}", "BPM", "red" if bad else "green"),
            ("CORE TEMP", f"{core:4.1f}", "C", "amber" if (i == SICK and s.warm > 0.05) else "green"),
            ("RESPIRATION", f"{rr:3d}", "/MIN", "blue"),
            ("OXYGEN SAT", f"{spo2:3d}", "PCT", "green")]
    for k, (lab, v, unit, c) in enumerate(vals):
        x = MX0 + (k % 2) * 220
        y = 438 + (k // 2) * 92
        pen.rect(x, y, x + 208, y + 82, c, 0.5, 1.4)
        pen.text(x + 10, y + 8, lab, c, 12, 0.85)
        lvl = 1.0 if not (bad and k == 0) or blink(u) else 0.4
        pen.text(x + 150, y + 54, v, c, 36, lvl, kind="mono", anchor="rm")
        pen.text(x + 158, y + 60, unit, c, 13, 0.8, anchor="lm")
    if bad:
        pen.text(MX1, 172, "IRREGULAR RHYTHM", "red", 13, 1.0 if blink(u) else 0.4, anchor="ra")


# ---------------------------------------------------------------- sidebar
def sidebar(pen, s):
    u = s.u
    q = St(np.floor(u * 20) / 20)
    clock_box(pen, "HYPERSLEEP", "MISSION DAY", f"D{DAY} {ship_time(u)}")
    field(pen, u, 156, "CREW  ASLEEP / AWAKE", [str(len(ASLEEP)), str(len(AWAKE))])
    field(pen, u, 236, "CRYO BAY TEMPERATURE", [f"{q.bay:+4.1f} C"])
    field(pen, u, 316, "POD 5 HEART RATE", [f"{s.hr[SICK]:3.0f} BPM", "IRREG" if s.irregular else "REG"],
          s.alarm)
    field(pen, u, 396, "MEAN CORE TEMPERATURE", [f"{np.mean([q.core[i] for i in ASLEEP]):4.2f} C"])
    field(pen, u, 476, "COOLANT FLOW", [f"{q.flow:4.2f} L/MIN"])
    field(pen, u, 556, "SEDATIVE  /  STABILISER", ["98 %", "96 %"])
    field(pen, u, 636, "NEXT REVIVAL", [f"POD {REVIVAL + 1}", f"DAY {DAY + REVIVAL_IN}"])
    pen.text(1430, 728, "POD CORE TEMPERATURES", "blue", 18)
    pen.line([(1430, 754), (1860, 754)], "blue", 0.5, 1.4)
    for i in range(7):
        if i in AWAKE:
            pen.text(1430, 774 + 36 * i, f"POD {i + 1}", "blue", 16, 0.6)
            pen.text(1500, 774 + 36 * i, "VACANT : ON WATCH", "blue", 14, 0.6, kind="mono")
            continue
        bad = i == SICK and (s.alarm or s.treat)
        block_gauge(pen, 766 + 36 * i, f"POD {i + 1}", (s.core[i] - 7.0) / 3.0, c="amber" if bad else "blue",
                    bad=(i == SICK and s.alarm and blink(u)))


# ---------------------------------------------------------------- lower panels
def lower(pen, s):
    u = s.u
    rows = []
    for i, (name, role) in enumerate(CREW):
        if i in AWAKE:
            rows.append([f"{i + 1}", name, role, "--", "--", "--", ("ON WATCH", "blue", 0.85)])
            continue
        if i == SICK and s.alarm:
            st = ("ARRHYTHMIA" if blink(u) else "", "red", 1.0)
        elif i == SICK and (s.ectopic or s.treat):
            st = ("ECTOPIC" if s.ectopic else "TREATING", "amber", 1.0)
        elif i == SICK and s.stable:
            st = ("STABLE", "amber", 1.0)
        elif i == REVIVAL:
            st = (f"REVIVAL D{DAY + REVIVAL_IN}", "amber", 0.85)
        else:
            st = ("HYPERSLEEP", "amber", 0.85)
        hr_c = "red" if (i == SICK and s.irregular) else "amber"
        rows.append([f"{i + 1}", name, role, (f"{s.hr[i]:3.0f}", hr_c, 1.0), f"{s.core[i]:4.1f}",
                     f"{RESP_N[i] * 6:3d}", st])
    table(pen, (56, 110, 260, 420, 490, 590, 680), ("POD", "NAME", "ROLE", "HR", "CORE C", "RESP", "STATUS"),
          rows, dy=23)
    log(pen, u, LOG)
    bits(pen, u)

    strip(pen, (960, 660, 1390, 740), lambda p: (heart_rate(SICK, p) - 10) / 30, u, "POD 5 HEART RATE")
    dial(pen, 1035, 840, 50, (s.bay + 2) / 12, "BAY TEMP", f"{s.bay:+4.1f} C")
    dial(pen, 1165, 840, 50, s.flow / 4, "COOLANT FLOW", f"{s.flow:4.2f} L/M")
    vbar(pen, 1262, 780, 950, s.stab * (1 - step(0.62, 0.70, u)), "STAB", f"{2 * s.stab * (1 - step(0.62, 0.70, u)):3.1f}",
         "amber" if s.treat else "green")
    vbar(pen, 1332, 780, 950, s.warm / 0.6, "WARM", f"{s.warm:+3.1f}", "amber" if s.warm > 0.05 else "green")
    hbar(pen, 994, frac(1.4 * u * 10 / 7) if not s.lock else 1.0, "SCAN")
    hbar(pen, 1016, np.mean(s.spo2) / 100, "OXYGEN")


# ---------------------------------------------------------------- frame
def draw(u):
    pen = Pen()
    s = St(u)
    draw_bay(pen, s)
    draw_vitals(pen, s)
    clip_view(pen)
    if s.alarm:
        status, mode = "POD 5 ARRHYTHMIA", "alert"
    elif s.ectopic:
        status, mode = "POD 5 ECTOPIC BEATS", "active"
    elif s.treat:
        status, mode = "POD 5 STABILISING", "active"
    elif s.stable:
        status, mode = "POD 5 RHYTHM STABLE", "normal"
    else:
        status, mode = f"{len(ASLEEP)} PODS STABLE : {len(AWAKE)} ON WATCH", "normal"
    layout(pen, u, "CREW STATUS", status, mode, f"CRYO :1:   ASLEEP :{len(ASLEEP)}/7:   DAY :{DAY}:",
           crosses=False)
    sidebar(pen, s)
    lower(pen, s)
    return pen


if __name__ == "__main__":
    run(draw, "crew_status", SECONDS)
