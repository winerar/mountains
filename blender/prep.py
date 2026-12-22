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
    np.savez_compressed(outp, eye=eye, target=target, fov=fov, w=w, h=h,
                        fine_r=fr.astype(np.float32), fine_a=fa.astype(np.float32), fine_y=fy,
                        wide_r=wr.astype(np.float32), wide_a=wa.astype(np.float32), wide_y=wy, trees=trees)
    print(f'view {fy.shape[0]} x {fy.shape[1]}, all round {wy.shape[0]} x {wy.shape[1]}, {len(trees)} trees')

if __name__ == '__main__':
    main()
