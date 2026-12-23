"""Merge the glue-in face parts of the "Squishy Dumpling Clicker" 3MF into the dumpling body.

The source project (multipart, no AMS) prints eyes, pupils, cheeks and mouth lying flat on their own plates.
This seats each part back in its pocket (rigid point-to-plane fit against the pocket walls), widens it by
a hair to close the glue clearance, trims it to the body, and writes a Bambu Studio project with one
multi-filament dumpling object. The body mesh and the three basket pieces are copied unchanged.

    python -m cad.dumpling_merge SOURCE.3mf [--out output/cad-dumpling]
"""

from __future__ import annotations

import argparse
import io
import json
import re
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import trimesh
from lxml import etree
from PIL import Image
from scipy.spatial import cKDTree
from scipy.spatial.transform import Rotation

CORE = "{http://schemas.microsoft.com/3dmanufacturing/core/2015/02}"
BODY = 14  # object ids in the source project
BASKET = (2, 20, 22)
# name: (source object id, host pocket, filament slot, clearance to close in mm)
FACE = {
    "Eye right": (6, "body", 2, 0.10),
    "Eye left": (12, "body", 2, 0.10),
    "Cheek right": (10, "body", 3, 0.20),
    "Cheek left": (18, "body", 3, 0.20),
    "Mouth": (16, "body", 2, 0.10),
    "Pupil right": (4, "Eye right", 1, 0.10),
    "Pupil left": (8, "Eye left", 1, 0.10),
}
PLATE_PITCH = 256 * 1.2
SEAT_DROP = 1.3  # the stored assembly centers sit this much above the pockets


def read_mesh(data: bytes) -> trimesh.Trimesh:
    root = etree.fromstring(data, etree.XMLParser(huge_tree=True))
    v = np.array([[float(e.get(a)) for a in "xyz"] for e in root.iter(CORE + "vertex")])
    f = np.array([[int(e.get(a)) for a in ("v1", "v2", "v3")] for e in root.iter(CORE + "triangle")])
    return trimesh.Trimesh(v, f, process=False)


def pocket_axis(host: trimesh.Trimesh, center: np.ndarray, radius: float = 3.4) -> np.ndarray:
    """Outward normal of the largest flat face (the pocket floor) near center."""
    near = np.linalg.norm(host.triangles_center - center, axis=1) < radius
    n, w = host.face_normals[near], host.area_faces[near]
    out = center / np.linalg.norm(center)
    picks = n[np.random.default_rng(1).choice(len(n), 400)]
    best = max((q for q in picks if q @ out > 0.3), key=lambda q: w[n @ q > 0.9995].sum())
    flat = n @ best > 0.9995
    axis = (n[flat] * w[flat, None]).sum(0)
    return axis / np.linalg.norm(axis)


def seat(part: trimesh.Trimesh, host: trimesh.Trimesh, axis: np.ndarray, center: np.ndarray):
    """Fit part (its +Z facing out along axis) to the host faces that oppose it. Returns 4x4, match, gaps."""
    near = np.linalg.norm(host.triangles_center - center, axis=1) < 6
    p, q = host.triangles_center[near], host.face_normals[near]
    pick = np.random.default_rng(0).choice(len(part.faces), 6000, p=part.area_faces / part.area)
    c, n = part.triangles_center[pick], part.face_normals[pick]
    cross = np.cross([0, 0, 1.0], axis)
    s = np.linalg.norm(cross)
    r = Rotation.from_rotvec(cross / s * np.arctan2(s, axis[2]))
    t = np.array(center, float)
    tree = cKDTree(p)
    for it in range(80):
        x, xn = r.apply(c) + t, r.apply(n)
        d, i = tree.query(x, k=12, distance_upper_bound=max(0.25, 0.93**it))
        good = np.isfinite(d)
        i = np.where(good, i, 0)
        ok = good & (np.einsum("nkc,nc->nk", q[i], xn) < -0.8)
        has = ok.any(1)
        if has.sum() < 50:
            raise ValueError("part does not reach its pocket")
        j = i[np.arange(len(x)), ok.argmax(1)][has]
        gap = ((p[j] - x[has]) * q[j]).sum(1)
        a = np.c_[np.cross(x[has] - t, q[j]), q[j]]
        step = np.linalg.solve(a.T @ a + np.eye(6) * 1e-3 * len(a), a.T @ gap)
        r, t = Rotation.from_rotvec(step[:3]) * r, t + step[3:]
    m = np.eye(4)
    m[:3, :3], m[:3, 3] = r.as_matrix(), t
    return m, float(has.mean()), np.abs(gap)


def widen(mesh: trimesh.Trimesh, axis: np.ndarray, by: float) -> trimesh.Trimesh:
    """Grow sideways and backwards by `by`, leaving the visible front (along axis) where it is."""
    n = mesh.vertex_normals.copy()
    n -= np.outer(np.clip(n @ axis, 0, None), axis)
    return trimesh.Trimesh(mesh.vertices + n * by, mesh.faces, process=False)


def subtract(a: trimesh.Trimesh, *b: trimesh.Trimesh) -> trimesh.Trimesh:
    m = trimesh.boolean.difference([a, *b], engine="manifold")
    parts = m.split(only_watertight=True)
    return max(parts, key=lambda x: x.volume)  # drop boolean slivers


def build(objects: dict[int, trimesh.Trimesh], offsets: dict[int, np.ndarray]):
    body = objects[BODY]
    seated, axes, info = {}, {}, {}
    for name, (oid, host, _, _) in FACE.items():
        if host == "body":
            center, h = offsets[oid] - [0, 0, SEAT_DROP], body
            axis = pocket_axis(body, center)
        else:
            center, h, axis = offsets[oid], seated[host], axes[host]
        m, match, gap = seat(objects[oid], h, axis, center)
        seated[name] = objects[oid].copy().apply_transform(m)
        axes[name] = m[:3, 2]
        info[name] = {"pocket_match": round(match, 3), "original_gap_mm_median": round(float(np.median(gap)), 3)}
    parts = {}
    for name, (_, host, _, by) in FACE.items():
        src = seated[name]
        if host == "body":
            wide = widen(src, axes[name], by)
            pupil = next((k for k, v in FACE.items() if v[1] == name), None)
            if pupil:  # keep the pupil hole as it is; the pupil grows into it instead
                hole = cKDTree(seated[pupil].vertices).query(src.vertices)[0] < 0.25
                wide.vertices = np.where(hole[:, None], src.vertices, wide.vertices)
            parts[name] = subtract(wide, body)
        else:
            parts[name] = subtract(widen(src, axes[name], by), body, parts[host])
    return parts, info


def checks(body: trimesh.Trimesh, parts: dict[str, trimesh.Trimesh]) -> dict:
    meshes = {"body": body, **parts}
    names = list(meshes)
    report = {"watertight": {k: bool(m.is_watertight and m.is_winding_consistent) for k, m in meshes.items()}}
    pairs = [(a, b) for i, a in enumerate(names) for b in names[i + 1:]
             if (np.minimum(meshes[a].bounds[1], meshes[b].bounds[1])
                 > np.maximum(meshes[a].bounds[0], meshes[b].bounds[0])).all()]

    def overlap(pair):
        m = trimesh.boolean.intersection([meshes[k] for k in pair], engine="manifold")
        return float(m.volume) if len(m.faces) else 0.0

    with ThreadPoolExecutor(4) as pool:
        report["overlap_mm3"] = {" / ".join(p): round(v, 5) for p, v in zip(pairs, pool.map(overlap, pairs))}
    solid = trimesh.boolean.union(list(meshes.values()), engine="manifold")
    shells = sorted((float(s.volume) for s in solid.split(only_watertight=False)), key=abs, reverse=True)
    report["union_shell_volumes_mm3"] = [round(s, 4) for s in shells[:20]]
    report["union_volume_mm3"] = round(float(solid.volume), 2)
    report["size_mm"] = [round(float(x), 2) for x in solid.extents]
    report["body_size_mm"] = [round(float(x), 2) for x in body.extents]
    return report


def render(colored, look, px: int, center, span: float, supersample: int = 2) -> Image.Image:
    """Orthographic z-buffer view along `look`; colored = [(mesh, rgb)]. Transparent background."""
    size = px * supersample
    d = np.array(look, float) / np.linalg.norm(look)
    r = np.cross(d, [0, 0, 1])
    r /= np.linalg.norm(r)
    u = np.cross(r, d)
    light = -d + 0.5 * u - 0.4 * r
    light /= np.linalg.norm(light)
    basis = np.c_[r, u]
    zbuf = np.full(size * size, np.inf)
    img = np.zeros((size * size, 4))
    for mesh, rgb in colored:
        front = mesh.face_normals @ d < 0
        tri, nrm = mesh.triangles[front], mesh.face_normals[front]
        q = ((tri - np.array(center)) @ basis) / span * size + size / 2
        q[..., 1] = size - q[..., 1]
        z = tri @ d
        steps = np.clip(np.ceil(np.ptp(q, axis=1).max(1) * 1.5).astype(int) + 1, 1, 400)
        shade = np.array(rgb)[None] * (0.35 + 0.65 * np.clip(nrm @ light, 0, 1))[:, None]
        for k in np.unique(steps):
            a, b = np.meshgrid(np.arange(k + 1), np.arange(k + 1))
            w = np.c_[(k - a - b)[a + b <= k], a[a + b <= k], b[a + b <= k]] / k
            idx = np.where(steps == k)[0]
            for part in np.array_split(idx, max(1, len(idx) * len(w) // 4_000_000)):
                xy = np.einsum("wk,nkc->nwc", w, q[part]).reshape(-1, 2).astype(int)
                depth = np.einsum("wk,nk->nw", w, z[part]).ravel()
                face = np.repeat(part, len(w))
                ok = ((xy >= 0) & (xy < size)).all(1)
                pix, depth, face = xy[ok, 1] * size + xy[ok, 0], depth[ok], face[ok]
                order = np.argsort(-depth)
                near, owner = np.full(size * size, np.inf), np.zeros(size * size, int)
                near[pix[order]], owner[pix[order]] = depth[order], face[order]
                hit = near < zbuf
                zbuf[hit] = near[hit]
                img[hit] = np.c_[shade[owner[hit]], np.full(hit.sum(), 255)]
    im = Image.fromarray(np.clip(img, 0, 255).astype(np.uint8).reshape(size, size, 4))
    return im.resize((px, px), Image.LANCZOS)


def mesh_object(oid: int, mesh: trimesh.Trimesh) -> str:
    v = "\n".join(f'     <vertex x="{x:.7g}" y="{y:.7g}" z="{z:.7g}"/>' for x, y, z in mesh.vertices)
    f = "\n".join(f'     <triangle v1="{a}" v2="{b}" v3="{c}"/>' for a, b, c in mesh.faces)
    return (f'  <object id="{oid}" p:UUID="{oid:04x}0000-b206-40ff-9872-83e8017abed1" type="model">\n   <mesh>\n'
            f"    <vertices>\n{v}\n    </vertices>\n    <triangles>\n{f}\n    </triangles>\n   </mesh>\n  </object>\n")


def write_project(files: dict[str, bytes], parts: dict[str, trimesh.Trimesh], thumbs: dict[str, bytes], dst: Path):
    """Rewrite the source project: plate 1 = merged dumpling, plate 2 = basket (moved plate, same mesh files)."""
    files = dict(files)
    root = etree.fromstring(files["3D/3dmodel.model"])
    objs = {int(o.get("id")): o for o in root.iter(CORE + "object")}
    p_path = "{http://schemas.microsoft.com/3dmanufacturing/production/2015/06}path"
    p_uuid = p_path.replace("path", "UUID")
    sub = {i: next(o.iter(CORE + "component")).get(p_path) for i, o in objs.items()}
    gone = {v[0] for v in FACE.values()}
    part_ids = {name: 101 + i for i, name in enumerate(parts)}

    body_file = sub[BODY].lstrip("/")
    new = "".join(mesh_object(part_ids[n], m) for n, m in parts.items()).encode()
    head, tail = files[body_file].rsplit(b" </resources>", 1)
    files[body_file] = head + new + b" </resources>" + tail
    comps = next(objs[BODY].iter(CORE + "components"))
    for i in part_ids.values():
        etree.SubElement(comps, CORE + "component", {p_path: sub[BODY], "objectid": str(i),
                         p_uuid: f"{i:04x}0001-b206-40ff-9872-83e8017abed1", "transform": "1 0 0 0 1 0 0 0 1 0 0 0"})
    for i in gone:
        objs[i].getparent().remove(objs[i])
        del files[sub[i].lstrip("/")]
    for item in list(root.iter(CORE + "item")):
        oid = int(item.get("objectid"))
        if oid in gone:
            item.getparent().remove(item)
        elif oid in BASKET:  # plate 5 of a 3-column layout becomes plate 2 of a 2-column layout
            m = item.get("transform").split()
            m[10] = f"{float(m[10]) + PLATE_PITCH:.9g}"
            item.set("transform", " ".join(m))
    for meta in root.iter(CORE + "metadata"):
        if meta.get("name") in ("Title", "ProfileTitle"):
            meta.text = "Squishy Dumpling Clicker - one-piece multicolor dumpling"
    files["3D/3dmodel.model"] = etree.tostring(root, xml_declaration=True, encoding="UTF-8")
    rels = files["3D/_rels/3dmodel.model.rels"].decode()
    for i in gone:
        rels = re.sub(rf'\s*<Relationship Target="{re.escape(sub[i])}"[^>]*/>', "", rels)
    files["3D/_rels/3dmodel.model.rels"] = rels.encode()

    cfg = etree.fromstring(files["Metadata/model_settings.config"])
    for o in list(cfg.findall("object")):
        if int(o.get("id")) in gone:
            cfg.remove(o)
        elif int(o.get("id")) == BODY:
            o.find("metadata[@key='name']").set("value", "Dumpling (one piece)")
            o.find("metadata[@face_count]").set("face_count", str(sum(
                len(m.faces) for m in parts.values()) + int(o.find("part/mesh_stat").get("face_count"))))
            for name, i in part_ids.items():
                e = etree.SubElement(o, "part", id=str(i), subtype="normal_part")
                for k, v in (("name", name), ("matrix", "1 0 0 0 0 1 0 0 0 0 1 0 0 0 0 1"),
                             ("extruder", str(FACE[name][2]))):
                    etree.SubElement(e, "metadata", key=k, value=v)
                etree.SubElement(e, "mesh_stat", face_count=str(len(parts[name].faces)), edges_fixed="0",
                                 degenerate_facets="0", facets_removed="0", facets_reversed="0", backwards_edges="0")
    for pl in list(cfg.findall("plate")):
        pid = pl.find("metadata[@key='plater_id']")
        if pid.get("value") in "234":
            cfg.remove(pl)
        elif pid.get("value") == "5":
            pid.set("value", "2")
            for e in pl.findall("metadata"):
                if e.get("value", "").startswith("Metadata/"):
                    e.set("value", e.get("value").replace("_5.png", "_2.png"))
        else:
            pl.remove(pl.find("metadata[@key='pick_file']"))
    asm = cfg.find("assemble")
    for e in list(asm):
        if int(e.get("object_id")) in gone:
            asm.remove(e)
    files["Metadata/model_settings.config"] = etree.tostring(cfg, xml_declaration=True, encoding="UTF-8",
                                                             pretty_print=True)

    # Per-object files count objects in order of appearance.
    order = list(objs)
    renum = {order.index(i) + 1: n + 1 for n, i in enumerate(i for i in order if i not in gone)}
    prof = files["Metadata/layer_heights_profile.txt"].decode().splitlines()
    out = []
    for line in prof:
        k, v = line.split("|", 1)
        if (old := int(k.split("=")[1])) in renum:
            out.append(f"object_id={renum[old]}|{v}")
    files["Metadata/layer_heights_profile.txt"] = ("\n".join(out) + "\n").encode()
    del files["Metadata/brim_ear_points.txt"]  # only the loose pupils had brim ears
    cut = etree.fromstring(files["Metadata/cut_information.xml"])
    for o in list(cut):
        if int(o.get("id")) in renum:
            o.set("id", str(renum[int(o.get("id"))]))
        else:
            cut.remove(o)
    files["Metadata/cut_information.xml"] = etree.tostring(cut, xml_declaration=True, encoding="UTF-8")
    seq = json.loads(files["Metadata/filament_sequence.json"])
    files["Metadata/filament_sequence.json"] = json.dumps({k: seq[k] for k in ("plate_1", "plate_2")}).encode()

    for kind in ("plate", "plate_no_light", "top", "pick"):
        files[f"Metadata/{kind}_2.png"] = files[f"Metadata/{kind}_5.png"]
        for i in (3, 4, 5):
            del files[f"Metadata/{kind}_{i}.png"]
    del files["Metadata/pick_1.png"]
    files.update(thumbs)
    dst.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for n, data in files.items():
            z.writestr(n, data)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("source", type=Path)
    ap.add_argument("--out", type=Path, default=Path("output/cad-dumpling"))
    args = ap.parse_args()
    with zipfile.ZipFile(args.source) as z:
        files = {n: z.read(n) for n in z.namelist()}
    root = etree.fromstring(files["3D/3dmodel.model"])
    prod = "{http://schemas.microsoft.com/3dmanufacturing/production/2015/06}path"
    sub = {int(o.get("id")): next(o.iter(CORE + "component")).get(prod).lstrip("/")
           for o in root.iter(CORE + "object")}
    need = [BODY] + [v[0] for v in FACE.values()]
    objects = {i: read_mesh(files[sub[i]]) for i in need}
    cfg = etree.fromstring(files["Metadata/model_settings.config"])
    offsets = {int(e.get("object_id")): np.array(e.get("offset").split(), float) for e in cfg.iter("assemble_item")}
    parts, info = build(objects, offsets)
    body = objects[BODY]
    report = {"fit": info, **checks(body, parts)}

    colors = json.loads(files["Metadata/project_settings.config"])["filament_colour"]
    def rgb(slot):
        return tuple(int(colors[slot - 1][i:i + 2], 16) for i in (1, 3, 5))

    scene = [(body, rgb(5))] + [(m, rgb(FACE[n][2])) for n, m in parts.items()]
    thumbs = {}
    for name, look in (("plate_1", (0.35, 1, -0.6)), ("plate_no_light_1", (0.35, 1, -0.6)), ("top_1", (0, 0.001, -1))):
        buf = io.BytesIO()
        render(scene, look, 512, (0, 0, 0), 54).save(buf, "PNG")
        thumbs[f"Metadata/{name}.png"] = buf.getvalue()
    args.out.mkdir(parents=True, exist_ok=True)
    sheet = Image.new("RGB", (2400, 800), "white")
    for i, (look, c, span) in enumerate([((0, 1, -0.35), (0, 0, 0), 50), ((0, 1, -0.25), (0, -20, 1), 27),
                                         ((-0.8, 1, -0.3), (4, -18, 1), 27)]):
        im = render(scene, look, 800, c, span)
        sheet.paste(im, (i * 800, 0), im)
    sheet.save(args.out / "render.png")
    dst = args.out / "squishy_dumpling_clicker_one_piece.3mf"
    write_project(files, parts, thumbs, dst)
    (args.out / "report.json").write_text(json.dumps(report, indent=2))
    print(json.dumps({"file": str(dst), **report}, indent=2))


if __name__ == "__main__":
    main()
