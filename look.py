"""The look laid over a baked frame before it goes into the app: what a good camera and a careful edit
would give. Local contrast, a polariser on clear blue sky, a little vibrance, a faint bloom and grain.
Usage: python3 -I look.py FRAME.png DEPTH.png OUT.png; bake.py runs it on every frame."""
import sys
import numpy as np
from PIL import Image
from scipy import ndimage

LUM = np.array([.2126, .7152, .0722], np.float32)

def step(a, b, x):
    t = np.clip((x - a) / (b - a), 0, 1); return t * t * (3 - 2 * t)

def sat(c, k):
    l = (c @ LUM)[..., None]; return l + (c - l) * k

def spread(a, sigma):
    return ndimage.gaussian_filter(a, (sigma, sigma) + (0,) * (a.ndim - 2), truncate=2.5, mode='nearest')

def realistic(c, depth, polar=1.):
    """c: H x W x 3, 0..1; depth: its depth map, H x W x 3 uint8; polar: how much of the polariser, less
    over a dusty plain, whose sky pales toward the horizon"""
    c = c.astype(np.float32); H, W = c.shape[:2]
    land = (depth[..., 0].astype(int) + depth[..., 1]) > 0
    # what lies around a pixel, from its own layer only, the sky or the land: across the skyline the
    # contrast drew a band along every ridge, and the snow's glow spilled into the sky, and on the phone,
    # where the ridge moves over the sky, both stayed behind in it as an outline
    around = np.zeros_like(c); glow = np.zeros_like(c); light = np.maximum(c ** 2.2 - .55, 0)
    for m in (land, ~land):
        w = m.astype(np.float32)[..., None]
        near = spread(c * w, H * .015) / np.maximum(spread(w, H * .015), 1e-4)
        around = np.where(m[..., None], near, around)
        glow = np.where(m[..., None], spread(light * w, H * .0023) * .667, glow)
    c = c + (c - around) * .22
    # the polariser: clear blue sky goes deep, and a little its reflection; on the land the snow in shade
    # is as blue, and taken as deep it was a saturated blue on every shaded roof
    r, g, b = c[..., 0], c[..., 1], c[..., 2]
    blue = step(.03, .2, b - np.maximum(r, g * .92)) * step(.25, .5, b) * np.where(land, .25, .75) * polar
    c = c + (sat(c, 1.7) * np.array([.82, .86, .95], np.float32) - c) * blue[..., None]
    grey = np.sqrt(((c - (c @ LUM)[..., None]) ** 2).sum(-1))
    c = sat(c, (1 + .12 * (1 - step(.1, .5, grey)))[..., None])
    c = np.maximum(np.maximum(c, 0) ** 2.2 + glow * .05, 0) ** (1 / 2.2)
    y, x = np.mgrid[0:H, 0:W].astype(np.float32); y = (y + .5) / H - .5; x = ((x + .5) / W - .5) * W / H
    c *= (1 - .12 * 2.56 * (x * x + y * y))[..., None]
    rng = np.random.default_rng(1)
    grain = ndimage.gaussian_filter(rng.normal(size=(H, W)).astype(np.float32), .6)
    c += (grain / grain.std() * .003)[..., None] + (rng.random((H, W, 1), np.float32) - .5) / 255
    return np.clip(c, 0, 1)

def apply(frame, depth, out, polar=1.):
    c = np.asarray(Image.open(frame).convert('RGB'), np.float32) / 255
    d = np.asarray(Image.open(depth).convert('RGB'))
    Image.fromarray((realistic(c, d, polar) * 255 + .5).astype(np.uint8)).save(out)

if __name__ == '__main__': apply(*sys.argv[1:4])
