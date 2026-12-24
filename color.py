"""Cloud-free true colour from Sentinel-2 L2A (AWS open data), on a DEM's grid.
Takes late-summer scenes, masks cloud and cloud shadow with the scene classification, keeps the median.
Usage: python3 -I color.py DIR NAME [MONTHS]  (writes NAME-color.png)
       python3 -I color.py DIR NAME MONTHS LAT0,LON0,LAT1,LON1
The second takes a box of it at the satellite's own 10 m, for a mountain seen through a long lens, and
writes NAME-ortho.png and NAME-ortho.json as ortho.py does."""
import json, math, os, re, sys, urllib.request
import numpy as np, rasterio, mgrs
from rasterio.vrt import WarpedVRT
from rasterio.transform import from_origin
from rasterio.enums import Resampling
from PIL import Image
from scipy import ndimage

os.environ['GDAL_DISABLE_READDIR_ON_OPEN'] = 'EMPTY_DIR'
d, name = sys.argv[1], sys.argv[2]
months = [int(x) for x in (sys.argv[3] if len(sys.argv) > 3 else '8,9').split(',')]
m = json.load(open(os.path.join(d, name + '.json')))
n = 2 ** m['z'] * 256; R = 6378137.0; C = 2 * math.pi * R
box = [float(v) for v in sys.argv[4].split(',')] if len(sys.argv) > 4 else None
# the piece of the map drawn, in its texels, and the texels of the map to one drawn
bx, by, bw, bh, step = 0, 0, m['w'], m['h'], 2
if box:
    def at(lat, lon): return (lon + 180) / 360 * n - m['ox'], (1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * n - m['oy']
    (xa, yb), (xb, ya) = at(box[0], box[1]), at(box[2], box[3])
    bx, by = max(0, int(xa)), max(0, int(ya)); bw, bh = min(m['w'], int(xb)) - bx, min(m['h'], int(yb)) - by
    step = 1 / max(1, round(m['m'] / 10))
W, H = round(bw / step), round(bh / step)
x0 = (m['ox'] + bx) / n * C - C / 2; y0 = C / 2 - (m['oy'] + by) / n * C; px = C / n * step
tr = from_origin(x0, y0, px, px)
def lat_lon(xp, yp):
    lon = (xp + m['ox']) / n * 360 - 180
    return math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * (yp + m['oy']) / n)))), lon
tiles = set()
for fx in (0.02, 0.5, 0.98):
    for fy in (0.02, 0.5, 0.98):
        tiles.add(mgrs.MGRS().toMGRS(*lat_lon(bx + fx * bw, by + fy * bh), MGRSPrecision=0))
B = 'https://sentinel-cogs.s3.us-west-2.amazonaws.com/'
def ls(prefix):
    x = urllib.request.urlopen(f'{B}?list-type=2&delimiter=/&prefix={prefix}', timeout=30).read().decode()
    return re.findall(r'<Prefix>([^<]*)</Prefix>', x)[1:]
scenes = []
# a square next to a latitude band's edge may be filed under the neighbouring band (38SMK is 38TMK)
bands = 'CDEFGHJKLMNPQRSTUVWX'
def filed(t):
    zone, band, sq = t[:2], t[2], t[3:5]
    i = bands.index(band)
    for b in band + bands[max(i - 1, 0):i] + bands[i + 1:i + 2]:
        if ls(f'sentinel-s2-l2a-cogs/{int(zone)}/{b}/{sq}/'): return zone, b, sq
    return zone, band, sq
for t in sorted(tiles):
    zone, band, sq = filed(t)
    for year in (2022, 2023, 2024):
        for mo in months:
            for p in ls(f'sentinel-s2-l2a-cogs/{int(zone)}/{band}/{sq}/{year}/{mo}/'):
                sid = p.rstrip('/').split('/')[-1]
                try: cc = json.load(urllib.request.urlopen(f'{B}{p}{sid}.json', timeout=30))['properties']['eo:cloud_cover']
                except Exception: continue
                scenes.append((cc, t, p))
scenes.sort()
print(name, 'tiles', sorted(tiles), 'scenes', len(scenes), 'best cloud', [round(s[0], 1) for s in scenes[:8]], flush=True)
if box:
    wide = np.asarray(Image.open(os.path.join(d, name + '-color.png')).convert('RGB').crop((bx / 2, by / 2, (bx + bw) / 2, (by + bh) / 2)).resize((W, H), Image.BICUBIC), np.float32).transpose(2, 0, 1)
    def broad(a, ok):
        # worked out an eighth the size: so wide a blur loses nothing by it
        def soft(c): return ndimage.gaussian_filter(np.pad(c, ((0, -H % 8), (0, -W % 8)), 'edge').reshape(-(-H // 8), 8, -(-W // 8), 8).mean((1, 3)), 15)
        under = np.maximum(soft(ok), 1e-3)
        return np.stack([np.asarray(Image.fromarray(soft(c * ok) / under).resize((W, H), Image.BILINEAR)) for c in a])
stack = []
per_tile = {}
for cc, t, p in scenes:
    if cc > 30 or per_tile.get(t, 0) >= 5: continue
    per_tile[t] = per_tile.get(t, 0) + 1
    opts = dict(crs='EPSG:3857', transform=tr, width=W, height=H)
    with rasterio.open(f'/vsicurl/{B}{p}TCI.tif') as s, WarpedVRT(s, resampling=Resampling.bilinear, **opts) as v:
        rgb = v.read().astype(np.float32)
    with rasterio.open(f'/vsicurl/{B}{p}SCL.tif') as s, WarpedVRT(s, resampling=Resampling.nearest, **opts) as v:
        scl = v.read(1)
    # keep vegetation, bare, water, snow; drop nodata, saturated, dark, cloud shadow, clouds, cirrus
    ok = np.isin(scl, [4, 5, 6, 11, 2]) & (rgb.sum(0) > 0)
    if box and ok.any():
        # every scene brought to the wide colour's tone, three kilometres at a time: the edges of the
        # satellite's passes, days and years apart, lay over the slopes as straight seams
        f = ok.astype(np.float32); rgb *= np.clip(broad(wide, f) / np.maximum(broad(rgb, f), 1), .5, 2)
    rgb[:, ~ok] = np.nan
    stack.append(rgb)
    print(' used', p.split('/')[-2], 'cloud', round(cc, 1), 'valid', round(ok.mean() * 100), '%', flush=True)
a = np.nanmedian(np.stack(stack), axis=0)
hole = np.isnan(a[0]); a = np.nan_to_num(a, nan=0)
print('holes', round(hole.mean() * 100, 2), '%')
a = np.clip(a, 0, 255).astype(np.uint8).transpose(1, 2, 0)
if box:
    # into the wide colour round it over half a kilometre
    e = np.minimum(np.arange(W), np.arange(W)[::-1])[None], np.minimum(np.arange(H), np.arange(H)[::-1])[:, None]
    fade = np.clip(np.minimum(*e) / 50, 0, 1) * ~hole * 255
    Image.fromarray(np.dstack([a, fade.astype(np.uint8)]), 'RGBA').save(os.path.join(d, name + '-ortho.png'), optimize=True)
    json.dump({'x0': bx, 'y0': by, 'step': round(1 / step), 'w': W, 'h': H}, open(os.path.join(d, name + '-ortho.json'), 'w'))
else: Image.fromarray(a).save(os.path.join(d, name + '-color.png'))
