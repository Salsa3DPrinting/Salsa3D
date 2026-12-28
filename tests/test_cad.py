"""Bambu multi-part 3MF writer and the parametric isolator model."""

import json
import zipfile

import numpy as np
import pytest
import trimesh

from meshy3d import bambu3mf


def test_bambu3mf_round_trip(tmp_path):
    a = trimesh.creation.box(extents=[20, 10, 30])
    b = trimesh.creation.box(extents=[4, 4, 4])
    b.apply_translation([0, -7, 10])  # touches a's front face
    path = bambu3mf.write([bambu3mf.Part("body", a, 1), bambu3mf.Part("button", b, 3)],
                          ["#222222", "#FFFFFF", "#FF0000"], tmp_path / "m.3mf", name="demo")
    parts = bambu3mf.read_parts(path)
    assert [(p["name"], p["filament"]) for p in parts] == [("body", 1), ("button", 3)]
    assert all(p["mesh"].is_watertight for p in parts)
    allv = np.vstack([p["mesh"].vertices for p in parts])
    assert allv[:, 2].min() == pytest.approx(0)  # placed on the bed
    np.testing.assert_allclose(allv.max(axis=0) - allv.min(axis=0), [20, 14, 30], atol=1e-4)  # button spans y -9..-5
    with zipfile.ZipFile(path) as z:
        settings = json.loads(z.read("Metadata/project_settings.config"))
        root = z.read("3D/3dmodel.model").decode()
    assert settings["filament_colour"] == ["#222222FF", "#FFFFFFFF", "#FF0000FF"]
    assert root.count("<component ") == 2
    # Standard 3MF readers see the geometry too.
    assert trimesh.load(path).extents[2] == pytest.approx(30)


def test_bambu3mf_rejects_bad_filament(tmp_path):
    with pytest.raises(ValueError, match="filament 4"):
        bambu3mf.write([bambu3mf.Part("x", trimesh.creation.box(), 4)], ["#000000"], tmp_path / "x.3mf")


def test_isolator_builds_clean():
    from cad import isolator

    parts = isolator.build()
    report = isolator.check(parts)
    assert report["overlaps_mm3"] == {}
    assert all(p["watertight"] for p in report["parts"].values())
    assert report["extents_mm"][2] == pytest.approx(isolator.HEIGHT)
    assert {p.filament for p in parts} == set(range(1, 9))
    combined = isolator.union([p.mesh for p in parts])
    assert combined.is_watertight and len(combined.split(only_watertight=False)) == 1


def test_repaint_changes_only_codes_and_palette(tmp_path):
    box = trimesh.creation.box(extents=[10, 10, 10])
    src = bambu3mf.write([bambu3mf.Part("b", box, 1, paint=["4"] * 12)], ["#111111", "#222222"], tmp_path / "a.3mf")
    new = ["8"] * 6 + [""] * 6
    dst = bambu3mf.repaint(src, tmp_path / "b.3mf", new, ["#AABBCC", "#222222"])
    mesh, codes, palette = bambu3mf.read_painted(dst)
    assert codes == new and palette == ["#AABBCC", "#222222"]
    orig, _, _ = bambu3mf.read_painted(src)
    np.testing.assert_array_equal(mesh.vertices, orig.vertices)
    np.testing.assert_array_equal(mesh.faces, orig.faces)
    with pytest.raises(ValueError, match="codes for 12"):
        bambu3mf.repaint(src, tmp_path / "c.3mf", ["4"] * 3)


def test_figure_base_fills_floating_feature_and_keeps_paint(tmp_path):
    from cad import figure_base

    body = trimesh.creation.box(extents=[10, 10, 30])
    body.apply_translation([0, 0, 15])
    arm = trimesh.creation.box(extents=[4, 4, 20])  # hangs 2 mm above the bottom, beside the body
    arm.apply_translation([9, 0, 12])
    bridge = trimesh.creation.box(extents=[6, 4, 4])
    bridge.apply_translation([6, 0, 20])
    fig = trimesh.boolean.union([body, arm, bridge], engine="manifold")
    paint = ["8"] * len(fig.faces)
    src = bambu3mf.write([bambu3mf.Part("fig", fig, 1, paint=paint)], ["#FF0000", "#00FF00"], tmp_path / "f.3mf")

    parts, info = figure_base.build(src, total_mm=40, base_mm=5, cell_mm=0.5)
    fig_part, base_part = parts
    assert fig_part.paint == paint and base_part.filament == 3
    assert info["total_height_mm"] == pytest.approx(40)
    assert len(info["pedestals"]) == 1 and info["pedestals"][0]["gap_mm"] == pytest.approx(2 * 35 / 30, abs=0.3)
    assert base_part.mesh.is_watertight
    assert fig_part.mesh.bounds[0][2] == pytest.approx(5)


def test_repaint_moves_only_given_vertices(tmp_path):
    box = trimesh.creation.box(extents=[10, 10, 10])
    src = bambu3mf.write([bambu3mf.Part("b", box, 1, paint=["4"] * 12)], ["#111111"], tmp_path / "a.3mf")
    orig, codes, _ = bambu3mf.read_painted(src)
    dst = bambu3mf.repaint(src, tmp_path / "b.3mf", codes, moved={0: (1.5, 2.5, 3.5)})
    mesh, _, _ = bambu3mf.read_painted(dst)
    np.testing.assert_allclose(mesh.vertices[0], [1.5, 2.5, 3.5])
    np.testing.assert_array_equal(mesh.vertices[1:], orig.vertices[1:])
    with pytest.raises(ValueError, match="out of range"):
        bambu3mf.repaint(src, tmp_path / "c.3mf", codes, moved={99: (0, 0, 0)})


def test_name_tag_builds_clean():
    from cad import name_tag
    from cad.pixelfont import text_pixels

    parts, layout = name_tag.build("M. Rodriguez", "Room 14")
    assert all(layout[k] for k in ("text_inside_rim", "creeper_inside_rim", "text_clear_of_hole",
                                   "text_clear_of_creeper"))
    report = name_tag.check(parts)
    assert report["overlaps_mm3"] == {}
    assert all(p["watertight"] for p in report["parts"].values())
    assert report["extents_mm"] == pytest.approx([63.5, 63.5, 2.0], abs=1e-3)
    with pytest.raises(ValueError, match="no glyph"):
        text_pixels("Zoë")


def test_rack_mount_fits_pc_and_rack():
    from cad import rack_mount_10in as r

    body, info = r.build()
    assert body.is_watertight and len(body.split(only_watertight=False)) == 1
    assert info["tray_fits_rail_opening"]
    lo, hi = info["slot_center_range_mm"]
    assert lo <= 233.0 and hi >= 241.0  # user's rack measured ~237 mm center-to-center
    for dev in (r.pc_dummy(), r.kvm_dummy()):
        inter = trimesh.boolean.intersection([body, dev], engine="manifold")
        assert (inter.volume if len(inter.faces) else 0) < 1e-3
    # The two windows sit side by side inside the rails, with a wall between them.
    lay = r.layout()
    # Zip-tie slots go through the floor behind the JetKVM; the floor next to them is solid.
    kmid, fz = sum(lay["kvm"]) / 2, r.floor_top() - r.FLOOR_T / 2
    holes = [[kmid + s * r.TIE_SPAN / 2, r.TIE_Y, fz] for s in (-1, 1)]
    assert not body.contains(holes).any() and body.contains([[kmid, r.TIE_Y, fz]]).all()
    assert r.TIE_Y - r.TIE_L / 2 > r.KVM_D - r.KVM_HEAD_D
    assert lay["kvm"][0] - lay["pc"][1] >= 10 and -r.OPENING_W / 2 < lay["outer"][0] and lay["outer"][1] < r.OPENING_W / 2
    assert body.extents == pytest.approx([254.0, 112.0, 88.11], abs=0.01)
    # Rounded faceplate corners: the old sharp corners are gone, the edges are not.
    x1, z0, z1 = r.PANEL_W / 2, 0.79 / 2, 0.79 / 2 + r.PANEL_H
    probes = [[x1 - 0.3, 1.0, z0 + 0.3], [-x1 + 0.3, 1.0, z1 - 0.3], [x1 - 0.3, 1.0, 44.0]]
    assert body.contains(probes).tolist() == [False, False, True]


def test_soldier_puzzle_fits_and_prints(tmp_path):
    from shapely.ops import unary_union

    from cad import puzzle_soldier as ps
    from meshy3d import bambu3mf

    parts, info, pieces = ps.build()
    assert info["piece_count"] == 8
    assert all(p.mesh.is_watertight for p in parts)
    allm = trimesh.util.concatenate([p.mesh for p in parts])
    assert allm.extents[0] <= ps.PLATE and allm.extents[1] <= ps.PLATE
    for i, a in enumerate(parts):  # no two filaments share volume
        for b in parts[i + 1:]:
            inter = trimesh.boolean.intersection([a.mesh, b.mesh], engine="manifold")
            assert (inter.volume if len(inter.faces) else 0) < 1e-3, (a.name, b.name)
    # Every piece fits its spot with clearance and stays clear of the other pieces' spots.
    for p in pieces:
        o = ps.piece_outline(p["shape"])
        assert p["shape"].buffer(-ps.CLEAR + 1e-6).contains(o)
    outlines = [ps.piece_outline(p["shape"]) for p in pieces]
    assert ps.overlaps(outlines) == 0
    assert unary_union([p["shape"] for p in pieces]).bounds[3] == pytest.approx(ps.HEIGHT)
    assert info["board_wall_area_thinner_than_3mm_mm2"] < 10  # only small corner notches
    path = tmp_path / "puzzle.3mf"
    bambu3mf.write(parts, ps.PALETTE, path)
    back = bambu3mf.read_parts(path)
    assert sorted(p["filament"] for p in back) == list(range(1, 9))
    assert sum(len(p["mesh"].faces) for p in back) == sum(len(p.mesh.faces) for p in parts)


def test_wizard_staff_segments_join_and_clear_the_pvc():
    from cad import wizard_staff as w

    a, b = w.shaft_segment(0), w.shaft_segment(1)
    for m in (a, b):
        assert m.is_watertight and len(m.split(only_watertight=False)) == 1
        assert m.extents[2] <= w.MAX_PRINT_H
    inter = trimesh.boolean.intersection([a, b], engine="manifold")
    assert (inter.volume if len(inter.faces) else 0) < 1e-3          # spigot fits its socket
    pipe = w.cyl(w.PVC_OD / 2, w.FOOT_T + 1, w.joints()[2] - 1)
    assert (w.to_m(a) ^ pipe).volume() + (w.to_m(b) ^ pipe).volume() < 1e-3
    assert a.contains([[0, 0, w.FOOT_T / 2]]).all()                   # closed foot hides the pipe
    assert w.min_wall() >= 6.0
    assert w.joints()[-1] + w.HEAD_H == pytest.approx(w.TOTAL_H)


def test_rack_sign_drawer_fits_and_prints():
    from cad import rack_sign_drawer as d

    fr = d.frame()
    parts, info = d.drawer("Salsa", "Homelab")
    assert fr.is_watertight and all(m.is_watertight for _, m in parts)
    assert fr.extents[2] == pytest.approx(d.U - 0.79, abs=0.01) and fr.extents[0] == pytest.approx(254.0)
    assert info["sleeve_fits_between_rails"] and info["text_inside_plate"] and info["text_clear_of_pull_mm"] > 2
    drawer = d.union([m for _, m in parts])
    inter = trimesh.boolean.intersection([fr, drawer], engine="manifold")
    assert (inter.volume if len(inter.faces) else 0) < 1e-3
    # Flat bottom: the drawer's lowest faces are all at one height (prints upright, no support).
    assert d.overhang(drawer.copy().apply_translation([0, 0, -drawer.bounds[0][2]])) < 300


def test_ornament_trace_makes_a_printable_color_in_ornament(tmp_path):
    from PIL import Image, ImageDraw

    from cad import ornament_trace as ot
    from cad.coloring_ornaments import check

    im = Image.new("L", (600, 760), 255)
    d = ImageDraw.Draw(im)
    d.ellipse((40, 150, 560, 670), outline=0, width=14)          # ball rim
    d.rectangle((250, 100, 350, 160), outline=0, width=10)        # cap
    d.ellipse((270, 30, 330, 100), outline=0, width=10)           # hanging ring
    d.line((300, 200, 300, 620), fill=0, width=10)                # a stripe across the ball
    d.ellipse((150, 380, 170, 400), outline=0, width=6)           # a ring too small for a marker
    path = tmp_path / "art.png"
    im.save(path)
    back, lines, info = ot.trace(path)
    assert back.bounds[2] - back.bounds[0] == pytest.approx(ot.BODY_D, abs=0.2)
    assert info["hanging_hole_mm"] and info["small_spaces_filled"] >= 1
    assert check(back, lines)["too_small"] == []
    assert all(m.is_watertight for _, _, m in ot.build(back, lines))


def test_ornament_fixes_draw_colorable_shapes():
    from PIL import Image

    from cad.ornament_fixes import FIXES

    blank = Image.new("L", (896, 1200), 255)
    for name, fix in FIXES.items():
        out = fix(blank)
        assert out.size == blank.size and 0 < (np.asarray(out) < 128).mean() < 0.2, name


def test_ornament_svg_is_sized_in_mm(tmp_path):
    import xml.etree.ElementTree as ET

    from PIL import Image, ImageDraw

    from cad import ornament_svg as osvg

    im = Image.new("L", (600, 760), 255)
    d = ImageDraw.Draw(im)
    d.ellipse((40, 150, 560, 670), outline=0, width=14)
    d.ellipse((270, 30, 330, 100), outline=0, width=10)
    d.line((270, 95, 300, 152), fill=0, width=10)
    png = tmp_path / "x.png"
    im.save(png)
    back, lines, w, h = osvg.vectorize(png, "x")
    assert w == pytest.approx(osvg.BODY_D, abs=0.1) and not lines.is_empty and back.area > lines.area
    root = ET.fromstring(osvg.svg([("lines", lines, "#000")], w, h))
    assert root.get("width") == f"{w:.3f}mm" and root.get("viewBox") == f"0 0 {w:.3f} {h:.3f}"


def test_find_circles_spots_outlined_dots():
    from PIL import Image, ImageDraw

    from cad import ornament_svg as osvg

    im = Image.new("1", (400, 300), 0)
    d = ImageDraw.Draw(im)
    for cx, cy in ((80, 80), (200, 150), (320, 220)):
        d.ellipse((cx - 30, cy - 30, cx + 30, cy + 30), outline=1, width=1)
    d.line((0, 270, 399, 270), fill=1)                                 # a straight line is not a circle
    found = osvg.find_circles(np.asarray(im, dtype=bool), mm_per_px=0.08, r_mm=(2.0, 2.8))
    assert len(found) == 3
    for cy, cx, r in found:
        assert abs(r - 30) < 3


def test_gift_ornament_follows_the_coloring_rules():
    from cad import gift_ornament as g

    back, lines = g.build()
    info = g.check(back, lines)
    assert info["spaces_too_small_for_marker"] == 0 and info["line_parts_thinner_than_min"] == 0
    assert info["openings_in_back"] == 1 and info["hole_mm"] == pytest.approx(g.HOLE_D, abs=0.05)
    assert 85 < info["size_mm"][0] < 100
    from cad.ornament_trace import build as extrude_parts

    parts = extrude_parts(back, lines)
    assert all(m.is_watertight for _, _, m in parts)
    assert trimesh.util.concatenate([m for _, _, m in parts]).extents[2] == pytest.approx(1.4, abs=0.01)


def test_bambu3mf_plate_with_several_objects(tmp_path):
    box = trimesh.creation.box(extents=[10, 10, 10])
    objs = [bambu3mf.PlateObject("a", [bambu3mf.Part("a1", box, 1), bambu3mf.Part("a2", box, 2)], (50, 60), True),
            bambu3mf.PlateObject("b", [bambu3mf.Part("b1", box, 2)], (100, 60))]
    path = bambu3mf.write_plate(objs, ["#111111", "#222222"], tmp_path / "p.3mf", {"printer_model": "X"})
    assert [(p["name"], p["filament"]) for p in bambu3mf.read_parts(path)] == [("a1", 1), ("a2", 2), ("b1", 2)]
    with zipfile.ZipFile(path) as z:
        root = z.read("3D/3dmodel.model").decode()
        cfg = z.read("Metadata/model_settings.config").decode()
        assert json.loads(z.read("Metadata/project_settings.config"))["printer_model"] == "X"
    assert root.count("<item ") == 2 and " 50 60 0" in root and " 100 60 0" in root
    assert cfg.count("<model_instance>") == 2 and cfg.count('key="enable_support" value="1"') == 1


@pytest.fixture(scope="module")
def soldier():
    from cad import soldier_figure

    return soldier_figure, soldier_figure.pieces()


def test_soldier_figure_is_one_foot_tall_in_five_clean_pieces(soldier):
    s, built = soldier
    info = s.check(built)
    assert list(built) == ["hat", "head", "torso", "legs-base", "rifle"]
    assert info["assembled_mm"][2] == pytest.approx(304.8, abs=0.01)
    assert all(p["one_solid_body"] and p["watertight"] and abs(p["color_overlap_mm3"]) < 0.02
               for p in info["pieces"].values())
    assert max(info["assembled_overlap_mm3"].values()) < 0.001
    objs = [(s.print_ready(n, d), s.PLATE_SPOTS[n]) for n, d in built.items()]
    boxes = []
    for solids, (cx, cy) in objs:
        bb = np.array([m.bounding_box() for m in solids.values()])
        boxes.append((bb[:, 0].min() + cx, bb[:, 1].min() + cy, bb[:, 3].max() + cx, bb[:, 4].max() + cy))
    assert all(b[0] > 0 and b[1] > 0 and b[2] < s.PLATE[0] and b[3] < s.PLATE[1] for b in boxes)
    for i, a in enumerate(boxes):
        for b in boxes[i + 1:]:
            assert a[2] < b[0] or b[2] < a[0] or a[3] < b[1] or b[3] < a[1]


def test_soldier_figure_joints_snap(soldier):
    s, built = soldier
    whole = {n: s.Man.batch_boolean(list(d.values()), s.m3.OpType.Add) for n, d in built.items()}
    for upper, lower in (("hat", "head"), ("head", "torso"), ("torso", "legs-base")):
        half_in = whole[upper].translate((0, 0, 5)) ^ whole[lower]     # only the two snap ridges touch
        ridges = half_in.decompose()
        assert len(ridges) == 2
        for r in ridges:
            bb = r.bounding_box()
            assert bb[3] - bb[0] == pytest.approx(s.RIDGE - s.CLEAR, abs=0.01)
        # turned around, the key keeps it from going in
        turned = whole[upper].rotate((0, 0, 180)).translate((0, 0, 5)) ^ whole[lower]
        assert turned.volume() > half_in.volume() + 5
    # The barrel swings sideways into the hand: blocked by the ridges just before home, clear further out.
    rest = whole["torso"] + whole["legs-base"]
    o = tuple(s.RIFLE_O)
    swing = lambda deg: (whole["rifle"].translate(tuple(-s.RIFLE_O)).rotate((0, deg, 0)).translate(o) ^ rest).volume()
    assert swing(0) < 0.001 and swing(0.25) > 0.5 and swing(1.0) < 0.1


def test_soldier_figure_options_fit_the_same_pieces(soldier):
    s, _ = soldier
    built = s.pieces("female", "candy-cane")
    info = s.check(built)
    assert list(built) == ["hat", "head", "torso", "legs-base", "candy-cane"]
    assert info["assembled_mm"][2] == pytest.approx(304.8, abs=0.01)
    assert all(p["one_solid_body"] and p["watertight"] and abs(p["color_overlap_mm3"]) < 0.02
               for p in info["pieces"].values())
    assert max(info["assembled_overlap_mm3"].values()) < 0.001
    # the cane clicks into the hand the same way the rifle does
    rest = s.Man.batch_boolean([m for n in ("torso", "legs-base") for m in built[n].values()], s.m3.OpType.Add)
    cane = s.Man.batch_boolean(list(built["candy-cane"].values()), s.m3.OpType.Add)
    swing = lambda deg: (cane.translate(tuple(-s.RIFLE_O)).rotate((0, deg, 0)).translate(tuple(s.RIFLE_O)) ^ rest).volume()
    assert swing(0) < 0.001 and swing(0.25) > 0.5 and swing(1.0) < 0.1


def test_soldier_viewer_geometry_keeps_shape_and_drops_hidden_faces():
    from cad import soldier_viewer as v

    data = v.build()
    assert set(data["groups"]) == {"body", "male", "female", "rifle", "candy-cane"}
    pts = {n: np.vstack([v.unpack(m)[0] for m in g.values()]) for n, g in data["groups"].items()}
    assert pts["body"][:, 2].min() == pytest.approx(0, abs=0.01) and pts["body"][:, 2].max() == pytest.approx(304.8, abs=0.01)
    assert sum(len(v.unpack(m)[1]) for g in data["groups"].values() for m in g.values()) < 40000


def test_soldier_base_takes_personal_text(soldier, tmp_path):
    s, built = soldier
    texts = {"front": "José & Mía", "top": "", "back": "Merry Christmas \u2665"}
    base = s.legs_base(texts)
    info = s.check({"legs-base": base})["pieces"]["legs-base"]
    assert info["one_solid_body"] and info["watertight"] and abs(info["color_overlap_mm3"]) < 0.02
    top = lambda d: (d[s.BLACK] ^ s.box(-30, 30, -45, -20.5, s.Z_BASE + 0.1, s.Z_BASE + 5)).volume()
    assert top(base) == 0 and top(built["legs-base"]) > 10
    for _, em, width in s.TEXTS.values():
        x0, _, x1, _ = s.text_shape("W" * 5, em, width).bounds
        assert x1 - x0 <= width + 0.01 and -x0 == pytest.approx(x1)
        with pytest.raises(ValueError, match="too long"):
            s.text_shape("W" * 20, em, width)
    with pytest.raises(ValueError, match="no letter shape"):
        s.text_shape("\u2603", 9, 60)
    assert s.main(["--out", str(tmp_path), "--front", "ANA", "--back", ""]) == 0
    assert [f.name for f in tmp_path.glob("*.3mf")] == ["soldier-legs-base-ANA-2024.3mf"]
