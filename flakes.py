"""The falling snow's shapes, for the shader to draw flakes with: app/src/main/assets/flakes.png, four by four,
grey: how much of the light behind it each hides. Snow falls as crystals, six-armed and feathered, but
what is seen of a snowfall is their clumps: a few to a couple of dozen caught in each other's arms,
every one turned its own way in space, and a few crystals alone.

Usage: python3 -I flakes.py [OUT.png]"""
import math, os, sys
import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
CELL, OVER = 128, 4      # a shape's pixels, and how much finer it is drawn
N = CELL * OVER

def crystal(rng):
    """one crystal's ice as segments in its own plane, arms 1 long: x0, y0, x1, y1, width"""
    side = int(rng.integers(3, 7)); at = np.sort(rng.uniform(.2, .92, side)); long = rng.uniform(.25, .5)
    seg = [(0., 0., 1., 0., .05)]
    for a in at:
        l = long * (1.05 - a) * rng.uniform(.8, 1.2)
        for s in (-1, 1): seg.append((a, 0., a + l * .5, s * l * .866, .035))
    seg = np.array(seg); out = []
    for k in range(6):
        if rng.random() < .12: continue          # an arm broken off on the way
        c, s = math.cos(k * math.pi / 3), math.sin(k * math.pi / 3)
        q = seg.copy(); q[:, 0], q[:, 1] = seg[:, 0] * c - seg[:, 1] * s, seg[:, 0] * s + seg[:, 1] * c
        q[:, 2], q[:, 3] = seg[:, 2] * c - seg[:, 3] * s, seg[:, 2] * s + seg[:, 3] * c
        out.append(q)
    return np.concatenate(out)

def turn(rng):
    q, r = np.linalg.qr(rng.normal(size=(3, 3))); return q * np.sign(np.diag(r))

def shape(rng, count):
    """a clump of COUNT crystals seen from one side: its ice's depth"""
    segs, at = [], np.zeros((0, 3))
    for i in range(count):
        size = rng.uniform(.6, 1.1); R = turn(rng)
        # the next one catches on one of those already there, an arm's length or less from it
        c = np.zeros(3) if i == 0 else at[rng.integers(len(at))] + turn(rng)[0] * rng.uniform(.5, .95) * np.array([1.15, .85, 1.])
        at = np.vstack([at, c]); s = crystal(rng)
        for j in (0, 2):
            p = np.stack([s[:, j], s[:, j + 1], 0 * s[:, 0]], 1) * size @ R.T + c
            s[:, j], s[:, j + 1] = p[:, 0], p[:, 1]
        segs.append(s)
    s = np.concatenate(segs)
    lo, hi = np.minimum(s[:, :2], s[:, 2:4]).min(0), np.maximum(s[:, :2], s[:, 2:4]).max(0)
    k = N * .84 / (hi - lo).max(); s[:, :4] = (s[:, :4] - np.tile((lo + hi) / 2, 2)) * k + N / 2; s[:, 4] *= k
    ice = np.zeros((N, N), np.float32)
    for x0, y0, x1, y1, w in s:
        a, b = int(max(min(x0, x1) - w, 0)), int(min(max(x0, x1) + w + 2, N)); c, d = int(max(min(y0, y1) - w, 0)), int(min(max(y0, y1) + w + 2, N))
        if a >= b or c >= d: continue
        y, x = np.mgrid[c:d, a:b].astype(np.float32); dx, dy = x1 - x0, y1 - y0
        t = np.clip(((x - x0) * dx + (y - y0) * dy) / max(dx * dx + dy * dy, 1e-6), 0, 1)
        ice[c:d, a:b] += np.clip(1.2 - np.hypot(x - x0 - t * dx, y - y0 - t * dy) / w * 1.2, 0, 1)
    return ice

def main():
    out = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, 'app', 'src', 'main', 'assets', 'flakes.png')
    rng = np.random.default_rng(11); sheet = np.zeros((4 * CELL, 4 * CELL), np.float32)
    for i, count in enumerate([1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 12, 14, 16, 18, 20, 24]):
        a = 1 - np.exp(-shape(rng, count) * 1.1)
        a = a.reshape(CELL, OVER, CELL, OVER).mean((1, 3))
        y, x = divmod(i, 4); sheet[y * CELL:(y + 1) * CELL, x * CELL:(x + 1) * CELL] = a
    Image.fromarray((sheet * 255 + .5).astype(np.uint8)).save(out, optimize=True)
    print(out, os.path.getsize(out), 'bytes, mean', [round(float(sheet[y * CELL:(y + 1) * CELL, x * CELL:(x + 1) * CELL].mean()), 2) for y in range(4) for x in range(4)])

if __name__ == '__main__': main()
