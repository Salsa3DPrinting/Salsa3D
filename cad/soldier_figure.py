"""12 in Framingham Shoppers World toy soldier in five snap-together, multi-color pieces.

Pieces: hat, head (with the yellow collar), torso (with both arms), legs + base, rifle.
Options, also from the user's photos: a female head, and a candy cane in place of the rifle. The skin tone
is only a filament choice (`DARK_SKIN` on screen).

Dimensions come from the user's four photos (front, back, both sides). They were not scaled off
the pixels directly: the four camera positions and the soldier's dimensions were solved together from
~190 corner points (mean error ~2 px, ~0.35 mm), which removes the perspective, then rounded.
Everything is in mm at the finished size: X right (as seen from the front), front = -Y, Z up, bottom
of the base at z=0, plume tip at 304.8 (1 ft).

Joints: every piece has its plug on top and its socket underneath, so each one prints upright on a
flat bottom. A plug is a stiff keyed core with a springy tongue on each side; a ridge on each tongue
clicks into a groove in the socket. The rifle stands on a peg in the base and its barrel clicks
sideways into the hand.

Run: python -m cad.soldier_figure [--out DIR]
"""

from __future__ import annotations

import argparse
import itertools
import json
import re
import unicodedata
from pathlib import Path

import manifold3d as m3
import numpy as np
import shapely.geometry as sg
from shapely.affinity import scale as sscale
from shapely.affinity import translate
from shapely.ops import unary_union

from cad.puzzle_soldier import stroke
from cad.wizard_staff import to_t
from meshy3d import bambu3mf, printprep

HEIGHT = 304.8                      # 12 in, base bottom to plume tip

PALETTE = ["#C8201C", "#1F2F9E", "#F5D90F", "#F4F2EC", "#F3C9AC", "#161616", "#7A3E1E", "#8E9196"]
DARK_SKIN = "#7A3A12"
RED, BLUE, YELLOW, WHITE, SKIN, BLACK, BROWN, SILVER = range(1, 9)
COLOR_NAMES = ["", "red", "blue", "yellow", "white", "skin", "black", "brown", "silver"]

# --- Heights (z) and half-widths (h) of the square-section body ------------------------------------
Z_BASE = 14.2                       # base top
Z_BOOT = 27.5                       # boot top / trouser cuff
Z_HEM = 115.0                       # tunic hem: legs | torso joint
Z_BELT0, Z_BELT1 = 163.2, 171.1
Z_SH = 214.2                        # shoulder edge
Z_NECK = 227.4                      # torso | head joint (bottom of the collar)
Z_CHIN = 232.4                      # collar top
Z_JAW = 236.8
Z_HEAD = 255.4                      # head | hat joint
Z_BAND0, Z_BAND1 = 257.1, 260.1
Z_HAT = 286.9                       # crown top
H_HEM, H_WAIST, H_BELT, H_CHEST, H_SH, H_NECK = 32.7, 20.4, 21.1, 19.6, 31.5, 10.8
H_CHIN, H_HEAD, H_BAND, H_HAT0, H_HAT1 = 10.5, 11.5, 12.6, 12.05, 14.1

# --- Base ----------------------------------------------------------------------------------------
BASE_BOT = (-39.0, 39.0, -57.5, 39.4)   # x0, x1, y0, y1 (the front slopes more, for the lettering)
BASE_TOP = (-35.5, 35.5, -46.0, 33.0)
BASE_R = 4.0
# Lettering on the base: default text, font size (mm, set by the original's lettering) and widest line.
# The top line is kept narrower so it stays clear of the rifle's or cane's foot.
TEXTS = {"front": ("FRAMINGHAM", 9.016, 61.4), "top": ("2024", 15.57, 52.0), "back": ("1951-1994", 10.48, 61.4)}
CAP_HEIGHT, MIN_FIT = 0.688, 0.6    # capitals per font size; how far a long line may shrink

# --- Joints --------------------------------------------------------------------------------------
CLEAR = 0.2                         # per side, plug in socket
RIDGE = 0.5                         # how far a tongue's ridge sticks out (0.3 mm of real grip)
# name: width X, width Y, height, tongue thickness
PLUGS = {"legs-torso": (34.0, 15.0, 18.0, 2.4), "torso-head": (12.6, 12.0, 12.0, 1.8),
         "head-hat": (12.6, 12.0, 11.0, 1.8)}
TONGUE_GAP = 1.1

INLAY = 1.2                         # depth of colored details into a surface
FACE_PROUD, STRAP_PROUD = 0.4, 0.7

# --- Rifle: flat plate leaning in the plane through its butt and bayonet --------------------------
RIFLE_O = np.array([-31.3, 0.0, Z_BASE])
RIFLE_B = np.array([0.055, 0.0, 0.998486])        # "up" along the plate (it leans in toward the body)
RIFLE_A = np.array([0.0, -1.0, 0.0])              # "forward"
RIFLE_N = np.cross(RIFLE_A, RIFLE_B)              # out of the plate, away from the body (-X side)
STOCK_N, BARREL_N = (-2.0, 2.0), (-1.4, 2.0)      # plate thickness ranges; the outside face is one plane
WOOD = [(43.4, 129.2), (48.5, 126.8), (48.8, 124.6), (41.9, 104.8), (42.6, 101.3), (38.5, 88.0), (42.6, 70.3),
        (40.7, 60.2), (40.5, 37.0), (36.0, 35.0), (35.0, 1.0), (33.9, 0.12), (26.3, 0.12), (23.5, 1.9), (16.4, 3.2),
        (26.6, 45.5), (22.7, 63.5)]
METAL = [(56.0, 164.6), (57.3, 166.0), (64.1, 165.3), (60.2, 152.7), (59.1, 151.1), (55.2, 151.1), (47.0, 127.0), (43.4, 127.5)]
LUG = [(60.7, 165.0), (62.8, 165.0), (64.5, 171.4), (63.5, 171.4)]
BAYONET = [(71.1, 191.0), (69.0, 189.0), (62.4, 165.0), (64.5, 165.0), (72.1, 188.6)]
PEG_A, PEG_N, PEG_L = (27.2, 33.4), (-0.8, 2.0), 5.5   # butt peg: extent along A, through the plate, length
BARREL_EDGES = [((56.4, 166.0), (43.4, 127.5), -1), ((55.2, 151.1), (47.0, 127.0), 1)]  # rear, front
CLIP_B = (138.0, 145.5)                           # where the hand's ridges grip the barrel
CLIP_N = 0.8                                      # their position through the plate
CLIP_NOTCH, CLIP_RIDGE, CLIP_CLEAR = 0.37, 0.3, 0.1

# --- Print plate (Bambu Lab H3C: 330 x 320 x 325 mm) ------------------------------------------------
PLATE = (330.0, 320.0)
PLATE_SPOTS = {"rifle": (45, 205), "torso": (120, 220), "legs-base": (212, 220), "head": (285, 195), "hat": (285, 240)}
NEEDS_SUPPORT = {"torso"}           # under the bent forearm and hand only
H3C = {"printer_model": "Bambu Lab H3C", "printer_settings_id": "Bambu Lab H3C 0.4 nozzle",
       "filament_settings_id": ["Bambu PLA Basic @BBL H3C"] * len(PALETTE),
       "print_settings_id": "0.16mm Standard @BBL H3C", "layer_height": "0.16",
       "printable_area": ["0x0", "330x0", "330x320", "0x320"], "printable_height": "325",
       "support_type": "tree(auto)", "enable_support": "0"}

Man = m3.Manifold


# --- Solid helpers --------------------------------------------------------------------------------
def hull(points) -> Man:
    return Man.hull_points(np.asarray(points, dtype=float))


def box(x0, x1, y0, y1, z0, z1) -> Man:
    return Man.cube((x1 - x0, y1 - y0, z1 - z0)).translate((x0, y0, z0))


def frustum(h0, z0, h1, z1) -> Man:
    """Square section: half-width h0 at z0, h1 at z1."""
    return hull([(sx * h, sy * h, z) for h, z in ((h0, z0), (h1, z1)) for sx in (-1, 1) for sy in (-1, 1)])


def loft(profile) -> Man:
    """Stack of square frustums through (half-width, z) points."""
    out = Man()
    for (h0, z0), (h1, z1) in itertools.pairwise(profile):
        if z1 - z0 > 1e-6:
            out += frustum(h0, z0, h1, z1)
    return out


def offset_profile(profile, d):
    """Move every slanted face of a loft out by d (measured square to the face); end heights stay."""
    lines = []
    for (h0, z0), (h1, z1) in itertools.pairwise(profile):
        t = np.array([h1 - h0, z1 - z0]) / np.hypot(h1 - h0, z1 - z0)
        lines.append((np.array([h0, z0]) + d * np.array([t[1], -t[0]]), t))
    at_z = lambda ln, z: (ln[0][0] + ln[1][0] * (z - ln[0][1]) / ln[1][1], z)
    pts = [at_z(lines[0], profile[0][1])]
    for (p, t), (q, u) in itertools.pairwise(lines):
        k = np.linalg.solve(np.array([t, -u]).T, q - p)[0]
        pts.append(tuple(p + k * t))
    return pts + [at_z(lines[-1], profile[-1][1])]


def extrude(shape, origin, u, v, n0: float, n1: float) -> Man:
    """Extrude a 2D shape (shapely polygon or point list) drawn on axes u, v from n0 to n1 along u x v."""
    u, v = np.asarray(u, float), np.asarray(v, float)
    if isinstance(shape, (list, np.ndarray)):
        shape = sg.Polygon(shape)
    rings = []
    for g in getattr(shape, "geoms", [shape]):
        if g.is_empty:
            continue
        g = sg.polygon.orient(g)
        rings += [np.asarray(r.coords)[:-1] for r in (g.exterior, *g.interiors)]
    n = np.cross(u, v)
    mat = np.column_stack([u, v, n, np.asarray(origin, float) + n * n0])
    return m3.CrossSection(rings).extrude(n1 - n0).transform(mat)


def front(shape, y0, y1) -> Man:
    """Prism along Y of a shape drawn in front view (x, z)."""
    return extrude(shape, (0, 0, 0), (1, 0, 0), (0, 0, 1), -y1, -y0)


def side(shape, x0, x1) -> Man:
    """Prism along X of a shape drawn in side view (y, z)."""
    return extrude(shape, (0, 0, 0), (0, 1, 0), (0, 0, 1), x0, x1)


def mirror_x(man: Man) -> Man:
    return man.mirror((1, 0, 0))


def rounded_rect(x0, x1, y0, y1, r):
    return sg.box(x0 + r, y0 + r, x1 - r, y1 - r).buffer(r, quad_segs=10)


def text_font():
    from matplotlib.font_manager import FontProperties

    return FontProperties(family=["Liberation Sans", "DejaVu Sans"], weight="bold")


def text_shape(text: str, em: float, max_width: float):
    """Bold sans lettering (Arial-like, as on the original), its capitals centered on 0,0.

    Letters are `em` mm in font size, or smaller when the line would get wider than `max_width`. Lines that would
    shrink below MIN_FIT are refused: they stop printing clearly.
    """
    from matplotlib.textpath import TextPath

    if not text.strip():
        return sg.Polygon()
    if bad := [c for c in text if not printable(c)]:
        raise ValueError(f"no letter shape for: {' '.join(bad)}")
    shape = sg.Polygon()
    for ring in TextPath((0, 0), text.strip(), size=100, prop=text_font(), usetex=False).to_polygons():
        if len(ring) > 3:
            shape = shape.symmetric_difference(sg.Polygon(ring).buffer(0))
    x0, _, x1, _ = shape.bounds
    fit = min(1.0, max_width / ((x1 - x0) * em / 100))
    if fit < MIN_FIT:
        raise ValueError(f"{text!r} is too long: its letters would shrink to {fit:.0%}, the limit is {MIN_FIT:.0%}")
    k = em / 100 * fit
    return translate(sscale(shape, k, k, origin=(0, 0)), -(x0 + x1) / 2 * k, -CAP_HEIGHT / 2 * em * fit)


def printable(char: str) -> bool:
    """Characters offered on the base: ASCII (not $, which matplotlib reads as math), accented Latin letters, a heart."""
    return char == "\u2665" or (" " <= char <= "~" and char != "$") or (0xC0 <= ord(char) <= 0xFF and char not in "\u00d7\u00f7")


# --- Snap joints ----------------------------------------------------------------------------------
def _ridge(x: float, half_y: float, zt: float, h: float) -> Man:
    """Ridge on the +X face at x: 45-degree underside (holds, and prints without support), gentler lead-in."""
    return hull([(x + dx, y, zt + dz) for y in (-half_y, half_y) for dx, dz in
                 ((-0.3, -h - 0.3), (h, 0), (h, 0.5), (-0.3, 0.5 + 2.0 * (h + 0.3)))])


def plug(kind: str, z: float) -> Man:
    """Core + two spring tongues standing on a surface at height z."""
    w, d, h, t = PLUGS[kind]
    core = w / 2 - t - TONGUE_GAP
    taper = lambda hx, hy: hull([(sx * (hx - c), sy * (hy - c), z + dz) for sx in (-1, 1) for sy in (-1, 1)
                                 for c, dz in ((0, -1), (0, h - 1), (0.8, h))])
    out = taper(core, d / 2) + box(-1.2, 1.2, -d / 2 - 1.0, 0, z - 1, z + h - 1)       # key at the front
    tongue = hull([(x, sy * y, z + dz) for sy in (-1, 1) for x, y, dz in
                   ((w / 2 - t, d / 2 - 0.6, -1), (w / 2, d / 2 - 0.6, -1), (w / 2 - t, d / 2 - 0.6, h - 0.5),
                    (w / 2, d / 2 - 0.6, h - 1.2), (w / 2 - 0.6, d / 2 - 0.6, h - 0.5))])
    tongue += _ridge(w / 2, d / 2 - 1.2, z + h - 3.0, RIDGE)
    # 45-degree fillet at the tongue's root, where it bends the most
    tongue += hull([(w / 2 - t - dx, sy * (d / 2 - 0.6), z + dz) for sy in (-1, 1)
                    for dx, dz in ((-0.5, -1), (0.5, -1), (0.5, 0), (-0.1, 0.6), (-0.5, 0.6))])
    return out + tongue + mirror_x(tongue)


def socket(kind: str, z: float, roof: bool = False) -> Man:
    """Hole that takes plug(kind) from below; roof=True ends it in a 45-degree gable (no support inside)."""
    w, d, h, _ = PLUGS[kind]
    hx, hy, top = w / 2 + CLEAR, d / 2 + CLEAR, z + h + 0.5
    out = box(-hx, hx, -hy, hy, z - 1, top)
    out += hull([(sx * (hx + c), sy * (hy + c), z + dz) for sx in (-1, 1) for sy in (-1, 1)
                 for c, dz in ((0.5, -1), (0.5, 0), (0, 0.5))])                          # lead-in
    out += box(-1.2 - CLEAR, 1.2 + CLEAR, -hy - 1.0, 0, z - 1, top)
    groove = _ridge(w / 2, d / 2 - 0.8, z + h - 3.0, RIDGE + 0.05)
    out += groove + mirror_x(groove)
    if roof:
        out += hull([(sx * hx, y, zz) for sx in (-1, 1) for y, zz in ((-hy, top), (hy, top), (0, top + hy))])
        # the key slot gets its own little 45-degree roof
        out += hull([(sx * (1.2 + CLEAR), y, zz) for sx in (-1, 1)
                     for y, zz in ((-hy - 1.0, top), (-hy + 1, top), (-hy + 1, top + 2.0))])
    return out


class Piece:
    """One printed piece: colored solids where, on overlap, the first one added wins."""

    def __init__(self, name: str):
        self.name, self.solids = name, []

    def add(self, color: int, solid: Man):
        self.solids.append((color, solid))

    def finish(self, plus: tuple[int, Man] | None = None, minus: Man | None = None) -> dict[int, Man]:
        out: dict[int, Man] = {}
        used = Man()
        for color, s in self.solids:
            s = s - used
            used = used + s
            out[color] = out.get(color, Man()) + s
        if plus:
            out[plus[0]] = out[plus[0]] + (plus[1] - used)
        if minus is not None:
            out = {c: s - minus for c, s in out.items()}
        return {c: clean(s) for c, s in out.items() if s.volume() > 0.01}


def clean(s: Man) -> Man:
    """Drop specks left by booleans (far below what a nozzle can print)."""
    parts = [p for p in s.decompose() if p.volume() > 0.05]
    return Man.batch_boolean(parts, m3.OpType.Add) if parts else s


# --- Hat ------------------------------------------------------------------------------------------
def hat() -> dict[int, Man]:
    p = Piece("hat")
    slope = (H_HAT1 - H_HAT0) / (Z_HAT - Z_BAND1)                    # the plume lies along the leaning front
    y_at = lambda z: -(H_HAT0 + slope * (z - Z_BAND1))
    outline = unary_union([
        sg.Polygon([(0, HEIGHT + 1.2), (-6.0, 287.0), (-2.7, 264.0), (2.7, 264.0), (6.0, 287.0)])
        .buffer(-1.0).buffer(1.0, quad_segs=10),                     # rounded tip and corners
        sg.Point(0, 262.4).buffer(2.95, quad_segs=16), sg.box(-2.4, 262, 2.4, 265)])
    outline = translate(outline, 0, HEIGHT - outline.bounds[3])
    zs = (250.0, 310.0)
    slab = side([(y_at(zs[0]) - 1.2, zs[0]), (y_at(zs[1]) - 1.2, zs[1]), (y_at(zs[1]) + 2.2, zs[1]),
                 (y_at(zs[0]) + 2.2, zs[0])], -10, 10)
    p.add(YELLOW, front(outline, -30, 0) ^ slab ^ box(-20, 20, -40, 0, Z_BAND0 + 0.3, 320))
    band = loft([(H_BAND - 0.6, Z_BAND0), (H_BAND, Z_BAND0 + 0.6), (H_BAND, Z_BAND1)])
    p.add(YELLOW, band - frustum(H_BAND - 0.6 - INLAY, Z_BAND0 - 1, H_BAND - 0.6 - INLAY, Z_BAND1 + 1))
    p.add(BLUE, loft([(H_HEAD, Z_HEAD), (H_HEAD, Z_BAND0), (H_HAT0, Z_BAND0 + 0.6), (H_HAT0, Z_BAND1), (H_HAT1, Z_HAT)]))
    visor = [(-11.5, -11.0), (-11.5, -12.6), (-9.8, -21.3), (9.8, -21.3), (11.5, -12.6), (11.5, -11.0)]
    p.add(BLUE, extrude(visor, (0, 0, 0), (1, 0, 0), (0, 1, 0), Z_HEAD, Z_HEAD + 2.0))
    return p.finish(minus=socket("head-hat", Z_HEAD))


# --- Head -----------------------------------------------------------------------------------------
def face_art() -> list[tuple[int, sg.Polygon]]:
    """Front view (x, z) of the face, traced from the front photo and made symmetric."""
    pair = lambda s: unary_union([s, sscale(s, -1, 1, origin=(0, 0))])
    brow = stroke([(-9.7, 249.0), (-8.6, 250.4), (-6.3, 251.7), (-4.2, 251.3), (-2.5, 250.2), (-1.5, 249.1)],
                  [0.42, 0.6, 0.78, 0.75, 0.6, 0.42])
    white = sg.Polygon([(-9.3, 249.0), (-8.2, 247.9), (-6.6, 247.25), (-5.2, 247.15), (-3.6, 247.4), (-2.4, 248.0),
                        (-1.7, 249.0), (-3.2, 251.0), (-5.4, 251.8), (-8.0, 251.0)])
    pupil = sscale(sg.Point(-5.3, 249.6).buffer(1.0, quad_segs=16), 1.05, 1.6)
    path = [(-0.1, 243.6), (-1.4, 243.4), (-2.6, 242.6), (-4.4, 242.2), (-5.8, 243.0), (-7.0, 244.7)]
    half = stroke(path, [0.95, 1.2, 1.3, 1.05, 0.7, 0.45])
    lips = sg.Polygon([(-3.1, 241.6), (3.1, 241.6), (2.6, 240.2), (1.4, 238.9), (0, 238.3), (-1.4, 238.9), (-2.6, 240.2)])
    teeth = sg.Polygon([(-0.8, 242.5), (0.8, 242.5), (1.5, 241.8), (1.4, 241.0), (0.6, 240.3), (-0.6, 240.3), (-1.4, 241.0), (-1.5, 241.8)])
    return [(BLACK, pair(brow)), (BLACK, pair(pupil)), (WHITE, pair(white)), (WHITE, teeth), (BLACK, pair(half)),
            (RED, lips.buffer(0.15))]


HAIR = [(-9.9, 256.5), (-9.9, 255.0), (-8.0, 254.6), (-6.0, 253.1), (-4.5, 251.3), (-3.4, 249.0), (-2.7, 245.3),
        (-1.2, 245.3), (-1.0, 246.8), (-1.8, 248.2), (-1.3, 249.2), (-0.2, 249.7), (1.2, 249.4), (2.3, 248.4),
        (3.0, 246.8), (3.2, 245.2), (5.4, 244.8), (7.2, 244.1), (8.5, 243.1), (9.3, 241.9), (9.6, 240.8), (13, 240.8), (13, 256.5)]


def face_art_female() -> list[tuple[int, sg.Polygon]]:
    """Front view (x, z) of the female face, traced from the user's two photos (right half, mirrored)."""
    pair = lambda s: unary_union([s, sscale(s, -1, 1, origin=(0, 0))])
    brow = stroke([(3.9, 251.3), (4.9, 251.5), (6.7, 251.6), (7.9, 251.2), (9.0, 250.5), (10.0, 249.9)],
                  [0.6, 0.62, 0.6, 0.55, 0.5, 0.42])
    lashes = [stroke(path, [0.38] * 3) for path in ([(6.45, 249.6), (6.4, 249.0), (6.1, 248.3)],
                                                   [(8.05, 249.5), (8.0, 248.8), (7.65, 247.8)],
                                                   [(9.75, 249.2), (9.6, 247.8), (9.2, 246.8)])]
    white = sg.Polygon([(2.25, 246.1), (2.7, 247.3), (3.5, 248.2), (4.7, 248.6), (6.0, 248.35), (7.9, 247.3), (9.4, 246.1),
                        (8.5, 244.9), (7.1, 243.9), (5.3, 243.5), (3.6, 243.9), (2.5, 244.9)]).buffer(-0.3).buffer(0.3)
    pupil = sscale(sg.Point(5.45, 246.1).buffer(1.0, quad_segs=16), 1.28, 1.45)
    smile = [stroke([(4.2, 239.3), (5.4, 239.75), (6.5, 240.35), (6.85, 241.1), (6.75, 242.1)], [0.4, 0.36, 0.42, 0.42, 0.4]),
             stroke([(6.5, 240.35), (7.4, 239.6), (8.3, 239.0)], [0.42, 0.42, 0.42])]
    half = [(0, 240.95), (0.9, 241.35), (1.9, 241.5), (3.1, 240.95), (4.1, 240.15), (4.6, 239.6), (3.8, 238.45), (2.4, 237.5),
            (1.1, 237.1), (0, 237.0)]
    lips = sg.Polygon(half + [(-x, z) for x, z in half[-2:0:-1]])
    return [(BLACK, pair(brow)), (BLACK, pair(unary_union(lashes))), (BLACK, pair(pupil)), (WHITE, pair(white)),
            (RED, lips), (BLACK, pair(unary_union(smile)))]


def head(gender: str = "male") -> dict[int, Man]:
    """The two heads differ in the face only; no photo shows the female head from the side or back."""
    female = gender == "female"
    p = Piece("head")
    core = loft([(H_NECK, Z_NECK), (H_NECK, Z_CHIN)])
    skull = loft([(H_CHIN, Z_CHIN), (H_HEAD, Z_JAW), (H_HEAD, Z_HEAD - 1.5), (H_HEAD - 0.8, Z_HEAD)])
    p.add(YELLOW, core)
    nose_r, nose_z = (2.1, 244.2) if female else (2.35, 246.9)
    p.add(SKIN, Man.sphere(nose_r, 48).translate((0, -H_HEAD - 0.05, nose_z)))
    done = sg.Polygon()
    for color, shape in (face_art_female() if female else face_art()):
        shape, done = shape.difference(done), done.union(shape)
        proud = 0.0 if color == WHITE else FACE_PROUD
        p.add(color, front(shape, -H_HEAD - proud, -H_HEAD + INLAY))
    ear = stroke([(-1.3, 248.3), (-0.2, 249.0), (1.4, 248.5), (2.3, 246.6), (2.0, 244.2), (0.8, 242.3), (-0.6, 242.1),
                  (-1.3, 243.2)], [0.65] * 8)
    ear = side(ear, H_HEAD - INLAY, H_HEAD + 0.6)
    p.add(SKIN, ear + mirror_x(ear))
    inner = frustum(H_HEAD - INLAY, 230, H_HEAD - INLAY, 260)
    p.add(BLACK, (side(HAIR, -20, 20) ^ skull) - inner)
    p.add(SKIN, skull)
    return p.finish(plus=(SKIN, plug("head-hat", Z_HEAD)), minus=socket("torso-head", Z_NECK))


# --- Torso ----------------------------------------------------------------------------------------
CHEST = [(H_CHEST, Z_BELT1), (H_SH, Z_SH), (H_NECK, Z_NECK)]
SKIRT = [(H_HEM, Z_HEM), (H_WAIST, Z_BELT0)]
STRAP_X0, STRAP_X1, STRAP_W = 15.9, 25.1, 6.3     # strap center at the belt and the shoulder; width across
STRAP_ROOF_Z = 217.9                              # the straps cross the shoulders just above the edge


def arm_block(zy_top, zy_bot, x_top, x_bot, x_in=15.0) -> Man:
    """Upper arm between a (y0, y1, z) top edge and a bottom edge given as two (y, z) points."""
    y0, y1, z = zy_top
    pts = [(x, y, z) for x in (x_in, x_top) for y in (y0, y1)]
    pts += [(x, y, zb) for x in (x_in, x_bot) for y, zb in zy_bot]
    return hull(pts)


def on_face(h0, z0, h1, z1, z, sign=-1):
    """Origin, up-slope direction and outward normal at height z on the front (sign -1) or back face."""
    y = sign * (h0 + (h1 - h0) * (z - z0) / (z1 - z0))
    up = np.array([0, sign * (h1 - h0), z1 - z0]) / np.hypot(h1 - h0, z1 - z0)
    return np.array([0, y, z]), up


def rifle_frame(shape, n0, n1) -> Man:
    """Extrude a shape drawn in rifle coordinates (forward, up) through the plate."""
    return extrude(shape, RIFLE_O, RIFLE_A, RIFLE_B, n0, n1)


def edge_point(edge, b: float) -> np.ndarray:
    (a0, b0), (a1, b1) = edge
    return np.array([a0 + (a1 - a0) * (b - b0) / (b1 - b0), b])


def clip_ridges(height: float, extra: float, clear: float = 0.0) -> Man:
    """V ridges along the barrel's front and rear edges, pointing into the barrel by `height`."""
    out = Man()
    for *edge, outward in BARREL_EDGES:
        d = np.subtract(*edge) / np.hypot(*np.subtract(*edge))
        nrm = np.array([d[1], -d[0]]) * outward               # square to the edge, out of the barrel
        pts = []
        for b in (CLIP_B[0] - extra, CLIP_B[1] + extra):
            e = edge_point(edge, b)
            for off, n in ((-height, 0), (0.4 + clear, height + 0.4 + clear), (0.4 + clear, -height - 0.4 - clear)):
                q = e + off * nrm
                pts.append(RIFLE_O + q[0] * RIFLE_A + q[1] * RIFLE_B + (CLIP_N + n) * RIFLE_N)
        out += hull(pts)
    return out


def hand_right() -> Man:
    """Curled hand: a C-shaped grip, open toward the body, that the barrel clicks into."""
    zr = Z_BASE + 142.0                                       # height where the plan below is drawn
    lean = np.array([[1, 0, 0.055, 0], [0, 1, -0.27, 0], [0, 0, 1, 0]])
    ob = lambda shape: extrude(shape, (0, 0, 0), (1, 0, 0), (0, 1, 0), -20, 20).transform(lean).translate((0, 0, zr))
    outer = rounded_rect(-30.9, -10.0, -57.4, -30.0, 3.2).intersection(sg.box(-31, -60, -22.8, -30))
    slab = side([(-36, 164.8), (-43, 163.3), (-59, 159.8), (-57, 148.0), (-39, 151.6), (-34, 152.4)], -40, -10)
    solid = ob(outer) ^ slab
    # Pocket for the barrel, then a hollow behind it so the front finger is thin enough to flex.
    pocket = rifle_frame(sg.Polygon(METAL[-2:] + METAL[:1] + METAL[5:6]).buffer(CLIP_CLEAR, join_style="mitre"), -8, 2.1)
    hollow = ob(sg.box(-29.3, -55.6, -25.0, -49.9).buffer(-1.2).buffer(1.2))
    lead = clip_lead()
    ridges = (clip_ridges(CLIP_RIDGE, 0.0, CLIP_CLEAR) ^ slab) - hollow
    return (solid - pocket - hollow - lead) + (ridges ^ ob(outer))


def clip_lead() -> Man:
    """Chamfer at the mouth of the grip so the barrel finds its way in."""
    out = Man()
    for *edge, outward in BARREL_EDGES:
        pts = []
        n_mouth = -0.55                                       # mouth of the grip, in plate coordinates
        for b in (130.0, 150.0):
            for off, n in ((-1.0, n_mouth + 0.7), (0.1, n_mouth + 0.7), (0.9, n_mouth - 0.4), (-1.0, n_mouth - 0.4)):
                q = edge_point(edge, b) + np.array([off * outward, 0])
                pts.append(RIFLE_O + q[0] * RIFLE_A + q[1] * RIFLE_B + n * RIFLE_N)
        out += hull(pts)
    return out


def torso() -> dict[int, Man]:
    p = Piece("torso")
    y_top = (-11.9, 11.4, 210.9)
    left = arm_block(y_top, [(-7.3, 137.1), (8.4, 137.1)], 31.2, 33.0)              # straight arm (+X)
    right = mirror_x(arm_block(y_top, [(-9.6, 173.5), (9.4, 163.7)], 31.2, 33.1))   # bent arm (-X)
    forearm = side([(-9.6, 173.5), (9.4, 163.7), (-38.0, 150.2), (-41.8, 165.0)], -33.1, -20.8)
    arms = left + right + forearm
    p.add(RED, arms)

    hand = [(-5.2, 138.0), (-5.0, 134.5), (-3.6, 132.8), (-3.6, 129.6), (-5.4, 126.8), (-5.4, 124.2), (-2.9, 121.6),
            (0, 120.6), (3.2, 121.4), (6.4, 124.0), (6.4, 138.0)]                    # thumb notch at the front
    p.add(WHITE, side(hand, 26.0, 32.2))
    p.add(WHITE, hand_right())

    # Belt, with the small chamfer along its lower edge.
    belt = loft([(H_BELT - 0.7, Z_BELT0), (H_BELT, Z_BELT0 + 0.9), (H_BELT, Z_BELT1)])
    p.add(WHITE, belt - frustum(H_WAIST - INLAY - 0.4, Z_BELT0 - 1, H_WAIST - INLAY - 0.4, Z_BELT1 + 1))

    # Crossed straps: a skin over chest and shoulders, kept only where the straps run.
    shell = loft(offset_profile(CHEST, STRAP_PROUD)) - loft(offset_profile(
        CHEST, -INLAY))
    w = STRAP_W / 2
    slope = (STRAP_X1 - -STRAP_X0) / (Z_SH - Z_BELT1)
    x_top = STRAP_X1 + slope * (STRAP_ROOF_Z - Z_SH)
    band = sg.Polygon([(-STRAP_X0 - w, Z_BELT1), (-STRAP_X0 + w, Z_BELT1), (x_top + w, STRAP_ROOF_Z), (x_top - w, STRAP_ROOF_Z)])
    band = unary_union([band, sscale(band, -1, 1, origin=(0, 0))]).intersection(sg.box(-28.4, 0, 28.4, 300))
    roof = box(21.9, 40, -40, 40, 215.6, STRAP_ROOF_Z) + box(-40, -21.9, -40, 40, 215.6, STRAP_ROOF_Z)
    sides = [(1.0, 0), (46, 45), (46, -45)]                    # only the sloping facets that face sideways
    sides = extrude(sides, (0, 0, 0), (1, 0, 0), (0, 1, 0), 200, 230)
    p.add(WHITE, shell ^ (front(band, -50, 50) + (roof ^ (sides + mirror_x(sides)))))

    # Buttons: two on the chest, two on the skirt, one on the slope under the collar.
    # The lower edge slopes back into the coat so no support is needed under a button.
    ring = np.asarray(sg.Point(0, 0).buffer(1.0, quad_segs=16).exterior.coords)
    for (h0, z0), (h1, z1), z in ((*CHEST[:2], 201.1), (*CHEST[:2], 177.2), (*SKIRT, 152.3), (*SKIRT, 131.8),
                                  (*CHEST[1:], 221.6)):
        o, up = on_face(h0, z0, h1, z1, z)
        n = np.cross((1, 0, 0), up)
        p.add(YELLOW, hull([o + r * u * np.array([1, 0, 0]) + (r * v + dv) * up + d * n for u, v in ring
                            for r, dv, d in ((2.85, 0, -INLAY), (2.85, 0, 0), (2.35, 0.4, 0.65))]))

    p.add(RED, loft(SKIRT) + frustum(H_WAIST - 0.4, Z_BELT0, H_CHEST, Z_BELT1) + loft(CHEST))
    return p.finish(plus=(RED, plug("torso-head", Z_NECK)), minus=socket("legs-torso", Z_HEM, roof=True))


# --- Legs and base --------------------------------------------------------------------------------
def base_solid() -> Man:
    ring = lambda b, z, inset=0.0: [(x, y, z) for x, y in
                                    rounded_rect(b[0] + inset, b[1] - inset, b[2] + inset, b[3] - inset, BASE_R).exterior.coords]
    k = 0.8 / Z_BASE
    mid = tuple(a + (b - a) * k for a, b in zip(BASE_BOT, BASE_TOP))
    return (hull(ring(BASE_BOT, 0, 0.4) + ring(BASE_BOT, 0.4) + ring(BASE_BOT, 0.8))
            + hull(ring(BASE_BOT, 0.8) + ring(mid, 0.8) + ring(BASE_TOP, Z_BASE)))


def text_places() -> dict[str, tuple[np.ndarray, np.ndarray, np.ndarray, float]]:
    """Where each line goes: center, reading direction, up direction, how far the letters stand out."""
    z0 = 0.8                                                  # the slope starts above the small bottom lip
    out = {"top": (np.array([0, -30.6, Z_BASE]), np.array([1.0, 0, 0]), np.array([0, 1.0, 0]), 0.6)}
    for name, y0, y1, sign, zc in (("front", BASE_BOT[2], BASE_TOP[2], -1, 7.4), ("back", BASE_BOT[3], BASE_TOP[3], 1, 7.3)):
        up = np.array([0, y1 - y0, Z_BASE - z0]) / np.hypot(y1 - y0, Z_BASE - z0)
        out[name] = (np.array([0, y0 + (y1 - y0) * (zc - z0) / (Z_BASE - z0), zc]), np.array([-sign, 0.0, 0]), up, 0.4)
    return out


def lettering(texts: dict[str, str] | None = None) -> Man:
    """Black text on the front, top and back of the base; an empty line leaves that side plain."""
    out = Man()
    for name, (o, right, up, proud) in text_places().items():
        default, em, width = TEXTS[name]
        shape = text_shape((texts or {}).get(name, default), em, width)
        if not shape.is_empty:
            out += extrude(shape, o, right, up, -INLAY, proud)
    return out


def legs_base(texts: dict[str, str] | None = None) -> dict[int, Man]:
    p = Piece("legs-base")
    boot_yz = [(9.5, Z_BASE - 1), (9.5, Z_BOOT), (-8.0, Z_BOOT), (-11.0, 27.0), (-14.1, 25.4), (-16.6, 23.2),
               (-18.4, 20.7), (-19.3, 18.2), (-19.6, 15.6), (-19.6, Z_BASE - 1)]
    boot = side(boot_yz, 9.6, 26.1)
    leg = hull([(x, y, Z_BOOT) for x in (9.6, 26.1) for y in (-8.7, 9.5)]
               + [(x, y, Z_HEM) for x in (0.0, 26.1) for y in (-13.0, 13.2)])
    y0, y1 = 0.45, 0.3                                        # stripe center at the cuff and at the hem
    stripe = side([(y0 - 1.95, Z_BOOT), (y0 + 1.95, Z_BOOT), (y1 + 1.6, Z_HEM), (y1 - 1.6, Z_HEM)], 26.1 - INLAY, 26.6)
    p.add(BLACK, boot + mirror_x(boot))
    p.add(YELLOW, stripe + mirror_x(stripe))
    p.add(BLUE, leg + mirror_x(leg))
    p.add(BLACK, lettering(texts))
    p.add(SILVER, base_solid())
    peg = sg.box(PEG_A[0] - CLEAR, -PEG_L - 0.5, PEG_A[1] + CLEAR, 1.0)
    hole = rifle_frame(peg, PEG_N[0] - CLEAR, PEG_N[1] + CLEAR)
    return p.finish(plus=(BLUE, plug("legs-torso", Z_HEM)), minus=hole)


# --- Rifle ----------------------------------------------------------------------------------------
def rifle() -> dict[int, Man]:
    p = Piece("rifle")
    hole = sscale(sg.Point(35.97, 67.4).buffer(1.0, quad_segs=4), 2.05, 4.3)
    slot = sg.Polygon([(35.1, 56.9), (38.0, 56.9), (37.2, 39.6), (34.6, 39.6)]).buffer(-0.9).buffer(0.9, quad_segs=6)
    wood = sg.Polygon(WOOD).difference(unary_union([hole, slot]))
    p.add(BLACK, rifle_frame(sg.Polygon(LUG), *BARREL_N))
    p.add(SILVER, rifle_frame(sg.Polygon(BAYONET), *BARREL_N))
    p.add(BROWN, rifle_frame(wood, *STOCK_N) - stock_bevel())
    p.add(BLACK, rifle_frame(sg.Polygon(METAL), *BARREL_N))
    return p.finish(plus=(BROWN, foot_peg()), minus=clip_ridges(CLIP_NOTCH, 0.5))


def foot_peg() -> Man:
    """Peg under the rifle's butt (or the cane) that stands in the base."""
    c = 0.5
    return hull([RIFLE_O + a * RIFLE_A + b * RIFLE_B + n * RIFLE_N
                for a, b, n in itertools.product(PEG_A, (1.0, -PEG_L + c), PEG_N)]
               + [RIFLE_O + a * RIFLE_A - PEG_L * RIFLE_B + n * RIFLE_N
                  for a in (PEG_A[0] + c, PEG_A[1] - c) for n in (PEG_N[0] + c, PEG_N[1])])


def stock_bevel() -> Man:
    """The flat facet along the rear of the stock, on the side facing the body."""
    pts = []
    for a, b in ((28.4, 92.0), (24.9, -1.0)):                 # ridge between the flat side and the facet
        for da, dn in ((0, 0), (-14.0, 3.7), (-14.0, -1), (0, -1)):
            pts.append(RIFLE_O + (a + da) * RIFLE_A + b * RIFLE_B + (STOCK_N[0] + dn) * RIFLE_N)
    return hull(pts)


# --- Candy cane (goes in the same peg hole and hand as the rifle) -----------------------------------
# Centerline in rifle-plate coordinates (forward, up), measured on the user's side photo.
CANE_PATH = [(30.0, 0.12), (46.1, 129.1), (48.8, 139.3), (51.8, 148.6), (58.1, 160.0), (67.0, 166.9), (78.3, 170.2),
             (90.3, 168.0), (98.6, 162.1), (104.2, 152.4), (105.9, 142.0), (103.5, 131.8)]
CANE_W, CANE_N = 8.6, (-2.0, 2.0)
STRIPE_PITCH, STRIPE_W, STRIPE_SHEAR = 18.3, 8.6, 0.75     # along the cane; shear = rise per mm across it
STRIPE_AT = 130.7                                          # distance from the foot to the middle of one red stripe
STRIPE_CORE = 0.5                                          # half-thickness of the white core between the two red faces


def cane_centerline(step: float = 0.6) -> np.ndarray:
    """Smooth curve through CANE_PATH, resampled at an even spacing."""
    from scipy.interpolate import PchipInterpolator, make_interp_spline

    pts = np.array(CANE_PATH)
    d = np.r_[0, np.cumsum(np.hypot(*np.diff(pts, axis=0).T))]
    lean = (pts[1] - pts[0]) / d[1]
    hook = make_interp_spline(d[1:], pts[1:], k=3, bc_type=([(1, lean)], [(2, np.zeros(2))]))
    t = np.linspace(d[1], d[-1], 400)
    curve = np.vstack([pts[0], hook(t)])
    s = np.r_[0, np.cumsum(np.hypot(*np.diff(curve, axis=0).T))]
    even = np.linspace(0, s[-1], int(s[-1] / step))
    return np.column_stack([even, PchipInterpolator(s, curve)(even)])


def cane_art() -> tuple[sg.Polygon, sg.Polygon]:
    """Outline and red stripes, in plate coordinates."""
    line = cane_centerline()
    s, xy = line[:, 0], line[:, 1:]
    outline = sg.LineString(xy).buffer(CANE_W / 2, cap_style="round", quad_segs=12).simplify(0.02)
    outline = outline.intersection(sg.box(0, 0.12, 200, 300))
    tan = np.gradient(xy, s, axis=0)
    tan /= np.hypot(*tan.T)[:, None]

    def at(q, t):                                          # beyond the ends the curve goes straight on
        c = np.clip(q, s[0], s[-1])
        p = np.array([np.interp(c, s, xy[:, i]) for i in (0, 1)])
        u = np.array([np.interp(c, s, tan[:, i]) for i in (0, 1)])
        return p + (q - c) * u + t * np.array([u[1], -u[0]])

    stripes = []
    across = np.linspace(-CANE_W, CANE_W, 13) * 0.6
    first = STRIPE_AT - STRIPE_PITCH * np.ceil(STRIPE_AT / STRIPE_PITCH)
    for mid in np.arange(first, s[-1] + STRIPE_PITCH, STRIPE_PITCH):
        q0, q1 = mid - STRIPE_W / 2, mid + STRIPE_W / 2
        ring = [at(q0 + STRIPE_SHEAR * t, t) for t in across]
        ring += [at(q, across[-1]) for q in np.linspace(q0, q1, 9)[1:-1] + STRIPE_SHEAR * across[-1]]
        ring += [at(q1 + STRIPE_SHEAR * t, t) for t in across[::-1]]
        ring += [at(q, across[0]) for q in np.linspace(q1, q0, 9)[1:-1] + STRIPE_SHEAR * across[0]]
        stripes.append(sg.Polygon(ring).buffer(0))
    return outline, unary_union(stripes).intersection(outline)


def candy_cane() -> dict[int, Man]:
    p = Piece("candy-cane")
    outline, stripes = cane_art()
    # Where the hand closes, the cane narrows to the rifle barrel's section, so the same grip holds either one.
    grip = side([(-30, 164.3), (-43, 164.0), (-70, 157.4), (-70, 144.6), (-39, 150.9), (-30, 151.9)], -40, -10)
    neck = rifle_frame(sg.Polygon(METAL[-2:] + METAL[:1] + METAL[5:6]), *BARREL_N) ^ grip
    p.add(RED, (rifle_frame(stripes, CANE_N[0], -STRIPE_CORE) + rifle_frame(stripes, STRIPE_CORE, CANE_N[1])) - grip)
    p.add(WHITE, (rifle_frame(outline, *CANE_N) - grip) + neck)
    return p.finish(plus=(WHITE, foot_peg()), minus=clip_ridges(CLIP_NOTCH, 0.5))


GENDERS, HELD = ("male", "female"), {"rifle": rifle, "candy-cane": candy_cane}


def pieces(gender: str = "male", held: str = "rifle") -> dict[str, dict[int, Man]]:
    """name -> {color slot: solid}, everything in its assembled position."""
    return {"hat": hat(), "head": head(gender), "torso": torso(), "legs-base": legs_base(), held: HELD[held]()}


def flat_rifle() -> np.ndarray:
    """Turns the assembled rifle onto its flat outer side for printing."""
    rot = np.array([RIFLE_A, -RIFLE_B, -RIFLE_N])             # its -N face looks up, +N face on the bed
    return np.column_stack([rot, -rot @ RIFLE_O])


def print_ready(name: str, solids: dict[int, Man]) -> dict[int, Man]:
    if name in HELD:
        solids = {c: s.transform(flat_rifle()) for c, s in solids.items()}
    lo = np.min([s.bounding_box()[:3] for s in solids.values()], axis=0)
    hi = np.max([s.bounding_box()[3:] for s in solids.values()], axis=0)
    move = (-(lo[0] + hi[0]) / 2, -(lo[1] + hi[1]) / 2, -lo[2])
    return {c: s.translate(move) for c, s in solids.items()}


def overhang_area(solid: Man) -> float:
    """Area (mm2) facing down more than 50 degrees from vertical, not counting what sits on the bed."""
    m = to_t(solid)
    n, c = m.face_normals[:, 2], m.triangles_center[:, 2]
    return round(float(m.area_faces[(n < -np.sin(np.radians(50))) & (c > 0.05)].sum()), 1)


def check(built: dict[str, dict[int, Man]]) -> dict:
    whole = {n: Man.batch_boolean(list(d.values()), m3.OpType.Add) for n, d in built.items()}
    bb = np.array([w.bounding_box() for w in whole.values()])
    lo, hi = bb[:, :3].min(axis=0), bb[:, 3:].max(axis=0)
    info = {"assembled_mm": [round(float(v), 2) for v in hi - lo], "height_in": round(float(hi[2] - lo[2]) / 25.4, 3),
            "pieces": {}, "assembled_overlap_mm3": {}, "snap_grip_mm": round(RIDGE - CLEAR, 2)}
    for name, solids in built.items():
        ready = print_ready(name, solids)
        full = Man.batch_boolean(list(ready.values()), m3.OpType.Add)
        b = full.bounding_box()
        info["pieces"][name] = {
            "print_size_mm": [round(b[i + 3] - b[i], 1) for i in range(3)],
            "colors": [COLOR_NAMES[c] for c in sorted(solids)],
            "one_solid_body": sum(abs(p.volume()) > 1e-4 for p in full.decompose()) == 1,   # skips rounding specks
            "watertight": all(to_t(s).is_watertight for s in ready.values()),
            "color_overlap_mm3": round(sum(s.volume() for s in solids.values()) - full.volume(), 3),
            "volume_cm3": round(full.volume() / 1000, 1),
            "overhang_mm2": overhang_area(full)}
    for a, b in itertools.combinations(whole, 2):
        info["assembled_overlap_mm3"][f"{a} / {b}"] = round((whole[a] ^ whole[b]).volume(), 4)
    return info


def as_parts(name: str, solids: dict[int, Man]) -> list[bambu3mf.Part]:
    return [bambu3mf.Part(f"{name} {COLOR_NAMES[c]}", to_t(s), c) for c, s in sorted(print_ready(name, solids).items())]


def render(groups: list[dict[int, Man]], path: Path, title: str, views, px_per_mm: float) -> None:
    rgb = printprep.hex_to_rgb(PALETTE)
    meshes = [(c, to_t(s)) for g in groups for c, s in g.items()]
    printprep.render_colored_faces(np.concatenate([m.triangles for _, m in meshes]),
                                   np.concatenate([np.tile(rgb[c - 1], (len(m.faces), 1)) for c, m in meshes]),
                                   path, title, views=views, px_per_mm=px_per_mm)


def fit_test(built: dict[str, dict[int, Man]]) -> list[bambu3mf.PlateObject]:
    """Small plate cut from the real pieces: neck plug + head socket, and hand grip + a bit of barrel."""
    cuts = {"neck plug": ("torso", box(-9, 9, -9, 9, Z_NECK - 3, 300)),
            "head socket": ("head", box(-20, 20, -10.8, 20, Z_NECK, Z_NECK + 16)),
            "hand grip": ("torso", box(-31, -20, -60, -40, Z_BASE + 137.6, Z_BASE + 146)),
            "barrel": ("rifle", rifle_frame(sg.box(30, 118, 70, 160), -5, 5))}
    out = []
    for i, (name, (piece, region)) in enumerate(cuts.items()):
        kept = {c: s ^ region for c, s in built[piece].items()}
        kept = {c: s for c, s in kept.items() if s.volume() > 0.05}
        if piece == "rifle":
            kept = {c: s.transform(flat_rifle()) for c, s in kept.items()}
        out.append(bambu3mf.PlateObject(name, as_parts(name, kept), (120 + 32 * i, 200), False))
    return out


def personalized_base(texts: dict[str, str], out: Path) -> int:
    try:
        solids = legs_base(texts)
    except ValueError as e:
        print(f"error: {e}")
        return 2
    lines = {n: texts.get(n, TEXTS[n][0]).strip() for n in TEXTS}
    slug = "-".join(re.findall(r"[A-Za-z0-9]+", unicodedata.normalize("NFKD", " ".join(lines.values())).encode("ascii", "ignore").decode())) or "plain"
    path = out / f"soldier-legs-base-{slug}.3mf"
    part = bambu3mf.PlateObject("legs-base", as_parts("legs-base", solids), (PLATE[0] / 2, PLATE[1] / 2), False)
    bambu3mf.write_plate([part], PALETTE, path, H3C)
    base = {c: s ^ box(-60, 60, -60, 60, 0, 30) for c, s in solids.items()}
    render([base], path.with_suffix(".png"), " / ".join(lines.values()), ((-20, "Front"), (160, "Back")), 8)
    info = check({"legs-base": solids})["pieces"]["legs-base"]
    print(json.dumps({"file": str(path), "text": lines, **info}, indent=2, ensure_ascii=False))
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="12 in snap-together toy soldier")
    ap.add_argument("--out", type=Path, default=Path("output/cad-soldier-figure"))
    for name, (default, *_) in TEXTS.items():
        ap.add_argument(f"--{name}", help=f"text on the {name} of the base instead of {default!r}; \"\" leaves it plain. "
                                          "With any of these, only the personalized legs + base is written")
    args = ap.parse_args(argv)
    out = args.out
    out.mkdir(parents=True, exist_ok=True)
    texts = {n: getattr(args, n) for n in TEXTS if getattr(args, n) is not None}
    if texts:
        return personalized_base(texts, out)
    built = pieces()
    info = check(built)
    objects = []
    for name, solids in built.items():
        parts = as_parts(name, solids)
        support = name in NEEDS_SUPPORT
        objects.append(bambu3mf.PlateObject(name, parts, PLATE_SPOTS[name], support))
        bambu3mf.write_plate([bambu3mf.PlateObject(name, parts, (PLATE[0] / 2, PLATE[1] / 2 + 30), support)],
                             PALETTE, out / f"soldier-{name}.3mf", H3C)
    bambu3mf.write_plate(objects, PALETTE, out / "soldier-all-pieces.3mf", H3C)

    options = pieces("female", "candy-cane")
    info["options"] = check(options)
    for name, label in (("head", "head-female"), ("candy-cane", "candy-cane")):
        bambu3mf.write_plate([bambu3mf.PlateObject(label, as_parts(name, options[name]), (PLATE[0] / 2, PLATE[1] / 2), False)],
                             PALETTE, out / f"soldier-{label}.3mf", H3C)
    bambu3mf.write_plate(fit_test(built), PALETTE, out / "fit-test.3mf", H3C)

    views = ((0, "Front"), (90, "Left side"), (180, "Back"), (-90, "Right side"))
    render(list(built.values()), out / "assembled.png", "Assembled, 12 in tall", views, 3)
    render(list(options.values()), out / "assembled-female-candy-cane.png", "Female head, candy cane", views, 3)
    gaps = {"legs-base": (0, 0, 0), "torso": (0, 0, 30), "head": (0, 0, 55), "hat": (0, 0, 80), "rifle": (-30, 0, 20)}
    render([{c: s.translate(gaps[n]) for c, s in d.items()} for n, d in built.items()], out / "exploded.png",
           "The five pieces", ((-25, "Front"), (150, "Back")), 3)
    (out / "report.json").write_text(json.dumps(info, indent=2))
    print(json.dumps(info, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
