"""Compares the skyline of a photograph with a render's: finds the scale and shift that best lay the
photo's skyline on the render's, then reports where they part, in render pixels.
Usage: python3 -I skyline.py PHOTO RENDER OUT.png [x0 x1]   (x0 x1: the render's columns to fit on, 0..1)"""
import sys
import numpy as np
from PIL import Image, ImageDraw

def skyline(path, width):
    im = Image.open(path).convert('RGB')
    im = im.resize((width, round(im.height * width / im.width)), Image.LANCZOS)
    a = np.asarray(im, dtype=np.float32) / 255.
    r, g, b = a[..., 0], a[..., 1], a[..., 2]
    # sky: bluer than it is red, and no snow white; grown down from the top row only
    sky = (b > r + 0.08) & (b > 0.25) & ~((r > 0.75) & (g > 0.75))
    top = np.zeros(width, dtype=np.float32)
    for x in range(width):
        col = sky[:, x]
        y = 0
        while y < len(col) and col[y]: y += 1
        top[x] = y
    return top, im

def main():
    photo, render, out = sys.argv[1:4]
    x0, x1 = (float(sys.argv[4]), float(sys.argv[5])) if len(sys.argv) > 5 else (0.2, 0.8)
    R, rim = skyline(render, 480)
    W = len(R)
    best = None
    for s in np.arange(0.6, 1.8, 0.01):
        P, _ = skyline(photo, int(round(W * s)))
        for dx in range(-int(W * s) + W // 3, W // 3):
            xs = np.arange(int(W * x0), int(W * x1))
            px = xs - dx
            ok = (px >= 0) & (px < len(P))
            if ok.mean() < 0.95: continue
            diff = R[xs[ok]] - P[px[ok]]
            dy = np.median(diff)
            err = np.mean(np.abs(diff - dy))
            if best is None or err < best[0]: best = (err, s, dx, dy)
    err, s, dx, dy = best
    P, pim = skyline(photo, int(round(W * s)))
    xs = np.arange(W); px = xs - dx; ok = (px >= 0) & (px < len(P))
    resid = np.full(W, np.nan); resid[ok] = R[ok] - (P[px[ok]] + dy)
    print(f'scale {s:.2f} shift {dx},{dy:.1f} mean error {err:.2f} px')
    for a, b in [(0, .2), (.2, .4), (.4, .6), (.6, .8), (.8, 1)]:
        seg = resid[int(a * W):int(b * W)]
        print(f'  columns {a:.1f}-{b:.1f}: render lower by {np.nanmedian(seg):+.1f} px (max {np.nanmax(np.abs(seg)):.1f})')
    # the render with the photo's skyline over it in red
    d = ImageDraw.Draw(rim)
    pts = [(x, P[x - dx] + dy) for x in range(W) if 0 <= x - dx < len(P)]
    d.line(pts, fill=(255, 0, 0), width=1)
    d.line([(x, R[x]) for x in range(W)], fill=(0, 255, 0), width=1)
    rim.save(out)

if __name__ == '__main__':
    main()
