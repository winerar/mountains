"""A mountain lake and the slopes round it, finer than the height map has them, where no better survey
is to be had (Fitz Roy's laguna; the map there is 30 m a sample). The lake's outline is OpenStreetMap's;
its shore is a beach that rises into the map's ground; and the slopes get the runnels, ribs and crags
that rock of their steepness has, drawn along the way the water runs. Written as the place's detailed
survey (the weights' blue: where crags stand out of the scree), so prep.py and scene.py take it for any other.
Usage: python3 -I blender/tarn.py DATA PLACE [bake.json]
The place's "tarn" in bake.json: "outlines", rings of [latitude, longitude]; "ground", optionally, a file
beside bake.json of what the slopes are made of, rings too: "hill" the ground it knows, bedded gneiss but
for its "tan" slabs a glacier has polished, "rust", "scree" and the "dark" rock that stands in spires.
Written as NAME-ground.png: tan, rust and scree in the colours, the hill in the alpha."""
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
    # what it is made of: the rings' edges frayed, as scree runs into rock
    made = {}; cuts = []
    if 'ground' in conf['tarn']:
        fray = [15 * soft(38) + 9 * soft(12) + 4 * soft(4) + 1.5 * soft(1.2) for _ in range(2)]
        for kind, rings in json.load(open(os.path.join(os.path.dirname(os.path.abspath(cfg)), conf['tarn']['ground']))).items():
            if kind == 'cuts': cuts = rings
            if kind in ('about', 'cuts'): continue
            im = Image.new('L', (SIZE, SIZE))
            for ring in rings: ImageDraw.Draw(im).polygon([((x / g.m - x0) * STEP, (z / g.m - y0) * STEP) for x, z in (g.merc(la, lo) for la, lo in ring)], fill=1)
            m = ndimage.gaussian_filter(np.asarray(im).astype(np.float64), (5 if kind not in ('dark', 'hill') else 1.5) / mpp)
            made[kind] = ndimage.map_coordinates(m, [Y + fray[0] * (.25 if kind == 'hill' else 1) / mpp, X + fray[1] * (.25 if kind == 'hill' else 1) / mpp], order=1)
    none = np.zeros((SIZE, SIZE)); hill, tan, rust, scree, dark = (made.get(k, none) for k in ('hill', 'tan', 'rust', 'scree', 'dark'))
    gneiss = np.clip(hill - tan - scree - dark - .8 * rust, 0, 1)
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
    crag = crag * (1 - hill) + np.clip(dark + gneiss * .75 * ramp(-.5, .9, soft(24)) + tan * .22 * ramp(.2, 1.2, soft(20)), 0, 1) * hill
    h = base + add * rocky * (1 - .9 * ice) * (1 - hill * (1 - .45 * gneiss - .2 * scree - .7 * dark - .15 * tan - .2 * rust)); wx, wy = 5 * soft(9) + 1.5 * soft(3), 5 * soft(9) + 1.5 * soft(3)
    # along a crest they stand in spires
    crest = ramp(4., 26., base - ndimage.gaussian_filter(base, 55 / mpp)) * ramp(-.1, .8, soft(28)) * (1 - ice) * (1 - hill * (1 - dark)); crag = np.maximum(crag, crest)
    # the rock breaks in blocks, each a flat face turned its own way, blocks within blocks
    px, py = X * mpp + wx, Y * mpp + wy
    for size, high in ((34., 7.), (13., 3.2), (5.5, 1.5)):
        n = int(SIZE * mpp / size) + 3; c = (np.mgrid[0:n, 0:n].reshape(2, -1).T - 1 + rng.random((n * n, 2))) * size
        k = cKDTree(c).query(np.stack([py, px], -1).reshape(-1, 2), workers=-1)[1].reshape(SIZE, SIZE)
        rise = rng.uniform(-.5, .5, n * n)[k]; ty, tx = (rng.normal(0, .55, n * n)[k] for _ in range(2))
        h += high * (rise + ((py - c[k, 0]) * ty + (px - c[k, 1]) * tx) / size + .9 * crest * np.maximum(rise, 0) * 2) * crag
    # gneiss lies in beds, each a ledge over the next, dipping into the hill; the polished slabs swell and
    # part along a few long joints
    bed = base + .30 * X * mpp - .22 * Y * mpp + 5 * soft(30) + 1.2 * soft(6)
    for thick, high in ((23., 7.), (8.3, 2.8)):
        q = bed / thick + .35 * soft(18); q -= np.floor(q)
        h += high * (np.minimum(q / .7, (1 - q) / .3) - .5) * gneiss * ramp(-1.2, .6, soft(22))
    h += tan * (3.4 * soft(26) + 1.7 * soft(9) + .45 * soft(2.5))
    # rounded lobes, big and small, a crease between each and the next, longer down the slope
    for size, high in ((44., 9.), (19., 5.), (8., 2.2), (4., .9)):
        n = int(SIZE * mpp / size) + 3; c = (np.mgrid[0:n, 0:n].reshape(2, -1).T - 1 + rng.random((n * n, 2))) * size
        far, k = cKDTree(c).query(np.stack([py + .4 * wy, px - .4 * wx], -1).reshape(-1, 2), workers=-1); up = rng.uniform(.45, 1., n * n)
        h += (high * (up[k] * (1 - (far / (.8 * size)) ** 2).clip(0) - .35)).reshape(SIZE, SIZE) * tan
    for size, deep in ((26., 3.), (9., 1.3), (4., .5)):
        n = int(SIZE * mpp / size) + 3; c = (np.mgrid[0:n, 0:n].reshape(2, -1).T - 1 + rng.random((n * n, 2))) * size
        two = cKDTree(c).query(np.stack([py + .6 * px, px - .2 * py], -1).reshape(-1, 2) * (.8, 1.), k=2, workers=-1)[0]
        h -= deep * ramp(1.6, .2, (two[:, 1] - two[:, 0]).reshape(SIZE, SIZE)) * tan
    # the dark rock stands in spires, sharp and leaning together
    for size, high in ((24., 20.), (11., 11.), (5.5, 5.)):
        n = int(SIZE * mpp / size) + 3; c = (np.mgrid[0:n, 0:n].reshape(2, -1).T - 1 + rng.random((n * n, 2))) * size
        far, k = cKDTree(c).query(np.stack([py, px], -1).reshape(-1, 2), workers=-1)
        h += (high * rng.random(n * n)[k] ** 1.6 * np.maximum(1 - far / (.75 * size), 0)).reshape(SIZE, SIZE) * dark * ramp(-3., 12., base - ndimage.gaussian_filter(base, 45 / mpp))
    # fallen blocks lie about below, most of them small
    for size, high, one in ((21., 4.2, .3), (10., 2.2, .3), (5., 1.1, .35)):
        n = int(SIZE * mpp / size) + 3; c = (np.mgrid[0:n, 0:n].reshape(2, -1).T - 1 + rng.random((n * n, 2))) * size
        far, k = cKDTree(c).query(np.stack([Y * mpp, X * mpp], -1).reshape(-1, 2), workers=-1); wide = rng.uniform(.14, .3, n * n) * size
        there = rng.random(n * n) < one
        h += (high * (wide / size / .3) * there)[k].reshape(SIZE, SIZE) * ramp(1.05, .65, (far / wide[k]).reshape(SIZE, SIZE)) * np.clip(scree + .5 * gneiss + .5 * tan, 0, 1) * ramp(-.6, .8, soft(35))
    # and the scree is all stones
    h += (soft(1.) * .22 + soft(2.5) * .25) * ramp(.1, .4, slope) * (1 - crag) * (1 - ice) * (1 - .8 * tan)
    h += ice * .5 * ndimage.gaussian_filter(rng.normal(size=(SIZE, SIZE)), 5 / mpp) * 10
    # no step sharper than the renderer's mesh can follow: it cut them into combs. The finer breaks are its own
    h = h * (1 - hill) + ndimage.gaussian_filter(h, 2.6 / mpp) * hill
    # the clefts that everyone knows the hill by, one side of each a lip over the other
    for line, deep, wide in cuts:
        im = Image.new('L', (SIZE, SIZE), 1); ImageDraw.Draw(im).line([((x / g.m - x0) * STEP, (z / g.m - y0) * STEP) for x, z in (g.merc(la, lo) for la, lo in line)], fill=0, width=1)
        away = ndimage.map_coordinates(ndimage.distance_transform_edt(np.asarray(im)) * mpp, [Y + 3 * wy / mpp * .3, X + 3 * wx / mpp * .3], order=1, mode='nearest')
        h += deep * (.45 * np.exp(-((away - 2 * wide) / (1.2 * wide)) ** 2) - np.exp(-(away / wide) ** 2))
    water = np.zeros((SIZE, SIZE), bool); level = np.zeros((SIZE, SIZE))
    for ring in conf['tarn']['outlines']:
        p = [g.merc(la, lo) for la, lo in ring]; im = Image.new('L', (SIZE, SIZE))
        ImageDraw.Draw(im).polygon([((x / g.m - x0) * STEP, (z / g.m - y0) * STEP) for x, z in p], fill=1)
        m = np.asarray(im) > 0; water |= m; inner = ndimage.binary_erosion(m, iterations=int(25 / mpp))
        level[m] = round(float(np.median(base[inner if inner.any() else m])), 2)
    d, (j, i) = ndimage.distance_transform_edt(~water, return_indices=True); d *= mpp; lv = level[j, i]
    # the beach: a gentle rise with the waves' and the ice's low ridges, then the ground
    lump = ndimage.gaussian_filter(rng.normal(size=(SIZE, SIZE)), 4 / mpp); lump /= lump.std()
    beach = lv + .05 + .085 * d + (.10 * np.sin(d / 1.7 + lump) + .12 * lump) * ramp(1., 6., d)
    near = ramp(34., 5., d); y = np.where(water, lv, beach * near + np.maximum(h, lv + .3) * (1 - near))
    e = np.minimum(np.arange(SIZE), np.arange(SIZE)[::-1]) / SIZE; edge = ramp(0., .08, np.minimum(e[:, None], e[None, :]))
    t = y + 32768; r = np.floor(t / 256); gg = np.floor(t - r * 256); b = np.floor((t - r * 256 - gg) * 256)
    Image.fromarray(np.stack([r, gg, b], -1).astype(np.uint8)).save(out + '.png')
    Image.fromarray(np.stack([edge * 255, water * 255., crag * 255], -1).round().astype(np.uint8)).save(out + '-w.png')
    if made: Image.fromarray((np.stack([tan, rust, scree, hill], -1) * 255).round().clip(0, 255).astype(np.uint8), 'RGBA').save(out[:-len('detail')] + 'ground.png')
    json.dump(dict(step=STEP, x0=x0, y0=y0, w=SIZE, h=SIZE), open(out + '.json', 'w'))
    print(place, 'water', round(water.sum() * mpp * mpp / 1e4, 1), 'ha at', sorted(set(level[water].tolist())))

if __name__ == '__main__': main()
