"""A mountain lake and the slopes round it, finer than the height map has them, where no better survey
is to be had (Fitz Roy's laguna; the map there is 30 m a sample). The lake's outline is OpenStreetMap's;
its shore is a beach that rises into the map's ground; and the slopes get the runnels, ribs and crags
that rock of their steepness has, drawn along the way the water runs. Written as the place's detailed
survey (the weights' blue: where crags stand out of the scree), so prep.py and scene.py take it for any other.
Usage: python3 -I blender/tarn.py DATA PLACE [bake.json]
The place's "tarn" in bake.json: "outlines", rings of [latitude, longitude].
DATA/NAME-photo.npz, where there is one, is what photographs of the slopes have measured (sfm.py), on a
grid of the height map's pixels from x0, y0, step to a cell: "h" the heights, "away" metres to the nearest
measured point, "rock" the rock's colour, the middle of many photographs' and a few metres wide, "snow" where
that is snow, "bare" where they saw rock, whatever the satellite sees. There the slope is as measured, none of it drawn; and NAME-ground.png is that colour (sRGB), in
the alpha where it is known."""
import json, math, os, sys
import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage
from scipy.spatial import cKDTree
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ground import Ground, bilinear, ramp

STEP = 4          # texels to one of the height map's
SIZE = 2048       # texels across
AHEAD = 1300.     # metres from the camera to the survey's middle

def main():
    data, place = sys.argv[1:3]
    cfg = sys.argv[3] if len(sys.argv) > 3 else os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'bake.json')
    conf = json.load(open(cfg))[place]
    q = dict(kv.split('=', 1) for kv in conf['view'].split('&'))
    out = os.path.join(data, q['dem'] + '-detail')
    for f in (out + '.json', out + '.png', out + '-w.png'):
        if os.path.exists(f): os.remove(f)
    g = Ground(data, q['dem']); mpp = g.m / STEP
    v, l = [float(t) for t in q['view'].split(',')], [float(t) for t in q['look'].split(',')]
    ex, ez = g.merc(v[0], v[1]); lx, lz = g.merc(l[0], l[1]); head = math.atan2(lx - ex, -(lz - ez))
    x0, y0 = (round((c + s * AHEAD) / g.m - SIZE / STEP / 2) for c, s in ((ex, math.sin(head)), (ez, -math.cos(head))))
    a = (np.arange(SIZE) + .5) / STEP - .5
    base = ndimage.map_coordinates(g.dem.astype(np.float64), np.meshgrid(y0 + a, x0 + a, indexing='ij'), order=3, mode='nearest')
    rng = np.random.default_rng(5)
    # the way down, off ground smoothed to the size of what is drawn along it
    gy, gx = np.gradient(ndimage.gaussian_filter(base, 12 / mpp), mpp); slope = np.hypot(gx, gy); n = np.maximum(slope, 1e-6)
    u, w = (gx / n).astype(np.float32), (gy / n).astype(np.float32)
    # how much rock stands out: nothing on the flats, all of it from some 40 degrees
    rocky = ramp(.12, .85, ndimage.gaussian_filter(slope, 8 / mpp))
    # ice and snow, as the satellite sees them, are smooth
    sat = np.asarray(Image.open(os.path.join(data, q['dem'] + '-color.png')).convert('RGB')).astype(np.float64).min(2)
    k = sat.shape[1] / g.meta['w']; r, c = np.meshgrid((y0 + a + .5) * k - .5, (x0 + a + .5) * k - .5, indexing='ij')
    ice = ndimage.gaussian_filter(ramp(205., 240., ndimage.map_coordinates(sat, [r, c], order=1, mode='nearest')), 10 / mpp)
    Y, X = np.mgrid[0:SIZE, 0:SIZE].astype(np.float32); add = np.zeros((SIZE, SIZE))
    def soft(size): a = ndimage.gaussian_filter(rng.normal(size=(SIZE, SIZE)), size / mpp); return a / a.std()
    # as far as photographs have measured it, the ground is that
    photo = os.path.join(data, q['dem'] + '-photo.npz'); told = snow = firm = rough = np.zeros((SIZE, SIZE))
    if os.path.exists(photo):
        f = np.load(photo); r, c = np.meshgrid((y0 + a + .5 - float(f['y0'])) / float(f['step']) - .5, (x0 + a + .5 - float(f['x0'])) / float(f['step']) - .5, indexing='ij')
        read = lambda k, out, order=1: ndimage.map_coordinates(f[k].astype(np.float64), [r, c], order=order, cval=out)
        inside = (r > 0) & (c > 0) & (r < f['h'].shape[0] - 1) & (c < f['h'].shape[1] - 1)
        base = np.where(inside, read('h', 0., 3), base); snow = ramp(.08, .3, ndimage.gaussian_filter(read('snow', 0.), 9 / mpp)); away = read('away', 999.); told = ramp(45., 6., away); bare = read('bare', 0.)
        rough = np.abs(base - ndimage.gaussian_filter(base, 5 / mpp)); rough = np.sqrt(ndimage.gaussian_filter(rough ** 2, 8 / mpp))
        gy, gx = np.gradient(ndimage.gaussian_filter(base, 6 / mpp), mpp); steep = np.hypot(gx, gy)
        colour = np.stack([ndimage.map_coordinates(f['rock'][..., k].astype(np.float64), [r, c], order=1, mode='nearest') for k in range(3)], -1)
        # rock where it is steep or broken or has a colour of its own; the rest is what has fallen from it
        firm = ramp(.35, .75, .8 * ramp(.6, 1.05, steep) + .5 * ramp(.3, 1., rough) + .35 * ramp(1.45, 1.9, colour[..., 0] / np.maximum(colour[..., 2], .01)) + .12 * soft(16) + .08 * soft(4))
    # each its width across the slope, its length down it and its height, in metres
    for wide, long, high in ((70., 320., 13.), (28., 130., 6.), (11., 45., 2.4), (6., 14., 1.2)):
        seed = ndimage.gaussian_filter(rng.normal(size=(SIZE, SIZE)), wide / 2.5 / mpp).astype(np.float32); s = seed.copy()
        step = max(2., wide / 5 / mpp)
        for way in (1, -1):
            y, x = Y.copy(), X.copy()
            for _ in range(int(long / 2 / (step * mpp))):
                at = np.clip(np.rint(y), 0, SIZE - 1).astype(np.int32) * SIZE + np.clip(np.rint(x), 0, SIZE - 1).astype(np.int32)
                s += seed.ravel()[at]; y += way * step * w.ravel()[at]; x += way * step * u.ravel()[at]
        s /= s.std(); add += high * (1. - np.abs(np.tanh(s * .9)) * 1.9)
    # crags stand out of the scree in patches, the more the steeper
    crag = ramp(.05, .5, .55 * soft(32) + .4 * soft(9) + .25 * soft(3) + 3.4 * (ndimage.gaussian_filter(slope, 14 / mpp) - .62)) * (1 - ice)
    h = base + add * rocky * (1 - .9 * ice) * (1 - told); wx, wy = 5 * soft(9) + 1.5 * soft(3), 5 * soft(9) + 1.5 * soft(3)
    # along a crest they stand in spires
    crest = ramp(4., 26., base - ndimage.gaussian_filter(base, 55 / mpp)) * ramp(-.1, .8, soft(28)) * (1 - ice); crag = np.maximum(crag, crest) * (1 - told) + told * firm * (1 - snow) * (.14 + .16 * ramp(.7, 1.8, rough) + .5 * ramp(7., 20., base - ndimage.gaussian_filter(base, 45 / mpp)))
    # the rock breaks in blocks, each a flat face turned its own way, blocks within blocks
    px, py = X * mpp + wx, Y * mpp + wy
    for size, high in ((34., 7.), (13., 3.2), (5.5, 1.5)):
        n = int(SIZE * mpp / size) + 3; c = (np.mgrid[0:n, 0:n].reshape(2, -1).T - 1 + rng.random((n * n, 2))) * size
        k = cKDTree(c).query(np.stack([py, px], -1).reshape(-1, 2), workers=-1)[1].reshape(SIZE, SIZE)
        rise = rng.uniform(-.5, .5, n * n)[k]; ty, tx = (rng.normal(0, .55, n * n)[k] for _ in range(2))
        h += high * (rise + ((py - c[k, 0]) * ty + (px - c[k, 1]) * tx) / size + .9 * crest * np.maximum(rise, 0) * 2) * crag
    water = np.zeros((SIZE, SIZE), bool); level = np.zeros((SIZE, SIZE))
    for ring in conf['tarn']['outlines']:
        p = [g.merc(la, lo) for la, lo in ring]; im = Image.new('L', (SIZE, SIZE))
        ImageDraw.Draw(im).polygon([((x / g.m - x0) * STEP, (z / g.m - y0) * STEP) for x, z in p], fill=1)
        m = np.asarray(im) > 0; water |= m; inner = ndimage.binary_erosion(m, iterations=int(25 / mpp))
        level[m] = round(float(np.median(base[inner if inner.any() else m])), 2)
    d, (j, i) = ndimage.distance_transform_edt(~water, return_indices=True); d *= mpp; lv = level[j, i]
    by_water = ramp(26., 6., d) * ramp(-.4, 1., soft(14))
    # fallen blocks lie about below, most of them small
    for size, high, one in ((21., 4.2, .3), (10., 2.2, .3), (5., 1.1, .35)):
        n = int(SIZE * mpp / size) + 3; c = (np.mgrid[0:n, 0:n].reshape(2, -1).T - 1 + rng.random((n * n, 2))) * size
        far, k = cKDTree(c).query(np.stack([Y * mpp, X * mpp], -1).reshape(-1, 2), workers=-1); wide = rng.uniform(.14, .3, n * n) * size
        there = rng.random(n * n) < one
        h += (high * (wide / size / .3) * there)[k].reshape(SIZE, SIZE) * ramp(1.05, .65, (far / wide[k]).reshape(SIZE, SIZE)) * told * np.maximum(1 - .75 * firm, by_water) * (1 - snow) * np.maximum(ramp(-.6, .8, soft(35)), by_water)
    # and the scree is all stones
    h += (soft(1.) * .22 + soft(2.5) * .25) * ramp(.1, .4, slope) * (1 - crag) * (1 - ice) * (1 - .6 * told)
    h += ice * (1 - told) * .5 * ndimage.gaussian_filter(rng.normal(size=(SIZE, SIZE)), 5 / mpp) * 10
    # the beach: a gentle rise with the waves' and the ice's low ridges, then the ground
    lump = ndimage.gaussian_filter(rng.normal(size=(SIZE, SIZE)), 4 / mpp); lump /= lump.std()
    beach = lv + .05 + .085 * d + (.10 * np.sin(d / 1.7 + lump) + .12 * lump) * ramp(1., 6., d)
    # rock that was measured goes down into the water as it is, no beach before it
    near = ramp(34., 5., d) * (1 - told); y = np.where(water, lv, beach * near + np.where(d < 30., np.minimum(np.maximum(h, lv + .08 + .4 * d), lv + .25 + 1.3 * d), h) * (1 - near))
    # drawn smooth along the water itself, where a survey a metre wide stood in teeth
    k = told * ramp(18., 9., d) * ~water; y = y * (1 - k) + np.maximum(ndimage.gaussian_filter(y, 3.2 / mpp), lv + .08) * k
    # and a wall steeper than the mesh can follow tore it into a comb
    gy, gx = np.gradient(y, mpp); k = told * ndimage.gaussian_filter(ramp(1.7, 3., np.hypot(gx, gy)), 2 / mpp) * ~water * (1 - .75 * ramp(7., 20., base - ndimage.gaussian_filter(base, 45 / mpp))); k = np.minimum(k * 1.6, 1); y = y * (1 - k) + ndimage.gaussian_filter(y, 3.2 / mpp) * k
    e = np.minimum(np.arange(SIZE), np.arange(SIZE)[::-1]) / SIZE; edge = ramp(0., .08, np.minimum(e[:, None], e[None, :]))
    t = y + 32768; r = np.floor(t / 256); gg = np.floor(t - r * 256); b = np.floor((t - r * 256 - gg) * 256)
    Image.fromarray(np.stack([r, gg, b], -1).astype(np.uint8)).save(out + '.png')
    Image.fromarray(np.stack([edge * 255, water * 255., np.where(told > .02, crag * (1 - told) + told * firm, crag) * 255], -1).round().astype(np.uint8)).save(out + '-w.png')
    if told.any():
        srgb = np.where(colour < .0031308, colour * 12.92, 1.055 * np.maximum(colour, 0) ** (1 / 2.4) - .055)
        # a hole no camera saw into is the same rock as all round it
        white = ice * ramp(50., 120., d) * (1 - bare); known = np.maximum(told, ramp(150., 80., away)) * (1 - np.maximum(snow, white))
        Image.fromarray((np.concatenate([srgb, known[..., None]], -1) * 255).round().clip(0, 255).astype(np.uint8), 'RGBA').save(out[:-len('detail')] + 'ground.png')
    json.dump(dict(step=STEP, x0=x0, y0=y0, w=SIZE, h=SIZE), open(out + '.json', 'w'))
    print(place, 'water', round(water.sum() * mpp * mpp / 1e4, 1), 'ha at', sorted(set(level[water].tolist())))

if __name__ == '__main__': main()
