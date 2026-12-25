"""Looks for the artifacts that have crept into bakes before, so they are not left for the eye to find:
  spikes   thin columns standing out of the skyline or out of the ground in front of farther ground
           (the moraine's pillars on the Riffelhorn), found in the depth map
  halos    a rim of light or shade along the skyline, where the sky just above the land differs from
           the sky a few pixels higher
  sparks   in a cloud plan, colour where the deck is all but clear: the phone divides it by next to
           nothing and it lights up (a clear frame's sky has stars, and only stars, for points)
  changes  what moved since an earlier bake (a git revision of the app's frames): where, and how much
Reads the app's frames of a place; writes data/qa/PLACE.jpg with every finding boxed (red spikes,
yellow halos, cyan the biggest changes) and prints a line per finding.

Usage: python3 -I qa.py PLACE [--against REV] [--frames DIR]
  --against  the revision to compare with (default HEAD; '' to skip)
  --frames   the frames to look at, if not the app's
Exit status 1 when it found spikes, halos or sparks. What is really there (a summit, a hut, a tree on
the skyline) goes into bake.json's qaKnown for the place, as [x0, y0, x1, y1] in frame pixels, with
what it is: those boxes are passed."""
import argparse, io, json, os, subprocess, sys
import numpy as np
from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
FRAMES = os.path.join(HERE, 'app', 'src', 'main', 'assets', 'frames')
TIMES = ['day', 'overcast', 'storm', 'sunrise', 'overcastsunrise', 'evening', 'overcastevening', 'twilight', 'night']
LUM = np.array([.2126, .7152, .0722], np.float32)

def disparity(im):
    # as blender/scene.py writes it: 16 bits over red and green, 1 at 10 m, 0 the sky
    a = np.asarray(im.convert('RGB')).astype(np.float32)
    return (a[..., 0] * 256 + a[..., 1]) / 65535.

def boxes(mask, pad=6, min_px=1):
    """Groups of set pixels, as boxes, by a coarse grid: enough to point at a place."""
    h, w = mask.shape; c = 24
    g = mask[:h // c * c, :w // c * c].reshape(h // c, c, w // c, c).sum((1, 3))
    out = []
    seen = np.zeros_like(g, bool)
    for y, x in zip(*np.nonzero(g >= min_px)):
        if seen[y, x]: continue
        stack, cells = [(y, x)], []
        seen[y, x] = True
        while stack:
            cy, cx = stack.pop(); cells.append((cy, cx))
            for ny, nx in ((cy + dy, cx + dx) for dy in (-1, 0, 1) for dx in (-1, 0, 1)):
                if 0 <= ny < g.shape[0] and 0 <= nx < g.shape[1] and not seen[ny, nx] and g[ny, nx] >= min_px:
                    seen[ny, nx] = True; stack.append((ny, nx))
        ys, xs = [p[0] for p in cells], [p[1] for p in cells]
        out.append((int(min(xs) * c - pad), int(min(ys) * c - pad), int((max(xs) + 1) * c + pad), int((max(ys) + 1) * c + pad), int(sum(g[p] for p in cells))))
    return out

def skyline(d):
    """The first land row of each column, or the height where the column is all sky."""
    land = d > 0
    return np.where(land.any(0), land.argmax(0), d.shape[0])

def spikes(d):
    found = np.zeros(d.shape, bool)
    # out of the skyline: a column whose land starts well above its neighbours' on both sides, a few pixels wide
    top = skyline(d).astype(np.float32)
    for w in (3, 5, 8):
        l, r = np.roll(top, w), np.roll(top, -w)
        up = np.minimum(l, r) - top
        cols = np.nonzero((up > 5) & (np.abs(l - r) < up))[0]
        cols = cols[(cols >= w) & (cols < d.shape[1] - w)]
        for x in cols: found[int(top[x]):int(top[x]) + int(up[x]), x] = True
    # out of the ground: near columns over farther ground on both sides, tall and thin; a tree is
    # wider below than above and does not run as far down
    for w in (3, 5):
        near = d - np.maximum(np.roll(d, w, 1), np.roll(d, -w, 1))
        m = (near > d * .12) & (d > 0)
        run = np.zeros(d.shape, np.int32)
        for y in range(1, d.shape[0]): run[y] = (run[y - 1] + 1) * m[y]
        found |= run >= 40
    return found

def halos(img, d):
    """Pixels along the skyline whose sky is off the sky a little higher."""
    a = np.asarray(img).astype(np.float32) @ LUM / 255.
    top = skyline(d); h = d.shape[0]
    found = np.zeros(d.shape, bool)
    for x in range(1, d.shape[1] - 1):
        y = top[x]
        if y < 14 or y >= h: continue
        near, far = a[y - 3:y, x].mean(), a[y - 12:y - 7, x].mean()
        if abs(near - far) > max(.06, far * .25): found[y - 3:y, x] = True
    return found

def plan_sparks(path):
    a = np.asarray(Image.open(path).convert('RGB')).astype(np.float32) / 255.
    h = a.shape[0] * 4 // 9   # the colour, the opacity under it, and the wisps last
    return int(((a[:h].max(2) - a[h:2 * h, :, 0]) > .1).sum())

def at_rev(rev, name):
    r = subprocess.run(['git', 'show', f'{rev}:app/src/main/assets/frames/{name}'], cwd=HERE, capture_output=True)
    return Image.open(io.BytesIO(r.stdout)) if r.returncode == 0 else None

def changes(img, old):
    a = np.asarray(img.convert('RGB').resize((360, 600))).astype(np.float32)
    b = np.asarray(old.convert('RGB').resize((360, 600))).astype(np.float32)
    diff = np.abs(a - b).mean(2) / 255.
    return diff, float((diff > .08).mean())

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('place'); ap.add_argument('--against', default='HEAD'); ap.add_argument('--frames', default=FRAMES)
    a = ap.parse_args()
    known = json.load(open(os.path.join(HERE, 'bake.json')))[a.place].get('qaKnown', [])
    def real(b):
        # a finding wholly inside a known box is the place itself
        return any(k[0] <= b[0] + 6 and k[1] <= b[1] + 6 and b[2] - 6 <= k[2] and b[3] - 6 <= k[3] for k in known)
    dimg = Image.open(os.path.join(a.frames, f'{a.place}-depth.png'))
    d = disparity(dimg)
    sheet, bad = [], 0
    sp = spikes(d)
    spb = [b for b in boxes(sp, min_px=8) if not real(b)]
    for b in spb:
        print(f'spike     depth  {b[:4]}  ({b[4]} px)'); bad += 1
    for t in TIMES:
        path = os.path.join(a.frames, f'{a.place}-{t}.jpg')
        if not os.path.exists(path): continue   # not every place has every light
        img = Image.open(path).convert('RGB').resize(dimg.size)
        draw_on = img.copy(); dr = ImageDraw.Draw(draw_on)
        for b in spb: dr.rectangle(b[:4], outline=(255, 0, 0), width=4)
        for b in [b for b in boxes(halos(img, d), min_px=20) if not real(b)]:
            print(f'halo      {t:8} {b[:4]}  ({b[4]} px)'); bad += 1; dr.rectangle(b[:4], outline=(255, 220, 0), width=4)
        plan = os.path.join(a.frames, f'{a.place}-{t}-clouds.jpg')
        if os.path.exists(plan):
            n = plan_sparks(plan)
            if n > 50: print(f'sparks    {t:8} cloud plan: {n} texels of colour where the deck is clear'); bad += 1
        if a.against:
            old = at_rev(a.against, f'{a.place}-{t}.jpg')
            if old is not None:
                diff, share = changes(img, old)
                k = img.width / 360
                for b in sorted(boxes(diff > .08, pad=0, min_px=60), key=lambda b: -b[4])[:3]:
                    dr.rectangle([v * k for v in b[:4]], outline=(0, 230, 255), width=3)
                print(f'changes   {t:8} {share * 100:.1f}% of the frame since {a.against}')
        sheet.append(draw_on.resize((360, 600)))
    out = os.path.join(HERE, 'data', 'qa'); os.makedirs(out, exist_ok=True)
    s = Image.new('RGB', (360 * len(sheet), 600))
    for k, im in enumerate(sheet): s.paste(im, (k * 360, 0))
    s.save(os.path.join(out, f'{a.place}.jpg'), quality=88)
    print(('found ' + str(bad) if bad else 'clean') + ':', os.path.join(out, f'{a.place}.jpg'))
    sys.exit(1 if bad else 0)

if __name__ == '__main__':
    main()
