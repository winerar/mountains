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
  boulders (N, 5): x, y, z of a boulder on the snow, its size and how far its foot stands over the
      nearest water: the half metre survey's lumps near the camera, and stones along the waterline
  wind: the view's wind, 0 to 1, for the ripples on its lakes
  trees (N, 4): x, y, z of the foot and the height, every tree of the lidar's canopy map
  relief_box (x0, z0, width, depth in metres), relief_lo, relief_range: OUT-relief.png, the ground's
      heights at the detailed survey's spacing (16 bits from lo over range), for the light: the
      mesh far off is a few of its texels apart and smooth shaded, and the ribs and gullies were lost
Heights are the drifted snow's top where drift.py laid it, else the bare ground; the earth's
curve (with the air's refraction, as the renderer has it) is taken off them."""
import json, math, os, sys
import numpy as np
from PIL import Image
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ground import Ground, EARTH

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

def find_boulders(g, eye, fr, fa, above, reach=300.):
    """the boulders near the camera: the half metre survey's lumps a third of a metre to a metre and a
    half over the ground round them (bigger ones are the ground's own crags, already in it), and
    stones strewn along the waterline, a few to every metre or two of shore"""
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
    # the waterline's stones: from the grid's points a hand to half a metre over the water
    near = (np.abs(above) < 99) & (above > .02) & (above < .5) & (fr[:, None] < reach)
    ri, ai = np.nonzero(near)
    pick = rng.random(len(ri)) < .05
    ri, ai = ri[pick], ai[pick]
    jx = rng.normal(0, .5, len(ri)); jz = rng.normal(0, .5, len(ri))
    sx = eye[0] + fr[ri] * np.sin(fa[ai]) + jx; sz = eye[2] - fr[ri] * np.cos(fa[ai]) + jz
    x = np.concatenate([x, sx]); z = np.concatenate([z, sz]); size = np.concatenate([size, .15 + .45 * rng.random(len(sx)) ** 2])
    r = np.hypot(x - eye[0], z - eye[2])
    # where a stone can lie: on the flats and gentle slopes, not on the crags' faces
    e = 1.
    sl = np.hypot(g.surface(x + e, z) - g.surface(x - e, z), g.surface(x, z + e) - g.surface(x, z - e)) / (2 * e)
    keep = (r < reach) & (g.lake(x, z)[0] < .5) & (sl < .45)
    x, z, size, r = x[keep], z[keep], size[keep], r[keep]
    # on the winter's snow, as they stand out of it: under the drift's top they were buried, the shore
    # one smooth bank
    y = g.surface(x, z) - curve(r)
    # over the water, from the grid's nearest point
    az = np.arctan2(x - eye[0], -(z - eye[2]))
    ii = np.clip(np.searchsorted(fr, r), 0, len(fr) - 1); jj = np.clip(np.round((az - fa[0]) / (fa[1] - fa[0])).astype(int), 0, len(fa) - 1)
    return np.stack([x, y, z, size, above[ii, jj]], 1).astype(np.float32)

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

def main():
    data, place, cfg, outp = sys.argv[1:5]
    conf = json.load(open(cfg))[place]
    q = query(conf['view'] + '&' + next(iter(conf['times'].values())))
    w, h = int(conf.get('w', 1440)), int(conf.get('h', 2400))
    snow = os.path.join(os.path.dirname(os.path.abspath(cfg)), 'web', 'snow')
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
    # the lakes: the water at its level (less the earth's curve, as the ground), the bed under it
    # going down from the shore, so the shallows show through near the edge and the water meets the
    # ground where the shore rises out of it
    lw, lv, ls = g.lake(fx.ravel(), fz.ravel())
    lw, ls = lw.reshape(fx.shape).astype(np.float32), ls.reshape(fx.shape).astype(np.float32)
    lv = (lv.reshape(fx.shape) - curve(fr)[:, None]).astype(np.float32)
    wet = (lw > .5) & ~np.isnan(lv)
    fy = np.where(wet, np.minimum(fy, lv - np.minimum(.1 + .3 * ls, 3.)), fy).astype(np.float32)
    # the snow comes down to the water as a bank at its angle of repose, some 35 degrees, to a hand over
    # it: the drift model filled the hollow round the lake and stopped dead at its edge, a metre of
    # snow standing over the water as a wall. The ground under the snow keeps its own shape: its
    # stones stand out of the water as they are
    if wet.any():
        from scipy.spatial import cKDTree
        near = fr < 800
        wi = wet[near]
        tree = cKDTree(np.stack([fx[near][wi], fz[near][wi]], 1))
        dist, idx = tree.query(np.stack([fx[near].ravel(), fz[near].ravel()], 1), distance_upper_bound=8.)
        ok = np.isfinite(dist)
        lvl = np.full(dist.shape, np.nan); lvl[ok] = lv[near][wi][idx[ok]]
        bare = grid(g, eye, fr[near], fa, False)
        cap = np.where(ok, lvl + .1 + .7 * dist, np.inf)
        sub = fy[near]
        fy[near] = np.where(~wi, np.minimum(sub, np.maximum(cap.reshape(sub.shape), bare)), sub)
    # and how far each point near a lake stands over its water, for the wet band and the ice at the
    # waterline: the level of the nearest water on the grid, a few metres out
    from scipy import ndimage
    if wet.any():
        d, (ii, jj) = ndimage.distance_transform_edt(~wet, return_indices=True)
        above = np.where(d < 30, fy - lv[ii, jj], 99.).astype(np.float32)
        # the water's sheet a few cells past the wet ones, under the shore: it meets the ground where the
        # ground rises out of it, and not along the grid's steps
        sheet = np.where(d <= 3, lv[ii, jj], np.nan).astype(np.float32)
    else: above = np.full(fy.shape, 99., np.float32); sheet = np.full(fy.shape, np.nan, np.float32)
    wa_all = np.arange(0, 2 * math.pi, math.radians(.5))
    off = (wa_all - head + math.pi) % (2 * math.pi) - math.pi
    wa = wa_all[np.abs(off) > half - math.radians(.5)]
    wr = rings(20., far, math.radians(.5), 2.)
    wy = grid(g, eye, wr, wa, False)
    boulders = find_boulders(g, eye, fr, fa, above)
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
    np.savez_compressed(outp, eye=eye, target=target, fov=fov, w=w, h=h, **relief,
                        fine_r=fr.astype(np.float32), fine_a=fa.astype(np.float32), fine_y=fy, fine_lake=lw, fine_level=lv, fine_shore=ls, fine_above=above, fine_sheet=sheet, boulders=boulders,
                        wind=float(q.get('wind', .4)),
                        wide_r=wr.astype(np.float32), wide_a=wa.astype(np.float32), wide_y=wy, trees=trees)
    print(f'view {fy.shape[0]} x {fy.shape[1]}, all round {wy.shape[0]} x {wy.shape[1]}, {len(trees)} trees')

if __name__ == '__main__':
    main()
