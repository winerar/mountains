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

def clear_sky(c, sky):
    """the sky's colour at given pixels without its points of light: the median of the sky round each.
    A star a little further out, copied to every pixel of the sky beside the ridge that took its
    colour from there, was a bright fleck on the crest. Wide: by the ridge, half of a small square
    is the mountain, and a star's glow was most of the sky left in it"""
    h, w = sky.shape
    def at(y, x):
        vals = []; ok = []
        for dy in range(-4, 5):
            for dx in range(-4, 5):
                yy = np.clip(y + dy, 0, h - 1); xx = np.clip(x + dx, 0, w - 1)
                vals.append(c[yy, xx]); ok.append(sky[yy, xx])
        v = np.stack(vals, 1); k = np.stack(ok, 1)
        v = np.where(k[..., None], v, np.nan)
        m = np.nanmedian(v, 1)
        return np.where(np.isnan(m), c[y, x], m)
    return at

def take_apart(depth, frames, coverage=None):
    """depth: H x W x 3 uint8, frames: {name: H x W x 3 float 0..1}; coverage: H x W 0..1, how much
    of each pixel the land covers where the renderer knows it (Blender's alpha), else guessed from
    the frames' colours. Returns the new depth and frames."""
    d = depth.astype(np.int32)
    disp = d[..., 0] * 256 + d[..., 1]
    water = d[..., 2] > 127
    ground = disp > 0
    sky = ~ground
    eight = np.ones((3, 3), bool)
    to_sky = ndimage.distance_transform_edt(ground)
    to_ground = ndimage.distance_transform_edt(sky)
    band = (ground & (to_sky <= BAND)) | (sky & (to_ground <= BAND))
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
    # the renderer's own count is exact: the guess took a sunlit snow rim, brighter than the face a
    # few pixels in, for a pixel the sky shows through, and brightened it to make up, a pale line the
    # phone's moves showed over the sky
    # what a lake mirrors it does not count: a reed's image against the sky's is told by its colour, and an
    # image is wholly the one or the other. Left blended, the blue of a clear sky stood between the
    # stalks under an overcast
    mirrored = water[ys, xs]
    if coverage is not None: a = np.where(mirrored & ground[ys, xs], a, coverage[ys, xs])
    # only the outermost mountain pixel may turn out to be sky: deeper in, a mountain as pale as the sky
    # behind it would be holed
    a = np.where(ground[ys, xs] & (to_sky[ys, xs] > 1), np.maximum(a, MIN_A), a)

    alpha = ground.astype(float)
    alpha[ys, xs] = a
    layer = alpha >= np.where(water & ground & (to_sky <= 1.5), .5, MIN_A)
    out_d = depth.copy()
    # sky pixels the mountain covers in part join it, at its nearest pixel's depth
    joined = layer & sky
    out_d[joined, 0] = depth[gy[joined], gx[joined], 0]
    out_d[joined, 1] = depth[gy[joined], gx[joined], 1]
    left = ~layer & ground
    out_d[left, :2] = 0
    out_d[..., 2] = np.where(water, 255, np.where(layer, np.clip(np.round(alpha * FULL), 1, FULL), 0)).astype(np.uint8)

    ly, lx, ty, tx = ridge_over_ridge(disp, water)
    wy, wx, vy, vx = water_by_land(out_d)
    m = band & layer; my, mx = np.nonzero(m)
    s = band & ~layer; sy, sx = np.nonzero(s)
    am = alpha[my, mx][:, None]
    out = {}
    for n, c in frames.items():
        c = c.copy()
        clear = clear_sky(c, sky)
        C = c[my, mx]; F = c[fy[my, mx], fx[my, mx]]; B = clear(by[my, mx], bx[my, mx])
        # the mountain's own colour under the blend, where there is enough of it to tell; else its neighbour's
        # and no further from it than the pixel itself or the mountain beside it: the sky behind is the
        # sky a little further out only nearly, and a star or a cloud's rim that is in the one and not
        # the other, divided up by a thin coverage, lit the edge with a bright fleck
        Fh = np.clip(B + (C - B) / np.maximum(am, 1e-3), np.minimum(C, F), np.maximum(C, F))
        k = np.clip((am - .35) / .45, 0, 1)
        c[my, mx] = F + (Fh - F) * k
        # the sky beside it: the sky's own, from a little further out
        c[sy, sx] = clear(by[sy, sx], bx[sy, sx])
        c[ly, lx] = c[ty, tx]
        c[wy, wx] = c[vy, vx]
        out[n] = c
    return out_d, out

def ridge_over_ridge(disp, water):
    """where a near ridge stands over a farther one: each side's edge pixels, with the colour of
    their own side a few pixels in. Their colours blend the two, and each moves with its own side on
    the phone: a far one left the near ridge's pale edge behind on the farther mountain, a line along
    the ridge an inch over.  Returns the pixels and the ones to take their colours from."""
    land = (disp > 0) & ~water
    d = np.where(land, disp, 0).astype(np.float64)
    hi = ndimage.maximum_filter(d, 5); lo = ndimage.minimum_filter(np.where(land, d, np.inf), 5)
    far = land & (hi > 1.5 * d)
    near = land & (lo * 1.5 < d)
    ys, xs, ty, tx = [], [], [], []
    for edge, other in ((far, near), (near, far)):
        if not edge.any() or not other.any(): continue
        _, (oy, ox) = ndimage.distance_transform_edt(~other, return_indices=True)
        y, x = np.nonzero(edge)
        u = np.stack([y - oy[y, x], x - ox[y, x]], 1).astype(np.float64)
        u /= np.maximum(np.linalg.norm(u, axis=1, keepdims=True), 1e-9)
        sy = np.clip(np.round(y + 4 * u[:, 0]).astype(int), 0, disp.shape[0] - 1)
        sx = np.clip(np.round(x + 4 * u[:, 1]).astype(int), 0, disp.shape[1] - 1)
        # of its own side: as far, within a half, and no edge itself
        ok = land[sy, sx] & (np.abs(d[sy, sx] - d[y, x]) < .5 * d[y, x]) & ~far[sy, sx] & ~near[sy, sx]
        ys.append(y[ok]); xs.append(x[ok]); ty.append(sy[ok]); tx.append(sx[ok])
    if not ys: return [np.zeros(0, int)] * 4
    return [np.concatenate(a) for a in (ys, xs, ty, tx)]

def water_by_land(depth):
    """the water's pixels beside what stands in it: a reed's stalk is one pixel in the depth map and,
    blended, three in the colours. The two on either side stayed with the water when the phone moved the
    stalk, a dashed ghost of it where it had stood. Returns them and the nearest clean water's to take
    their colours from."""
    water = depth[..., 2] == 255; disp = depth[..., 0] * 256. + depth[..., 1]
    beside = ndimage.binary_dilation(~water & (disp > 0), np.ones((3, 3), bool))
    y, x = np.nonzero(water & beside)
    _, (vy, vx) = ndimage.distance_transform_edt(~(water & ~beside), return_indices=True)
    return y, x, vy[y, x], vx[y, x]
