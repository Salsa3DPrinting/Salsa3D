"""Geometry for the shop's 3D viewer of the toy soldier (shopify/viewer).

Every option is one group: the body (hat, torso, legs + base), two heads, rifle and candy cane. Faces nobody can
see (between colors, inside the snap joints) are dropped, and coordinates are packed as 16-bit integers.

Run: python -m cad.soldier_viewer        then build the script, see shopify/README.md
"""

from __future__ import annotations

import base64
import json
from pathlib import Path

import numpy as np

from cad import soldier_figure as sf

OUT = Path("shopify/viewer/geometry.json")
LO, SPAN = -160.0, 480.0                         # mm range the 16-bit numbers cover (0.007 mm steps)


def pack(points: np.ndarray, tris: np.ndarray) -> dict[str, str]:
    q = np.round((points - LO) / SPAN * 65535).astype("<u2")
    assert len(points) < 65536 and points.min() >= LO and points.max() <= LO + SPAN
    enc = lambda a: base64.b64encode(a.tobytes()).decode()
    return {"p": enc(q), "i": enc(tris.astype("<u2"))}


def unpack(mesh: dict[str, str]) -> tuple[np.ndarray, np.ndarray]:
    dec = lambda s: np.frombuffer(base64.b64decode(s), "<u2").reshape(-1, 3)
    return dec(mesh["p"]) / 65535 * SPAN + LO, dec(mesh["i"])


def visible(solids: list[tuple[int, sf.Man]]) -> dict[str, dict[str, str]]:
    """Outer surface of the solids' union, split by the color each face came from."""
    marked = [(c, s.as_original()) for c, s in solids]
    color_of = {s.original_id(): c for c, s in marked}
    mesh = sf.Man.batch_boolean([s for _, s in marked], sf.m3.OpType.Add).to_mesh()
    points, tris = np.asarray(mesh.vert_properties)[:, :3], np.asarray(mesh.tri_verts)
    runs = np.asarray(mesh.run_index) // 3
    color = np.zeros(len(tris), int)
    for a, b, oid in zip(runs[:-1], runs[1:], mesh.run_original_id):
        color[a:b] = color_of[int(oid)]
    out = {}
    for c in np.unique(color):
        used, idx = np.unique(tris[color == c], return_inverse=True)
        out[sf.COLOR_NAMES[c]] = pack(points[used], idx.reshape(-1, 3))
    return out


def build() -> dict:
    parts = lambda d: list(d.items())
    # The joints' hollows are filled, so the snap parts inside leave no faces behind.
    head = lambda g: visible(parts(sf.head(g)) + [(sf.YELLOW, sf.socket("torso-head", sf.Z_NECK) ^ sf.box(-10, 10, -10, 10, sf.Z_NECK, 300))])
    body = [*parts(sf.hat()), *parts(sf.torso()), *parts(sf.legs_base()),
            (sf.BLUE, sf.socket("head-hat", sf.Z_HEAD) ^ sf.box(-10, 10, -10, 10, sf.Z_HEAD, 300)),
            (sf.RED, sf.socket("legs-torso", sf.Z_HEM, roof=True) ^ sf.box(-19, 19, -19, 19, sf.Z_HEM, 200))]
    colors = dict(zip(sf.COLOR_NAMES[1:], sf.PALETTE))
    return {"lo": LO, "span": SPAN, "colors": colors, "darkSkin": sf.DARK_SKIN,
            "groups": {"body": visible(body), "male": head("male"), "female": head("female"),
                       "rifle": visible(parts(sf.rifle())), "candy-cane": visible(parts(sf.candy_cane()))}}


def main() -> int:
    data = build()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(data))
    counts = {n: sum(len(unpack(m)[1]) for m in g.values()) for n, g in data["groups"].items()}
    print(json.dumps({"file": str(OUT), "kb": round(OUT.stat().st_size / 1000), "triangles": counts}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
