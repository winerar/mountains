"""Every tree where it stands, from swisstopo's lidar: swissSURFACE3D (the tops of trees and roofs)
less swissALTI3D (the bare ground) gives each tree's height; its top is its place.
Usage: python3 -I canopy.py DATA NAME S,W,N,E [TREELINE]
TREELINE (metres, 2450 by default as round Zermatt): above it a crown is a lift station's mast, a
snowcat or a cliff's edge the 2 m ground missed, and is left out.
Writes NAME-canopy.png and NAME-canopy.json, on the renderer's tree cells (4.2 m): one tree per cell,
the tallest top in it.
  R  the tree's height, in 0.2 m (0: no tree in the cell)
  G, B  where in the cell its top stands, east and south, 0..255
  A  how much of the cell the crowns cover, 1 + 254 * share: the woods' density for the distant view
     (never 0: a browser that takes a zero alpha as see-through may drop the colour with it)
canopy.json: cx0, cz0 (the first texel's cell), w, h, cell.
A top is a tree's when the crown falls away from it on every side; a roof's ridge runs level one way
and a flat roof not at all, so houses are left out."""
import json, math, os, sys, urllib.request
import numpy as np, rasterio
from rasterio.enums import Resampling
from scipy import ndimage
from pyproj import Transformer
from PIL import Image
os.environ['GDAL_DISABLE_READDIR_ON_OPEN'] = 'EMPTY_DIR'

CELL = 4.2          # as the renderer's tree cells (blender/prep.py)
MIN_H = 3.          # lower is scrub, drawn as ground
d, name = sys.argv[1], sys.argv[2]
s_, w_, n_, e_ = map(float, sys.argv[3].split(','))
TREELINE = float(sys.argv[4]) if len(sys.argv) > 4 else 2450.
m = json.load(open(os.path.join(d, name + '.json')))
nn = 2 ** m['z'] * 256
to84 = Transformer.from_crs('EPSG:2056', 'EPSG:4326', always_xy=True)
def rend(lat, lon):
    """The renderer's metres: east and south from the place's corner."""
    s = np.sin(np.radians(lat))
    return ((lon + 180) / 360 * nn - m['ox']) * m['m'], ((0.5 - np.log((1 + s) / (1 - s)) / (4 * math.pi)) * nn - m['oy']) * m['m']

def tiles(coll, gsd, ext):
    url = (f'https://data.geo.admin.ch/api/stac/v0.9/collections/{coll}/items?bbox={w_},{s_},{e_},{n_}&limit=100')
    out = {}
    while url:
        page = json.load(urllib.request.urlopen(url, timeout=60))
        for f in page['features']:
            year, key = f['id'].split('_')[1], f['id'].split('_')[2]
            href = next((a['href'] for a in f['assets'].values() if a.get('eo:gsd') == gsd and a['href'].endswith(ext)), None)
            if href and (key not in out or out[key][0] < year): out[key] = (year, href)
        url = next((l['href'] for l in page.get('links', []) if l.get('rel') == 'next'), None)
    return {k: v[1] for k, v in out.items()}
dsm = tiles('ch.swisstopo.swisssurface3d-raster', 0.5, '.tif')
dtm = tiles('ch.swisstopo.swissalti3d', 2.0, '.tif')
print(f'{len(dsm)} lidar tiles', flush=True)

def read(href, size, how=Resampling.average):
    for tries in range(4):
        try:
            with rasterio.open('/vsicurl/' + href) as src:
                a = src.read(1, out_shape=(size, size), resampling=how).astype(np.float64)
                return a, src.bounds
        except rasterio.errors.RasterioIOError:
            if tries == 3: raise

x0, z0 = rend(n_, w_); x1, z1 = rend(s_, e_)
cx0, cz0 = int(x0 // CELL), int(z0 // CELL)
W, H = int(x1 // CELL) - cx0 + 1, int(z1 // CELL) - cz0 + 1
top = np.zeros((H, W)); pos = np.zeros((H, W, 2)); crown = np.zeros((H, W)); seen = np.zeros((H, W))
alt = np.zeros(H * W); altpos = np.zeros((H * W, 2))   # each cell's highest crown, where no top was found
# houses stand as tall as trees: where the survey's footprints are (buildings.py), nothing is a crown
house = None
if os.path.exists(os.path.join(d, name + '-bld.json')):
    bm = json.load(open(os.path.join(d, name + '-bld.json')))
    Image.MAX_IMAGE_PIXELS = None
    house = np.asarray(Image.open(os.path.join(d, name + '-bld.png')).convert('RGB'))[..., 2] < 64
def in_house(rx, rz):
    if house is None: return np.zeros(np.shape(rx), bool)
    i, j = ((rz - bm['z0']) / bm['step']).astype(int), ((rx - bm['x0']) / bm['step']).astype(int)
    ok = (i >= 0) & (j >= 0) & (i < house.shape[0]) & (j < house.shape[1])
    out = np.zeros(np.shape(rx), bool); out[ok] = house[i[ok], j[ok]]
    return out
ring = [(round(2.5 * math.cos(a)), round(2.5 * math.sin(a))) for a in np.arange(8) * math.pi / 4]
for k, (key, href) in enumerate(sorted(dsm.items())):
    if key not in dtm: continue
    s, b = read(href, 1000)                  # 1 m: crowns are 3-8 m across
    g, _ = read(dtm[key], 1000, Resampling.bilinear)   # the 2 m ground, brought to the same metres
    h = s - g
    h[(s < -1000) | (g < -1000)] = 0
    hs = ndimage.gaussian_filter(h, 1.)
    peak = (hs == ndimage.maximum_filter(hs, size=5)) & (hs > MIN_H)
    ys, xs = np.nonzero(peak)
    # falls away on every side, 2-3 m out: a crown's top, not a ridge or a flat roof
    drop = np.full(ys.size, np.inf)
    for dy, dx in ring:
        yy, xx = np.clip(ys + dy, 0, 999), np.clip(xs + dx, 0, 999)
        drop = np.minimum(drop, hs[ys, xs] - hs[yy, xx])
    tree = drop > .35
    ys, xs = ys[tree], xs[tree]
    E = b.left + (xs + .5); N = b.top - (ys + .5)
    lon, lat = to84.transform(E, N)
    rx, rz = rend(np.asarray(lat), np.asarray(lon))
    ci, cj = (rz // CELL).astype(int) - cz0, (rx // CELL).astype(int) - cx0
    ok = (ci >= 0) & (cj >= 0) & (ci < H) & (cj < W) & ~in_house(rx, rz)
    for i, j, hh, px, pz in zip(ci[ok], cj[ok], h[ys, xs][ok], rx[ok], rz[ok]):
        if hh > top[i, j]: top[i, j] = hh; pos[i, j] = (px / CELL - (j + cx0), pz / CELL - (i + cz0))
    # the woods' density: of the tile's metres in each cell, how many are under a crown
    yy, xx = np.mgrid[0:1000:2, 0:1000:2]
    lon, lat = to84.transform(b.left + xx + 1., b.top - yy - 1.)
    rx, rz = rend(np.asarray(lat), np.asarray(lon))
    ci, cj = (rz // CELL).astype(int) - cz0, (rx // CELL).astype(int) - cx0
    ok = (ci >= 0) & (cj >= 0) & (ci < H) & (cj < W)
    idx = ci[ok] * W + cj[ok]
    seen += np.bincount(idx, minlength=H * W).reshape(H, W)
    under = (h[yy, xx] > MIN_H) & ~in_house(rx, rz)
    crown += np.bincount(idx, weights=under[ok].astype(float), minlength=H * W).reshape(H, W)
    hv = np.where(under, h[yy, xx], 0.)[ok]
    o = np.lexsort((hv, idx)); last = o[np.r_[idx[o][1:] != idx[o][:-1], True]]
    better = hv[last] > alt[idx[last]]; c = idx[last][better]
    alt[c] = hv[last][better]; altpos[c] = np.stack([rx[ok][last][better], rz[ok][last][better]], -1)
    if k % 10 == 0: print(f'  {k + 1}/{len(dsm)}', flush=True)

frac = np.where(seen > 0, crown / np.maximum(seen, 1), 0)
# in a close wood the crowns touch and few tops fall away on every side: a cell the crowns mostly cover
# holds a tree all the same, at its highest crown
fill = ((top == 0) & (frac >= .35)).ravel() & (alt >= MIN_H)
jj, ii = np.meshgrid(np.arange(W) + cx0, np.arange(H) + cz0)
top.ravel()[fill] = alt[fill]
pos.reshape(-1, 2)[fill] = altpos[fill] / CELL - np.stack([jj.ravel(), ii.ravel()], -1)[fill]
print(f'{fill.sum()} trees in close woods from their highest crown', flush=True)
# above the treeline: a mast or a rock, which the renderer stood up as trees, from afar as blocks on the ridge
dem = np.asarray(Image.open(os.path.join(d, name + '.png')).convert('RGB')).astype(float)
dem = dem[..., 0] * 256 + dem[..., 1] + dem[..., 2] / 256 - 32768
ground = dem[np.clip(((ii + .5) * CELL / m['m']).astype(int), 0, dem.shape[0] - 1), np.clip(((jj + .5) * CELL / m['m']).astype(int), 0, dem.shape[1] - 1)]
high = ground > TREELINE
print(f'{(high & (top > 0)).sum()} crowns above {TREELINE:.0f} m left out', flush=True)
top[high] = 0; frac[high] = 0
img = np.dstack([np.clip(np.round(top * 5), 0, 255), np.clip(pos[..., 0] * 255, 0, 255), np.clip(pos[..., 1] * 255, 0, 255),
                 1 + np.clip(frac * 254, 0, 254)]).round().astype(np.uint8)
Image.fromarray(img, 'RGBA').save(os.path.join(d, name + '-canopy.png'))
json.dump({'cx0': cx0, 'cz0': cz0, 'w': W, 'h': H, 'cell': CELL}, open(os.path.join(d, name + '-canopy.json'), 'w'))
t = top[top > 0]
print(f'wrote {name}-canopy.png: {W}x{H} cells, {t.size} trees, height median {np.median(t):.0f} m, 90% under {np.percentile(t, 90):.0f} m')
