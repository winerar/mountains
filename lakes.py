"""Lay every lake flat at its own level, so the water mirrors the mountains instead of breaking up.
Height models follow noise across water; WorldCover says where the water is.
Usage: python3 -I lakes.py DATA NAME     (after prep.sh, and after sculpt.py, which starts from NAME-raw.png)
Each lake is set to the median height of the ground inside it. Long water that falls more than 15 m
(a river) is left as it is."""
import json, os, sys, collections
import numpy as np
from PIL import Image
d, name = sys.argv[1], sys.argv[2]
m = json.load(open(os.path.join(d, name + '.json')))
a = np.asarray(Image.open(os.path.join(d, name + '.png')).convert('RGB')).astype(np.float64)
h = a[..., 0] * 256 + a[..., 1] + a[..., 2] / 256 - 32768
c = np.asarray(Image.open(os.path.join(d, name + '-cover.png'))); c = c[..., 0] if c.ndim == 3 else c
st = m['w'] // c.shape[1]
water = np.kron((c == 80).astype(np.uint8), np.ones((st, st), np.uint8))[:m['h'], :m['w']].astype(bool)
lab = np.zeros(water.shape, np.int32); levels = {}; k = 0; delta = np.zeros_like(h)
ys, xs = np.nonzero(water)
for y, x in zip(ys, xs):
    if lab[y, x]: continue
    k += 1; q = collections.deque([(y, x)]); lab[y, x] = k; pts = []
    while q:
        p, r = q.popleft(); pts.append(p * m['w'] + r)
        for e, f in ((p + 1, r), (p - 1, r), (p, r + 1), (p, r - 1)):
            if 0 <= e < m['h'] and 0 <= f < m['w'] and water[e, f] and not lab[e, f]:
                lab[e, f] = k; q.append((e, f))
    idx = np.array(pts); hv = h.flat[idx]
    py, px = idx // m['w'], idx % m['w']; reach = max(np.ptp(py), np.ptp(px)) + 1
    river = reach * reach > 12 * len(idx)
    # specks of water on a slope are the map's noise, not lakes
    if len(idx) * m['m'] ** 2 < 10000 or (river and np.percentile(hv, 90) - np.percentile(hv, 10) > 15): continue
    levels[k] = float(np.median(hv)) - 0.5
    near = np.abs(hv - levels[k]) < 12                      # a rock in the lake stays a rock
    delta.flat[idx[near]] = levels[k] - hv[near]
    if len(idx) * m['m'] ** 2 > 20000: print(f"lake {k}: {len(idx) * m['m'] ** 2 / 1e4:.1f} ha at {levels[k]:.0f} m", flush=True)
# the change eases out over a few texels, so shores slope into the water instead of stepping
lakeMask = delta != 0
soft = delta.copy()
for ax in (0, 1):
    soft = 0.5 * soft + 0.25 * (np.roll(soft, 1, ax) + np.roll(soft, -1, ax))
h += np.where(lakeMask, delta, soft)
v = h + 32768
r = np.floor(v / 256); g = np.floor(v - r * 256); b = np.floor((v - r * 256 - g) * 256)
Image.fromarray(np.stack([r, g, b], -1).clip(0, 255).astype(np.uint8)).save(os.path.join(d, name + '.png'))
print(name, 'lakes laid flat', len(levels), 'of', k)
