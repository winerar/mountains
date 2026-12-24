"""A place's heights from Copernicus GLO-90 in place of the Terrain Tiles', for mountains the tiles have
holes in: on Ararat's faces towards Armenia theirs sink up to a kilometre, and the smaller summit had
lost a side. 90 m a sample, but measured everywhere, the gullies down the cones in it.
Usage: python3 -I copernicus.py DATA NAME     (after dem.py, before sculpt.py)
Heights between the samples are a cubic spline's: by straight lines the slopes came out in facets."""
import json, math, os, sys, urllib.request
import numpy as np, rasterio
from PIL import Image
from scipy import ndimage
d, name = sys.argv[1], sys.argv[2]
m = json.load(open(os.path.join(d, name + '.json')))
cache = os.path.join(d, 'tiles'); os.makedirs(cache, exist_ok=True)
n = 2 ** m['z'] * 256
lon = (m['ox'] + np.arange(m['w']) + .5) / n * 360 - 180
lat = np.degrees(np.arctan(np.sinh(np.pi * (1 - 2 * (m['oy'] + np.arange(m['h']) + .5) / n))))
h = np.full((m['h'], m['w']), np.nan)
for la in range(math.floor(lat.min()), math.floor(lat.max()) + 1):
    for lo in range(math.floor(lon.min()), math.floor(lon.max()) + 1):
        t = f"Copernicus_DSM_COG_30_{'N' if la >= 0 else 'S'}{abs(la):02d}_00_{'E' if lo >= 0 else 'W'}{abs(lo):03d}_00_DEM"
        p = os.path.join(cache, t + '.tif')
        if not os.path.exists(p):
            with urllib.request.urlopen(f'https://copernicus-dem-90m.s3.amazonaws.com/{t}/{t}.tif', timeout=90) as r: b = r.read()
            open(p, 'wb').write(b)
        with rasterio.open(p) as ds: a, T = ds.read(1).astype(np.float64), ~ds.transform
        i, j = np.nonzero(np.floor(lon) == lo)[0], np.nonzero(np.floor(lat) == la)[0]
        r, c = np.meshgrid(T.e * lat[j] + T.f - .5, T.a * lon[i] + T.c - .5, indexing='ij')
        h[np.ix_(j, i)] = ndimage.map_coordinates(a, [r, c], order=3, mode='nearest')
v = h + 32768; r = np.floor(v / 256); g = np.floor(v - r * 256); b = np.floor((v - r * 256 - g) * 256)
Image.fromarray(np.stack([r, g, b], -1).astype(np.uint8)).save(os.path.join(d, name + '.png'))
# sculpt.py starts from the raw heights it kept, the tiles' own
raw = os.path.join(d, name + '-raw.png')
if os.path.exists(raw): os.remove(raw)
print(name, 'from Copernicus,', round(float(h.min())), 'to', round(float(h.max())), 'm')
