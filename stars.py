"""The night sky for blender/scene.py from d3-celestial's data (BSD, blender/stars/LICENSE): every star to
magnitude 8 with its colour, and the Milky Way's brightness from its outlines, five levels one in
another. Usage: python3 -I stars.py OUT.npz, with stars.8.json and mw.json from
https://github.com/ofrohn/d3-celestial/tree/master/data in the current folder. Writes
  star (N, 4): right ascension and declination in degrees, magnitude, B-V
  way (512, 1024): 0..255, right ascension 0..360 across, declination 90..-90 down"""
import json, sys
import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage

S = [(*f['geometry']['coordinates'], f['properties']['mag'], float(f['properties']['bv'] or .6)) for f in json.load(open('stars.8.json'))['features']]
S = np.array(S, np.float32); S[:, 0] %= 360

W, H = 2048, 1024
way = np.zeros((H, W), np.float32)
# the glow fades out into the sky: the outermost outline is the softest, or its edge showed as a line
SOFT = {'ol1': 30, 'ol2': 18, 'ol3': 10, 'ol4': 7, 'ol5': 5}
for f in json.load(open('mw.json'))['features']:
    g = f['geometry']; polys = g['coordinates'] if g['type'] == 'MultiPolygon' else [g['coordinates']]
    level = np.zeros((H, W), bool)
    for ring in (r for p in polys for r in p):
        a = np.array(ring, float); ra = np.unwrap(a[:, 0], period=360)
        dec = a[:, 1]
        # an edge that goes all the way round the sky closes by the south pole, not straight back across
        if abs(ra[-1] - ra[0]) > 180: ra, dec = np.append(ra, [ra[-1], ra[0]]), np.append(dec, [-90, -90])
        # even-odd, each ring drawn at every turn that reaches the map
        im = Image.new('1', (W, H)); d = ImageDraw.Draw(im)
        for k in (-720, -360, 0, 360, 720): d.polygon(list(zip((ra + k) / 360 * W, (90 - dec) / 180 * H)), fill=1)
        level ^= np.asarray(im)
    way += ndimage.gaussian_filter(level.astype(np.float32), SOFT[f['id']], mode=('nearest', 'wrap'))
way = (way / way.max() * 255).reshape(H // 2, 2, W // 2, 2).mean((1, 3))
np.savez_compressed(sys.argv[1], star=S.astype(np.float32), way=way.astype(np.uint8))
print(len(S), 'stars')
