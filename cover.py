"""Land cover from ESA WorldCover 10 m, resampled onto a DEM's grid.
Usage: python3 -I cover.py DIR NAME  (reads NAME.json, writes NAME-cover.png)"""
import json, math, os, sys
import numpy as np, rasterio
from rasterio.windows import from_bounds
from PIL import Image

d, name = sys.argv[1], sys.argv[2]
m = json.load(open(os.path.join(d, name + '.json')))
n = 2 ** m['z'] * 256
def ll(px, py):
    lon = (px + m['ox']) / n * 360 - 180
    lat = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * (py + m['oy']) / n))))
    return lat, lon
step = 2  # one cover texel per two DEM texels: ~13 m, close to the 10 m source
W, H = m['w'] // step, m['h'] // step
xs = (np.arange(W) + 0.5) * step; ys = (np.arange(H) + 0.5) * step
lons = (xs + m['ox']) / n * 360 - 180
lats = np.degrees(np.arctan(np.sinh(np.pi * (1 - 2 * (ys + m['oy']) / n))))
out = np.zeros((H, W), np.uint8)
for la0 in range(int(math.floor(lats.min() / 3) * 3), int(lats.max()) + 1, 3):
    for lo0 in range(int(math.floor(lons.min() / 3) * 3), int(lons.max()) + 1, 3):
        t = f"{'N' if la0 >= 0 else 'S'}{abs(la0):02d}{'E' if lo0 >= 0 else 'W'}{abs(lo0):03d}"
        url = f"/vsicurl/https://esa-worldcover.s3.eu-central-1.amazonaws.com/v200/2021/map/ESA_WorldCover_10m_2021_v200_{t}_Map.tif"
        try: src = rasterio.open(url)
        except Exception as e: print('no tile', t); continue
        with src:
            b = (max(lons.min(), lo0), max(lats.min(), la0), min(lons.max(), lo0 + 3), min(lats.max(), la0 + 3))
            if b[0] >= b[2] or b[1] >= b[3]: continue
            win = from_bounds(*b, src.transform).round_offsets().round_lengths()
            a = src.read(1, window=win); tr = src.window_transform(win)
            cols = np.floor((lons - tr.c) / tr.a).astype(int); rows = np.floor((lats - tr.f) / tr.e).astype(int)
            ci = (cols >= 0) & (cols < a.shape[1]); ri = (rows >= 0) & (rows < a.shape[0])
            sub = a[np.clip(rows, 0, a.shape[0] - 1)][:, np.clip(cols, 0, a.shape[1] - 1)]
            mask = ri[:, None] & ci[None, :]
            out[mask] = sub[mask]
Image.fromarray(out).save(os.path.join(d, name + '-cover.png'))
vals, cnt = np.unique(out, return_counts=True)
print(name, out.shape, {int(v): round(c / out.size * 100, 1) for v, c in zip(vals, cnt)})
