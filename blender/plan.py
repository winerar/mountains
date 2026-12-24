"""A plan of the cloud deck for the app, from the path tracer's light (clouds.py): the clouds as the
place's frame would show them, by the frame's own sky, seen through the air between; over them the wisps
of cirrus, and beside them a heavy overcast's base. What each channel holds is told in Parallax.kt.

Usage: python3 -I plan.py DECK.npz FRAME DEPTH.png OUT.png --haze H"""
import argparse
import numpy as np
from PIL import Image
from scipy import ndimage

SPAN = 16000.                     # as in clouds.py
CIRRUS = .5                       # how much of the sky the wisps take
LUM = np.array([.2126, .7152, .0722])

def smooth(a, b, x):
    x = np.clip((x - a) / (b - a), 0, 1); return x * x * (3 - 2 * x)

def h33(x, y, z, per):
    """three random numbers for a lattice point; the pattern repeats across after per cells"""
    p = [np.mod(np.mod(x, per) * .1031 + .13, 1), np.mod(y * .1030 + .37, 1), np.mod(z * .0973 + .71, 1)]
    d = p[0] * (p[1] + 33.33) + p[1] * (p[0] + 33.33) + p[2] * (p[2] + 33.33)
    a, b, c = p[0] + d, p[1] + d, p[2] + d
    return np.mod((a + b) * c, 1), np.mod((a + a) * b, 1), np.mod((b + a) * a, 1)

def vnoise(x, y, z, per):
    """smooth noise, 0 to 1, on the level y of a lattice"""
    i, k = np.floor(x), np.floor(z); f, g = x - i, z - k; f, g = f * f * (3 - 2 * f), g * g * (3 - 2 * g)
    j = np.floor(y); u = y - j; u = u * u * (3 - 2 * u)
    at = lambda dx, dz: h33(i + dx, j, k + dz, per)[0] * (1 - u) + (h33(i + dx, j + 1, k + dz, per)[0] * u if u else 0)
    return (at(0, 0) * (1 - f) + at(1, 0) * f) * (1 - g) + (at(0, 1) * (1 - f) + at(1, 1) * f) * g

def cells(x, y, z, per):
    """1 at a cell's heart, falling to 0 between cells: billows"""
    i, j, k = np.floor(x), np.floor(y), np.floor(z); near = np.full(np.broadcast(x, z).shape, 9.)
    for dz in (-1, 0, 1):
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                a, b, c = h33(i + dx, j + dy, k + dz, per)
                near = np.minimum(near, (dx + a - (x - i)) ** 2 + (dy + b - (y - j)) ** 2 + (dz + c - (z - k)) ** 2)
    return 1 - np.minimum(np.sqrt(near), 1)

def base_at(x, z):
    """an overcast's base over a place on the ground: 0 its lowest belly, 1 its highest gap; lumps on
    lumps, bent as the wind tears them"""
    x, z = x + (vnoise(x / 2000, 11.3, z / 2000, 8) - .5) * 1400, z + (vnoise(x / 2000, 15.1, z / 2000, 8) - .5) * 1400
    big = .6 * vnoise(x / 3200, 21.5, z / 3200, 5) + .4 * vnoise(x / 1600, 23.5, z / 1600, 10)
    b = .5 * cells(x / 1600, 25.5, z / 1600, 10) + .28 * cells(x / 800, 27.5, z / 800, 20) + .14 * cells(x / 400, 29.5, z / 400, 40) + .08 * vnoise(x / 100, 31.5, z / 100, 160)
    return np.clip(1.1 - .75 * big - .65 * b, 0, 1)

def overcast(w, q, up, q0, q1):
    """a heavy overcast from below, 0 to 1 how bright. A ray going up meets the base where it hangs
    lowest, so nearer lumps stand before farther ones; a lump's belly is dark, the thin places between let
    the light through, and a flank turned to the low sky is lit"""
    deep, steps, e = 700., 48, 60.
    # the base drawn once from above, as fine as the view shows it: coarser with distance
    zs = [up / q1]
    while zs[-1] < (up + deep) / q0 + 2 * e: zs.append(zs[-1] + max(15., zs[-1] ** 2 / up * (q1 - q0) / len(q) / 2))
    zs = np.array(zs); x = (((np.arange(w) + .5) / w - .5) * SPAN).astype(np.float32); cols = np.arange(w)
    base = np.concatenate([base_at(x[None], z[:, None].astype(np.float32)) for z in np.array_split(zs, 16)]); right = max(1, round(e / SPAN * w))
    def at(z, side=0):
        r = np.interp(z, zs, np.arange(len(zs))); lo = np.minimum(r.astype(int), len(zs) - 2); f = r - lo
        c = (cols + side) % w; return base[lo, c] * (1 - f) + base[lo + 1, c] * f
    out = np.empty((len(q), w), np.float32); y = np.arange(steps) / steps
    for r, s in enumerate(q):
        ahead = up / s * (1 + deep / up * y); over = at(ahead[:, None]) - y[:, None]; met = over <= 0
        # between the two steps the base lies between: from step to step alone, one row of the view met it
        # a step nearer than the next, and the lumps' flanks came out combed
        i = np.maximum(np.where(met.any(0), met.argmax(0), steps - 1), 1); a, b = over[i - 1, cols], over[i, cols]
        z = ahead[i - 1] + (ahead[i] - ahead[i - 1]) * np.clip(a / np.maximum(a - b, 1e-6), 0, 1); g = at(z)
        dz, dx = (at(z + e) - g) / e * deep, (at(z, right) - g) / e * deep
        out[r] = .08 + .95 * g + .2 * dz / np.sqrt(1 + dz * dz) + .14 * dx / np.sqrt(1 + dx * dx)
        # and wide lighter and darker reaches of it
        out[r] += .9 * (.5 * vnoise(x / 8000, 33.5, z / 6000, 2) + .5 * vnoise(x / 4000, 35.5, z / 3000, 4) - .5)
    return np.clip(out, 0, 1)

def cirrus(w, q, up):
    """high wisps of ice, how much they hide: streaks drawn out across the view by the wind"""
    x, z = np.meshgrid((np.arange(w) + .5) / w, up / q / SPAN)
    v = z + .02 * (vnoise(x * 6, 0., z * 6, 6) - .5)
    n = .6 * vnoise(x * 8, 0., v * 16, 8) + .3 * vnoise(x * 16, 1., v * 45, 16) + .1 * vnoise(x * 32, 2., v * 120, 32)
    field = vnoise(x * 2, 3., z * 4, 2)
    return smooth(.5, .85, n) * smooth(.75 - .5 * CIRRUS, 1., field + .3 * CIRRUS) * .45 * smooth(0, .03, q)[:, None]

def curve(c):
    # the frames' own (scene.py, tone)
    c = np.clip(c, 0, None); c = c * (1 + c / 4) / (1 + c)
    return np.clip(np.where(c <= .0031308, c * 12.92, 1.055 * np.power(np.maximum(c, 1e-9), 1 / 2.4) - .055), 0, 1)

def held(c):
    """light too bright for the frame, made less so by as much as it is coloured: channel by channel it
    burnt out, and a cloud's orange rim before the sun came out lemon"""
    l = np.maximum(c @ LUM, 1e-9); c = np.clip(c, 0, None); full = c.max(-1)
    much = np.clip((1 - c.min(-1) / np.maximum(full, 1e-9)) * 1.5, 0, 1)
    low = np.where(l > .4, .4 + .5 * (1 - np.exp(-(l - .4) / .5)), l)
    return c * (1 + (low / l - 1) * much)[..., None]

def exposure(d, frame, depth, q, sky):
    """what turns the deck's light into the frame's: the clear sky is in both, at the same heights"""
    H, W = frame.shape[:2]; f = W / 2 / np.tan(np.radians(float(d['fov'])) / 2); pitch = float(d['pitch'])
    clear = (depth[..., 0] == 0) & (depth[..., 1] == 0) & (depth[..., 2] == 0)
    stops, tint = [], []; e = np.linspace(-14, 14, 4000)
    for t in np.linspace(.12, .42, 16):
        y = int(H / 2 - f * np.tan(np.arctan(t) - pitch))
        if not 0 <= y < H or clear[y].sum() < W / 6: continue
        want = np.median(frame[y][clear[y]], 0); have = np.array([np.interp(t, q[::-1], sky[::-1, k]) for k in range(3)])
        stops.append(e[np.argmin(abs(curve(have * 2. ** e[:, None]) @ LUM - want @ LUM))])
        k = (np.maximum(want, .02) / np.maximum(curve(have * 2 ** stops[-1]), .02)) ** 2.2; tint.append(k / (k @ LUM))
    if not stops: raise SystemExit('no clear sky in the frame to go by')
    print('exposure', np.round(np.percentile(stops, [0, 50, 100]), 2), 'tint', np.median(tint, 0).round(2))
    return 2 ** np.median(stops) * np.sqrt(np.median(tint, 0))   # half the frame's own cast: clouds are white

def main():
    ap = argparse.ArgumentParser()
    for n in ('deck', 'frame', 'depth', 'out'): ap.add_argument(n)
    ap.add_argument('--haze', type=float, default=.6); ap.add_argument('--gain', type=float, default=1.25)
    a = ap.parse_args(); d = np.load(a.deck)
    light, seen, al, turn = (d[k][::-1].astype(float) for k in ('light', 'seen', 'alpha', 'turn')); h, w = al.shape; up, q0, q1 = (float(d[k]) for k in ('up', 'q0', 'q1'))
    q = q1 - (np.arange(h) + .5) / h * (q1 - q0)
    row = lambda v: np.stack([np.interp(q, np.linspace(q0, q1, len(v)), v[:, k]) for k in range(3)], -1)
    sky, ice = row(d['sky']), row(d['ice'])
    depth = np.asarray(Image.open(a.depth).convert('RGB')); frame = np.asarray(Image.open(a.frame).convert('RGB').resize(depth.shape[1::-1], Image.BOX), float) / 255
    k = exposure(d, frame, depth, q, sky) * a.gain
    air = lambda far: np.exp(-far * a.haze / 90000)[:, None]   # what of a cloud's light comes through
    z = up / q; al = np.clip(al, 0, 1); T = air(z)[:, None]
    # the air before a belt of clouds is the plain's haze, lit by the sky higher up, as the frame has it
    # (scene.py): by the fire at a sunset's horizon the clouds shone yellow before a dark mountain
    haze = np.stack([np.interp(np.maximum(q, .17), q[::-1], sky[::-1, i]) for i in range(3)], -1) if d['band'] else sky
    # out at a thin edge the few rays that met the cloud tell its colour only together with those round it;
    # and a shred that none met takes the nearest one's, or it stood black in the sky
    soft = lambda v: ndimage.gaussian_filter(v, 2., mode=('nearest', 'wrap')); light = np.clip(light, 0, None); seen = np.clip(seen, 0, 1); thick = smooth(.95, 1., seen)
    near = soft(seen); at = tuple(ndimage.distance_transform_edt(near < .3, return_distances=False, return_indices=True))
    lit = np.stack([light[..., i] / np.maximum(seen, 1e-3) * thick + (soft(light[..., i]) / np.maximum(near, 1e-3))[at] * (1 - thick) for i in range(3)], -1)
    # the turn of the cloud nearest by, past its edge too, or the two would mix there
    at = ndimage.distance_transform_edt(al < .5, return_distances=False, return_indices=True); turn = ndimage.median_filter((np.clip(turn, 0, 1) / np.maximum(al, 1e-3))[tuple(at)], 7)
    lit = lit * T + haze[:, None] * (1 - T)
    al = al * (1 - smooth(70000, 130000, z))[:, None]   # gone into the haze before the horizon
    # toward a low sun the ice shines many times over its sky, which a frame shows as a burnt yellow: held
    # to where its colour still shows
    ice = ice * np.minimum(1, 3 * (sky @ LUM) / np.maximum(ice @ LUM, 1e-9))[:, None]
    ice = .5 * ice + .5 * (ice @ LUM)[:, None]   # orange over the blue came out olive
    high = float(d['high']); T = air(high / q); wisp = curve(held((ice * T + sky * (1 - T)) * k)); thin = cirrus(w, q, up)
    # high ice stands far behind the mountain, never before it
    if d['band']: thin = thin * smooth(.1, .15, q)[:, None]
    # the wisps apart, as light added to the sky: behind the clouds, they are there when a cloud is not
    thin = np.asarray(Image.fromarray(thin.astype(np.float32)).resize((w, h // 4), Image.BOX))
    more = np.clip(wisp - curve(held(sky * k / a.gain)), 0, None).reshape(h // 4, 4, 3).mean(1)
    # the overcast is soft: half as fine across is enough
    grey = overcast(w // 2, q, up, q0, q1); grey = np.asarray(Image.fromarray(grey.astype(np.float32)).resize((w, h), Image.BILINEAR))
    out = np.concatenate([curve(held(lit * k)) * al[..., None], np.dstack([al, turn, grey]), 2 * thin[..., None] * more[:, None]])
    Image.fromarray((np.clip(out, 0, 1) * 255 + .5).astype(np.uint8)).save(a.out)

if __name__ == '__main__':
    main()
