"""Cloud-free true colour from Sentinel-2 L2A (AWS open data), on a DEM's grid.
Takes late-summer scenes, masks cloud and cloud shadow with the scene classification, keeps the median.
Usage: python3 -I color.py DIR NAME [MONTHS]  (writes NAME-color.png)"""
import json, math, os, re, sys, urllib.request
import numpy as np, rasterio, mgrs
from rasterio.vrt import WarpedVRT
from rasterio.transform import from_origin
from rasterio.enums import Resampling
from PIL import Image

os.environ['GDAL_DISABLE_READDIR_ON_OPEN'] = 'EMPTY_DIR'
d, name = sys.argv[1], sys.argv[2]
months = [int(x) for x in (sys.argv[3] if len(sys.argv) > 3 else '8,9').split(',')]
m = json.load(open(os.path.join(d, name + '.json')))
n = 2 ** m['z'] * 256; R = 6378137.0; C = 2 * math.pi * R
step = 2; W, H = m['w'] // step, m['h'] // step
x0 = m['ox'] / n * C - C / 2; y0 = C / 2 - m['oy'] / n * C; px = C / n * step
tr = from_origin(x0, y0, px, px)
def lat_lon(xp, yp):
    lon = (xp + m['ox']) / n * 360 - 180
    return math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * (yp + m['oy']) / n)))), lon
tiles = set()
for fx in (0.02, 0.5, 0.98):
    for fy in (0.02, 0.5, 0.98):
        tiles.add(mgrs.MGRS().toMGRS(*lat_lon(fx * m['w'], fy * m['h']), MGRSPrecision=0))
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
    rgb[:, ~ok] = np.nan
    stack.append(rgb)
    print(' used', p.split('/')[-2], 'cloud', round(cc, 1), 'valid', round(ok.mean() * 100), '%', flush=True)
a = np.nanmedian(np.stack(stack), axis=0)
hole = np.isnan(a[0]); a = np.nan_to_num(a, nan=0)
print('holes', round(hole.mean() * 100, 2), '%')
Image.fromarray(np.clip(a, 0, 255).astype(np.uint8).transpose(1, 2, 0)).save(os.path.join(d, name + '-color.png'))
