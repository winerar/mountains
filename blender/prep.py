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
    wa_all = np.arange(0, 2 * math.pi, math.radians(.5))
    off = (wa_all - head + math.pi) % (2 * math.pi) - math.pi
    wa = wa_all[np.abs(off) > half - math.radians(.5)]
    wr = rings(20., far, math.radians(.5), 2.)
    wy = grid(g, eye, wr, wa, False)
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
                        fine_r=fr.astype(np.float32), fine_a=fa.astype(np.float32), fine_y=fy,
                        wide_r=wr.astype(np.float32), wide_a=wa.astype(np.float32), wide_y=wy, trees=trees)
    print(f'view {fy.shape[0]} x {fy.shape[1]}, all round {wy.shape[0]} x {wy.shape[1]}, {len(trees)} trees')

if __name__ == '__main__':
    main()
