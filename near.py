"""The ground round a camera at half a metre, from a national survey, on the place's own grid: the
nearest rock, scree and banks are then the real ones, not invented. Today: swissALTI3D (swisstopo,
0.5 m), so Switzerland only.
Usage: python3 -I near.py DATA NAME TAG LAT LON RADIUS_M [STEP]
Writes NAME-near-TAG.png (terrarium heights) and NAME-near-TAG.json; the terrain page takes it
with near=TAG and fades it out towards its edges. The survey must cover the whole square: no
alpha for a trust map, since a browser premultiplies it into the heights and breaks them.
STEP: texels per base texel (default 13: about 0.51 m at zoom 14)."""
import json, math, os, sys, urllib.request
import numpy as np, rasterio
from rasterio.vrt import WarpedVRT
from rasterio.transform import from_origin
from rasterio.enums import Resampling
from PIL import Image
os.environ['GDAL_DISABLE_READDIR_ON_OPEN'] = 'EMPTY_DIR'
d, name, tag = sys.argv[1], sys.argv[2], sys.argv[3]
lat, lon, radius = float(sys.argv[4]), float(sys.argv[5]), float(sys.argv[6])
step = int(sys.argv[7]) if len(sys.argv) > 7 else 13
m = json.load(open(os.path.join(d, name + '.json')))
n = 2 ** m['z'] * 256; R = 6378137.0; C = 2 * math.pi * R
def merc(la, lo):
    s = math.sin(math.radians(la))
    return (lo + 180) / 360 * n - m['ox'], (0.5 - math.log((1 + s) / (1 - s)) / (4 * math.pi)) * n - m['oy']
def ll(px, py):
    X = (px + m['ox']) / n; Y = (py + m['oy']) / n
    return math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * Y)))), X * 360 - 180
cx, cy = merc(lat, lon); rpx = radius / m['m']
x0, y0 = max(0, int(cx - rpx)), max(0, int(cy - rpx)); x1, y1 = min(m['w'], int(cx + rpx)), min(m['h'], int(cy + rpx))
W, H = (x1 - x0) * step, (y1 - y0) * step
la0, lo0 = ll(x0, y1); la1, lo1 = ll(x1, y0)
url = (f'https://data.geo.admin.ch/api/stac/v0.9/collections/ch.swisstopo.swissalti3d/items'
       f'?bbox={lo0},{la0},{lo1},{la1}&limit=100')
tiles = {}
while url:
    page = json.load(urllib.request.urlopen(url, timeout=60))
    for f in page['features']:
        year, key = f['id'].split('_')[1], f['id'].split('_')[2]
        href = next((a['href'] for a in f['assets'].values() if a.get('eo:gsd') == 0.5 and a['href'].endswith('.tif')), None)
        if href and (key not in tiles or tiles[key][0] < year): tiles[key] = (year, href)
    url = next((l['href'] for l in page.get('links', []) if l.get('rel') == 'next'), None)
print(name, tag, 'near tiles', len(tiles), flush=True)
if not tiles: sys.exit('no swissALTI3D here')
# each tile warped straight onto the place's grid: never the whole mosaic in memory at once
px = C / n / step
dst = from_origin(x0 / n * C + m['ox'] / n * C - C / 2, C / 2 - (y0 + m['oy']) / n * C, px, px)
hgt = np.full((H, W), -9999., np.float32)
for _, href in tiles.values():
    with rasterio.open('/vsicurl/' + href) as s, WarpedVRT(s, crs='EPSG:3857', transform=dst, width=W, height=H,
                                                          resampling=Resampling.bilinear, nodata=-9999) as v:
        a = v.read(1)
    hgt = np.where(a > -1000, a, hgt)
valid = hgt > -1000
if not valid.all(): sys.exit(f'the survey covers {valid.mean() * 100:.1f} % of the square: take a smaller radius')
v = hgt.astype(np.float64) + 32768
r = np.floor(v / 256); g = np.floor(v - r * 256); b = np.floor((v - r * 256 - g) * 256)
img = np.stack([r, g, b], -1).clip(0, 255).astype(np.uint8)
Image.fromarray(img, 'RGB').save(os.path.join(d, f'{name}-near-{tag}.png'))
json.dump({'x0': x0, 'y0': y0, 'step': step, 'w': W, 'h': H}, open(os.path.join(d, f'{name}-near-{tag}.json'), 'w'))
print(name, tag, 'near', (W, H), round(m['m'] / step, 2), 'm/px')
