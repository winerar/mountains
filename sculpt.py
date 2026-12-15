"""Give back the peaks the data cut off: steep spires, faceted like rock towers, at their true heights.
Radar and satellite stereo lose thin towers (Fitz Roy is 540 m short in every open model).
Usage: python3 -I sculpt.py DATA NAME PEAKS
PEAKS is a text file, one peak per line: name|lat|lon|height[|slope[|faces[|turn[|cap]]]]
  slope: how steep the walls are near the top (rise per metre, default 2.6, about 69 degrees)
  faces: how many flat faces the tower has (default 4); turn: their rotation in degrees
  cap: radius in metres of the summit block, so the top is a tower, not a needle (default 0)
The data is first softened with a 1-2-1 filter: radar models carry scan-line stripes and seams
that the renderer's sharpening would otherwise turn into terraces.
Each peak snaps to the highest point of the data within 250 m, then the tower is raised there.
The first run keeps the data as NAME-raw.png; later runs start again from it."""
import json, math, os, sys, shutil
import numpy as np
from PIL import Image
d, name, peaks = sys.argv[1], sys.argv[2], sys.argv[3]
m = json.load(open(os.path.join(d, name + '.json')))
png, raw = os.path.join(d, name + '.png'), os.path.join(d, name + '-raw.png')
if not os.path.exists(raw): shutil.copy(png, raw)
a = np.asarray(Image.open(raw).convert('RGB')).astype(np.float64)
h = a[..., 0] * 256 + a[..., 1] + a[..., 2] / 256 - 32768
for ax in (0, 1):
    h = 0.5 * h + 0.25 * (np.roll(h, 1, ax) + np.roll(h, -1, ax))
n = 2 ** m['z'] * 256; mpp = m['m']
def px(la, lo):
    s = math.sin(math.radians(la))
    return (lo + 180) / 360 * n - m['ox'], (0.5 - math.log((1 + s) / (1 - s)) / (4 * math.pi)) * n - m['oy']
def hash1(*v):
    return (math.sin(sum(x * k for x, k in zip(v, (12.9898, 78.233, 37.719)))) * 43758.5453) % 1
def noise(x, y, s):
    # smooth value noise for ragged walls
    xi, yi = np.floor(x / s), np.floor(y / s); fx, fy = x / s - xi, y / s - yi
    def r(i, j): return np.modf(np.sin((xi + i) * 127.1 + (yi + j) * 311.7) * 43758.5453)[0] % 1
    fx = fx * fx * (3 - 2 * fx); fy = fy * fy * (3 - 2 * fy)
    return (r(0, 0) * (1 - fx) + r(1, 0) * fx) * (1 - fy) + (r(0, 1) * (1 - fx) + r(1, 1) * fx) * fy
out = h.copy()
for line in open(peaks):
    line = line.strip()
    if not line or line.startswith('#'): continue
    f = line.split('|'); nm = f[0]; la, lo, top = float(f[1]), float(f[2]), float(f[3])
    slope = float(f[4]) if len(f) > 4 and f[4] else 2.6
    faces = int(f[5]) if len(f) > 5 and f[5] else 4
    turn = math.radians(float(f[6])) if len(f) > 6 and f[6] else hash1(la, lo) * math.pi
    cap = float(f[7]) if len(f) > 7 and f[7] else 0.
    cx, cy = px(la, lo); r = int(250 / mpp)
    x0, y0 = int(cx) - r, int(cy) - r
    win = h[y0:y0 + 2 * r + 1, x0:x0 + 2 * r + 1]
    iy, ix = np.unravel_index(np.argmax(win), win.shape); cx, cy = x0 + ix, y0 + iy
    found = win[iy, ix]
    if top <= found: print(f'{nm:14} data {found:6.0f} already at {top:.0f}'); continue
    # the tower's reach: where its walls come down to the data
    R = int(((top - found) / slope * 3 + cap) / mpp) + 8
    ys, xs = np.mgrid[cy - R:cy + R + 1, cx - R:cx + R + 1]
    ys = np.clip(ys, 0, m['h'] - 1); xs = np.clip(xs, 0, m['w'] - 1)
    dx, dy = (xs - cx) * mpp, (ys - cy) * mpp
    # plan: a polygon, so the walls are flat faces with sharp arêtes between them
    dist = np.zeros_like(dx)
    for k in range(faces):
        t = turn + 2 * math.pi * k / faces
        dist = np.maximum(dist, dx * math.cos(t) + dy * math.sin(t))
    dist /= math.cos(math.pi / faces)
    dist = 0.6 * dist + 0.4 * np.hypot(dx, dy)          # arêtes, but not a pyramid
    dist += (noise(dx, dy, 40) - .5) * 25 + (noise(dx, dy, 13) - .5) * 8
    # a summit block: its top barely falls, then the walls start
    dist = np.where(dist < cap, dist * 0.15, dist - cap * 0.85)
    dist = np.maximum(dist, 0)
    # profile: a pointed summit, near-vertical walls, then the slope eases towards the base
    drop = slope * dist * (1 - 0.35 * np.minimum(dist / max((top - found) / slope * 2, 1), 1))
    tower = top - drop
    out[ys, xs] = np.maximum(out[ys, xs], tower)
    print(f'{nm:14} data {found:6.0f} -> {top:.0f}  at {cx},{cy}  reach {R * mpp:.0f} m', flush=True)
v = out + 32768
r = np.floor(v / 256); g = np.floor(v - r * 256); b = np.floor((v - r * 256 - g) * 256)
Image.fromarray(np.stack([r, g, b], -1).clip(0, 255).astype(np.uint8)).save(png)
