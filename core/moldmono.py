"""One-piece (monovalve) rectangular mold: a block with a pocket that is the lower part of the model, open at the top.

The model is cut by a plane perpendicular to the chosen axis; the part below the plane is sunk into the block. Every
column of that part is filled from its lowest surface up to the plane, so the pocket has vertical walls and no
undercut: whatever is cast in it lifts straight out. Frame: the block rests on z = 0 with the opening on top, centred
on x/y = 0 (the caller places it)."""
from dataclasses import dataclass

import numpy as np
import trimesh
from scipy import ndimage as ndi
from shapely.geometry import Polygon
from skimage import measure

from . import modeling as md
from .moldshell import _mc, _voxelize

# The part of the model ABOVE the cut plane (the side facing +Z) is the one reproduced: the algorithm below works on the
# part under the plane, so the model is turned upside down first.


@dataclass
class MonoParams:
    margin: float = 10.0        # block wall around the pocket
    floor: float = 6.0          # block thickness under the deepest point of the pocket
    level: float = 0.0          # cut height as % of the model height from its lowest point; 0 = automatic (widest section)
    res: int = 320
    contour: bool = False       # block follows the outline of the pocket (offset by `margin`) instead of a rectangle
    smooth: float = 6.0         # contour only: dents narrower than 2*smooth are filled
    inverse: bool = False       # False: printed positive (the shape the silicone will take) inside an open box;
                                # True: printed negative (pocket), to cast the final material directly
    wall: float = 3.0           # positive mode: thickness of the printed box wall (margin = silicone thickness around the shape)
    top: float = 8.0            # positive mode: silicone above the shape


def _contour_block(has, lat0, pitch, p, z0, zc, off=None):
    """Prism whose outline is the footprint of the pocket grown by `off` (default margin; smoothed), from z0 to zc."""
    off = p.margin if off is None else off
    pad = int(np.ceil((off + p.smooth) / pitch)) + 3
    m = np.pad(has, pad)
    d = ndi.distance_transform_edt(~m, sampling=pitch) <= off + p.smooth
    d = ndi.distance_transform_edt(d, sampling=pitch) > p.smooth             # closing: fills the dents
    d = ndi.binary_fill_holes(d)
    f = ndi.gaussian_filter(d.astype(np.float32), 1.0)
    cs = measure.find_contours(f, 0.5)
    polys = [Polygon(c[:, ::-1] * pitch + [lat0[1] - pad * pitch, lat0[0] - pad * pitch]) for c in cs if len(c) > 8]
    if not polys:
        raise ValueError("Contorno non calcolabile")
    poly = max(polys, key=lambda q: q.area).simplify(pitch * 0.3)
    swap = Polygon([(y, x) for x, y in poly.exterior.coords])               # contours are (row=x, col=y): back to (x, y)
    blk = trimesh.creation.extrude_polygon(swap.buffer(0), zc - z0)
    blk.apply_translation([0, 0, z0])
    return blk


def _above_box(bounds, zc):
    b = trimesh.creation.box((bounds[1][0] - bounds[0][0] + 10, bounds[1][1] - bounds[0][1] + 10, bounds[1][2] - zc + 20))
    b.apply_translation([(bounds[0][0] + bounds[1][0]) / 2, (bounds[0][1] + bounds[1][1]) / 2, zc + (bounds[1][2] - zc + 20) / 2])
    return b


def _detail_shape(m, occ, cav, lo, pitch, zc):
    """Exact surface of the model under the plane (full detail) united with a fill of the undercut voids only.
    Returns None if the model is not a closed volume (the caller then uses the smoothed voxel shape)."""
    if not m.is_volume:
        return None
    cutter = _above_box(m.bounds, zc)
    exact = trimesh.boolean.difference([m, cutter], engine=md.ENGINE)
    near = ndi.binary_dilation(occ, iterations=2)
    void = cav & ~near                                          # gaps under overhangs (what the silicone could not leave)
    lab, n = ndi.label(void)
    if n:
        sizes = ndi.sum(void, lab, range(1, n + 1))
        void = np.isin(lab, [i + 1 for i, v in enumerate(sizes) if v >= 50])
    if not void.any():
        return exact
    fill = ndi.binary_dilation(void, iterations=3) & cav        # overlaps the model so the union is one solid
    pad = 3
    f = np.zeros(tuple(d + 2 * pad for d in fill.shape), np.float32)
    f[pad:-pad, pad:-pad, pad:-pad] = fill
    f = ndi.gaussian_filter(f, 0.8)
    fm = _mc(f, 0.5, lo - pad * pitch, pitch)
    fm = trimesh.boolean.difference([fm, _above_box(fm.bounds, zc)], engine=md.ENGINE)
    return trimesh.boolean.union([exact, fm], engine=md.ENGINE)


def _positive(pocket, has, lat0, pitch, p, zc, cav, cut_pct, shape=None):
    """The extruded shape (flat face down) standing on the floor of an open box whose walls keep `margin` of silicone around it."""
    zc = min(zc, pocket.bounds[1][2] - 3.0)
    if shape is not None:
        pos = shape.copy()
    else:
        pos = trimesh.boolean.difference([pocket, _above_box(pocket.bounds, zc)], engine=md.ENGINE)    # what is below the plane
    pos.apply_transform(trimesh.transformations.rotation_matrix(np.pi, [0, 1, 0]))     # flat face (the plane) down
    h = float(pos.extents[2])
    pos.apply_translation([0, 0, p.floor - pos.bounds[0][2]])
    has2 = has[::-1, :]
    lat2 = np.array(lat0, float)
    lat2[0] = -(lat0[0] + (has.shape[0] - 1) * pitch)
    H = p.floor + h + p.top
    pb = pos.bounds
    if p.contour:
        outer = _contour_block(has2, lat2, pitch, p, 0, H, p.margin + p.wall)
        inner = _contour_block(has2, lat2, pitch, p, p.floor, H + 1, p.margin)
    else:
        def box(off, z0, z1):
            b = trimesh.creation.box((pb[1][0] - pb[0][0] + 2 * off, pb[1][1] - pb[0][1] + 2 * off, z1 - z0))
            b.apply_translation([(pb[0][0] + pb[1][0]) / 2, (pb[0][1] + pb[1][1]) / 2, (z0 + z1) / 2])
            return b
        outer, inner = box(p.margin + p.wall, 0, H), box(p.margin, p.floor, H + 1)
    shell = trimesh.boolean.difference([outer, inner], engine=md.ENGINE)
    pos.apply_translation([0, 0, -0.3])                        # sink into the floor so the union is solid
    out = trimesh.boolean.union([shell, pos], engine=md.ENGINE)
    cx, cy = (float(v) for v in (outer.bounds[0][:2] + outer.bounds[1][:2]) / 2)
    out.apply_translation([-cx, -cy, 0])
    pos_ml = float(cav.sum()) * pitch ** 3 / 1000.0
    inner_vol = abs(float(inner.volume)) * (H - p.floor) / (H + 1 - p.floor) / 1000.0
    info = dict(size=tuple(float(v) for v in outer.extents), depth=h, cut_pct=cut_pct, ml=max(inner_vol - pos_ml, 0.0),
                positive=True)
    return dict(box=out, info=info)


def build(master: trimesh.Trimesh, p: MonoParams) -> dict:
    m = master.copy()
    m.apply_transform(trimesh.transformations.rotation_matrix(np.pi, [1, 0, 0], m.centroid))
    ext = m.extents
    if not np.all(ext > 0):
        raise ValueError("Il modello non ha volume")
    pitch = max(0.4, float(ext.max()) / p.res)
    while float(np.prod((ext + 2 * p.margin) / pitch)) > 3.5e7:
        pitch *= 1.1
    solid, lat0 = _voxelize(m, pitch)
    nz = solid.shape[2]
    if p.level > 0:
        kc = int(np.clip(round(p.level / 100.0 * (nz - 1)), 1, nz - 1))
    else:                                                      # widest horizontal section (median of the near-ties)
        area = solid.sum(axis=(0, 1)).astype(float)
        near = np.nonzero(area >= 0.98 * area.max())[0]
        kc = int(near[len(near) // 2])
        kc = max(kc, 1)
    occ = solid.copy()
    occ[:, :, kc + 1:] = False
    has = occ.any(axis=2)
    if not has.any():
        raise ValueError("Niente da incassare sotto il piano di taglio")
    k0 = occ.argmax(axis=2)                                    # lowest occupied voxel of every column
    k = np.arange(nz)[None, None, :]
    cav = (k >= k0[..., None]) & (k <= kc) & has[..., None]
    cav[:, :, kc + 1:] = False
    top_ext = int(np.ceil(4.0 / pitch))                        # stick out above the plane so the opening is clean
    pad = 3
    f = np.zeros((cav.shape[0] + 2 * pad, cav.shape[1] + 2 * pad, nz + top_ext + 2 * pad), np.float32)
    body = cav.astype(np.float32)
    f[pad:-pad, pad:-pad, pad:pad + nz] = body
    f[pad:-pad, pad:-pad, pad + kc + 1:pad + kc + 1 + top_ext] = body[:, :, kc:kc + 1]
    f = ndi.gaussian_filter(f, 0.8)
    lo = lat0 - pad * pitch
    pocket = _mc(f, 0.5, lo, pitch)

    zc = lat0[2] + kc * pitch + pitch / 2                      # cut plane
    shape = None
    try:
        shape = _detail_shape(m, occ, cav, lat0, pitch, zc)
    except Exception:                                          # booleans failed: keep the voxel shape
        shape = None
    if not p.inverse:
        return _positive(pocket, has, lat0, pitch, p, zc, cav, 100.0 * kc / max(nz - 1, 1), shape)
    zc = min(zc, pocket.bounds[1][2] - 3.0)
    if shape is not None:                                      # full detail below the plane, voxel column fill for the opening above it
        slab = trimesh.boolean.intersection([pocket, trimesh.creation.box(
            (pocket.extents[0] + 10, pocket.extents[1] + 10, pocket.bounds[1][2] - (zc - 1.0) + 5),
            transform=trimesh.transformations.translation_matrix(
                [pocket.centroid[0], pocket.centroid[1], (zc - 1.0 + pocket.bounds[1][2] + 5) / 2]))], engine=md.ENGINE)
        pocket = trimesh.boolean.union([shape, slab], engine=md.ENGINE)
    zlow = float(pocket.bounds[0][2])
    pb = pocket.bounds
    sx = float(pb[1][0] - pb[0][0]) + 2 * p.margin
    sy = float(pb[1][1] - pb[0][1]) + 2 * p.margin
    z0 = zlow - p.floor
    if p.contour:
        block = _contour_block(has, lat0, pitch, p, z0, zc)
        sx, sy = (float(v) for v in block.extents[:2])
    else:
        block = trimesh.creation.box((sx, sy, zc - z0))
        block.apply_translation([(pb[0][0] + pb[1][0]) / 2, (pb[0][1] + pb[1][1]) / 2, (z0 + zc) / 2])
    out = trimesh.boolean.difference([block, pocket], engine=md.ENGINE)
    cx, cy = (float(v) for v in (block.bounds[0][:2] + block.bounds[1][:2]) / 2)
    out.apply_translation([-cx, -cy, -z0])

    body_v = cav.sum() * pitch ** 3
    info = dict(size=(sx, sy, zc - z0), depth=float(zc - zlow), cut_pct=100.0 * kc / max(nz - 1, 1),
                ml=float(body_v) / 1000.0)
    return dict(box=out, info=info)
