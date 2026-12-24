"""Ponds on a plain the height map knows nothing of (Ararat's, from the Armash fish farm): water laid
in the ground with a dam round it, written as the place's detailed survey, so prep.py and scene.py
take it for any other lake.
Usage: python3 -I blender/pond.py DATA PLACE [bake.json]
The place's "ponds" in bake.json: outlines in metres right and ahead of the camera, along its view."""
import json, math, os, sys
import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ground import Ground, bilinear, ramp

STEP = 16         # texels to one of the height map's
SIZE = 1024       # texels across
DAM = .9          # metres the dams stand over the water

def main():
    data, place = sys.argv[1:3]
    cfg = sys.argv[3] if len(sys.argv) > 3 else os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'bake.json')
    conf = json.load(open(cfg))[place]
    q = dict(kv.split('=', 1) for kv in conf['view'].split('&'))
    out = os.path.join(data, q['dem'] + '-detail')
    # from the height map alone: an earlier run's ponds are not to be laid over themselves
    for f in (out + '.json', out + '.png', out + '-w.png'):
        if os.path.exists(f): os.remove(f)
    g = Ground(data, q['dem'])
    v, l = [float(t) for t in q['view'].split(',')], [float(t) for t in q['look'].split(',')]
    ex, ez = g.merc(v[0], v[1]); lx, lz = g.merc(l[0], l[1]); head = math.atan2(lx - ex, -(lz - ez))
    mpp = g.m / STEP
    x0, y0 = (round(c / g.m + s * 400 / g.m - SIZE / STEP / 2) for c, s in ((ex, math.sin(head)), (ez, -math.cos(head))))
    X, Z = np.meshgrid(x0 * g.m + (np.arange(SIZE) + .5) * mpp, y0 * g.m + (np.arange(SIZE) + .5) * mpp)
    # a plain: the height map's bumps of a metre or two are the radar's
    h = ndimage.gaussian_filter(bilinear(g.dem, X / g.m - .5, Z / g.m - .5).astype(np.float64), 120 / mpp)
    water = np.zeros((SIZE, SIZE), bool); level = np.zeros((SIZE, SIZE))
    for pond in conf['ponds']:
        im = Image.new('L', (SIZE, SIZE)); s, c = math.sin(head), math.cos(head)
        ImageDraw.Draw(im).polygon([((ex + a * s + r * c - x0 * g.m) / mpp, (ez - a * c + r * s - y0 * g.m) / mpp) for r, a in pond], fill=1)
        m = np.asarray(im) > 0; water |= m
        level[m] = round(float(np.median(h[m])) - .6, 2)
    d, (j, i) = ndimage.distance_transform_edt(~water, return_indices=True); d *= mpp
    lv = level[j, i]
    # a dam a cart's width across, its banks sloping to the water and to the fields
    k = ramp(26., 9., d)
    y = np.where(water, lv, (lv + DAM * ramp(0., 3., d)) * k + h * (1 - k))
    e = np.minimum(np.arange(SIZE), np.arange(SIZE)[::-1]) / SIZE; w = ramp(0., .08, np.minimum(e[:, None], e[None, :]))
    t = y + 32768; r = np.floor(t / 256); gg = np.floor(t - r * 256); b = np.floor((t - r * 256 - gg) * 256)
    Image.fromarray(np.stack([r, gg, b], -1).astype(np.uint8)).save(out + '.png')
    Image.fromarray(np.stack([w * 255, water * 255., water * 0], -1).round().astype(np.uint8)).save(out + '-w.png')
    json.dump(dict(step=STEP, x0=x0, y0=y0, w=SIZE, h=SIZE), open(out + '.json', 'w'))
    print(place, 'water', round(water.sum() * mpp * mpp / 1e4, 1), 'ha at', sorted(set(np.round(level[water], 2).tolist())))

if __name__ == '__main__': main()
