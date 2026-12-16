# a sunset sky: the sky (and its mirror) warmed towards the horizon, orange low, rose higher, as
# the glow of a sun just behind the mountains; the land is left as rendered
import sys
import numpy as np
from PIL import Image
src, depth, out, horizon = sys.argv[1], sys.argv[2], sys.argv[3], float(sys.argv[4])   # horizon: row as a share of the height
im = Image.open(src).convert('RGB'); W, H = im.size
c = np.asarray(im).astype(np.float32) / 255
d = np.asarray(Image.open(depth).convert('RGB').resize((W, H), Image.NEAREST)).astype(np.float32)
sky = ((d[..., 0] * 256 + d[..., 1]) == 0).astype(np.float32)
# soften the mask a pixel so ridge edges blend
from PIL import ImageFilter
sky = np.asarray(Image.fromarray((sky * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(max(W / 640, 0.8)))).astype(np.float32) / 255
row = np.arange(H, dtype=np.float32)[:, None] / H
t = np.abs(row - horizon) / horizon                      # 0 at the horizon, 1 at the top (and as far below)
x = np.linspace(-1, 1, W, dtype=np.float32)[None, :]
glow = np.exp(-(x / 0.9) ** 2)                            # strongest behind the peak, in the middle
orange = np.array([1.0, 0.56, 0.26]); rose = np.array([0.95, 0.55, 0.62])
k = (np.clip(t / 0.9, 0, 1) ** 1.5)[..., None]
tint = orange * (1 - k) + rose * k
w = (0.85 * (1 - np.clip((t - 0.25) / 0.75, 0, 1)) * (0.6 + 0.4 * glow))[..., None] * sky[..., None]
l = c @ np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)
lit = np.clip(l[..., None] * tint * 1.9, 0, 1)            # the sky's own brightness, in the sunset's colours
c = c * (1 - w) + lit * w
Image.fromarray((np.clip(c, 0, 1) * 255 + 0.5).astype(np.uint8)).save(out)
