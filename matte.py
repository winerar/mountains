"""The skyline's edge pixels taken apart: how much of each is mountain, and the mountain's and the sky's
own colours in it. A baked frame's edge pixel blends the two, but the depth map gives it to one of them;
when the phone's camera moves the mountain over the sky, a blended pixel left in the sky hung there as a
thin outline, and one carried with the mountain brought a rim of the old sky with it. After this, every
pixel holds one layer's colour, and an edge pixel of the mountain how much of it the mountain covers:
the phone's shader blends it with whatever sky is behind it now.

The coverage is the frame's geometry, the same at every time of day, so it is found from all of a
place's frames together, each weighed by how much its mountain and sky differ there. It goes in the
depth map's blue channel, which held only the water's mark: 255 water, 0 sky, 1..127 the mountain's
coverage (127 whole). Used by bake.py when it copies a place's frames into the app."""
import numpy as np
from scipy import ndimage

BAND = 2.5      # pixels either side of the skyline that may be blended
CLEAN = 3       # pixels in from it, the mountain's and the sky's own colours
MIN_A = .06     # less coverage than this is sky
FULL = 127

def take_apart(depth, frames):
    """depth: H x W x 3 uint8, frames: {name: H x W x 3 float 0..1}. Returns the new depth and frames."""
    d = depth.astype(np.int32)
    disp = d[..., 0] * 256 + d[..., 1]
    water = d[..., 2] > 127
    ground = disp > 0
    sky = ~ground
    eight = np.ones((3, 3), bool)
    to_sky = ndimage.distance_transform_edt(ground)
    to_ground = ndimage.distance_transform_edt(sky)
    band = (ground & (to_sky <= BAND) & ~water) | (sky & (to_ground <= BAND))
    # the nearest pixel well inside each layer, for its own colour
    _, (fy, fx) = ndimage.distance_transform_edt(~ndimage.binary_erosion(ground, eight, CLEAN), return_indices=True)
    _, (by, bx) = ndimage.distance_transform_edt(~ndimage.binary_erosion(sky, eight, CLEAN), return_indices=True)
    _, (gy, gx) = ndimage.distance_transform_edt(sky, return_indices=True)
    ys, xs = np.nonzero(band)

    num = np.zeros(len(ys)); den = np.zeros(len(ys))
    for c in frames.values():
        C = c[ys, xs]; F = c[fy[ys, xs], fx[ys, xs]]; B = c[by[ys, xs], bx[ys, xs]]
        D = F - B; w = (D * D).sum(1)
        a = np.clip(((C - B) * D).sum(1) / np.maximum(w, 1e-4), 0, 1)
        num += w * a; den += w
    known = den > len(frames) * .05 ** 2
    a = np.where(known, num / np.maximum(den, 1e-9), ground[ys, xs].astype(float))
    # only the outermost mountain pixel may turn out to be sky: deeper in, a mountain as pale as the sky
    # behind it would be holed
    a = np.where(ground[ys, xs] & (to_sky[ys, xs] > 1), np.maximum(a, MIN_A), a)

    alpha = ground.astype(float)
    alpha[ys, xs] = a
    layer = alpha >= MIN_A
    out_d = depth.copy()
    # sky pixels the mountain covers in part join it, at its nearest pixel's depth
    joined = layer & sky
    out_d[joined, 0] = depth[gy[joined], gx[joined], 0]
    out_d[joined, 1] = depth[gy[joined], gx[joined], 1]
    left = ~layer & ground
    out_d[left, :2] = 0
    out_d[..., 2] = np.where(water, 255, np.where(layer, np.clip(np.round(alpha * FULL), 1, FULL), 0)).astype(np.uint8)

    m = band & layer; my, mx = np.nonzero(m)
    s = band & ~layer; sy, sx = np.nonzero(s)
    am = alpha[my, mx][:, None]
    out = {}
    for n, c in frames.items():
        c = c.copy()
        C = c[my, mx]; F = c[fy[my, mx], fx[my, mx]]; B = c[by[my, mx], bx[my, mx]]
        # the mountain's own colour under the blend, where there is enough of it to tell; else its neighbour's
        Fh = np.clip(B + (C - B) / np.maximum(am, 1e-3), 0, 1)
        k = np.clip((am - .35) / .45, 0, 1)
        c[my, mx] = F + (Fh - F) * k
        # the sky beside it: the sky's own, from a little further out
        c[sy, sx] = c[by[sy, sx], bx[sy, sx]]
        out[n] = c
    return out_d, out
