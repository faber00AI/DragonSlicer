"""Generates the stone roller patterns as seamless SVG tiles in assets/roller_patterns/.

    python tools/make_roller_svgs.py

Convention of the tiles (read by core/roller.svg_tile):
  - square viewBox 0 0 1000 1000, x = around the roller, y = along its axis;
  - black = background (lowest), grey level = height of a stone (white = highest), black strokes = cracks;
  - every shape that crosses the border is repeated on the other side, so the tile is seamless;
  - root attributes data-bevel / data-grain (fractions of the tile) round the stone edges and add a fine grain,
    data-ru / data-rv / data-detail are the repeats and detail suggested for a 36 x 90 mm roller.
The layouts are random but seeded, so running this again gives the same files."""
import math
from pathlib import Path

import numpy as np

S = 1000.0
OUT = Path(__file__).resolve().parent.parent / "assets" / "roller_patterns"


def grey(v):
    g = int(round(255 * min(max(v, 0.0), 1.0)))
    return f"#{g:02x}{g:02x}{g:02x}"


class Tile:
    def __init__(self, transpose=False):
        self.items = []                      # (bbox, svg text) in tile coordinates
        self.transpose = transpose           # layouts drawn like the photo (rolling downwards) -> x = around

    def _pt(self, p):
        return (p[1], p[0]) if self.transpose else (p[0], p[1])

    def _add(self, pts, fmt):
        pts = [self._pt(p) for p in pts]
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        self.items.append(((min(xs), min(ys), max(xs), max(ys)), pts, fmt))

    def stone(self, pts, level, radius):
        """Closed polygon with corners rounded by `radius` (drawn inset by radius, with a round-joined stroke)."""
        c = grey(level)
        self._add(pts, f'<path d="{{d}} Z" fill="{c}" stroke="{c}" stroke-width="{2 * radius:.1f}" stroke-linejoin="round"/>')

    def crack(self, pts, width):
        self._add(pts, f'<path d="{{d}}" fill="none" stroke="#000" stroke-width="{width:.1f}" stroke-linecap="round" '
                       f'stroke-linejoin="round"/>')

    def svg(self, title, bevel, grain, ru, rv, detail):
        out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {S:g} {S:g}" width="1000" height="1000" '
               f'data-bevel="{bevel}" data-grain="{grain}" data-ru="{ru}" data-rv="{rv}" data-detail="{detail}">',
               f'<title>{title} - DragonSlicer roller pattern (seamless tile)</title>',
               f'<rect width="{S:g}" height="{S:g}" fill="#000"/>']
        m = 40.0                              # stroke and rounding reach
        for (x0, y0, x1, y1), pts, fmt in self.items:
            for dx in (-S, 0.0, S):
                for dy in (-S, 0.0, S):
                    if x1 + dx < -m or x0 + dx > S + m or y1 + dy < -m or y0 + dy > S + m:
                        continue
                    d = "M" + " L".join(f"{x + dx:.1f} {y + dy:.1f}" for x, y in pts)
                    out.append(fmt.format(d=d))
        out.append("</svg>")
        return "\n".join(out) + "\n"


# ---------------------------------------------------------------- shapes
def rough_rect(rng, x, y, w, h, gap, jitter, side_pts=1):
    """Irregular quadrilateral inside the cell (x, y, w, h), `gap` from its border, corners moved by up to `jitter`,
    `side_pts` extra wobbling points per side."""
    x0, y0, x1, y1 = x + gap / 2, y + gap / 2, x + w - gap / 2, y + h - gap / 2
    j = min(jitter, 0.2 * (x1 - x0), 0.2 * (y1 - y0))
    corners = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    inward = [(1, 1), (-1, 1), (-1, -1), (1, -1)]
    cs = [(cx + sx * rng.uniform(0, j), cy + sy * rng.uniform(0, j)) for (cx, cy), (sx, sy) in zip(corners, inward)]
    pts = []
    for i in range(4):
        a, b = cs[i], cs[(i + 1) % 4]
        pts.append(a)
        nx, ny = b[1] - a[1], a[0] - b[0]                       # outward normal (clockwise in y-down)
        ln = math.hypot(nx, ny) or 1.0
        for k in range(side_pts):
            t = (k + 1) / (side_pts + 1) + rng.uniform(-0.12, 0.12) / (side_pts + 1)
            off = rng.uniform(-0.15, 0.3) * j
            pts.append((a[0] + (b[0] - a[0]) * t + nx / ln * off, a[1] + (b[1] - a[1]) * t + ny / ln * off))
    return pts


def inset(pts, r):
    """Offsets the (nearly convex) polygon inwards by r: each side moves r along its inner normal, corners are the
    intersections of the moved sides. With the round-joined stroke of width 2r the stone gets back its size, with
    rounded corners."""
    n = len(pts)
    area = sum(pts[i][0] * pts[(i + 1) % n][1] - pts[(i + 1) % n][0] * pts[i][1] for i in range(n))
    sgn = 1.0 if area > 0 else -1.0
    lines = []
    for i in range(n):
        (x0, y0), (x1, y1) = pts[i], pts[(i + 1) % n]
        dx, dy = x1 - x0, y1 - y0
        ln = math.hypot(dx, dy) or 1.0
        nx, ny = -dy / ln * sgn, dx / ln * sgn                  # inner normal
        lines.append(((x0 + nx * r, y0 + ny * r), (dx, dy)))
    out = []
    for i in range(n):
        (p0, d0), (p1, d1) = lines[i - 1], lines[i]
        den = d0[0] * d1[1] - d0[1] * d1[0]
        if abs(den) < 1e-9 * (math.hypot(*d0) * math.hypot(*d1) + 1e-12):
            out.append(p1)
            continue
        t = ((p1[0] - p0[0]) * d1[1] - (p1[1] - p0[1]) * d1[0]) / den
        out.append((p0[0] + d0[0] * t, p0[1] + d0[1] * t))
    return out


def crack_line(rng, x, y, w, h, gap, segs=4):
    """Crack crossing a stone from one side to another, as a wobbling polyline."""
    m = gap / 2 + 4
    x0, y0, x1, y1 = x + m, y + m, x + w - m, y + h - m

    def on_side(s):
        t = rng.uniform(0.2, 0.8)
        return [(x0 + (x1 - x0) * t, y0), (x1, y0 + (y1 - y0) * t), (x0 + (x1 - x0) * t, y1), (x0, y0 + (y1 - y0) * t)][s]

    s0 = int(rng.integers(4))
    s1 = (s0 + int(rng.integers(1, 4))) % 4
    a, b = on_side(s0), on_side(s1)
    if rng.random() < 0.4:                                      # short chip from the edge
        b = (a[0] + (b[0] - a[0]) * 0.45, a[1] + (b[1] - a[1]) * 0.45)
    pts = [a]
    for k in range(1, segs):
        t = k / segs
        pts.append((a[0] + (b[0] - a[0]) * t + rng.normal(0, 0.025 * w), a[1] + (b[1] - a[1]) * t + rng.normal(0, 0.025 * h)))
    pts.append(b)
    return pts


def split_sum(rng, total, lo, hi):
    """Random lengths in [lo, hi] that add up to `total` exactly."""
    out = []
    while sum(out) < total:
        out.append(rng.uniform(lo, hi))
    out = np.array(out)
    return list(out * total / out.sum())


def rows_layout(rng, row_lo, row_hi, w_lo, w_hi, p_split=0.0):
    """Cells of stones laid in courses that wrap around the tile: list of (x, y, w, h)."""
    cells = []
    y = 0.0
    for h in split_sum(rng, S, row_lo, row_hi):
        x = rng.uniform(0, S)                                   # each course starts somewhere else (staggered joints)
        for w in split_sum(rng, S, w_lo, w_hi):
            r = rng.random()
            if r < p_split / 2 and h > 1.6 * row_lo:            # two stones one above the other
                t = rng.uniform(0.4, 0.6)
                cells += [(x, y, w, h * t), (x, y + h * t, w, h * (1 - t))]
            elif r < p_split and w > 1.6 * w_lo:                # two stones side by side
                t = rng.uniform(0.35, 0.65)
                cells += [(x, y, w * t, h), (x + w * t, y, w * (1 - t), h)]
            else:
                cells.append((x, y, w, h))
            x += w
        y += h
    return cells


# ---------------------------------------------------------------- patterns
def selciato():
    """Cobbles: small upright blocks in staggered courses, chipped edges (photo 1, top left)."""
    rng = np.random.default_rng(101)
    t = Tile(transpose=True)
    for x, y, w, h in rows_layout(rng, 140, 200, 85, 150, p_split=0.15):
        level = rng.uniform(0.82, 1.0)
        gap, r = 26, 10
        t.stone(inset(rough_rect(rng, x, y, w, h, gap, 16, side_pts=1), r), level, r)
        if rng.random() < 0.45:
            t.crack(crack_line(rng, x, y, w, h, gap, 3), 5)
    return t.svg("Selciato", bevel=0.018, grain=0.06, ru=3, rv=3, detail=128)


def lastricato():
    """Flagstones: large irregular slabs in courses, some split, with long cracks (photo 1, bottom left)."""
    rng = np.random.default_rng(202)
    t = Tile(transpose=True)
    for x, y, w, h in rows_layout(rng, 200, 330, 190, 380, p_split=0.55):
        level = rng.uniform(0.85, 1.0)
        gap, r = 28, 18
        t.stone(inset(rough_rect(rng, x, y, w, h, gap, 22, side_pts=2), r), level, r)
        if rng.random() < 0.55:
            t.crack(crack_line(rng, x, y, w, h, gap, 6), 6)
    return t.svg("Lastricato", bevel=0.022, grain=0.05, ru=3, rv=3, detail=128)


def muro_secco():
    """Dry stone wall: long rounded stones in uneven horizontal courses, small fillers (photo 2)."""
    rng = np.random.default_rng(303)
    t = Tile(transpose=False)
    for x, y, w, h in rows_layout(rng, 95, 175, 120, 330, p_split=0.35):
        level = rng.uniform(0.8, 1.0)
        gap, r = 24, min(22, 0.22 * h)
        t.stone(inset(rough_rect(rng, x, y, w, h, gap, 18, side_pts=2), r), level, r)
    return t.svg("Muro a secco", bevel=0.035, grain=0.07, ru=3, rv=3, detail=128)


def pietra_spacco():
    """Split-face ledgestone: thin long stones stacked in many courses (photo 1, bottom right)."""
    rng = np.random.default_rng(404)
    t = Tile(transpose=True)
    for x, y, w, h in rows_layout(rng, 48, 80, 110, 300, p_split=0.2):
        level = rng.uniform(0.7, 1.0)
        gap, r = 18, 5
        t.stone(inset(rough_rect(rng, x, y, w, h, gap, 8, side_pts=2), r), level, r)
        if rng.random() < 0.3:
            t.crack(crack_line(rng, x, y, w, h, gap, 3), 6)
    return t.svg("Pietra a spacco", bevel=0.01, grain=0.1, ru=3, rv=3, detail=128)


def lastre_ghiaia():
    """Square slabs scattered on a bed of gravel (photo 3)."""
    rng = np.random.default_rng(505)
    t = Tile(transpose=True)
    slabs = []                                                  # (cx, cy, half-size) for the overlap test

    def free(cx, cy, hx, hy, gap):
        for sx, sy, shx, shy in slabs:
            dx = abs((cx - sx + S / 2) % S - S / 2)             # distance on the torus
            dy = abs((cy - sy + S / 2) % S - S / 2)
            if dx < hx + shx + gap and dy < hy + shy + gap:
                return False
        return True

    for i in range(4000):
        big = i < 1500
        w = rng.uniform(120, 210) if big else rng.uniform(55, 120)
        h = w * rng.uniform(0.75, 1.3)
        cx, cy = rng.uniform(0, S), rng.uniform(0, S)
        if not free(cx, cy, w / 2, h / 2, 34 if big else 26):
            continue
        slabs.append((cx, cy, w / 2, h / 2))
        a = math.radians(rng.normal(0, 5) + (45 if rng.random() < 0.04 else 0))
        pts = rough_rect(rng, -w / 2, -h / 2, w, h, 0, 10, side_pts=1)
        ca, sa = math.cos(a), math.sin(a)
        pts = [(cx + px * ca - py * sa, cy + px * sa + py * ca) for px, py in pts]
        r = 9
        t.stone(inset(pts, r), rng.uniform(0.85, 1.0), r)
        if rng.random() < 0.5:
            c = crack_line(rng, -w / 2, -h / 2, w, h, 10, 3)
            t.crack([(cx + px * ca - py * sa, cy + px * sa + py * ca) for px, py in c], 6)
    # gravel: small low chips filling the space between the slabs
    pebbles = []
    for _ in range(30000):
        rr = rng.uniform(7, 15)
        cx, cy = rng.uniform(0, S), rng.uniform(0, S)
        if not free(cx, cy, rr, rr, 8):
            continue
        if any(math.hypot((cx - px + S / 2) % S - S / 2, (cy - py + S / 2) % S - S / 2) < rr + pr + 5 for px, py, pr in pebbles):
            continue
        pebbles.append((cx, cy, rr))
        k = int(rng.integers(5, 8))
        ang = np.sort(rng.uniform(0, 2 * math.pi, k))
        pts = [(cx + math.cos(q) * rr * rng.uniform(0.6, 1.0), cy + math.sin(q) * rr * rng.uniform(0.6, 1.0)) for q in ang]
        t.stone(pts, rng.uniform(0.3, 0.5), 2)
    return t.svg("Lastre e ghiaia", bevel=0.012, grain=0.05, ru=3, rv=3, detail=128)


PATTERNS = {"selciato": selciato, "lastricato": lastricato, "muro_secco": muro_secco,
            "pietra_spacco": pietra_spacco, "lastre_ghiaia": lastre_ghiaia}


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    for name, fn in PATTERNS.items():
        (OUT / f"{name}.svg").write_text(fn(), encoding="utf-8")
        print("scritto", OUT / f"{name}.svg")
