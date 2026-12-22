#!/usr/bin/env python3
"""Real buildings for the renderer, from swisstopo's swissBUILDINGS3D 2.0 (DXF sheets), or 3.0
as blender/sb3.py brought it onto the renderer's ground (--sb3), so the renderer and Blender draw
the same houses standing at the same heights.

    python3 buildings.py NAME OUT_PREFIX SHEET.dxf [SHEET.dxf ...] [--step 0.5] [--box S,W,N,E]
                         [--roads swissTLM3D_TLM_STRASSE.shp]
    python3 buildings.py NAME OUT_PREFIX --sb3 NAME-sb3.npz [--window OLD-bld.json] [--no-lane]

--window keeps an earlier bld.json's window (and so its lane.png, which --no-lane leaves as it is).

Reads NAME.json (the DEM's Web Mercator window) and, when there, NAME-detail.png/-detail-w.png,
and writes OUT_PREFIX-bld.png, -bldstep.png, -bld2.png, -lane.png and -bld.json:

  bld.png   R,G  the roof's height, 16 bits: (z - 1000) * 64
            B    signed distance to the nearest wall, (d + 4) * 16: inside < 64, outside > 64
  bldstep.png    signed distance to the nearest step between roofs inside one outline (two houses
                 wall to wall, one taller), 128 + d * 32: < 128 on the taller one's side; 255 or 1
                 where none is within 4 m
  bld2.png  R,G  the building's foot, the same 16 bits
            B    the building's way, from its walls: 1 + 254 * angle / 90 degrees (0 where none)
  lane.png  the streets and paths: from swissTLM3D's roads when given, each as wide as its class
            (255 a street, 150 a path), and else, at half strength, open ground that buildings close
            in on both sides (a 7 m closing of the footprints)
  bld.json  the window: origin x0, z0 in the renderer's metres, step, w, h

Each building is moved up or down as one, so its lowest corner stands on the renderer's ground;
roofs and feet are spread a few texels past the walls, so filtering at the edge stays on the roof.
Needs ezdxf, pyproj, numpy, scipy, Pillow.
"""
import json, math, sys
import numpy as np
from PIL import Image
import ezdxf
from pyproj import Transformer
from scipy import ndimage

args = [a for a in sys.argv[1:]]
step = 0.5
if "--step" in args:
    i = args.index("--step"); step = float(args[i + 1]); del args[i:i + 2]
box = None; roads = None
if "--roads" in args:
    i = args.index("--roads"); roads = args[i + 1]; del args[i:i + 2]
if "--box" in args:
    i = args.index("--box"); box = [float(a) for a in args[i + 1].split(",")]; del args[i:i + 2]
sb3 = window = None; no_lane = "--no-lane" in args
if no_lane: args.remove("--no-lane")
if "--sb3" in args:
    i = args.index("--sb3"); sb3 = args[i + 1]; del args[i:i + 2]
if "--window" in args:
    i = args.index("--window"); window = json.load(open(args[i + 1])); del args[i:i + 2]
name, out, sheets = args[0], args[1], args[2:]
meta = json.load(open(name + ".json"))
to84 = Transformer.from_crs("EPSG:2056", "EPSG:4326", always_xy=True)

def merc(lat, lon):
    n = 2 ** meta["z"]; s = np.sin(np.radians(lat))
    x = ((lon + 180) / 360 * n * 256 - meta["ox"]) * meta["m"]
    z = ((0.5 - np.log((1 + s) / (1 - s)) / (4 * math.pi)) * n * 256 - meta["oy"]) * meta["m"]
    return x, z

# the renderer's ground: the DEM, and the finer survey blended in where it reaches
def decode(a): a = a.astype(np.float64); return a[..., 0] * 256 + a[..., 1] + a[..., 2] / 256 - 32768
dem = decode(np.asarray(Image.open(name + ".png").convert("RGB")))
try:
    dmeta = json.load(open(name + "-detail.json"))
    det = decode(np.asarray(Image.open(name + "-detail.png").convert("RGB")))
    detw = np.asarray(Image.open(name + "-detail-w.png").convert("RGB"))[..., 0] / 255.
except FileNotFoundError:
    dmeta = None

def bilin(a, t):
    t = t - 0.5; i = np.floor(t).astype(int); f = t - i
    i0 = np.clip(i, 0, np.array(a.shape[::-1]) - 2)
    v = lambda dx, dy: a[i0[..., 1] + dy, i0[..., 0] + dx]
    return (v(0, 0) * (1 - f[..., 0]) + v(1, 0) * f[..., 0]) * (1 - f[..., 1]) + (v(0, 1) * (1 - f[..., 0]) + v(1, 1) * f[..., 0]) * f[..., 1]

def ground(xz):
    h = bilin(dem, xz / meta["m"])
    if dmeta:
        dm = meta["m"] / dmeta["step"]; o = np.array([dmeta["x0"], dmeta["y0"]]) * meta["m"]
        t = (xz - o) / dm
        w = bilin(detw, t)  # the texture is filtered linearly, as here
        inside = np.all((t >= 0) & (t <= np.array([dmeta["w"], dmeta["h"]])), axis=-1)
        w = np.where(inside, w, 0.)
        h = h * (1 - w) + bilin(det, t) * w
    return h

# every building: its triangles, in the renderer's metres
blds = []
for path in ([] if sb3 else sheets):
    for e in ezdxf.readfile(path).modelspace():
        if e.dxftype() != "POLYLINE" or e.dxf.layer == "Gebaeude unsichtbar": continue
        tris = []
        for f in e.faces():
            v = [tuple(p.dxf.location) for p in f]
            v = [p for p in v if p[0] > 1e5]  # the fourth corner of a triangle is (0, 0, 0)
            if len(v) >= 3: tris += [(v[0], v[k], v[k + 1]) for k in range(1, len(v) - 1)]
        if tris: blds.append(np.array(tris))
if sb3:
    # already in the renderer's metres (x, height, z) and seated on its ground
    d = np.load(sb3); v = d["v"].astype(np.float64)[:, [0, 2, 1]]
    blds = [v[d["t"][d["bid"] == k]] for k in np.unique(d["bid"])]
    # the walls, for the steps between roofs
    wt = v[d["t"][~d["roof"]]]
    lo = wt[..., 2].min(1); far = wt[:, :, None, :2] - wt[:, None, :, :2]
    dd = (far ** 2).sum(-1).reshape(len(wt), 9); k = dd.argmax(1); i, j = k // 3, k % 3
    a = wt[np.arange(len(wt)), i, :2]; b = wt[np.arange(len(wt)), j, :2]
    mid = (a + b) / 2; e = b - a; n = np.stack([-e[:, 1], e[:, 0]], 1) / np.maximum(np.hypot(*e.T), 1e-6)[:, None]
    walls = np.concatenate([a, b, wt[..., 2].max(1)[:, None], lo[:, None], n, ground(mid)[:, None]], 1)[dd.max(1) > .04]
else:
    allv = np.concatenate([b.reshape(-1, 3) for b in blds])
    lon, lat = to84.transform(allv[:, 0], allv[:, 1])
    x, z = merc(np.array(lat), np.array(lon))
    xyz = np.stack([x, z, allv[:, 2]], -1)
    k = 0; keep = []
    lat, lon = np.array(lat), np.array(lon)
    for i, b in enumerate(blds):
        n = b.shape[0] * 3
        if box is None or (box[0] < lat[k:k + n].mean() < box[2] and box[1] < lon[k:k + n].mean() < box[3]):
            keep.append(xyz[k:k + n].reshape(-1, 3, 3))
        k += n
    blds = keep
xyz = np.concatenate([b.reshape(-1, 3) for b in blds])

if window:
    x0, z0, step, W, H = window["x0"], window["z0"], window["step"], window["w"], window["h"]
else:
    x0, z0 = np.floor(xyz[:, 0].min() - 20), np.floor(xyz[:, 1].min() - 20)
    W = int(math.ceil((xyz[:, 0].max() + 20 - x0) / step)); H = int(math.ceil((xyz[:, 1].max() + 20 - z0) / step))
print(f"{len(blds)} buildings, {W} x {H} texels of {step} m")
assert W <= 8192 and H <= 8192, "too big for a texture: a coarser --step"
roof = np.full((H, W), -1e9); foot = np.zeros((H, W)); bid = np.zeros((H, W), np.uint8)

for n, b in enumerate(blds):
    zmin = b[..., 2].min()
    lo = b.reshape(-1, 3)[np.argmin(b.reshape(-1, 3)[:, 2])]
    shift = 0. if sb3 else ground(np.array([[lo[0], lo[1]]]))[0] - zmin
    # its way: the walls' directions, weighted by length, averaged on four turns of the circle
    acc = np.zeros(2)
    for t in b:
        d = t[:, :2] - t[[1, 2, 0], :2]
        e1, e2 = t[1, :2] - t[0, :2], t[2, :2] - t[0, :2]
        if abs(e1[0] * e2[1] - e1[1] * e2[0]) > 1e-3: continue
        j = np.argmax((d ** 2).sum(1)); a = math.atan2(d[j, 1], d[j, 0]); L = math.hypot(*d[j])
        acc += L * np.array([math.cos(4 * a), math.sin(4 * a)])
    way = (math.atan2(acc[1], acc[0]) / 4) % (math.pi / 2)
    tag = 1 + int(round(way / (math.pi / 2) * 254)) % 255
    for t in b:
        p = (t[:, :2] - [x0, z0]) / step   # texel space, texel centres at +0.5
        e1, e2 = p[1] - p[0], p[2] - p[0]
        area = e1[0] * e2[1] - e1[1] * e2[0]
        if abs(area) < 1e-6: continue       # a wall, seen from above
        i0, j0 = np.maximum(np.floor(p.min(0)).astype(int), 0); i1, j1 = np.minimum(np.ceil(p.max(0)).astype(int), [W - 1, H - 1])
        if i0 > i1 or j0 > j1: continue
        ii, jj = np.meshgrid(np.arange(i0, i1 + 1), np.arange(j0, j1 + 1))
        c = np.stack([ii + .5, jj + .5], -1) - p[0]
        u = (c[..., 0] * e2[1] - c[..., 1] * e2[0]) / area
        v = (e1[0] * c[..., 1] - e1[1] * c[..., 0]) / area
        m = (u >= -1e-4) & (v >= -1e-4) & (u + v <= 1 + 1e-4)
        if not m.any(): continue
        zz = t[0, 2] + u * (t[1, 2] - t[0, 2]) + v * (t[2, 2] - t[0, 2]) + shift
        jj, ii, zz = jj[m], ii[m], zz[m]
        top = zz > roof[jj, ii]
        roof[jj[top], ii[top]] = zz[top]; foot[jj[top], ii[top]] = zmin + shift; bid[jj[top], ii[top]] = tag

has = roof > -1e8; raw = roof.copy()
# a one-texel crack between two roofs is no lane: close it
mask = ndimage.binary_closing(has, iterations=1) | has
_, idx = ndimage.distance_transform_edt(~has, return_indices=True)
dout = ndimage.distance_transform_edt(~mask)
din = ndimage.distance_transform_edt(mask)
sdf = np.where(mask, -(din - .5), dout - .5) * step
# outside, each texel takes the nearest roof's height and foot
roof = roof[idx[0], idx[1]]; foot = foot[idx[0], idx[1]]
bid2 = bid[idx[0], idx[1]]
bid = np.where(mask, bid2, 0)

def roof_steps(roof, mask, step, base, jump=2.5):
    """Where houses stand wall to wall the outline holds both, and the taller one's wall above the
    other's roof is a step in the roofs: the distance to it, signed, as bldstep.png. Each texel
    takes the side of its nearest step; between two steps the sign may turn where there is no step,
    so the renderer keeps only those with a real drop across them."""
    hi = np.zeros(mask.shape, bool); lo = np.zeros(mask.shape, bool)
    # both sides standing a storey over the ground (base): an underground garage's or a terrace's
    # outline, its "roof" the ground, drew a dark wall along the house beside it
    up = mask & (roof - base > 2.)
    for dy, dx in ((0, 1), (1, 0), (0, -1), (-1, 0)):
        nb = np.roll(roof, (dy, dx), (0, 1)); nm = np.roll(up, (dy, dx), (0, 1))
        hi |= up & nm & (roof - nb > jump); lo |= up & nm & (nb - roof > jump)
    if not hi.any(): return np.full(mask.shape, 255, np.uint8)
    dhi, ihi = ndimage.distance_transform_edt(~hi, return_indices=True)
    dlo = ndimage.distance_transform_edt(~lo)
    d = (dhi + dlo) / 2 * step                    # to the line between the two rows of texels
    # the taller side: as high as the nearest of the step's upper texels. Judged by distance alone, or
    # blurred straight, the side turned between neighbouring steps and drew a dark slot along roofs
    high = roof >= roof[ihi[0], ihi[1]] - jump / 2
    s = np.where(high, -d, d)
    return np.where(mask, np.clip(np.round(128 + s * 32), 1, 255), 255).astype(np.uint8)

def wall_steps(walls, roof, raw, mask, step, jump=2.5):
    """bldstep.png from the walls themselves, for sources that have them as faces (swissBUILDINGS3D
    3.0): each wall that stands on a lower roof, not on the ground, is a step, a straight line where
    it is. Taken from the rasterised roofs instead, a step aslant the texels came out a zigzag, and
    the renderer drew the wall above it as one."""
    # a step's wall rises from a roof a storey over the ground, its own building's or a neighbour's
    # built against it, to well above that roof: just off it on one side stands that roof, which the
    # wall reaches down to
    def at(p):
        i = np.clip(((p - [x0, z0]) / step).astype(int), 0, [W - 1, H - 1]); return raw[i[:, 1], i[:, 0]]
    mid = (walls[:, 0:2] + walls[:, 2:4]) / 2; nn = walls[:, 6:8]
    on = np.zeros(len(walls), bool)
    for side in (1, -1):
        r = at(mid + side * nn * .6)
        on |= (r - walls[:, 8] > 2.) & (walls[:, 4] - r > jump) & (walls[:, 5] < r + .7)
    walls = walls[on]
    print(len(walls), "walls on lower roofs")
    best = np.full(mask.shape, 1e9); top = np.zeros(mask.shape)
    for (ax, az, bx, bz, ztop, *_) in walls:
        i0, j0 = int((min(ax, bx) - 4 - x0) / step), int((min(az, bz) - 4 - z0) / step)
        i1, j1 = int((max(ax, bx) + 4 - x0) / step) + 1, int((max(az, bz) + 4 - z0) / step) + 1
        i0, j0, i1, j1 = max(i0, 0), max(j0, 0), min(i1, W), min(j1, H)
        if i0 >= i1 or j0 >= j1: continue
        px = x0 + (np.arange(i0, i1) + .5) * step; pz = z0 + (np.arange(j0, j1) + .5) * step
        px, pz = np.meshgrid(px, pz)
        ex, ez = bx - ax, bz - az; L2 = ex * ex + ez * ez
        u = np.clip(((px - ax) * ex + (pz - az) * ez) / max(L2, 1e-9), 0, 1)
        d = np.hypot(px - ax - u * ex, pz - az - u * ez)
        sub = best[j0:j1, i0:i1]; near = d < sub
        sub[near] = d[near]; top[j0:j1, i0:i1][near] = ztop
    high = roof >= top - jump / 2
    s = np.where(high, -best, best)
    keep = mask & (best < 4)
    return np.where(keep, np.clip(np.round(128 + s * 32), 1, 255), 255).astype(np.uint8)

def enc16(a):
    v = np.clip(np.round((a - 1000) * 64), 0, 65535).astype(np.uint32)
    return (v >> 8).astype(np.uint8), (v & 255).astype(np.uint8)
r1, g1 = enc16(roof); b1 = np.clip(np.round((sdf + 4) * 16), 0, 255).astype(np.uint8)
r2, g2 = enc16(foot)
a1 = wall_steps(walls, roof, raw, mask, step) if sb3 else roof_steps(roof, mask, step, foot)
Image.fromarray(np.stack([r1, g1, b1], -1)).save(out + "-bld.png", optimize=True)
# its own grey file: a browser drawing on the graphics card read an alpha channel here as all opaque
Image.fromarray(a1).save(out + "-bldstep.png", optimize=True)
Image.fromarray(np.stack([r2, g2, bid.astype(np.uint8)], -1)).save(out + "-bld2.png", optimize=True)
json.dump({"x0": float(x0), "z0": float(z0), "step": step, "w": W, "h": H}, open(out + "-bld.json", "w"))
if no_lane: sys.exit()
r = int(round(7 / step)); yy, xx = np.mgrid[-r:r + 1, -r:r + 1]
closed = ndimage.binary_closing(mask, structure=(xx * xx + yy * yy) <= r * r, iterations=1, border_value=0)
gaps = (closed & ~mask).astype(np.float32) * (.5 if roads else 1.)
lane = gaps
if roads:
    import pyogrio
    from PIL import ImageDraw
    back = Transformer.from_crs("EPSG:4326", "EPSG:2056", always_xy=True)
    bx0, by0 = back.transform(box[1], box[0]) if box else (0, 0); bx1, by1 = back.transform(box[3], box[2]) if box else (1e7, 1e7)
    r = pyogrio.raw.read(roads, bbox=(bx0, by0, bx1, by1), columns=["OBJEKTART", "KUNSTBAUTE"])
    from shapely import from_wkb
    width = {"1m Weg": (1.2, 150), "1m Wegfragment": (1.2, 150), "2m Weg": (2.2, 150), "2m Wegfragment": (2.2, 150),
             "3m Strasse": (3.6, 255), "4m Strasse": (4.6, 255), "6m Strasse": (6.5, 255), "8m Strasse": (8.5, 255), "10m Strasse": (10., 255)}
    img = Image.new("L", (W, H), 0); dr = ImageDraw.Draw(img); n = 0
    order = sorted(range(len(r[2])), key=lambda i: width.get(r[3][0][i], (0, 0))[1])   # streets over paths
    for i in order:
        kind, art = r[3][0][i], r[3][1][i]
        if kind not in width or (art and "Tunnel" in art): continue
        wm, val = width[kind]
        g = from_wkb(r[2][i]); c = np.asarray(g.coords)
        lo, la = back.transform(c[:, 0], c[:, 1], direction="INVERSE")
        x, z = merc(np.array(la), np.array(lo))
        pts = list(zip((x - x0) / step, (z - z0) / step)); wpx = wm / step
        dr.line(pts, fill=val, width=max(1, int(round(wpx))))
        for p_ in pts: dr.ellipse([p_[0] - wpx / 2, p_[1] - wpx / 2, p_[0] + wpx / 2, p_[1] + wpx / 2], fill=val)
        n += 1
    print(n, "roads and paths")
    lane = np.maximum(np.asarray(img, np.float32) / 255., gaps * .59)
lane = ndimage.gaussian_filter(lane, .4 / step)
Image.fromarray(np.clip(lane * 255, 0, 255).astype(np.uint8)).save(out + "-lane.png", optimize=True)
json.dump({"x0": float(x0), "z0": float(z0), "step": step, "w": W, "h": H}, open(out + "-bld.json", "w"))
print("roofs", float(roof[mask].min()), float(roof[mask].max()))
