"""Lays a photogrammetry point cloud (sfm.py's NAME-mvs.ply) into the height map: the walls and towers
that open height models cut off, measured from photos.

Usage: python3 -I mvs.py DATA NAME [--ply PLY] [--peaks PEAKS] [--min 4] [--dry]
  --ply    the cloud, in earth-centred metres as COLMAP writes it after a GPS alignment
           (default DATA/NAME-mvs.ply)
  --peaks  sculpt.py's table: after the merge each summit's height is printed beside its true one,
           the plainest check that the cloud stands where it should
  --min    points a texel needs before the cloud replaces the data there
  --dry    reports the fit and the merge without writing
Run it after sculpt.py and before lakes.py: sculpt starts again from NAME-raw.png and would undo it.

The alignment from photos' GPS is off by metres, and over kilometres a small turn or tilt grows to
tens of metres, so the cloud is first fitted onto the data's own ground: a turn about each axis, a
shift and a scale, over open slopes away from the towers (where the data is known to be wrong).
Then each texel with enough points takes a high percentile of their heights (a heightfield holds
the top of a wall, not its face); lone spikes are dropped, and the edge of what the cloud covers
fades into the data over a few texels."""
import argparse, json, math, os, sys
import numpy as np
from PIL import Image
from scipy import ndimage
from scipy.optimize import least_squares

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)   # -I leaves the script's folder out
from pose import terrarium, sample

A, F = 6378137., 1 / 298.257223563
E2 = F * (2 - F)

def ply(path):
    """x, y, z of a binary little-endian or ascii PLY's vertices."""
    with open(path, 'rb') as f:
        fmt, n, props = None, 0, []
        while True:
            line = f.readline().decode('ascii', 'replace').strip()
            if line.startswith('format'): fmt = line.split()[1]
            elif line.startswith('element'):
                el = line.split(); n = int(el[2]) if el[1] == 'vertex' else n
                inside = el[1] == 'vertex'
            elif line.startswith('property') and inside:
                p = line.split(); props.append((p[-1], p[1]))
            elif line == 'end_header': break
        kinds = {'float': '<f4', 'float32': '<f4', 'double': '<f8', 'float64': '<f8', 'uchar': 'u1', 'uint8': 'u1',
                 'char': 'i1', 'int': '<i4', 'int32': '<i4', 'uint': '<u4', 'short': '<i2', 'ushort': '<u2'}
        if fmt == 'binary_little_endian':
            v = np.fromfile(f, dtype=np.dtype([(k, kinds[t]) for k, t in props]), count=n)
            return np.stack([v['x'], v['y'], v['z']], -1).astype(np.float64)
        if fmt == 'ascii':
            names = [k for k, _ in props]
            v = np.loadtxt(f, max_rows=n, ndmin=2)
            return v[:, [names.index('x'), names.index('y'), names.index('z')]]
        sys.exit(f'{path}: {fmt} PLY is not read')

def geodetic(p):
    """Earth-centred metres to latitude, longitude (degrees) and height over the ellipsoid."""
    x, y, z = p[:, 0], p[:, 1], p[:, 2]
    lon = np.arctan2(y, x); r = np.hypot(x, y)
    lat = np.arctan2(z, r * (1 - E2))
    for _ in range(5):
        n = A / np.sqrt(1 - E2 * np.sin(lat) ** 2)
        h = r / np.cos(lat) - n
        lat = np.arctan2(z, r * (1 - E2 * n / (n + h)))
    return np.degrees(lat), np.degrees(lon), h

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('data'); ap.add_argument('name')
    ap.add_argument('--ply'); ap.add_argument('--peaks')
    ap.add_argument('--min', type=int, default=4); ap.add_argument('--dry', action='store_true')
    a = ap.parse_args()
    meta = json.load(open(os.path.join(a.data, a.name + '.json')))
    png = os.path.join(a.data, a.name + '.png')
    h = terrarium(png).astype(np.float64)
    H, W = h.shape; m = meta['m']; n = 256 * 2 ** meta['z']

    lat, lon, z = geodetic(ply(a.ply or os.path.join(a.data, a.name + '-mvs.ply')))
    s = np.sin(np.radians(lat))
    px = (lon + 180) / 360 * n - meta['ox']
    py = (.5 - np.log((1 + s) / (1 - s)) / (4 * math.pi)) * n - meta['oy']
    ground = sample(h, px, py)
    # off the map, or far from any ground: sky and cloud the matcher took for rock
    keep = np.isfinite(ground) & (np.abs(z - ground - np.nanmedian(z - ground)) < 800)
    px, py, z = px[keep], py[keep], z[keep]
    print(f'{keep.sum()} of {keep.size} points over the map', flush=True)
    if keep.sum() < 1000: sys.exit('too few points over the map: is the cloud aligned (sfm.py, model_aligner)?')

    # the fit's ground: gentle slopes, off the towers sculpt.py built and away from water
    gy, gx = np.gradient(h, m)
    open_ = np.hypot(gx, gy) < math.tan(math.radians(35))
    rp = os.path.join(a.data, a.name + '-rock.png')
    if os.path.exists(rp): open_ &= np.asarray(Image.open(rp).convert('RGB'))[..., 0] < 8
    open_ = ndimage.binary_erosion(open_, iterations=3)
    on = open_[np.clip(py.astype(int), 0, H - 1), np.clip(px.astype(int), 0, W - 1)]
    rng = np.random.default_rng(1)
    pick = np.nonzero(on)[0]
    if pick.size < 1000: sys.exit('too few points on open ground to fit the cloud to the data')
    pick = rng.choice(pick, min(pick.size, 200000), replace=False)
    # local metres round the cloud's middle: east, north, up
    c = np.array([px[pick].mean(), py[pick].mean(), np.median(z[pick])])
    def place(q, ix):
        e, nn, u = (px[ix] - c[0]) * m, -(py[ix] - c[1]) * m, z[ix] - c[2]
        ax, ay, az, sc = q[0], q[1], q[2], 1 + q[6]
        # small turns: about east (tilt north), north (tilt east), up (heading)
        e2 = e - az * nn + ay * u; n2 = nn + az * e - ax * u; u2 = u - ay * e + ax * nn
        return (c[0] + (sc * e2 + q[3]) / m, c[1] - (sc * n2 + q[4]) / m, c[2] + sc * u2 + q[5])
    def resid(q, ix):
        x, y, u = place(q, ix)
        return np.nan_to_num(u - sample(h, x, y), nan=0.)
    q = np.zeros(7); cut = 200.
    for _ in range(4):
        r = resid(q, pick); use = pick[np.abs(r) < cut]
        q = least_squares(resid, q, args=(use,), loss='soft_l1', f_scale=10., x_scale=[1e-3, 1e-3, 1e-3, 10, 10, 10, 1e-3]).x
        r = resid(q, use); cut = max(5 * np.median(np.abs(r)), 15.)
    r = resid(q, pick)
    print(f'fit: shift {q[3]:+.1f} m east, {q[4]:+.1f} m north, {q[5]:+.1f} m up; turn {math.degrees(q[2]):+.3f}°, '
          f'tilt {math.degrees(q[0]):+.3f}°/{math.degrees(q[1]):+.3f}°; scale {1 + q[6]:.4f}', flush=True)
    print(f'open ground after the fit: median miss {np.median(np.abs(r)):.1f} m, 90% within {np.percentile(np.abs(r), 90):.1f} m')

    x, y, u = place(q, np.arange(px.size))
    i, j = np.round(y).astype(int), np.round(x).astype(int)
    ok = (i >= 0) & (j >= 0) & (i < H) & (j < W)
    t, u = i[ok] * W + j[ok], u[ok]
    o = np.lexsort((u, t)); t, u = t[o], u[o]
    cells, first, count = np.unique(t, return_index=True, return_counts=True)
    top = np.full(H * W, np.nan); cnt = np.zeros(H * W)
    # the 90th percentile: the top of the wall in the texel, without its few strays
    top[cells] = u[first + np.floor(.9 * (count - 1)).astype(int)]; cnt[cells] = count
    top, cnt = top.reshape(H, W), cnt.reshape(H, W)
    good = cnt >= a.min
    top[~good] = np.nan
    # a spike stands far over all its neighbours: what a texel's few points say alone
    tz = np.where(good, top, 0.); k = np.ones((5, 5)); k[2, 2] = 0
    around = ndimage.convolve(good.astype(float), k, mode='constant')
    near = ndimage.convolve(tz, k, mode='constant') / np.maximum(around, 1)
    spike = good & (around >= 3) & (np.abs(top - near) > 40)
    good &= ~spike; top[spike] = np.nan

    d = np.where(good, top - h, 0.)
    w = good.astype(float)
    soft_w, soft_d = w.copy(), d * w
    for _ in range(4):
        soft_w = ndimage.uniform_filter(soft_w, 3); soft_d = ndimage.uniform_filter(soft_d, 3)
    fill = np.where(good, d, soft_d / np.maximum(soft_w, 1e-6))
    weight = np.where(good, np.maximum(w, soft_w), soft_w)
    out = h + weight * fill
    ch = np.abs(out - h) > .5
    print(f'texels from the cloud: {good.sum()} ({good.mean() * 100:.1f}% of the map), changed {ch.sum()}, '
          f'spikes dropped {spike.sum()}; change: up to +{(out - h).max():.0f} / {(out - h).min():.0f} m')

    if a.peaks:
        for line in open(a.peaks):
            if line.startswith('#') or line.count('|') < 3: continue
            nm, la, lo, tp = line.strip().split('|')[:4]
            ss = math.sin(math.radians(float(la)))
            cx = (float(lo) + 180) / 360 * n - meta['ox']
            cy = (.5 - math.log((1 + ss) / (1 - ss)) / (4 * math.pi)) * n - meta['oy']
            r = int(250 / m); sl = np.s_[max(0, int(cy) - r):int(cy) + r, max(0, int(cx) - r):int(cx) + r]
            seen = good[sl].sum()
            print(f'{nm:14} true {float(tp):5.0f}  now {out[sl].max():5.0f}  cloud {np.nanmax(top[sl]) if seen else float("nan"):5.0f} '
                  f'({seen} texels seen)')
    if a.dry: return
    v = out + 32768
    rr = np.floor(v / 256); g = np.floor(v - rr * 256); b = np.floor((v - rr * 256 - g) * 256)
    Image.fromarray(np.stack([rr, g, b], -1).clip(0, 255).astype(np.uint8)).save(png)
    print('wrote', png)

if __name__ == '__main__':
    main()
