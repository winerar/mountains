"""Ground colour at 2 m from swisstopo's SWISSIMAGE, in place of the satellite's 13 m where it reaches.
Usage: python3 -I ortho.py DATA NAME S,W,N,E [STEP]
  S,W,N,E  the box, degrees
  STEP     texels per base texel (default 3: about 2.2 m at zoom 14)
Writes NAME-ortho.png and NAME-ortho.json (x0, y0: base texels; step, w, h), on the place's own grid as
detail.py's survey. The photo is brought to the satellite's colours: a gain and an offset per channel,
fitted where both see the same ground, so the renderer's thresholds (snow, water, scree) hold as
before. SWISSIMAGE is flown in summer near midday, as the satellite passes: the shade it holds on
north faces is the shade the satellite colour already had."""
import json, math, os, sys, urllib.request
import numpy as np, rasterio
from rasterio.warp import reproject, Resampling
from rasterio.transform import from_origin
from PIL import Image
os.environ['GDAL_DISABLE_READDIR_ON_OPEN'] = 'EMPTY_DIR'
Image.MAX_IMAGE_PIXELS = None

d, name = sys.argv[1], sys.argv[2]
s_, w_, n_, e_ = map(float, sys.argv[3].split(','))
step = int(sys.argv[4]) if len(sys.argv) > 4 else 3
m = json.load(open(os.path.join(d, name + '.json')))
n = 2 ** m['z'] * 256; C = 2 * math.pi * 6378137.0
def merc(la, lo):
    s = math.sin(math.radians(la))
    return (lo + 180) / 360 * n - m['ox'], (0.5 - math.log((1 + s) / (1 - s)) / (4 * math.pi)) * n - m['oy']
xa, ya = merc(n_, w_); xb, yb = merc(s_, e_)
x0, y0 = max(0, int(xa)), max(0, int(ya)); x1, y1 = min(m['w'], int(math.ceil(xb))), min(m['h'], int(math.ceil(yb)))
W, H = (x1 - x0) * step, (y1 - y0) * step
res = C / (n * step)
dst_t = from_origin((x0 + m['ox']) / n * C - C / 2, C / 2 - (y0 + m['oy']) / n * C, res, res)

url = (f'https://data.geo.admin.ch/api/stac/v0.9/collections/ch.swisstopo.swissimage-dop10/items'
       f'?bbox={w_},{s_},{e_},{n_}&limit=100')
tiles = {}
while url:
    page = json.load(urllib.request.urlopen(url, timeout=60))
    for f in page['features']:
        year, key = f['id'].split('_')[1], f['id'].split('_')[2]
        href = next(a['href'] for a in f['assets'].values() if a.get('eo:gsd') == 2.0)
        if key not in tiles or tiles[key][0] < year: tiles[key] = (year, href)
    url = next((l['href'] for l in page.get('links', []) if l.get('rel') == 'next'), None)
print(f'{len(tiles)} tiles of SWISSIMAGE at 2 m, grid {W}x{H}', flush=True)

out = np.zeros((3, H, W), np.uint8)
for k, (year, href) in enumerate(sorted(tiles.values())):
    for tries in range(4):
        try:
            with rasterio.open('/vsicurl/' + href) as src:
                part = np.zeros((3, H, W), np.uint8)
                for b in range(3):
                    reproject(rasterio.band(src, b + 1), part[b], dst_transform=dst_t, dst_crs='EPSG:3857',
                              resampling=Resampling.average, dst_nodata=0)
            break
        except rasterio.errors.RasterioIOError:
            if tries == 3: raise
    got = part.any(0)
    out[:, got] = part[:, got]
    if k % 20 == 0: print(f'  {k + 1}/{len(tiles)}', flush=True)
have = out.any(0)

# the satellite's colour on the same ground, every 13 m: fit the photo to it there
sat = np.asarray(Image.open(os.path.join(d, name + '-color.png')).convert('RGB')).astype(np.float64)
cs = m['w'] / sat.shape[1]                     # base texels per colour texel
k = int(round(cs * step))                      # photo texels per colour texel
hh, ww = H // k * k, W // k * k
blk = out[:, :hh, :ww].reshape(3, hh // k, k, ww // k, k).astype(np.float64).mean((2, 4))
full = have[:hh, :ww].reshape(hh // k, k, ww // k, k).all((1, 3))
cy0, cx0 = int(round(y0 / cs)), int(round(x0 / cs))
sv = sat[cy0:cy0 + hh // k, cx0:cx0 + ww // k].transpose(2, 0, 1)
ph = blk[:, :sv.shape[1], :sv.shape[2]]; full = full[:sv.shape[1], :sv.shape[2]]
# fit on ground that is neither in deep shade nor snow nor water, where the two see alike
L = ph.mean(0)
ok = full & (L > 40) & (L < 200) & (sv.mean(0) > 8)
gain, off = [], []
for b in range(3):
    x, y = ph[b][ok], sv[b][ok]
    for _ in range(3):
        A = np.stack([x, np.ones_like(x)], 1); g, o = np.linalg.lstsq(A, y, rcond=None)[0]
        r = y - (g * x + o); keep = np.abs(r) < 2.5 * np.std(r); x, y = x[keep], y[keep]
    gain.append(g); off.append(o)
    print(f'channel {"RGB"[b]}: satellite = {g:.3f} x photo {o:+.1f}', flush=True)
img = np.stack([np.clip(out[b] * gain[b] + off[b], 0, 255) for b in range(3)], -1).astype(np.float32)
# alpha: where the photo is, faded over 100 m at its edge so the satellite colour takes over smoothly
from scipy import ndimage
mres = res * math.cos(math.radians((s_ + n_) / 2))
fade = np.clip(ndimage.distance_transform_edt(have) * mres / 100., 0, 1)
# and not in the photo's deep shade: the flight's shadows fall where the satellite's composite of many
# days saw the ground lit (a north face's ice read as dark rock); there the satellite's colour stays
sl = sat[cy0:cy0 + int(math.ceil(H / k)) + 1, cx0:cx0 + int(math.ceil(W / k)) + 1].mean(2).astype(np.float32)
sl = ndimage.zoom(sl, k, order=1)[:H, :W]
sl = np.pad(sl, ((0, H - sl.shape[0]), (0, W - sl.shape[1])), mode='edge')
pl = ndimage.gaussian_filter(img.mean(2), 8 / mres)
lit = np.clip((pl / np.maximum(ndimage.gaussian_filter(sl, 8 / mres), 1) - .45) / .25, 0, 1)
lit = ndimage.gaussian_filter(lit, 6 / mres)
print(f'in the photo\'s shade, the satellite\'s colour: {(lit[have] < .5).mean() * 100:.1f}% of it', flush=True)
fade *= lit
Image.fromarray(np.dstack([img, fade * 255]).round().astype(np.uint8), 'RGBA').save(os.path.join(d, name + '-ortho.png'))
json.dump({'x0': x0, 'y0': y0, 'step': step, 'w': W, 'h': H}, open(os.path.join(d, name + '-ortho.json'), 'w'))
print(f'wrote {name}-ortho.png: {W}x{H}, {have.mean() * 100:.0f}% covered')
