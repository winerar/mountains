"""Give back the towers the data cut off: granite spires with flat faces, at their true heights.
Radar and satellite stereo lose thin towers (Fitz Roy is 540 m short in every open model).
Usage: python3 -I sculpt.py DATA NAME PEAKS
PEAKS is a text file, one tower per line:
  name|lat|lon|top|foot|half-width|half-length|azimuth|tip|rime|cap|taper
  top, foot: the summit and the height where the tower's walls meet the snow or scree below, in metres
  half-width, half-length: the tower's plan at its foot, in metres; azimuth turns the long side (degrees)
  tip: how far below the summit the walls start to close into a point (whole tower: top - foot)
  rime: 1 if the summit carries an ice mushroom, as on Cerro Torre
A line of just name|lat|lon|top lifts a broad summit the data has a little short (Ararat): a smooth
mound over a few hundred metres, no walls.
  cap (optional, default 1): 1 the faces meet in a point; 1.2-1.5 a broader, blunter top
  taper (optional, default 0.82): the plan at the top of the walls as a share of the foot; lower leans the walls in
Shape it from photos: the walls between foot and top - tip are almost vertical; above, the faces
lean in to the summit. Each tower snaps to the highest point of the data within 250 m.
Writes NAME.png and NAME-rock.png (red: bare granite of the towers, green: summit ice) for the renderer.
The data is first softened with a 1-2-1 filter: radar models carry scan-line stripes and seams
that the renderer's sharpening would otherwise turn into terraces.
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
def noise(x, y, s, seed=0.):
    # smooth value noise
    xi, yi = np.floor(x / s), np.floor(y / s); fx, fy = x / s - xi, y / s - yi
    def r(i, j): return np.modf(np.abs(np.sin((xi + i) * 127.1 + (yi + j) * 311.7 + seed * 74.7) * 43758.5453))[0]
    fx = fx * fx * (3 - 2 * fx); fy = fy * fy * (3 - 2 * fy)
    return (r(0, 0) * (1 - fx) + r(1, 0) * fx) * (1 - fy) + (r(0, 1) * (1 - fx) + r(1, 1) * fx) * fy
out = h.copy()
rock = np.zeros(h.shape + (2,))
for line in open(peaks):
    line = line.strip()
    if not line or line.startswith('#'): continue
    f = line.split('|'); nm = f[0]
    if len(f) == 4:
        la, lo, top = (float(v) for v in f[1:4]); cx, cy = px(la, lo); r = int(400 / mpp)
        x0, y0 = int(cx) - r, int(cy) - r
        win = out[y0:y0 + 2 * r + 1, x0:x0 + 2 * r + 1]
        iy, ix = np.unravel_index(np.argmax(win), win.shape); found = win[iy, ix]
        ys, xs = np.mgrid[0:win.shape[0], 0:win.shape[1]]
        win += (top - found) * np.exp(-(((xs - ix) ** 2 + (ys - iy) ** 2) * mpp * mpp) / 250. ** 2)
        print(f'{nm:14} data {found:6.0f} -> {top:.0f}  at {x0 + ix},{y0 + iy}  lifted', flush=True)
        continue
    la, lo, top, foot, W, L, az, tip = (float(v) for v in f[1:9])
    rime = len(f) > 9 and f[9].strip() == '1'
    cap = float(f[10]) if len(f) > 10 and f[10].strip() else 1.   # 1: the faces meet in a point; more: a rounder shoulder
    s_body = float(f[11]) if len(f) > 11 and f[11].strip() else 0.82   # how much the plan shrinks up the walls
    cx, cy = px(la, lo); r = int(250 / mpp)
    x0, y0 = int(cx) - r, int(cy) - r
    win = h[y0:y0 + 2 * r + 1, x0:x0 + 2 * r + 1]
    iy, ix = np.unravel_index(np.argmax(win), win.shape); cx, cy = x0 + ix, y0 + iy
    found = win[iy, ix]
    # reach out until the walls have come down below the valleys around
    low = float(np.percentile(h[max(cy - 400, 0):cy + 400, max(cx - 400, 0):cx + 400], 5))
    R = int(max(W, L) * (1 + max(foot - low, 0) / (3 * min(W, L))) / mpp) + 8
    ys, xs = np.mgrid[cy - R:cy + R + 1, cx - R:cx + R + 1]
    ys = np.clip(ys, 0, m['h'] - 1); xs = np.clip(xs, 0, m['w'] - 1)
    dx, dy = (xs - cx) * mpp, -(ys - cy) * mpp                 # east, north
    t = math.radians(az)
    u = dx * math.cos(t) - dy * math.sin(t); v = dx * math.sin(t) + dy * math.cos(t)
    # plan: a superellipse, so the faces are flat with sharp arêtes; vertical flutes are the cracks
    ang = np.arctan2(v, u)
    q = ((np.abs(u) / W) ** 5 + (np.abs(v) / L) ** 5) ** 0.2
    # flat panels with sharp dihedrals between them (a step in angle), plus fine cracks, only on the walls
    k = 7.
    a = ang * k / math.pi + 50; i0 = np.floor(a); fr = a - i0
    panel = noise(i0, 0 * a, 1., len(nm)) * (1 - np.clip((fr - .9) / .1, 0, 1)) + noise(i0 + 1, 0 * a, 1., len(nm)) * np.clip((fr - .9) / .1, 0, 1)
    cracks = noise(ang * 60 + 100, 0 * ang, 1., len(nm) + 1) - .5
    q = q * (1 + (0.07 * (panel - .5) + 0.012 * cracks) * np.clip(1.3 - q, 0, 1)) + (noise(dx, dy, 60, len(nm)) - .5) * 0.05
    # height of the tower over each point: steep walls, then the faces close into the summit
    body = top - tip
    z = np.where(q <= s_body,
                 top - tip * (np.maximum(q, 0) / s_body) ** cap,
                 foot + (1 - q) / (1 - s_body) * (body - foot))
    # below its foot the walls carry on down until they meet the data's own slopes
    z = np.where(q > 1, foot - (q - 1) * W * 3, z)
    z -= (noise(dx, dy, 9, len(nm) + 2) - .5) * 4 * (q < 1)    # blocks and flakes on the faces
    # ledges every ~45 m on the walls: they break the faces into tiers and hold snow
    lz = np.floor(z / 45) * 45 + 45 * np.clip((z / 45 - np.floor(z / 45) - .75) / .25, 0, 1)
    z = np.where((q > s_body * .7) & (q < 1), z * .75 + lz * .25, z)
    new = np.maximum(out[ys, xs], z)
    wall = (z > out[ys, xs] + 2) & (q < 1.02)
    out[ys, xs] = new
    rock[ys, xs, 0] = np.maximum(rock[ys, xs, 0], wall.astype(float))
    if rime: rock[ys, xs, 1] = np.maximum(rock[ys, xs, 1], np.clip((z - (top - 45)) / 20, 0, 1) * (q < 0.5))
    print(f'{nm:14} data {found:6.0f} -> {top:.0f}  at {cx},{cy}  walls {foot:.0f}-{top:.0f} m', flush=True)
v = out + 32768
r = np.floor(v / 256); g = np.floor(v - r * 256); b = np.floor((v - r * 256 - g) * 256)
Image.fromarray(np.stack([r, g, b], -1).clip(0, 255).astype(np.uint8)).save(png)
# soften the mask by a texel so the granite fades into snow and scree
for ax in (0, 1):
    rock = 0.5 * rock + 0.25 * (np.roll(rock, 1, ax) + np.roll(rock, -1, ax))
Image.fromarray(np.dstack([rock[..., 0], rock[..., 1], np.zeros(h.shape)]).__mul__(255).round().clip(0, 255).astype(np.uint8)).save(os.path.join(d, name + '-rock.png'))
