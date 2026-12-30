"""The ground and the trees of a view, ready for blender/scene.py: Blender's own Python has numpy
but not Pillow, and reading the place's big PNGs there would be slow.
Usage: python3 -I blender/prep.py DATA PLACE BAKE.json OUT.npz
PLACE is a view in bake.json (its dem, near, w, h, fov, view, look...). Writes OUT.npz:
  eye, target (3,): the camera and where it looks, renderer metres (x east, y up, z south)
  fov, w, h: the horizontal field of view in degrees, the frame in pixels
  fine_r (R,), fine_a (C,), fine_y (R, C): the ground in the view, on rings round the camera and
      rays across the view (azimuth, radians from north, clockwise): one ray every two pixels
      or so, and rings as far apart as the rays, but never nearer than the survey's half metre
  wide_r, wide_a, wide_y: the same, coarse, all round outside the view: it only casts shadows
  fine_lake, fine_level, fine_shore: on the same grid, how much is still water, its level (NaN off
      the lakes), metres in from the shore, metres over the nearest water (99 far from any), and
      the water's sheet: its level a little past the lake, under the shore (NaN elsewhere)
  boulders (N, 7): x, y, z of a boulder on the snow, its size, how far its foot stands over the
      nearest water, which scan it is and its turn (-1: any): the place's "stones" in bake.json, the half metre survey's lumps near the camera, and stones along the waterline
  trees (N, 4): x, y, z of the foot and the height, every tree of the lidar's canopy map
  reeds (N, 5), fine_dip and trees (N, 5): a summer plain's ("flora": "plain" in bake.json)
  relief_box (x0, z0, width, depth in metres), relief_lo, relief_range: OUT-relief.png, the ground's
      heights at the detailed survey's spacing (16 bits from lo over range), for the light: the
      mesh far off is a few of its texels apart and smooth shaded, and the ribs and gullies were lost
  ribs_box (as relief_box): OUT-ribs.png and OUT-chutes.png, a summit's rock ribs and the snow's chutes (ribs)
Heights are the drifted snow's top where drift.py laid it, else the bare ground; the earth's
curve (with the air's refraction, as the renderer has it) is taken off them."""
import json, math, os, sys
import numpy as np
from PIL import Image
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ground import Ground, EARTH, bilinear, ramp

RAY = 2.          # pixels between rays across the view
NEAREST = .5      # metres: the survey's spacing
MARGIN = 6.       # degrees past the view's edges, for what the camera's moves bring in

def query(s):
    return dict(kv.split('=', 1) for kv in s.split('&') if kv)

def curve(r):
    return r * r / (2 * EARTH) * .87

def rings(r0, r1, da, nearest):
    r = [r0]
    while r[-1] < r1: r.append(r[-1] + max(nearest, r[-1] * da))
    return np.array(r)

def grid(g, eye, r, a, surface):
    x = eye[0] + r[:, None] * np.sin(a)[None, :]
    z = eye[2] - r[:, None] * np.cos(a)[None, :]
    inside = (x > 0) & (z > 0) & (x < g.meta['w'] * g.m) & (z < g.meta['h'] * g.m)
    y = np.full(x.shape, np.nan, np.float32)
    f = (g.surface if surface else g.bare)
    y[inside] = f(x[inside], z[inside]) - curve(r[:, None].repeat(len(a), 1)[inside])
    return y

def ribs(g, low, streaks, cell=10.):
    """the rock ribs down a summit and the snow chutes between them, over all the ground above low: finer than
    the survey, whose summits are smooth domes. Noise drawn out along the way water would run, so they
    fan out from the top and turn with the slope. Its box in metres, 0 (a chute) to 1 (a rib's crest),
    and on their own the long narrow chutes, 1 the deepest, ranked over the ground above streaks"""
    from scipy import ndimage
    # the one mountain, not every other as high on the map
    lab, _ = ndimage.label(g.dem > low); j, i = np.nonzero(lab == lab.ravel()[np.argmax(g.dem)]); pad = 4
    j0, i0 = max(j.min() - pad, 0), max(i.min() - pad, 0); j1, i1 = j.max() + pad, i.max() + pad
    W, H = int((i1 - i0) * g.m / cell), int((j1 - j0) * g.m / cell)
    b, a = np.meshgrid(np.arange(H) * cell / g.m, np.arange(W) * cell / g.m, indexing='ij')
    gy, gx = np.gradient(ndimage.gaussian_filter(g.dem[j0:j1 + 1, i0:i1 + 1].astype(np.float64), 45 / g.m))
    u, v = (ndimage.map_coordinates(c, [b, a], order=1, mode='nearest') for c in (gx, gy))
    n = np.maximum(np.hypot(u, v), 1e-6); u /= n; v /= n
    rng = np.random.default_rng(7); Y, X = np.mgrid[0:H, 0:W].astype(np.float32); u = u.astype(np.float32); v = v.astype(np.float32); out = np.zeros((H, W))
    def rank(a):
        """each one's place among all, 0 to 1, so that a share of the values is a share of the ground"""
        r = np.empty(a.size); r[np.argsort(a, None)] = np.linspace(0, 1, a.size); return r.reshape(a.shape)
    # each its width across the slope and its length down it, in metres; the last the snow's chutes
    drawn = ((210., 900.), (80., 420.), (26., 130.), (75., 1300.))
    seeds = [ndimage.gaussian_filter(rng.normal(size=(H, W)), wide / 2.5 / cell).astype(np.float32) for wide, _ in drawn]
    sums = [s.copy() for s in seeds]
    for way in (1, -1):
        y, x = Y.copy(), X.copy()
        for k in range(int(max(l for _, l in drawn) / 4 / cell)):
            jj = np.clip(np.rint(y), 0, H - 1).astype(np.int32); ii = np.clip(np.rint(x), 0, W - 1).astype(np.int32); at = jj * W + ii
            for s, seed, (_, long) in zip(sums, seeds, drawn):
                if k * 4 * cell < long: s += seed.ravel()[at]
            y += way * 2 * v.ravel()[at]; x += way * 2 * u.ravel()[at]
    # crests sharp, chutes round
    for s, weight in zip(sums, (.5, .34, .16)): out += weight * (1 - np.abs(2 * rank(s) - 1)) ** 1.5
    # not all of a summit is ribbed: whole snowfields and smooth screes lie between, the ribs drowned in them
    up = ndimage.map_coordinates(g.dem[j0:j1 + 1, i0:i1 + 1], [b, a], order=1, mode='nearest') > streaks
    # against the slope about it, or one face got them all and the next summit none
    s = sums[-1]; s -= ndimage.gaussian_filter(s, 250 / cell); s /= np.sqrt(ndimage.gaussian_filter(s * s, 400 / cell)) + 1e-6
    chutes = np.sort(s[up])
    q = ndimage.gaussian_filter(rng.normal(size=(H, W)), 170 / cell); q = np.clip(q / q.std() * .4 + .7, .25, 1)
    return np.array([i0 * g.m, j0 * g.m, W * cell, H * cell]) + (.5 * g.m, .5 * g.m, 0, 0), rank(out) * q, np.searchsorted(chutes, s) / chutes.size

def shoreline(g, eye, reach, step=.5, wide=25.):
    """the lakes near the camera and their shores, on a square grid of step metres: x0, z0, the ground
    with the snow, its height over the nearest water, metres in from the shore (0 on land), and the
    water's level (NaN farther than wide metres from any lake). The waterline is where the survey's
    ground comes down to the lake's level: its map of still water is a couple of metres a texel, and
    the snow, stopped dead at it, stood over the water as a wall in steps. The snow thins out toward
    the water instead, and the shore's stones stand out of it"""
    from scipy import ndimage
    n = int(2 * reach / step); x0, z0 = eye[0] - reach, eye[2] - reach
    X, Z = np.meshgrid(x0 + (np.arange(n) + .5) * step, z0 + (np.arange(n) + .5) * step)
    lw, lv, _ = [a.reshape(X.shape) for a in g.lake(X.ravel(), Z.ravel())]
    wet = (lw > .5) & ~np.isnan(lv)
    if not wet.any(): return None
    d, (j, i) = ndimage.distance_transform_edt(~wet, return_indices=True); d = d * step
    lvl = np.where(d < wide, lv[j, i], np.nan)
    bare = np.stack([g.bare(X[k], Z[k]) for k in range(n)]); snow = np.stack([g.surface(X[k], Z[k]) for k in range(n)]) - bare
    # the snow under the lake's map was cut off with it: carried on from the shore
    snow = snow[tuple(ndimage.distance_transform_edt(lw > .02, return_distances=False, return_indices=True))]
    h = bare - np.where(np.isnan(lvl), 0, lvl)
    soft = ndimage.gaussian_filter(h, 1.2 / step)
    near = ~np.isnan(lvl)
    # the flats at the water's own level are the survey's noise about it: a little lower, they are shallows
    h = h - .14 * np.clip((.5 - soft) / .4, 0, 1)
    # the middle of the lake has no bed in the survey, only its surface: one going down from the shore
    inside = ndimage.distance_transform_edt((soft < .1) & (d < 1)) * step
    h = np.where(inside > 2., np.minimum(h, -np.minimum(.12 * (inside - 2.), 3.)), h)
    t = np.clip((soft + .02 * d - .12) / 1.7, 0, 1); t = t * t * (3 - 2 * t)
    top = h + snow * t + .07 * np.clip((soft - .1) / .1, 0, 1)
    shore = ndimage.distance_transform_edt(top < 0) * step
    # beyond the lakes' reach the ground is the drifted snow as it was, met over the last metres
    k = np.clip((wide - 2. - d) / 10., 0, 1); k = k * k * (3 - 2 * k)
    y = np.where(near, (top + np.nan_to_num(lvl)) * k + (bare + snow) * (1 - k), bare + snow)
    return x0, z0, step, y, np.where(near, y - np.nan_to_num(lvl), 99.), shore, lvl

def find_boulders(g, eye, fr, fa, fy, above, reach=300.):
    """the boulders near the camera: the half metre survey's lumps a third of a metre to a metre and a
    half over the ground round them (bigger ones are the ground's own crags, already in it), and
    stones strewn along the waterline, thinning out up the shore and into the shallows"""
    if g.near is None: return np.zeros((0, 5), np.float32)
    from scipy import ndimage
    nm = g.nearm; mpp = g.m / nm['step']
    h = g.near.astype(np.float32)
    rel = h - ndimage.gaussian_filter(h, 3. / mpp)
    pk = (rel == ndimage.maximum_filter(rel, int(2.5 / mpp))) & (rel > .3) & (rel < 1.6)
    j, i = np.nonzero(pk)
    x = nm['x0'] * g.m + (i + .5) * mpp; z = nm['y0'] * g.m + (j + .5) * mpp
    size = .3 + 1.5 * rel[j, i]
    rng = np.random.default_rng(7)
    # the waterline's stones, so many to a square metre: they lie in clusters, not evenly
    near = (above > -.25) & (above < 1.) & (fr[:, None] < reach)
    ri, ai = np.nonzero(near)
    area = fr[ri] * (fa[1] - fa[0]) * np.gradient(fr)[ri]
    px = eye[0] + fr[ri] * np.sin(fa[ai]); pz = eye[2] - fr[ri] * np.cos(fa[ai])
    clump = np.clip(np.sin(px / 3.1 + 2. * np.sin(pz / 5.3)) * np.sin(pz / 2.7 + 2. * np.sin(px / 6.1)) + .15, 0, 1)
    pick = rng.random(len(ri)) < area * 1.6 * clump * np.exp(-np.abs(above[ri, ai] - .1) / .3)
    ri, ai = ri[pick], ai[pick]
    jx = rng.normal(0, .5, len(ri)); jz = rng.normal(0, .5, len(ri))
    sx = eye[0] + fr[ri] * np.sin(fa[ai]) + jx; sz = eye[2] - fr[ri] * np.cos(fa[ai]) + jz
    x = np.concatenate([x, sx]); z = np.concatenate([z, sz]); size = np.concatenate([size, .18 + 1.1 * rng.random(len(sx)) ** 4])
    r = np.hypot(x - eye[0], z - eye[2])
    # where a stone can lie: on the flats and gentle slopes, not on the crags' faces
    e = 1.
    sl = np.hypot(g.surface(x + e, z) - g.surface(x - e, z), g.surface(x, z + e) - g.surface(x, z - e)) / (2 * e)
    # over the water, from the grid's nearest point
    az = np.arctan2(x - eye[0], -(z - eye[2]))
    ii = np.clip(np.searchsorted(fr, r), 0, len(fr) - 1); jj = np.clip(np.round((az - fa[0]) / (fa[1] - fa[0])).astype(int), 0, len(fa) - 1)
    keep = (r < reach) & (above[ii, jj] > -.3) & (sl < .45)
    ii, jj = ii[keep], jj[keep]
    x, z, size, r = x[keep], z[keep], size[keep], r[keep]
    # on the winter's snow, as they stand out of it: under the drift's top they were buried, the shore
    # one smooth bank
    y = fy[ii, jj]
    return np.stack([x, y, z, size, above[ii, jj]], 1).astype(np.float32)

def scree(g, eye, fr, fa, fy, above, want, reach=420.):
    """want stones strewn over a glacier lake's beach, where no survey counts them: as many near as far
    for the eye. The beach is fine rubble, most of its stones no more than a fist or a head; the great
    ones lie along the waterline, where the waves have washed the rubble from round them"""
    rng = np.random.default_rng(17); n = want * 4
    r = 4. * (reach / 4.) ** rng.random(n); a = fa[0] + (fa[-1] - fa[0]) * rng.random(n)
    ii = np.clip(np.searchsorted(fr, r), 0, len(fr) - 1); jj = np.clip(np.round((a - fa[0]) / (fa[1] - fa[0])).astype(int), 0, len(fa) - 1)
    up = above[ii, jj]; x = eye[0] + r * np.sin(a); z = eye[2] - r * np.cos(a)
    size = np.maximum(.035, .0018 * r) * (1 - rng.random(n)) ** (-1 / 2.1)
    size = np.minimum(size, np.maximum(.6, .006 * r))
    # they gather in fans and drifts, not evenly, and the great ones in a broken row
    clump = np.sin(x / 7.3 + 2 * np.sin(z / 11.)) * np.sin(z / 5.9 + 2 * np.sin(x / 13.))
    row = (np.abs(up - .04) < .16) & (rng.random(n) < np.where(clump > .2, .045, .01))
    size = np.where(row, np.maximum(.3, .0025 * r) * np.minimum((1 - rng.random(n)) ** (-1 / 2.4), 3.6), size)
    # down in the water the waves have left no sand between them: the bed is cobbles, most of them quite under
    size = np.where(up < -.08, np.clip(size * 2.6, .1, np.maximum(.12, np.minimum(1.1, -1.1 * up))), size)
    sl = np.hypot(g.bare(x + 2, z) - g.bare(x - 2, z), g.bare(x, z + 2) - g.bare(x, z - 2)) / 4
    # one before the lens would hide the view, one in deep water nobody sees
    # and far off under water, where the lake is no longer seen into, they were loose crumbs on it
    keep = (up > np.where(r < 60., -1.4, .02)) & (sl < .8) & (row | (up < -.08) & (clump + rng.random(n) > .25) | (clump + rng.random(n) > -.1)) & (size < .07 * r) & (size < 1.6)
    keep &= (r < 60.) | (up < 6.) | (rng.random(n) < .3)   # high on the slopes over the lake most have rolled on down
    k = np.nonzero(keep)[0][:want]
    return np.stack([x[k], fy[ii[k], jj[k]], z[k], size[k], up[k]], 1).astype(np.float32)

def off_houses(data, dem, b, far=60.):
    """which of the boulders lie well away from any house: in a village the survey's lumps are cars,
    sheds and walls"""
    p = os.path.join(data, dem + '-sb3.npz')
    if not len(b) or not os.path.exists(p): return np.ones(len(b), bool)
    from scipy.spatial import cKDTree
    return cKDTree(np.load(p)['v'][:, [0, 2]]).query(b[:, [0, 2]])[0] > far

def stones(g, eye, a0, f, w, want):
    """the stones set by hand in the lake before the camera, for a foreground: each [column of the
    frame, metres off, size, scan, turn in degrees], a quarter of it under the water"""
    out = []
    for col, r, size, scan, turn in want:
        a = a0 + math.atan((col - w / 2) / f); x, z = eye[0] + r * math.sin(a), eye[2] - r * math.cos(a)
        level = float(g.lake(np.array([x]), np.array([z]))[1][0])
        if math.isnan(level): raise ValueError(f'the stone at {col}, {r} m is not in the lake')
        out.append([x, level - .22 * size - curve(r), z, size, -.22 * size, scan, turn])
    return np.array(out, np.float32).reshape(-1, 7)

def eave_drifts(data, dem, x, z, step=.5):
    """the snow slid off the roofs: a bank along each house under the edge of its roof, highest at
    the drip line and dying away a couple of metres out, a house's bank its own height. From the
    roofs of NAME-sb3.npz (blender/sb3.py) where there is one; nothing elsewhere"""
    p = os.path.join(data, dem + '-sb3.npz')
    if not os.path.exists(p): return np.zeros(x.shape, np.float32)
    from PIL import ImageDraw
    from scipy import ndimage
    d = np.load(p); v = d['v'].astype(np.float64); tri = d['t'][d['roof']]; bid = d['bid'][d['roof']]
    x0, z0 = v[:, 0].min() - 10, v[:, 2].min() - 10
    W = int((v[:, 0].max() + 10 - x0) / step); H = int((v[:, 2].max() + 10 - z0) / step)
    img = Image.new('L', (W, H), 0); dr = ImageDraw.Draw(img)
    for t in tri:
        dr.polygon([((v[k, 0] - x0) / step, (v[k, 2] - z0) / step) for k in t], fill=1)
    under = np.asarray(img, bool)
    dist, (iy, ix) = ndimage.distance_transform_edt(~under, return_indices=True)
    dist *= step
    # each house's bank its own: some roofs shed it all, some hold it, some were cleared
    hb = np.zeros((H, W), np.float32)
    idx = np.zeros((H, W), np.int32)
    for t, b in zip(tri, bid):
        c = ((v[t, 0].mean() - x0) / step, (v[t, 2].mean() - z0) / step)
        idx[min(H - 1, max(0, int(c[1]))), min(W - 1, max(0, int(c[0])))] = b + 1
    near_b = idx[iy, ix]
    amp = .35 + .75 * ((np.sin(near_b * 12.9898) * 43758.5453) % 1.)
    bank = np.where(under, 0., amp * np.exp(-(dist / 1.7) ** 2) * (dist > 0)).astype(np.float32)
    i = np.clip(((x - x0) / step).astype(int), 0, W - 1); j = np.clip(((z - z0) / step).astype(int), 0, H - 1)
    inside = (x > x0) & (z > z0) & (x < x0 + W * step) & (z < z0 + H * step)
    return np.where(inside, bank[j, i], 0.).astype(np.float32)

def reeds(g, eye, head, w, fov, want, rng):
    """reeds in the shallows, clumps of them as x, y, z of the foot and the height: along the ponds'
    shores a few metres deep where the camera looks, and the stands set by hand, each [metres right,
    metres ahead, radius, how much deeper than wide, clumps to a square metre and whether they are
    green (0), last year's (1) or a few stems of those (2)]. x, y, z of the foot, the height and which of the three"""
    if g.det is None: return np.zeros((0, 5), np.float32)
    s, c = math.sin(head), math.cos(head); half = math.tan(math.radians(fov / 2 + 1.5))
    n = 900000; ahead = 60 + 900 * np.sqrt(rng.random(n)); right = (2 * rng.random(n) - 1) * ahead * half
    r2, a2, old, low = [], [], [np.zeros(n)], [np.ones(n)]
    for r0, a0, rad, deep, thick, dry in want:
        m = int(thick * math.pi * rad * rad * deep); t = rng.uniform(0, 2 * math.pi, m); q = rad * np.sqrt(rng.random(m))
        rr, aa = r0 + q * np.cos(t), a0 + deep * q * np.sin(t)
        # a wide stand has holes and a ragged edge, and is lower and thinner towards it
        hole = np.sin(rr / 2.9 + 2 * np.sin(aa / 7.)) * np.sin(aa / 5.3 + 1.5 * np.sin(rr / 4.1)) + (q / rad) ** 3 * .9
        ok = ((hole < .35) | (rad < 3)) & (rng.random(m) > .7 * (q / rad) ** 2); r2.append(rr[ok]); a2.append(aa[ok]); old.append(np.full(ok.sum(), float(dry))); low.append(1 - .55 * (q[ok] / rad) ** 2)
    k = len(right); right = np.concatenate([right, *r2]); ahead = np.concatenate([ahead, *a2]); old, low = np.concatenate(old), np.concatenate(low)
    x = eye[0] + ahead * s + right * c; z = eye[2] - ahead * c + right * s
    lw, lv, ls = g.lake(x, z)
    # the belt wanders, thins to gaps where the dam comes down to the water, and stands lower at its edge
    wave = np.sin(right / 17. + 1.7 * np.sin(ahead / 60. + right / 41.)); belt = np.maximum(4.5 + 3.5 * wave + 1.5 * np.sin(right / 4.3 + 1.), 2.5)
    keep = (lw > .5) & (ls < belt); keep[k:] = lw[k:] > .5
    # last year's straw stands among the green in long beds
    old[:k] = (np.sin(right[:k] / 23. + 2.1 * np.sin(right[:k] / 9.) + ahead[:k] / 31.) + rng.normal(0, .35, k) > .35) * 1.
    x, z, lv, old, low = x[keep], z[keep], lv[keep], old[keep], low[keep]
    r = np.hypot(x - eye[0], z - eye[2])
    tall = low * (1.4 + 1.4 * rng.random(len(x))) * (.8 + .2 * np.sin(x / 7.) * np.sin(z / 5.)) * (.8 + .3 * np.sin(x / 29. + z / 47.)) * (1 - np.minimum(old, 1) * (.35 + .35 * rng.random(len(x))))
    return np.stack([x, lv - .1 - curve(r), z, tall, old], 1).astype(np.float32)

def plain_trees(g, data, dem, eye, head, fov, rng):
    """the plain's trees, that no survey counts: rows of poplars along the fields' edges and willows
    and orchards in clumps, where the land cover has fields and woods; x, y, z of the foot, height
    and kind (0 a poplar, 1 a broad crown)"""
    cv = np.asarray(Image.open(os.path.join(data, dem + '-cover.png')).convert('L')); k = cv.shape[1] / g.meta['w']
    out = []; half = math.radians(fov / 2 + 2)
    for _ in range(70):
        # none by the ponds: there it is all reeds and steppe
        r = 2500 * (16000 / 2500) ** rng.random(); a = head + rng.uniform(-half, half)
        x, z = eye[0] + r * math.sin(a), eye[2] - r * math.cos(a)
        row = rng.random() < .2
        if row:
            # the fields lie along the valley, their edges two ways
            t = math.radians(38) + (math.pi / 2 if rng.random() < .35 else 0); n = int(rng.integers(5, 18)); u = np.arange(n) * rng.uniform(3., 7.)
            px = x + u * math.cos(t) + rng.normal(0, .5, n); pz = z + u * math.sin(t) + rng.normal(0, .5, n)
            hh = rng.uniform(9, 19) * rng.uniform(.75, 1.1, n); kind = np.full(n, 0. if rng.random() < .4 else 1.)
        else:
            n = int(rng.integers(8, 70)); s = rng.uniform(8, 45)
            px = x + rng.normal(0, s, n); pz = z + rng.normal(0, s, n); hh = rng.uniform(4, 11) * rng.uniform(.6, 1.2, n); kind = (rng.random(n) < .92) * 1.
        out.append(np.stack([px, pz, hh, kind], 1))
    t = np.concatenate(out); x, z = t[:, 0], t[:, 1]
    i, j = (x / g.m * k).astype(int), (z / g.m * k).astype(int)
    ok = (i >= 0) & (j >= 0) & (i < cv.shape[1]) & (j < cv.shape[0]); t, x, z = t[ok], x[ok], z[ok]
    ok = np.isin(cv[j[ok], i[ok]], (10, 40, 50, 90)) & (g.lake(x, z)[0] < .02); t, x, z = t[ok], x[ok], z[ok]
    r = np.hypot(x - eye[0], z - eye[2])
    return np.stack([x, g.bare(x, z) - curve(r) - .1, z, t[:, 2], t[:, 3]], 1).astype(np.float32)

def main():
    data, place, cfg, outp = sys.argv[1:5]
    conf = json.load(open(cfg))[place]
    q = query(conf['view'] + '&' + next(iter(conf['times'].values())))
    w, h = int(conf.get('w', 1440)), int(conf.get('h', 2400))
    snow = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'snow')
    g = Ground(data, q['dem'], near=q.get('near'), snow_dir=snow if q.get('snowcover') == '1' else None)
    v, l = [float(t) for t in q['view'].split(',')], [float(t) for t in q['look'].split(',')]
    ex, ez = g.merc(v[0], v[1]); lx, lz = g.merc(l[0], l[1])
    ey = float(q['alt']) if 'alt' in q else float(g.bare(np.array([ex]), np.array([ez]))[0]) + v[2]
    ly = float(q['lookalt']) if 'lookalt' in q else float(g.bare(np.array([lx]), np.array([lz]))[0]) + l[2]
    fov = float(q['fov'])
    eye = np.array([ex, ey, ez]); target = np.array([lx, ly, lz])
    head = math.atan2(lx - ex, -(lz - ez))
    da = math.radians(fov) / w * RAY
    half = math.radians(fov / 2 + MARGIN)
    far = math.hypot(g.meta['w'], g.meta['h']) * g.m
    fa = np.arange(head - half, head + half + da / 2, da)
    fr = rings(1., far, da, NEAREST)
    fy = grid(g, eye, fr, fa, True)
    fx = eye[0] + fr[:, None] * np.sin(fa)[None, :]; fz = eye[2] - fr[:, None] * np.cos(fa)[None, :]
    fy = fy + eave_drifts(data, q['dem'], fx, fz)
    # the lakes: the water at its level (less the earth's curve, as the ground) and the shores that rise
    # out of it. Far ones by the map of still water; near the camera by the ground itself (shoreline)
    lw, lv, ls = g.lake(fx.ravel(), fz.ravel())
    lw, ls = lw.reshape(fx.shape).astype(np.float32), ls.reshape(fx.shape).astype(np.float32)
    lv = (lv.reshape(fx.shape) - curve(fr)[:, None]).astype(np.float32)
    wet = (lw > .5) & ~np.isnan(lv)
    fy = np.where(wet, np.minimum(fy, lv - np.minimum(.1 + .3 * ls, 3.)), fy).astype(np.float32)
    above = np.full(fy.shape, 99., np.float32)
    # the water's sheet reaches under the shore: it ends where the ground rises out of it
    sheet = np.where(wet, lv, np.nan).astype(np.float32)
    reach = 420.
    sl = shoreline(g, eye, reach)
    if sl is not None:
        x0, z0, step, top, over, sh, lvl = sl
        k = int(np.searchsorted(fr, reach - 25.)); cv = curve(fr[:k])[:, None]
        u, v = (fx[:k] - x0) / step - .5, (fz[:k] - z0) / step - .5
        fine = np.maximum(fr[:k, None], 1.)
        ny = bilinear(top, u, v) - cv; ov = bilinear(over, u, v); nl = bilinear(np.where(np.isnan(lvl), -999., lvl), u, v)
        by = np.clip((reach - 25. - fine) / 40., 0, 1)
        lake = nl > -900
        fy[:k] = np.where(ov < 90, ny * by + fy[:k] * (1 - by), fy[:k])
        above[:k] = np.where(ov < 90, ov, 99.)
        sheet[:k] = np.where(lake & (ov < 1.), nl - cv, np.nan)
        ls[:k] = bilinear(sh, u, v)
    wa_all = np.arange(0, 2 * math.pi, math.radians(.5))
    off = (wa_all - head + math.pi) % (2 * math.pi) - math.pi
    wa = wa_all[np.abs(off) > half - math.radians(.5)]
    wr = rings(20., far, math.radians(.5), 2.)
    wy = grid(g, eye, wr, wa, False)
    boulders = find_boulders(g, eye, fr, fa, fy, above)
    boulders = boulders[off_houses(data, q['dem'], boulders)]
    if 'scree' in conf['blender']: boulders = np.concatenate([boulders, scree(g, eye, fr, fa, fy, above, conf['blender']['scree'])])
    boulders = np.concatenate([np.pad(boulders, ((0, 0), (0, 2)), constant_values=-1),
                               stones(g, eye, head, w / 2 / math.tan(math.radians(fov / 2)), w, conf.get('stones', []))])
    trees = np.zeros((0, 4), np.float32)
    p = os.path.join(data, q['dem'] + '-canopy.json')
    if os.path.exists(p):
        cm = json.load(open(p))
        c = np.asarray(Image.open(os.path.join(data, q['dem'] + '-canopy.png')).convert('RGBA')).astype(np.float32)
        j, i = np.nonzero(c[..., 0] > 0)
        tx = (cm['cx0'] + i + c[j, i, 1] / 255) * cm['cell']; tz = (cm['cz0'] + j + c[j, i, 2] / 255) * cm['cell']
        th = c[j, i, 0] * .2
        r = np.hypot(tx - ex, tz - ez)
        # sunk a little: the foot stands in the snow, not on it
        ty = g.surface(tx, tz) - curve(r) - .3
        trees = np.stack([tx, ty, tz, th], 1).astype(np.float32)
    relief = {}
    if g.det is not None:
        mpp = g.m / g.detm['step']; W, H = g.detm['w'], g.detm['h']
        x = g.detm['x0'] * g.m + (np.arange(W) + .5) * mpp
        hm = np.zeros((H, W), np.float32)
        for j0 in range(0, H, 256):
            zz = g.detm['y0'] * g.m + (np.arange(j0, min(H, j0 + 256)) + .5) * mpp
            X, Z = np.meshgrid(x, zz)
            hm[j0:j0 + len(zz)] = g.surface(X.ravel(), Z.ravel()).reshape(X.shape)
        lo, hi = float(hm.min()), float(hm.max())
        Image.fromarray(np.round((hm - lo) / (hi - lo) * 65535).astype(np.uint16)).save(outp[:-4] + '-relief.png')
        relief = dict(relief_box=np.array([g.detm['x0'] * g.m, g.detm['y0'] * g.m, W * mpp, H * mpp]),
                      relief_lo=lo, relief_range=hi - lo)
    if conf['blender'].get('flora') == 'plain':
        rng = np.random.default_rng(11)
        # how far each point lies under the ground 200 m round it: the snow stays there into the summer
        from scipy import ndimage
        dip = ndimage.gaussian_filter(g.dem, 200 / g.m) - ndimage.gaussian_filter(g.dem, 25 / g.m)
        inside = (fx > 0) & (fz > 0) & (fx < g.meta['w'] * g.m) & (fz < g.meta['h'] * g.m)
        relief['fine_dip'] = np.where(inside, bilinear(dip, fx / g.m - .5, fz / g.m - .5), 0).astype(np.float32)
        line = conf['blender'].get('snowline')
        if line:
            relief['ribs_box'], rb, ch = ribs(g, line - 1650, line - 560)
            for n, a in (('ribs', rb), ('chutes', ch)): Image.fromarray(np.round(a * 65535).astype(np.uint16)).save(f'{outp[:-4]}-{n}.png')
        relief['reeds'] = reeds(g, eye, head, w, fov, conf.get('reeds', []), rng)
        trees = plain_trees(g, data, q['dem'], eye, head, fov, rng)
        print(len(relief['reeds']), 'clumps of reeds')
    np.savez_compressed(outp, eye=eye, target=target, fov=fov, w=w, h=h, **relief,
                        fine_r=fr.astype(np.float32), fine_a=fa.astype(np.float32), fine_y=fy, fine_lake=lw, fine_level=lv, fine_shore=ls, fine_above=above, fine_sheet=sheet, boulders=boulders,
                        wide_r=wr.astype(np.float32), wide_a=wa.astype(np.float32), wide_y=wy, trees=trees)
    print(f'view {fy.shape[0]} x {fy.shape[1]}, all round {wy.shape[0]} x {wy.shape[1]}, {len(trees)} trees')

if __name__ == '__main__':
    main()
