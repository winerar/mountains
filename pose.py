"""Finds where a photograph was taken from and how: the camera's place, heading, tilt, roll and field of
view that lay the data's skyline on the photo's. With a photo from a known spot it says how far the
data's ridges are off; with one from somewhere near, it finds the spot, so a view can be matched to it.

Usage: python3 -I pose.py DATA NAME PHOTO LAT LON [--radius 200] [--step 50] [--above 1.7] [--alt M]
                          [--fov 10,80] [--near 100] [--out OUT.png]
  LAT LON   where the photo was taken, as near as is known; the search runs --radius metres round it
            in --step metres, then finer round the best
  --above   the eye over the ground (or --alt, over the sea, when it is known)
  --fov     the range of horizontal fields of view to try, degrees
  --near    ground closer than this is left out of the data's skyline: the height map is too coarse
            there (at a lake's shore its ground can stand metres over the water and the eye)
Prints the pose, the mismatch in photo pixels by fifths of the frame, and the terrain.html query for
the view; draws the photo with its skyline (red) and the data's from the pose found (green).

The data's skyline is the horizon of the height map seen from the eye, the earth's curve and the
air's bending taken as the renderer takes them. The photo's is where its sky ends, as skyline.py finds
it: a clear blue sky works best. Trees, roofs or wires on the skyline weigh little; a skyline in
cloud does not work."""
import argparse, json, math, os, sys
import numpy as np
from PIL import Image, ImageDraw
from scipy.optimize import least_squares

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)   # -I leaves the script's folder out
from skyline import skyline

RE = 6371000.
BEND = .87          # as terrain.html's curvature(): the air bends the rays a little back down
AZ_STEP = .03       # degrees between the horizon's samples
WIDTH = 800         # the photo is looked at this wide

def terrarium(path):
    a = np.asarray(Image.open(path).convert('RGB')).astype(np.float32)
    return a[..., 0] * 256 + a[..., 1] + a[..., 2] / 256 - 32768

def merc(lat, lon, z):
    n = 2 ** z * 256; s = math.sin(math.radians(lat))
    return (lon + 180) / 360 * n, (.5 - math.log((1 + s) / (1 - s)) / (4 * math.pi)) * n

def unmerc(x, y, z):
    n = 2 ** z * 256
    return math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * y / n)))), x / n * 360 - 180

def sample(h, x, y):
    """Bilinear heights at pixel positions; NaN off the map."""
    H, W = h.shape
    ok = (x >= 0) & (y >= 0) & (x < W - 1) & (y < H - 1)
    x, y = np.clip(x, 0, W - 1.001), np.clip(y, 0, H - 1.001)
    i, j = y.astype(int), x.astype(int); fy, fx = y - i, x - j
    v = (h[i, j] * (1 - fx) + h[i, j + 1] * fx) * (1 - fy) + (h[i + 1, j] * (1 - fx) + h[i + 1, j + 1] * fx) * fy
    return np.where(ok, v, np.nan)

class Place:
    def __init__(self, data, name, near=100.):
        self.meta = json.load(open(os.path.join(data, f'{name}.json')))
        self.h = terrarium(os.path.join(data, f'{name}.png'))
        # detail.py's finer survey where there is one, as the renderer takes it: the summits it
        # sharpens stand metres higher than the base heights have them
        self.det = None
        dj = os.path.join(data, f'{name}-detail.json')
        if os.path.exists(dj):
            self.det = json.load(open(dj))
            self.dh = terrarium(os.path.join(data, f'{name}-detail.png'))
            self.dw = np.asarray(Image.open(os.path.join(data, f'{name}-detail-w.png')).convert('RGB'))[..., 0].astype(np.float32) / 255.
        self.az = np.radians(np.arange(0, 360, AZ_STEP))
        self.d = near * 1.006 ** np.arange(int(math.log(120000 / near) / math.log(1.006)))

    def pix(self, lat, lon):
        x, y = merc(lat, lon, self.meta['z'])
        return x - self.meta['ox'], y - self.meta['oy']

    def height(self, x, y):
        v = sample(self.h, x, y)
        if self.det is not None:
            m = self.det; dx, dy = (x - m['x0']) * m['step'], (y - m['y0']) * m['step']
            w = np.nan_to_num(sample(self.dw, dx, dy))
            v = np.where(w > 0, v * (1 - w) + np.nan_to_num(sample(self.dh, dx, dy)) * w, v)
        return v

    def ground(self, lat, lon):
        return float(self.height(*map(np.array, self.pix(lat, lon))))

    def offset(self, lat, lon, east, north):
        k = 2 * math.pi * RE / 360
        return lat + north / k, lon + east / (k * math.cos(math.radians(lat)))

    def horizon(self, lat, lon, eye, around=None):
        """The skyline's elevation, in radians, every AZ_STEP degrees: all round, or only within
        around = (azimuth, half width) in radians, the rest left at the nadir."""
        x, y = self.pix(lat, lon)
        m = self.meta['m']
        out = np.full(len(self.az), -np.pi / 2)
        drop = self.d ** 2 / (2 * RE) * BEND
        idx = np.arange(len(self.az))
        if around is not None:
            idx = idx[np.abs((self.az - around[0] + np.pi) % (2 * np.pi) - np.pi) <= around[1]]
        for k in range(0, len(idx), 1500):
            sel = idx[k:k + 1500]; a = self.az[sel, None]
            hh = self.height(x + np.sin(a) * self.d / m, y - np.cos(a) * self.d / m)
            el = np.arctan((hh - eye - drop) / self.d)
            out[sel] = np.nanmax(np.where(np.isnan(el), -np.pi / 2, el), 1)
        return out

def rays(p, xs, ys, cx, cy):
    """Each photo pixel's azimuth and elevation for the pose p: heading, pitch, roll (radians), log focal (pixels)."""
    th, ph, ro, lf = p
    f = math.exp(lf)
    u, v = (xs - cx) / f, -(ys - cy) / f
    u, v = u * math.cos(ro) - v * math.sin(ro), u * math.sin(ro) + v * math.cos(ro)
    F = np.array([math.sin(th) * math.cos(ph), math.sin(ph), math.cos(th) * math.cos(ph)])
    R = np.array([math.cos(th), 0., -math.sin(th)])
    U = np.cross(R, F) * -1
    d = F[:, None] + u * R[:, None] + v * U[:, None]
    return np.arctan2(d[0], d[2]) % (2 * np.pi), np.arctan2(d[1], np.hypot(d[0], d[2]))

def residual(p, hor, xs, ys, cx, cy):
    az, el = rays(p, xs, ys, cx, cy)
    k = np.radians(AZ_STEP)
    i = az / k; i0 = i.astype(int) % len(hor); f = i - np.floor(i)
    return (el - (hor[i0] * (1 - f) + hor[(i0 + 1) % len(hor)] * f)) * math.exp(p[3])

def score(r):
    # the typical miss, in pixels: the trees and roofs that stand in a photo's skyline count only so much
    return float(np.mean(np.minimum(np.abs(r), 15.)))

def first_guess(hor, xs, ys, cx, cy, fovs, headings=np.arange(0, 360, .5)):
    """Heading and field of view by brute force, the pitch from the median: something least squares can start from."""
    best = (np.inf, None)
    for fov in np.arange(fovs[0], fovs[1] + 1e-6, max(.5, (fovs[1] - fovs[0]) / 12)):
        lf = math.log(WIDTH / 2 / math.tan(math.radians(fov) / 2))
        for th in np.radians(headings):
            r = residual((th, 0., 0., lf), hor, xs, ys, cx, cy)
            ph = -np.median(r) / math.exp(lf)   # a ray tilted up meets the skyline lower in the frame
            e = score(r - np.median(r))
            if e < best[0]: best = (e, np.array([th, ph, 0., lf]))
    return best[1]

def fit(p0, hor, xs, ys, cx, cy, fovs=(5, 100)):
    lo, hi = (math.log(WIDTH / 2 / math.tan(math.radians(f) / 2)) for f in (fovs[1], fovs[0]))
    p0 = np.clip(p0, [-np.inf, -.6, -.2, lo], [np.inf, .6, .2, hi])
    r = least_squares(residual, p0, args=(hor, xs, ys, cx, cy), loss='soft_l1', f_scale=2.,
                      bounds=([-np.inf, -.6, -.2, lo], [np.inf, .6, .2, hi]))
    return r.x, score(residual(r.x, hor, xs, ys, cx, cy))

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('data'); ap.add_argument('name'); ap.add_argument('photo')
    ap.add_argument('lat', type=float); ap.add_argument('lon', type=float)
    ap.add_argument('--radius', type=float, default=200); ap.add_argument('--step', type=float, default=50)
    ap.add_argument('--above', type=float, default=1.7); ap.add_argument('--alt', type=float)
    ap.add_argument('--fov', default='10,80'); ap.add_argument('--near', type=float, default=100); ap.add_argument('--out')
    a = ap.parse_args()
    place = Place(a.data, a.name, a.near)
    top, im = skyline(a.photo, WIDTH)
    H = im.height; cx, cy = WIDTH / 2, H / 2
    xs = np.arange(WIDTH, dtype=np.float64)
    # only where the photo has both sky and land in the column, away from its edges
    keep = (top > 2) & (top < H - 2) & (xs > WIDTH * .01) & (xs < WIDTH * .99)
    xs, ys = xs[keep], top[keep].astype(np.float64) + .5
    if len(xs) < WIDTH * .2: sys.exit('too little skyline in the photo: is its sky clear and blue?')

    def eye(lat, lon): return a.alt if a.alt is not None else place.ground(lat, lon) + a.above
    lat0, lon0 = a.lat, a.lon
    hor = place.horizon(lat0, lon0, eye(lat0, lon0))
    fovs = [float(v) for v in a.fov.split(',')]
    p = fit(first_guess(hor, xs, ys, cx, cy, fovs), hor, xs, ys, cx, cy, fovs)[0]
    best = None
    step, radius = a.step, a.radius
    while step >= a.step / 16:
        n = int(radius / step)
        for i in range(-n, n + 1):
            for j in range(-n, n + 1):
                lat, lon = place.offset(lat0, lon0, i * step, j * step)
                e = eye(lat, lon)
                # a fixed eye under the ground there sees nothing but the slope it stands in
                if not np.isfinite(e) or e < place.ground(lat, lon) - .5: continue
                # from a new place the same skyline is seen a little turned and nearer or farther
                th, hf = math.degrees(p[0]), math.degrees(2 * math.atan(WIDTH / 2 / math.exp(p[3])))
                hor = place.horizon(lat, lon, e, (p[0], math.radians(hf)))
                g = first_guess(hor, xs, ys, cx, cy, (max(fovs[0], hf * .85), min(fovs[1], hf * 1.15)), np.arange(th - 6, th + 6, .25))
                q, err = fit(g, hor, xs, ys, cx, cy, fovs)
                if best is None or err < best[0]: best = (err, lat, lon, e, q)
        _, lat0, lon0, _, p = best
        radius, step = step, step / 4
        print(f'  {best[0]:.2f} px at {lat0:.6f}, {lon0:.6f}', flush=True)
    err, lat, lon, e, p = best
    th, ph, ro, lf = p
    hfov = math.degrees(2 * math.atan(WIDTH / 2 / math.exp(lf)))
    print(f'camera   {lat:.6f}, {lon:.6f}, eye {e:.1f} m ({e - place.ground(lat, lon):.1f} over the ground)')
    print(f'heading  {math.degrees(th) % 360:.2f}°  pitch {math.degrees(ph):+.2f}°  roll {math.degrees(ro):+.2f}°' + ('  (the renderer has no roll: level the photo first)' if abs(math.degrees(ro)) > 1 else ''))
    print(f'fov      {hfov:.2f}° across, {math.degrees(2 * math.atan(H / 2 / math.exp(lf))):.2f}° high')
    hor = place.horizon(lat, lon, e)
    res = residual(p, hor, xs, ys, cx, cy)
    print(f'miss     {err:.2f} px typical (photo {WIDTH} wide); data higher than the photo by, in fifths of the frame:')
    for k in range(5):
        m = (xs >= k * WIDTH / 5) & (xs < (k + 1) * WIDTH / 5)
        if m.any(): print(f'  {k / 5:.1f}-{(k + 1) / 5:.1f}: {-np.median(res[m]):+.1f} px (worst {np.max(np.abs(res[m])):.1f})')
    D = 5000.
    llat, llon = place.offset(lat, lon, D * math.sin(th), D * math.cos(th))
    print(f'query    view={lat:.6f},{lon:.6f},0&alt={e:.1f}&look={llat:.6f},{llon:.6f},0&lookalt={e + D * math.tan(ph):.0f}&fov={hfov:.2f}'
          f'&w={WIDTH}&h={H}')
    if a.out:
        d = ImageDraw.Draw(im)
        d.line(list(zip(xs, ys)), fill=(255, 0, 0), width=2)
        # the data's skyline: for each column, the row whose ray meets the horizon
        px = np.arange(WIDTH, dtype=np.float64); rows = []
        for x in px:
            yy = np.arange(0, H, .5)
            r = residual(p, hor, np.full_like(yy, x), yy, cx, cy)
            k = np.nonzero(r < 0)[0]
            rows.append((x, yy[k[0]] if len(k) else H))
        d.line(rows, fill=(0, 255, 0), width=2)
        im.save(a.out)

if __name__ == '__main__':
    main()
