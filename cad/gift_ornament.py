"""Stand-alone gift box color-in ornament, drawn as exact geometry (no tracing).

The ornament is the gift's own silhouette: a box with polka dots, a lid, a ribbon and a two-loop bow.
The hook hole goes through the bow's knot (top center, so it hangs level); the knot is solid black.
Every black line is exactly LW wide and every white space must hold a MARKER_D circle (checked).

Output (output/gift-ornament/): gift-lines.svg (raised black), gift-back.svg (white back with the hole),
gift.svg (both), gift-preview.png, report.json. Units: mm.

Run: python -m cad.gift_ornament [--line 1.2] [--out DIR]
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import shapely.geometry as sg
from shapely.affinity import scale
from shapely.ops import unary_union

LW = 1.2                    # black line width
MARKER_D = 1.0              # every white space must fit a 1 mm marker tip
HOLE_D = 5.0                # hook hole
# Box layout (mm, origin at the bottom center of the box, +y up)
BOX_W, BOX_H = 82.0, 58.0
LID_W, LID_H = 90.0, 15.0
RIBBON_W = 13.0
DOT_R = 4.5                 # polka dot outline radius (to the line's center)
TAIL_W0, TAIL_W1, TAIL_NOTCH = 7.0, 9.0, 3.5   # bow tail width at the knot and at the end, V-notch depth


def rrect(x0, y0, x1, y1, r):
    return sg.box(x0 + r, y0 + r, x1 - r, y1 - r).buffer(r, quad_segs=16)


def smooth(pts, rounds: int = 4, closed: bool = True):
    """Chaikin corner cutting for a soft hand-drawn curve."""
    p = np.asarray(pts, float)
    for _ in range(rounds):
        q = np.r_[p, p[:1]] if closed else p
        a, b = q[:-1], q[1:]
        p = np.empty((2 * len(a), 2))
        p[0::2], p[1::2] = 0.75 * a + 0.25 * b, 0.25 * a + 0.75 * b
    return p


def bow_tail(top, end, w0: float = TAIL_W0, w1: float = TAIL_W1, notch: float = TAIL_NOTCH):
    """A ribbon tail from under the knot (top) to `end`, widening a little, with a V-notch cut in the end."""
    p0, p1 = np.asarray(top, float), np.asarray(end, float)
    d = (p1 - p0) / np.linalg.norm(p1 - p0)
    n = np.array([-d[1], d[0]])
    a, b = p0 + n * w0 / 2, p0 - n * w0 / 2
    c, e = p1 - n * w1 / 2, p1 + n * w1 / 2
    v = p1 - d * notch                                         # the notch's inner point
    return sg.Polygon([tuple(a), tuple(b), tuple(c), tuple(v), tuple(e)])


def design():
    """Filled shapes, front to back, and the extra detail strokes. Returns (shapes, details, hole)."""
    box = rrect(-BOX_W / 2, 0, BOX_W / 2, BOX_H, 3)
    lid_y0 = BOX_H - 3
    lid = rrect(-LID_W / 2, lid_y0, LID_W / 2, lid_y0 + LID_H, 3)
    lid_top = lid_y0 + LID_H
    knot_c = (0.0, lid_top + 6.0)
    knot = rrect(knot_c[0] - 7.5, knot_c[1] - 6.5, knot_c[0] + 7.5, knot_c[1] + 6.5, 3.5)
    loop_l = sg.Polygon(smooth([(-5, lid_top + 2), (-14, lid_top - 1), (-30, lid_top + 1), (-38, lid_top + 9),
                                (-36, lid_top + 20), (-26, lid_top + 25), (-14, lid_top + 19), (-5, lid_top + 11)]))
    loop_r = scale(loop_l, -1, 1, origin=(0, 0))
    # folds inside each loop (a curve from the knot toward the loop's tip)
    fold_l = sg.LineString(smooth([(-8, lid_top + 6), (-18, lid_top + 9), (-28, lid_top + 12), (-33, lid_top + 13)],
                                  closed=False))
    fold_r = scale(fold_l, -1, 1, origin=(0, 0))
    ribbon = sg.box(-RIBBON_W / 2, 0, RIBBON_W / 2, lid_top)
    tail_l = bow_tail((-3.0, lid_top + 1.0), (-19.0, lid_y0 - 11.0))
    tail_r = scale(tail_l, -1, 1, origin=(0, 0))
    # polka dots on the box panels either side of the ribbon (centers chosen to keep >= 2 mm clear of lines)
    dots_xy = [(-30, 44), (-15, 34), (-31, 22), (-16, 12), (-30, 7),
               (30, 44), (15, 34), (31, 22), (16, 12), (30, 7)]
    dots = [sg.Point(c).buffer(DOT_R, quad_segs=32) for c in dots_xy]
    lid_dots = [sg.Point(c).buffer(3.4, quad_segs=32) for c in ((-30, lid_y0 + LID_H / 2), (30, lid_y0 + LID_H / 2))]
    hole = sg.Point(knot_c).buffer(HOLE_D / 2, quad_segs=32)
    # front-to-back order: what's in front hides the outlines behind it
    shapes = [("knot", knot), ("loop_l", loop_l), ("loop_r", loop_r), ("tail_l", tail_l), ("tail_r", tail_r),
              ("lid", lid), ("box", box)]
    details = [("ribbon", ribbon), ("fold_l", fold_l), ("fold_r", fold_r)] + \
              [(f"dot{i}", d) for i, d in enumerate(dots + lid_dots)]
    return shapes, details, hole


def build(lw: float = LW):
    shapes, details, hole = design()
    half = lw / 2
    silhouette = unary_union([s for _, s in shapes])
    # small enclosed nooks between the bow loops, knot and lid: fill them (solid black, like a shadow)
    nooks = [sg.Polygon(r) for r in getattr(silhouette, "interiors", []) if sg.Polygon(r).area < 20]
    silhouette = sg.Polygon(silhouette.exterior, [r for r in silhouette.interiors if sg.Polygon(r).area >= 20])
    back = silhouette.buffer(half, quad_segs=16).difference(hole)
    lines, covered = [], sg.Polygon()
    for name, s in shapes:                                     # front to back
        edge = s.exterior.buffer(half, quad_segs=16).difference(covered)
        lines.append(edge)
        if name == "knot":
            lines.append(s)                                    # solid black knot around the hook hole
        covered = covered.union(s.buffer(-half))
    front_of_box = unary_union([s for n, s in shapes if n in ("knot", "loop_l", "loop_r", "tail_l", "tail_r")])
    hidden = front_of_box.buffer(-half)
    for name, d in details:
        if name == "ribbon":
            # ribbon edges run down the lid and the box, behind the bow
            edges = unary_union([sg.LineString([(x, 0), (x, d.bounds[3])]) for x in (-RIBBON_W / 2, RIBBON_W / 2)])
            g = edges.buffer(half, cap_style="flat").intersection(unary_union([s for n, s in shapes
                                                                               if n in ("lid", "box")]))
            lines.append(g.difference(front_of_box.buffer(-half)))
        elif name.startswith("fold"):
            lines.append(d.buffer(half, quad_segs=12))
        else:
            lines.append(d.exterior.buffer(half, quad_segs=24).difference(hidden))   # dots hide behind the bow
    lines = unary_union([*lines, *[n.buffer(half) for n in nooks]]).intersection(back)
    return back, lines


def check(back, lines, marker: float = MARKER_D, lw: float = LW) -> dict:
    from cad.ornament_svg import verify

    v = verify(back, lines, marker, lw)
    x0, y0, x1, y1 = back.bounds
    holes = sorted((sg.Polygon(r).area for r in back.interiors), reverse=True)
    hole_d = 2 * np.sqrt(holes[0] / np.pi) if holes else None
    return {"size_mm": [round(x1 - x0, 1), round(y1 - y0, 1)], "line_mm": lw, "marker_mm": marker,
            "hole_mm": round(hole_d, 2) if hole_d else None, "openings_in_back": len(holes), **v}


def preview(back, lines, path: Path):
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    from cad.coloring_ornaments import _patches

    x0, y0, x1, y1 = back.bounds
    fig = plt.figure(figsize=((x1 - x0 + 16) / 14, (y1 - y0 + 16) / 14), dpi=120, facecolor="#B98A5A")
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(x0 - 8, x1 + 8)
    ax.set_ylim(y0 - 8, y1 + 8)
    ax.set_aspect("equal")
    ax.axis("off")
    from shapely.affinity import translate

    for p in _patches(translate(back, 1.0, -1.0), color="black", alpha=0.25, lw=0):
        ax.add_patch(p)
    for p in _patches(back, color="#F4F4F0", lw=0):
        ax.add_patch(p)
    for p in _patches(lines, color="#1C1C1C", lw=0):
        ax.add_patch(p)
    fig.savefig(path, facecolor=fig.get_facecolor())
    plt.close(fig)


def model_3d(back, lines, out: Path) -> dict:
    """Printable model like the reference ornaments: white back (slot 1) with the black lines raised on top
    (slot 2). Writes gift.3mf (two filaments), gift-back.stl, gift-lines.stl and a 3D render."""
    import numpy as np
    import trimesh

    from cad.coloring_ornaments import BACK_T, BLACK, LINE_T, WHITE
    from cad.ornament_trace import build as extrude_parts
    from meshy3d import bambu3mf, printprep

    parts = extrude_parts(back, lines)
    bambu3mf.write([bambu3mf.Part(n, m, s) for s, n, m in parts], [WHITE, BLACK], out / "gift.3mf",
                   name="gift ornament")
    for s, n, m in parts:
        m.export(out / ("gift-back.stl" if s == 1 else "gift-lines.stl"))
    inter = trimesh.boolean.intersection([parts[0][2], parts[1][2]], engine="manifold")
    allm = trimesh.util.concatenate([m for _, _, m in parts])
    # render: stand it up facing the camera, front view and an angled view
    stand = trimesh.transformations.rotation_matrix(np.pi / 2, [1, 0, 0])
    rgb = printprep.hex_to_rgb([WHITE, BLACK])
    tri = np.concatenate([m.copy().apply_transform(stand).triangles for _, _, m in parts])
    cols = np.concatenate([np.tile(rgb[s - 1], (len(m.faces), 1)) for s, _, m in parts])
    printprep.render_colored_faces(tri, cols, out / "gift-3d.png", "Gift ornament",
                                   views=((0, "Front"), (-35, "Angled")), px_per_mm=6)
    return {"extents_mm": [round(float(v), 2) for v in allm.extents],
            "back_mm": BACK_T, "lines_raised_mm": LINE_T,
            "watertight": {n: bool(m.is_watertight) for _, n, m in parts},
            "overlap_mm3": round(float(inter.volume), 4) if len(inter.faces) else 0.0,
            "volume_cm3": {n: round(float(m.volume) / 1000, 2) for _, n, m in parts}}


def main(argv: list[str] | None = None) -> int:
    from shapely.affinity import translate

    from cad.ornament_svg import svg

    ap = argparse.ArgumentParser(description="Stand-alone gift box color-in ornament")
    ap.add_argument("--line", type=float, default=LW)
    ap.add_argument("--out", type=Path, default=Path("output/gift-ornament"))
    args = ap.parse_args(argv)
    back, lines = build(args.line)
    info = check(back, lines, MARKER_D, args.line)
    x0, y0, x1, y1 = back.bounds
    back, lines = translate(back, -x0, -y0), translate(lines, -x0, -y0)       # SVG origin at the corner
    w, h = x1 - x0, y1 - y0
    out = args.out
    out.mkdir(parents=True, exist_ok=True)
    (out / "gift-lines.svg").write_text(svg([("lines", lines, "#000000")], w, h))
    (out / "gift-back.svg").write_text(svg([("back", back, "#000000")], w, h))
    (out / "gift.svg").write_text(svg([("back", back, "#DDDDDD"), ("lines", lines, "#000000")], w, h))
    preview(back, lines, out / "gift-preview.png")
    info["model"] = model_3d(back, lines, out)
    (out / "report.json").write_text(json.dumps(info, indent=2))
    print(json.dumps(info, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
