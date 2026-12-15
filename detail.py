"""Finer heights over part of a place, from a national survey, on the place's own grid.
Today: swissALTI3D (swisstopo, 2 m), so Switzerland only; outside it the base heights stay.
Usage: python3 -I detail.py DATA NAME LAT LON RADIUS_M [STEP]
Writes NAME-detail.png (terrarium encoding, base heights where the survey stops),
NAME-detail-w.png (red: how much to trust it, green: still water) and NAME-detail.json.
STEP: detail texels per base texel (default 3: about 2.2 m at zoom 14)."""
import json, math, os, sys, urllib.request
import numpy as np, rasterio
from rasterio.merge import merge
from rasterio.vrt import WarpedVRT
from rasterio.transform import from_origin
from rasterio.enums import Resampling
from PIL import Image
os.environ['GDAL_DISABLE_READDIR_ON_OPEN'] = 'EMPTY_DIR'
d, name, lat, lon, radius = sys.argv[1], sys.argv[2], float(sys.argv[3]), float(sys.argv[4]), float(sys.argv[5])
step = int(sys.argv[6]) if len(sys.argv) > 6 else 3
m = json.load(open(os.path.join(d, name + '.json')))
n = 2 ** m['z'] * 256; R = 6378137.0; C = 2 * math.pi * R
# the area, in base texels, snapped to whole texels
def merc(la, lo):
    s = math.sin(math.radians(la))
    return (lo + 180) / 360 * n - m['ox'], (0.5 - math.log((1 + s) / (1 - s)) / (4 * math.pi)) * n - m['oy']
cx, cy = merc(lat, lon); rpx = radius / m['m']
x0, y0 = max(0, int(cx - rpx)), max(0, int(cy - rpx)); x1, y1 = min(m['w'], int(cx + rpx)), min(m['h'], int(cy + rpx))
W, H = (x1 - x0) * step, (y1 - y0) * step
def ll(px, py):
    X = (px + m['ox']) / n; Y = (py + m['oy']) / n
    return math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * Y)))), X * 360 - 180
la0, lo0 = ll(x0, y1); la1, lo1 = ll(x1, y0)
# swissALTI3D tiles that touch it, the latest survey of each
url = (f'https://data.geo.admin.ch/api/stac/v0.9/collections/ch.swisstopo.swissalti3d/items'
       f'?bbox={lo0},{la0},{lo1},{la1}&limit=100')
tiles = {}
while url:
    page = json.load(urllib.request.urlopen(url, timeout=60))
    for f in page['features']:
        year, key = f['id'].split('_')[1], f['id'].split('_')[2]
        href = next(a['href'] for a in f['assets'].values() if a.get('eo:gsd') == 2.0 and a['href'].endswith('.tif'))
        if key not in tiles or tiles[key][0] < year: tiles[key] = (year, href)
    url = next((l['href'] for l in page.get('links', []) if l.get('rel') == 'next'), None)
print(name, 'detail tiles', len(tiles), flush=True)
if not tiles: sys.exit('no swissALTI3D here')
srcs = [rasterio.open('/vsicurl/' + h) for _, h in tiles.values()]
mosaic, tr = merge(srcs, nodata=-9999)
prof = srcs[0].profile; prof.update(height=mosaic.shape[1], width=mosaic.shape[2], transform=tr, count=1, nodata=-9999, driver='GTiff')
tmp = os.path.join(d, name + '-detail-src.tif')
with rasterio.open(tmp, 'w', **prof) as o: o.write(mosaic)
px = C / n / step
dst = from_origin(x0 / n * C * 1 + m['ox'] / n * C - C / 2, C / 2 - (y0 + m['oy']) / n * C, px, px)
with rasterio.open(tmp) as s, WarpedVRT(s, crs='EPSG:3857', transform=dst, width=W, height=H, resampling=Resampling.bilinear, nodata=-9999) as v:
    hgt = v.read(1).astype(np.float64)
os.remove(tmp)
valid = hgt > -1000
# where the survey stops, carry on with the base heights, and fade between them over ~45 texels
base_img = np.asarray(Image.open(os.path.join(d, name + '.png')).convert('RGB')).astype(np.float64)
bh = base_img[..., 0] * 256 + base_img[..., 1] + base_img[..., 2] / 256 - 32768
ys = (np.arange(H) + 0.5) / step + y0 - 0.5; xs = (np.arange(W) + 0.5) / step + x0 - 0.5
iy = np.clip(np.floor(ys).astype(int), 0, m['h'] - 2); ix = np.clip(np.floor(xs).astype(int), 0, m['w'] - 2)
fy = (ys - iy)[:, None]; fx = (xs - ix)[None, :]
up = (bh[iy][:, ix] * (1 - fx) + bh[iy][:, ix + 1] * fx) * (1 - fy) + (bh[iy + 1][:, ix] * (1 - fx) + bh[iy + 1][:, ix + 1] * fx) * fy
hgt = np.where(valid, hgt, up)
def box(a, r):
    c = np.cumsum(np.cumsum(np.pad(a, ((r + 1, r), (r + 1, r)), mode='edge'), 0), 1)
    return (c[2 * r + 1:, 2 * r + 1:] - c[:-2 * r - 1, 2 * r + 1:] - c[2 * r + 1:, :-2 * r - 1] + c[:-2 * r - 1, :-2 * r - 1]) / (2 * r + 1) ** 2
wgt = valid.astype(np.float64)
wgt[[0, -1], :] = 0; wgt[:, [0, -1]] = 0           # fade at the edges of the area too
wgt = box(wgt, 22); wgt = np.clip((wgt - 0.5) * 2, 0, 1); wgt = wgt * wgt * (3 - 2 * wgt)
# still water: the survey sets a lake to one level, so it is flat to the centimetre
def run(a, r, f):
    o = a.copy()
    for k in range(1, r + 1):
        for ax in (0, 1):
            o = f(o, np.roll(a, k, ax)); o = f(o, np.roll(a, -k, ax))
    return o
hi = run(run(hgt, 2, np.maximum), 0, np.maximum); lo = run(hgt, 2, np.minimum)
flat = ((hi - lo) < 0.05) & valid
lake = box(flat.astype(np.float64), 4) > 0.97            # drop specks and flat roofs
lake = box(lake.astype(np.float64), 5) > 0.02            # back out to the shore
lake &= flat | (box(flat.astype(np.float64), 2) > 0.3)
for _ in range(12):                                      # grow to the shore: same level, next to the lake
    lf = lake.astype(np.float64); near = box(lf, 2)
    level = box(hgt * lf, 2) / np.maximum(near, 1e-9)
    lake |= (near > 0) & (np.abs(hgt - level) < 0.08) & valid
water = box(lake.astype(np.float64), 1)
print(name, 'still water', round(lake.mean() * 100, 2), '%', flush=True)
v = hgt + 32768
r = np.floor(v / 256); g = np.floor(v - r * 256); b = np.floor((v - r * 256 - g) * 256)
img = np.stack([r, g, b], -1).clip(0, 255).astype(np.uint8)
Image.fromarray(img).save(os.path.join(d, name + '-detail.png'))
Image.fromarray(np.stack([(wgt * 255).round(), (water * 255).round(), np.zeros_like(wgt)], -1).astype(np.uint8)).save(os.path.join(d, name + '-detail-w.png'))
json.dump({'x0': x0, 'y0': y0, 'step': step, 'w': W, 'h': H}, open(os.path.join(d, name + '-detail.json'), 'w'))
print(name, 'detail', (W, H), round(m['m'] / step, 2), 'm/px', 'valid', round(valid.mean() * 100), '%', 'max', round(hgt.max()))
