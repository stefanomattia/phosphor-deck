# crtlib.py - shared building blocks for the 1979-style CRT ship displays
#
# Every panel script (propulsion.py, power.py, ...) imports this module and only
# defines its own draw(u) function, where u runs 0 -> 1 over one loop.
# This module provides: the shared story world (WORLD and its clocks), the layered
# vector pen, layout furniture (frame, title, status box, sidebar fields, tables,
# log, gauges, strip charts), flow dashes, simple 3D projection, the CRT pipeline
# and the command-line renderer.

import argparse
import os
import subprocess
from pathlib import Path

import cv2
import numpy as np
from numpy import cos, exp, pi, sin
from PIL import Image, ImageDraw, ImageFont

W, H = 1920, 1080
SS = 2                                   # supersampling for drawing
TAU = 2 * pi
VIEW = (34, 124, 1407, 644)              # main display box

LAYERS = ["blue", "green", "amber", "red"]
COLORS = {"blue": (70, 130, 255), "green": (90, 255, 120),
          "amber": (255, 185, 60), "red": (255, 70, 55)}

FONT_FILES = {
    "sans": ["/System/Library/Fonts/Helvetica.ttc",
             "/usr/share/fonts/liberation/LiberationSans-Bold.ttf",
             "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"],
    "mono": ["/System/Library/Fonts/Menlo.ttc",
             "/usr/share/fonts/dejavu-sans-mono-fonts/DejaVuSansMono-Bold.ttf",
             "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf"],
}
FONT_PATH, _fonts = {}, {}

# ---------------------------------------------------------------- shared story world
# One place for the facts that several panels show. Change them here, or per render
# with --day and --time (e.g. to render a later segment of a long video).
WORLD = {
    "ship": "MV KESTREL",
    "day": 211,                                  # mission day (days since departure)
    "time": "14:27",                             # ship time, HH:MM
    "revived": (210, "19:09"),                   # day and time the watch crew left hypersleep
    "crew": [                                    # pod number = position in this list + 1
        ("HALVORSEN", "CAPTAIN"), ("OKAFOR", "EXEC OFFICER"), ("MARCHETTI", "NAVIGATOR"),
        ("LINDQVIST", "ENGINEER"), ("DUVAL", "MEDICAL"), ("NAKAMURA", "SCIENCE"), ("REYES", "ENGINEER"),
    ],
    "awake": (0, 1, 3),                          # crew on watch (indices into "crew")
    "revival": (2, 3),                           # next revival: crew index, days from now
}

_wp = argparse.ArgumentParser(add_help=False, allow_abbrev=False)
_wp.add_argument("--day", type=int)
_wp.add_argument("--time")
_wo, _ = _wp.parse_known_args()
if _wo.day is not None:
    if _wo.day < WORLD["revived"][0] + 1:
        raise SystemExit(f"--day must be at least {WORLD['revived'][0] + 1} (the watch crew was revived on day "
                         f"{WORLD['revived'][0]})")
    WORLD["day"] = _wo.day
if _wo.time is not None:
    _hm = _wo.time.split(":")
    if len(_hm) != 2 or not all(v.isdigit() for v in _hm) or int(_hm[0]) > 23 or int(_hm[1]) > 59:
        raise SystemExit("--time must look like 14:27 (HH:MM)")
    WORLD["time"] = f"{int(_hm[0]):02d}:{int(_hm[1]):02d}"


def _minutes(day, hhmm):
    h, m = (int(v) for v in hhmm.split(":"))
    return day * 1440 + h * 60 + m


def colon(u, seconds=10):
    """Clock separator that blinks once per second (a whole number of times per loop)."""
    return ":" if (u * round(seconds)) % 1.0 < 0.5 else " "


def ship_time(u, seconds=10):
    """Ship time HH:MM with a blinking colon. Minutes don't advance within a loop, so the
    clock never jumps at the loop point; render later segments with --time."""
    return WORLD["time"].replace(":", colon(u, seconds))


def mission_elapsed(u, seconds=10, day_digits=3):
    """Time since departure as DDD:HH:MM with blinking colons."""
    t = _minutes(WORLD["day"], WORLD["time"])
    c = colon(u, seconds)
    return f"{t // 1440:0{day_digits}d}{c}{t % 1440 // 60:02d}{c}{t % 60:02d}"


def since_revival(u, seconds=10):
    """Time the watch crew has been awake, HH:MM with a blinking colon."""
    t = _minutes(WORLD["day"], WORLD["time"]) - _minutes(*WORLD["revived"])
    return f"{t // 60:02d}{colon(u, seconds)}{t % 60:02d}"



def find_fonts():
    for kind, cands in FONT_FILES.items():
        p = next((c for c in cands if Path(c).exists()), None)
        if p is None:
            raise SystemExit(f"No font found for '{kind}'; edit FONT_FILES in crtlib.py")
        FONT_PATH[kind] = p


def font(kind, px):
    if (kind, px) not in _fonts:
        _fonts[kind, px] = ImageFont.truetype(FONT_PATH[kind], px)
    return _fonts[kind, px]


# ---------------------------------------------------------------- maths helpers
def smooth(v):
    v = np.clip(v, 0, 1)
    return v * v * (3 - 2 * v)


def step(a, b, v):
    """Smooth 0->1 ramp between a and b (fades out if a > b)."""
    return smooth((v - a) / (b - a))


def frac(v):
    return v - np.floor(v)


def blink(u, rate=10, duty=-0.2):
    return sin(rate * TAU * u) > duty


# ---------------------------------------------------------------- pen
class Pen:
    """Four greyscale layers (one per phosphor colour), drawn at 2x resolution."""

    def __init__(self):
        self.img = {k: Image.new("L", (W * SS, H * SS)) for k in LAYERS}
        self.d = {k: ImageDraw.Draw(v) for k, v in self.img.items()}

    @staticmethod
    def v(lvl):
        return int(255 * float(np.clip(lvl, 0, 1)))

    def line(self, pts, c="green", lvl=1.0, w=2.0):
        if lvl <= 0.004 or len(pts) < 2:
            return
        self.d[c].line([(float(x) * SS, float(y) * SS) for x, y in pts], fill=self.v(lvl),
                       width=max(1, round(w * SS)), joint="curve")

    def rect(self, x0, y0, x1, y1, c="blue", lvl=1.0, w=2.0, fill=False):
        b = [x0 * SS, y0 * SS, x1 * SS, y1 * SS]
        if fill:
            self.d[c].rectangle(b, fill=self.v(lvl))
        else:
            self.d[c].rectangle(b, outline=self.v(lvl), width=max(1, round(w * SS)))

    def ellipse(self, cx, cy, rx, ry, c="green", lvl=1.0, w=2.0, fill=False):
        b = [(cx - rx) * SS, (cy - ry) * SS, (cx + rx) * SS, (cy + ry) * SS]
        if fill:
            self.d[c].ellipse(b, fill=self.v(lvl))
        else:
            self.d[c].ellipse(b, outline=self.v(lvl), width=max(1, round(w * SS)))

    def arc(self, cx, cy, r, a0, a1, c="green", lvl=1.0, w=2.0):
        self.d[c].arc([(cx - r) * SS, (cy - r) * SS, (cx + r) * SS, (cy + r) * SS], a0, a1,
                      fill=self.v(lvl), width=max(1, round(w * SS)))

    def text(self, x, y, s, c="blue", size=18, lvl=1.0, kind="sans", anchor="la"):
        self.d[c].text((x * SS, y * SS), s, font=font(kind, round(size * SS)),
                       fill=self.v(lvl), anchor=anchor)

    def cross(self, x, y, s=26, c="blue", lvl=0.45):
        for o in (-3, 3):
            self.line([(x - s, y + o), (x + s, y + o)], c, lvl, 2.0)
            self.line([(x + o, y - s), (x + o, y + s)], c, lvl, 2.0)


def clip_view(pen):
    """Erase everything outside the main display box (call before the frame)."""
    x0, y0, x1, y1 = VIEW
    for c in LAYERS:
        for b in ((0, 0, W, y0), (0, y1, W, H), (0, 0, x0, H), (x1, 0, W, H)):
            pen.rect(*b, c, 0.0, fill=True)


# ---------------------------------------------------------------- layout furniture
def layout(pen, u, title, status, mode="normal", sysline="", crosses=True):
    """Outer frame, title box, status box, system line and panel dividers.
    mode: 'normal' | 'active' (blinking highlight) | 'alert' (red blink)."""
    w = TAU * u
    pen.rect(30, 30, 1890, 1050, "blue", 0.9, 3)
    pen.rect(40, 40, 900, 112, "blue", 1.0, 3)
    pen.text(470, 76, title, "blue", 40, 1.0, anchor="mm")
    pen.rect(918, 40, 1400, 74, "blue", 1.0, 2)
    if mode == "active":
        if sin(6 * w) > -0.5:
            pen.rect(924, 45, 1394, 69, "blue", 0.9, fill=True)
            pen.text(1159, 57, status, "blue", 18, 0.0, anchor="mm")
        else:
            pen.text(1159, 57, status, "blue", 18, 0.8, anchor="mm")
    elif mode == "alert":
        pen.text(1159, 57, status, "red", 18, 1.0 if blink(u) else 0.3, anchor="mm")
    else:
        pen.text(1159, 57, status, "blue", 18, 0.85, anchor="mm")
    pen.rect(918, 80, 1400, 112, "blue", 1.0, 2)
    pen.text(1159, 96, sysline, "blue", 16, 0.95, kind="mono", anchor="mm")
    pen.line([(40, 120), (1400, 120)], "blue", 0.8, 2)
    pen.line([(40, 648), (1400, 648)], "blue", 0.8, 2)
    pen.line([(1410, 40), (1410, 1040)], "blue", 0.9, 3)
    if crosses:
        for x, y in ((100, 230), (1340, 230), (100, 550), (1340, 550)):
            pen.cross(x, y)


def clock_box(pen, label1, label2, text):
    pen.text(1430, 48, label1, "blue", 18)
    pen.text(1430, 70, label2, "blue", 18)
    pen.rect(1430, 96, 1660, 128, "blue", 1.0, 2)
    pen.text(1440, 112, text, "blue", 20, 1.0, kind="mono", anchor="lm")


def field(pen, u, y, label, values, bad=False):
    """Sidebar label with one or more boxed values."""
    pen.text(1430, y, label, "blue", 18)
    x = 1430
    c = "red" if bad else "blue"
    lvl = 1.0 if not bad or blink(u) else 0.35
    for v in values:
        wbox = 22 + 13 * len(v)
        pen.rect(x, y + 26, x + wbox, y + 58, c, lvl, 2)
        pen.text(x + 10, y + 42, v, c, 19, lvl, kind="mono", anchor="lm")
        x += wbox + 12


def block_gauge(pen, y, label, val, c="blue", bad=False, x0=1430, x1=1860):
    """Segmented horizontal gauge (sidebar style)."""
    cc = "red" if bad else c
    pen.text(x0, y + 8, label, cc, 16, 0.9)
    pen.rect(x0 + 70, y, x1, y + 18, cc, 0.8, 1.6)
    n = int(np.clip(val, 0, 1) * (x1 - x0 - 82) / 12)
    for k in range(n):
        pen.rect(x0 + 75 + 12 * k, y + 4, x0 + 83 + 12 * k, y + 14, cc, 0.95, fill=True)


def table(pen, cols, headers, rows, y_head=662, y0=690, dy=25):
    """Amber table. rows: list of lists of cells; a cell is str or (text, colour, level)."""
    for x, h in zip(cols, headers):
        pen.text(x, y_head, h, "amber", 15, 0.85)
    for i, row in enumerate(rows):
        y = y0 + dy * i
        for x, cell in zip(cols, row):
            if isinstance(cell, str):
                cell = (cell, "amber", 1.0)
            t, c, lvl = cell
            if t:
                pen.text(x, y, t, c, 16, lvl, kind="mono")


def log(pen, u, lines, x0=56, y0=860):
    """Rolling event log: one new line per 1/len(lines) of the loop, newest typed out.
    lines: list of (text, colour)."""
    w = TAU * u
    n = len(lines)
    k = int(u * n)
    part = frac(u * n)
    s = ""
    for j in range(4):
        idx = (k - 3 + j) % n
        s, c = lines[idx]
        if j == 3:
            s = s[:int(len(s) * min(1, part * 2.2))]
        pen.text(x0, y0 + 26 * j, ("> " if j == 3 else "  ") + s, c, 16, 1.0 if j == 3 else 0.75, kind="mono")
    if sin(12 * w) > 0:
        cx = x0 + 9.8 * (3 + len(s))
        pen.rect(cx, y0 + 78, cx + 10, y0 + 98, "amber", 1.0, fill=True)


BITS = "".join(np.random.default_rng(5).choice(["0", "1"], 200)) * 2   # period 200: the scroll wraps seamlessly


def bits(pen, u):
    off = int(u * 200)
    pen.text(56, 1004, BITS[off:off + 26], "amber", 15, 0.7, kind="mono")
    pen.text(420, 1004, BITS[(off * 2) % 200:(off * 2) % 200 + 40], "amber", 15, 0.7, kind="mono")


def strip(pen, box, fn, u, label, c="green"):
    """Strip chart showing the last half loop of fn(u) (0..1), scrolling right to left."""
    x0, y0, x1, y1 = box
    pen.rect(x0, y0, x1, y1, c, 0.9, 2)
    pen.text(x0 + 8, y0 + 4, label, c, 12, 0.8)
    xs = np.arange(x0 + 8, x1 - 7, 2.0)
    up = (u - (x1 - 8 - xs) / (x1 - x0 - 16) * 0.5) % 1
    v = np.clip(np.array([fn(p) for p in up]), 0, 1)
    ys = y1 - 8 - (y1 - y0 - 34) * v - 2.5 * (0.5 + 0.5 * sin(0.9 * xs + 37 * TAU * u))
    pen.line(list(zip(xs, ys)), c, 1.0, 2.0)
    for gx in range(int(x0) + 40, int(x1), 40):
        pen.line([(gx, y1 - 6), (gx, y1 - 1)], c, 0.5, 1.2)


def dial(pen, cx, cy, r, val, label, valtext, c="green"):
    pen.arc(cx, cy, r, 135, 405, c, 0.95, 2.4)
    for k in range(11):
        a = np.radians(135 + 27 * k)
        r0 = r - (10 if k % 5 == 0 else 6)
        pen.line([(cx + r0 * cos(a), cy + r0 * sin(a)), (cx + r * cos(a), cy + r * sin(a))], c, 0.9, 1.8)
    a = np.radians(135 + 270 * float(np.clip(val, 0, 1)))
    pen.line([(cx, cy), (cx + (r - 12) * cos(a), cy + (r - 12) * sin(a))], c, 1.0, 2.4)
    pen.ellipse(cx, cy, 4, 4, c, 1.0, fill=True)
    pen.text(cx, cy + r + 10, label, c, 12, 0.85, anchor="ma")
    pen.text(cx, cy + r + 28, valtext, c, 13, 1.0, kind="mono", anchor="ma")


def vbar(pen, x, y0, y1, val, label, toptext, c="green"):
    pen.rect(x, y0, x + 24, y1, c, 0.8, 1.6)
    hgt = (y1 - y0 - 4) * float(np.clip(val, 0, 1))
    pen.rect(x + 4, y1 - 2 - hgt, x + 20, y1 - 2, c, 0.95, fill=True)
    pen.text(x + 12, y0 - 18, toptext, c, 13, 1.0, kind="mono", anchor="ma")
    pen.text(x + 12, y1 + 6, label, c, 13, 0.85, anchor="ma")


def hbar(pen, y, val, label, c="green", x_label=1095, x0=1170, x1=1390):
    pen.text(x_label, y - 2, label, c, 13, 0.85)
    pen.rect(x0, y, x1, y + 12, c, 0.8, 1.6)
    pen.rect(x0 + 4, y + 3, x0 + 4 + (x1 - x0 - 8) * float(np.clip(val, 0, 1)), y + 9, c, 0.95, fill=True)


# ---------------------------------------------------------------- flows
def densify(pts, step_px=3.0):
    pts = np.asarray(pts, "f")
    out = [pts[0]]
    for a, b in zip(pts[:-1], pts[1:]):
        n = max(1, int(np.hypot(*(b - a)) / step_px))
        t = np.linspace(0, 1, n + 1)[1:, None]
        out.extend(a + (b - a) * t)
    return np.array(out)


def dashes(pen, pts, phase, c="amber", lvl=1.0, w=2.4, period=26.0, duty=0.45):
    """Dashes moving along a 2D polyline; phase is measured in dash periods."""
    p = densify(pts)
    s = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(p, axis=0).T))])
    on = frac(s / period - phase) < duty
    run = []
    for pt, o in zip(p, on):
        if o:
            run.append(tuple(pt))
        else:
            if len(run) > 1:
                pen.line(run, c, lvl, w)
            run = []
    if len(run) > 1:
        pen.line(run, c, lvl, w)


_flow = {}


def flow_phase(key, rate_fn, u, cycles=30):
    """Integral of a (signed) flow rate over the loop, nudged so the total is a whole
    number of dash periods - keeps moving dashes seamless at the loop point."""
    key = (getattr(rate_fn, "__module__", ""), key)
    if key not in _flow:
        g = np.linspace(0, 1, 2001)
        r = np.array([rate_fn(x) for x in g], "f")
        c = np.concatenate([[0], np.cumsum((r[1:] + r[:-1]) / 2 * np.diff(g))]) * cycles
        c -= g * (c[-1] - round(c[-1]))
        _flow[key] = (g, c)
    g, c = _flow[key]
    return float(np.interp(u % 1, g, c))


# ---------------------------------------------------------------- 3D
def proj(P, yaw, pitch, cx, cy, D=22.0, f=1900.0):
    P = np.asarray(P, "f")
    x, y, z = P[..., 0], P[..., 1], P[..., 2]
    x1, z1 = x * cos(yaw) + z * sin(yaw), -x * sin(yaw) + z * cos(yaw)
    y2, z2 = y * cos(pitch) - z1 * sin(pitch), y * sin(pitch) + z1 * cos(pitch)
    return cx + f * x1 / (z2 + D), cy - f * y2 / (z2 + D), z2


def wire(pen, P, cam, c="green", base=0.75, w=2.0, fade=0.09, chunk=8):
    """Depth-cued 3D polyline. cam = (yaw, pitch, cx, cy, D, f)."""
    sx, sy, sz = proj(P, *cam)
    for k in range(0, len(sx) - 1, chunk):
        sl = slice(k, min(k + chunk + 1, len(sx)))
        lvl = float(np.clip(base - fade * sz[sl].mean(), 0.15, 1.0)) if base > 0 else 0
        pen.line(list(zip(sx[sl], sy[sl])), c, lvl, w)


def circle3(center, r, axis="x", n=48):
    a = np.linspace(0, TAU, n + 1)
    cx, cy, cz = center
    if axis == "x":
        return np.stack([np.full_like(a, cx), cy + r * cos(a), cz + r * sin(a)], 1)
    if axis == "y":
        return np.stack([cx + r * cos(a), np.full_like(a, cy), cz + r * sin(a)], 1)
    return np.stack([cx + r * cos(a), cy + r * sin(a), np.full_like(a, cz)], 1)


def callout(pen, ax, ay, side, ly, name, value, c="green", vc="amber", lvl=1.0):
    lx = 70 if side == "L" else 1370
    edge = lx + 210 if side == "L" else lx - 210
    elbow = edge + (30 if side == "L" else -30)
    pen.rect(ax - 7, ay - 7, ax + 7, ay + 7, c, lvl, 2.0)
    pen.line([(ax, ay), (elbow, ly + 10), (edge, ly + 10)], c, 0.6 * lvl, 1.4)
    anchor = "la" if side == "L" else "ra"
    pen.text(lx, ly - 12, name, c, 17, lvl, anchor=anchor)
    pen.text(lx, ly + 16, value, vc, 14, lvl, kind="mono", anchor=anchor)


# ---------------------------------------------------------------- shared ship model
def box(c, s):
    cx, cy, cz = c
    sx, sy, sz = (v / 2 for v in s)
    V = [(cx + a * sx, cy + b * sy, cz + d * sz) for a in (-1, 1) for b in (-1, 1) for d in (-1, 1)]
    E = [(0, 1), (2, 3), (4, 5), (6, 7), (0, 2), (1, 3), (4, 6), (5, 7), (0, 4), (1, 5), (2, 6), (3, 7)]
    return V, E


def cyl(c, r, length, n=10, axis="x"):
    cx, cy, cz = c
    V, E = [], []
    for side in (-1, 1):
        for k in range(n):
            a = TAU * k / n
            if axis == "x":
                V.append((cx + side * length / 2, cy + r * cos(a), cz + r * sin(a)))
            else:
                V.append((cx + r * cos(a), cy + side * length / 2, cz + r * sin(a)))
    for k in range(n):
        E += [(k, (k + 1) % n), (n + k, n + (k + 1) % n), (k, n + k)]
    return V, E


# The freighter used across panels. Object axes: +x = bow, +y = up, +z = starboard.
SHIP_PARTS = [
    ("spine", box((0.0, 0.0, 0.0), (6.4, 0.7, 0.7))),
    ("command", box((3.7, 0.5, 0.0), (1.6, 1.4, 1.8))),
    ("bridge", box((4.75, 0.75, 0.0), (0.5, 0.5, 1.2))),
    ("tower", box((2.2, 1.3, 0.0), (0.5, 1.6, 0.5))),
    ("engine_block", box((-3.6, 0.0, 0.0), (1.6, 2.4, 2.8))),
    ("nozzle_s", cyl((-4.85, 0.0, -0.85), 0.45, 0.9, 10)),
    ("nozzle_p", cyl((-4.85, 0.0, 0.85), 0.45, 0.9, 10)),
    ("nozzle_top", cyl((-4.85, 0.75, 0.0), 0.38, 0.8, 10)),
    ("tank_s", cyl((0.4, -0.85, 0.85), 0.48, 3.2, 12)),
    ("tank_p", cyl((0.4, -0.85, -0.85), 0.48, 3.2, 12)),
    ("radiator_a", box((-1.6, 0.0, 1.75), (2.0, 0.06, 1.6))),
    ("radiator_b", box((-1.6, 0.0, -1.75), (2.0, 0.06, 1.6))),
    ("antenna", ([(2.2, 2.1, 0), (2.2, 2.9, 0), (2.0, 2.6, 0), (2.4, 2.6, 0)], [(0, 1), (2, 3)])),
]


def ship_model(exclude=()):
    """Return (vertices N x 3, edge list) for the ship, optionally leaving parts out."""
    V, E = [], []
    for name, (pv, pe) in SHIP_PARTS:
        if name in exclude:
            continue
        o = len(V)
        V += list(pv)
        E += [(a + o, b + o) for a, b in pe]
    return np.array(V, "f"), E


def rotate(P, yaw=0.0, pitch=0.0, roll=0.0):
    """Rotate object-space points: roll about x, then pitch about z, then yaw about y."""
    P = np.asarray(P, "f")
    x, y, z = P[..., 0], P[..., 1], P[..., 2]
    y, z = y * cos(roll) - z * sin(roll), y * sin(roll) + z * cos(roll)
    x, y = x * cos(pitch) - y * sin(pitch), x * sin(pitch) + y * cos(pitch)
    x, z = x * cos(yaw) + z * sin(yaw), -x * sin(yaw) + z * cos(yaw)
    return np.stack([x, y, z], -1)


def draw_edges(pen, V, E, cam, c="green", base=0.75, fade=0.09, w=2.0, color_fn=None):
    """Project and draw a wireframe. color_fn(midpoint_object_space) -> layer name (optional)."""
    sx, sy, sz = proj(V, *cam)
    for a, b in E:
        lvl = float(np.clip(base - fade * (sz[a] + sz[b]) / 2, 0.3, 1.0))
        cc = color_fn((V[a] + V[b]) / 2) if color_fn else c
        pen.line([(sx[a], sy[a]), (sx[b], sy[b])], cc, lvl, w)
    return sx, sy, sz


# ---------------------------------------------------------------- output size and threads
# Drawing always uses the 1920 x 1080 coordinate space (W, H). The rendered output is
# OW x OH: full size normally, half size with --draft (layers drawn at 1x instead of 2x).
OW, OH = W, H
WARMUP = 12                              # frames rendered before the first output frame (afterglow history)
THREADS = os.environ.get("PHOSPHOR_THREADS")
if THREADS:                              # set by render_parallel.py: one thread per worker process
    cv2.setNumThreads(int(THREADS))


def set_draft(on=True):
    """Draft mode: 960 x 540 output for quick previews, roughly 3-4x faster to render."""
    global SS, OW, OH
    SS, OW, OH = (1, W // 2, H // 2) if on else (2, W, H)
    _static.clear()


# ---------------------------------------------------------------- tube effects (transitions)
_static = []


def static_noise(n, amp=1.0):
    """Analogue 'snow': horizontally smeared noise with line-to-line brightness variation."""
    if not _static:
        g = np.random.default_rng(31)
        for _ in range(12):
            a = g.random((OH // 2, OW // 4), dtype="f") ** 2.2
            a *= (0.6 + 0.8 * g.random((OH // 2, 1), dtype="f"))
            _static.append(a)
    a = cv2.resize(_static[n % len(_static)], (OW, OH), interpolation=cv2.INTER_NEAREST)
    a = np.roll(a, (n * 197) % OW, axis=1)
    return a[..., None] * (np.array((0.85, 0.92, 1.0), "f") * 1.4 * amp)


def tear(n, amp):
    """Per-line horizontal offsets (output px) for sync tearing; amp ~ 0..60 (full-size px)."""
    if amp <= 0:
        return None
    g = np.random.default_rng(1000 + n)
    sc = OH / H                                      # 1.0 at full size: every "* sc" is then exact
    rows = np.arange(OH, dtype="f")
    walk = cv2.GaussianBlur(g.normal(size=(OH, 1)).astype("f"), (1, 0), 12 * sc)[:, 0] * 6
    band = np.zeros(OH, "f")
    for _ in range(2):
        c, h = g.uniform(0, OH), g.uniform(10, 60) * sc
        band += g.uniform(-3, 3) * np.exp(-((rows - c) / h) ** 2)
    wave = np.sin(rows * 0.03 + n) if sc == 1 else np.sin(rows * (0.03 / sc) + n)
    return amp * sc * (walk + band + 0.4 * wave)


def pen_light(pen, gain=1.6):
    """Convert a Pen to light (OH x OW x 3, 0..1+) - e.g. for on-screen displays passed as fx['osd']."""
    lum = np.dstack([cv2.resize(np.asarray(pen.img[k]), (OW, OH), interpolation=cv2.INTER_AREA)
                     for k in LAYERS]).reshape(-1, 4).astype("f")
    mix = np.array([COLORS[k] for k in LAYERS], "f") / (255 * 255)
    out = (lum @ mix).reshape(OH, OW, 3)
    return out * gain


# ---------------------------------------------------------------- CRT pipeline
class CRT:
    """Turns the four drawn layers into the final CRT image.

    Every step is the same as in 1.1.0; the implementations are chosen for speed (OpenCV
    lookups, work limited to the non-empty part of each layer and to the bright pixels),
    and the output is pixel-identical."""

    def __init__(self, draw, seconds):
        self.draw, self.seconds = draw, seconds
        ow, oh = self.ow, self.oh = OW, OH
        k = self.k = ow / W                                   # output px per coordinate unit
        y, x = np.indices((oh, ow)).astype("f")
        nx, ny = (x - ow / 2) / (ow / 2), (y - oh / 2) / (oh / 2)
        bend = 0.045
        r2 = nx * nx * 0.6 + ny * ny * 0.4
        mx, my = nx * (1 + bend * r2), ny * (1 + bend * r2)
        self.mapx = (ow / 2 + mx * ow / 2).astype("f")
        self.mapy = (oh / 2 + my * oh / 2).astype("f")
        dx, dy = np.abs(mx), np.abs(my)
        corner = np.hypot(np.maximum(dx - 0.95, 0) / 0.05, np.maximum(dy - 0.92, 0) / 0.08)
        mask = smooth((1.0 - corner) / 0.08) * smooth((1.0 - np.maximum(dx, dy)) / 0.012)
        vig = 1 - 0.42 * smooth(np.hypot(nx * 0.9, ny) - 0.4)
        glass = 0.03 * smooth(1 - np.hypot((x - ow * 0.27) / ow, (y - oh * 0.15) / oh) * 3)
        self.scan = (0.74 + 0.26 * cos(TAU * y[:, :1] / 3)).astype("f")
        self.rows = np.arange(oh, dtype="f")[:, None]
        grain = np.random.default_rng(9).random((6, oh // 2, ow // 2), dtype="f") - 0.5
        tintn = np.array((0.5, 0.7, 1.0), "f")
        self.noise = [(cv2.resize(g, (ow, oh), interpolation=cv2.INTER_NEAREST) * 0.03 + 0.012)[..., None] * tintn
                      for g in grain]
        self.mix = np.array([COLORS[c] for c in LAYERS], "f") / (255 * 255)   # lum 0-255 x colour 0-1
        xx = np.arange(4096, dtype="f")
        self.tone = (255 * (1 - np.exp(-1.6 * xx / 1024))).astype("f")
        self.white = (0.6 * step(1.4, 3.2, xx / 512)).astype("f")
        self.tone_img, self.white_img = self.tone[None, :].copy(), self.white[None, :].copy()
        self.zmap = np.zeros((oh, ow * 3), np.float32)       # y coordinates for the tone lookup
        self.ones13 = np.ones((1, 3), np.float32)
        vm = (vig * mask).astype("f")[..., None]
        self.vm3 = np.ascontiguousarray(np.repeat(vm, 3, axis=2))
        self.add3 = np.ascontiguousarray(np.broadcast_to(255 * glass[..., None] + np.array((2, 3, 6), "f"),
                                                         (oh, ow, 3))).astype("f")
        self.prev = None

    def _layer(self, img):
        """Box-downsample one drawn layer to output size; only the non-empty area is converted."""
        bb = img.getbbox()
        if bb is None:
            return None
        f = img.size[0] // self.ow                            # 2 in both normal and draft mode
        x0, y0, x1, y1 = bb
        x0, y0 = x0 // f * f, y0 // f * f                     # keep the f x f blocks aligned
        x1, y1 = min(-(-x1 // f) * f, img.size[0]), min(-(-y1 // f) * f, img.size[1])
        if (x1 - x0) * (y1 - y0) > 0.5 * img.size[0] * img.size[1]:
            return cv2.resize(np.asarray(img), (self.ow, self.oh), interpolation=cv2.INTER_AREA)
        out = np.zeros((self.oh, self.ow), np.uint8)
        out[y0 // f:y1 // f, x0 // f:x1 // f] = cv2.resize(np.asarray(img.crop((x0, y0, x1, y1))),
                                                           ((x1 - x0) // f, (y1 - y0) // f),
                                                           interpolation=cv2.INTER_AREA)
        return out

    def _lut(self, lut_img, x, scale, zmap=None):
        """lut[trunc(clip(x * scale, 0, 4095))], done with cv2.remap (exact, and much faster)."""
        q = np.multiply(x, np.float32(scale))
        np.clip(q, 0, 4095, out=q)
        np.trunc(q, out=q)
        q2 = q.reshape(q.shape[0], -1)
        r = cv2.remap(lut_img, q2, self.zmap if zmap is None else zmap, cv2.INTER_NEAREST)
        return r.reshape(q.shape)

    def frame(self, t, fps, n, warm=False):
        """Render frame n at time t. warm=True only updates the afterglow history (fast)."""
        ow, oh, k = self.ow, self.oh, self.k
        u = (t / self.seconds) % 1.0
        w = TAU * u
        pen = self.draw(u)
        fx = getattr(pen, "fx", None) or {}         # optional tube effects set by the draw function
        lum = np.zeros((oh, ow, 4), np.uint8)
        for i, c in enumerate(LAYERS):
            a = self._layer(pen.img[c])
            if a is not None:
                lum[..., i] = a
        em = (lum.reshape(-1, 4).astype("f") @ self.mix).reshape(oh, ow, 3)
        decay = 0.5 ** (30 / fps)                     # phosphor afterglow
        if self.prev is not None:
            np.maximum(em, self.prev * decay, out=em)
        self.prev = em
        if warm:
            return None
        if fx.get("content", 1.0) != 1.0:
            em = em * fx["content"]
        if fx.get("extra") is not None:
            em = em + fx["extra"]
        small = cv2.resize(em, (ow // 2, oh // 2), interpolation=cv2.INTER_AREA)
        bloom = cv2.addWeighted(cv2.GaussianBlur(small, (0, 0), 1.8 * k), 0.8,
                                cv2.GaussianBlur(small, (0, 0), 8 * k), 1.0, 0)
        v = em + cv2.resize(bloom, (ow, oh), interpolation=cv2.INTER_LINEAR)
        roll = 1 + 0.07 * exp(-((self.rows - frac(u * 2) * (oh + 400 * k) + 200 * k) / (80 * k)) ** 2)
        flick = 1 + 0.025 * sin(23 * w) + 0.015 * sin(57 * w + 1)
        v *= (self.scan * roll * flick * fx.get("gain", 1.0)).astype("f")[..., None]
        pw = fx.get("power", 1.0)
        v += self.noise[n % len(self.noise)] if pw == 1.0 else self.noise[n % len(self.noise)] * pw
        mx, my = self.mapx, self.mapy
        sx, sy = fx.get("sx", 1.0), fx.get("sy", 1.0)
        if sx != 1.0 or sy != 1.0:                      # raster shrunk towards the centre
            mx = ow / 2 + (mx - ow / 2) / max(sx, 1e-4)
            my = oh / 2 + (my - oh / 2) / max(sy, 1e-4)
        if fx.get("dx") is not None:                    # per-line horizontal tearing (px)
            mx = mx + fx["dx"][:, None].astype("f")
        if fx.get("roll"):                              # vertical sync roll (full-size px)
            my = (my + fx["roll"] * k) % oh
        out = cv2.remap(v, mx.astype("f", copy=False), my.astype("f", copy=False), cv2.INTER_LINEAR,
                        borderMode=cv2.BORDER_CONSTANT, borderValue=0)
        if fx.get("osd") is not None:                   # on-screen display: unaffected by roll / tearing
            osd = fx["osd"].astype("f")
            half = cv2.resize(osd, (ow // 2, oh // 2), interpolation=cv2.INTER_AREA)
            shade = np.clip(cv2.GaussianBlur(half.max(-1), (0, 0), 3.5 * k) * 6, 0, 1)   # dark halo behind the text
            glow = cv2.GaussianBlur(half, (0, 0), 1.5 * k) * 0.8
            osd = np.dstack([osd + cv2.resize(glow, (ow, oh)), cv2.resize(shade, (ow, oh))])
            osd = cv2.remap(osd, self.mapx, self.mapy, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
            dark = 0.9 if fx.get("osd_shade", True) else 0.0
            out = out * (1 - dark * osd[..., 3:]) + osd[..., :3]
        rgb = self._lut(self.tone_img, out, 1024)
        # overdriven phosphor turns white: the lookup is zero below index 717, so only the
        # bounding box of the pixels at or above it needs the blend
        s = cv2.transform(out, self.ones13).reshape(oh, ow)
        hot = np.multiply(s, np.float32(512)) >= 717
        bx, by, bw, bh = cv2.boundingRect(hot.view(np.uint8))
        if bw and bh:
            sb = s[by:by + bh, bx:bx + bw]
            white = self._lut(self.white_img, sb, 512, np.zeros(sb.shape, np.float32))
            rb = rgb[by:by + bh, bx:bx + bw]
            rb += (255 - rb) * white[..., None]
        cv2.multiply(rgb, self.vm3, dst=rgb)
        cv2.add(rgb, self.add3, dst=rgb)
        np.minimum(rgb, 255, out=rgb)                   # never negative here, so only the top is clipped
        return rgb.astype("u1")


# ---------------------------------------------------------------- command line
def run(draw, name, seconds, loop=True):
    ap = argparse.ArgumentParser(description=f"Render the {name} panel.")
    ap.add_argument("--at", type=float, help="render a single PNG at this time (s)")
    ap.add_argument("--out", type=Path)
    ap.add_argument("--fps", type=int, default=30)
    ap.add_argument("--frames", help="render only frames A:B (e.g. 0:150) to a separate file")
    ap.add_argument("--preset", default="veryfast", help="x264 preset (ultrafast = quicker, bigger file)")
    ap.add_argument("--crf", type=int, default=17, help="x264 quality: lower = better and bigger (default 17)")
    ap.add_argument("--draft", action="store_true", help="half-size 960x540 output for quick previews")
    ap.add_argument("--info", action="store_true", help="print the number of frames and exit")
    ap.add_argument("--day", type=int, help=f"mission day shown on the panels (default {WORLD['day']})")
    ap.add_argument("--time", help=f"ship time HH:MM shown on the panels (default {WORLD['time']})")
    args, _ = ap.parse_known_args()                  # scripts may add their own options
    fps = args.fps
    if args.info:
        print(f"frames {round(seconds * fps)} seconds {seconds:g} loop {int(loop)}")
        return
    if args.draft:
        set_draft(True)
    find_fonts()
    crt = CRT(draw, seconds)

    def warm_up(first):                             # afterglow history before the first frame
        for j in range(first - WARMUP, first):
            crt.frame((j if loop else max(j, 0)) / fps, fps, j, warm=True)

    if args.at is not None:
        n0 = round(args.at * fps)
        warm_up(n0)
        path = args.out or Path("preview.png")
        Image.fromarray(crt.frame(n0 / fps, fps, n0)).save(path)
        print(path)
        return

    a, b = 0, round(seconds * fps)
    if args.frames:
        a, b = (int(v) for v in args.frames.split(":"))
    tag = "_draft" if args.draft else ""
    path = args.out or Path(f"{name}{tag}.mp4" if not args.frames else f"{name}{tag}_{a:04d}.mp4")
    if path.exists():
        ap.error(f"{path} exists. Choose another name with --out.")
    tmp = path.with_name(f".{path.stem}.partial{path.suffix}")     # renamed when complete
    warm_up(a)
    cmd = ["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{crt.ow}x{crt.oh}",
           "-r", str(fps), "-i", "pipe:0", "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p",
           "-crf", str(args.crf), "-preset", args.preset, "-movflags", "+faststart"]
    if THREADS:
        cmd += ["-threads", THREADS]
    try:
        with subprocess.Popen(cmd + [str(tmp)], stdin=subprocess.PIPE) as video:
            for n in range(a, b):
                video.stdin.write(crt.frame(n / fps, fps, n).tobytes())
                if (n + 1 - a) % fps == 0:
                    print(f"{n + 1 - a}/{b - a}", flush=True)
        if video.returncode:
            raise SystemExit("FFmpeg failed")
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            tmp.unlink()
    print(path)
