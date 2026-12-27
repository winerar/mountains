"""A plan of the cloud deck for the app, from the path tracer's light (clouds.py): the clouds as the
place's frame would show them, by the frame's own sky, seen through the air between; over them the wisps
of cirrus, and beside them a heavy overcast's base. What each channel holds is told in Parallax.kt.

Usage: python3 -I plan.py DECK.npz SHEET.npz FRAME DEPTH.png OUT.png --haze H"""
import argparse, os, sys
import numpy as np
from PIL import Image
from scipy import ndimage

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lattice import vnoise

SPAN = 16000.                     # as in clouds.py
CIRRUS = .5                       # how much of the sky the wisps take
LUM = np.array([.2126, .7152, .0722])

def smooth(a, b, x):
    x = np.clip((x - a) / (b - a), 0, 1); return x * x * (3 - 2 * x)

PIN = (9, 25)   # quarter texels, up and across: a light in the overcast's base smaller than this is a pinhole, not a gap

def unpin(b):
    """the overcast's base without its pinholes overhead: a lone white speck with a ragged edge in an even grey
    sky. What is as large as a gap is kept whole, to its own edge: grown back from its heart as far as it goes.
    Lower down the gaps are seen aslant, thin streaks of light, and stay"""
    wrap = ('nearest', 'wrap'); h, w = b.shape
    low = b.reshape(h // 4, 4, w // 4, 4).mean((1, 3)); keep = ndimage.grey_opening(low, PIN, mode=wrap)
    while True:
        more = np.minimum(ndimage.grey_dilation(keep, (3, 3), mode=wrap), low)
        if (more - keep).max() < .004: break
        keep = more
    keep = ndimage.gaussian_filter(ndimage.grey_dilation(keep, (3, 3), mode=wrap), 1., mode=wrap)
    most = ndimage.zoom(np.pad(keep, ((0, 0), (1, 1)), 'wrap'), 4, order=1, mode='nearest', grid_mode=True)[:, 4:-4]
    return np.minimum(b, most + .03 + smooth(.32, .45, np.arange(h) / h)[:, None])

SMEAR = .003   # of the overcast's width: how far the edges of its gaps are smoothed

def overcast(path, w, h):
    """how bright the closed deck is from below (clouds.py, overcast), .45 as a rule"""
    d = np.load(path); light = d['light'][::-1] @ LUM; a = d['alpha'][::-1]
    # a gap shows the bright sky over the deck; and past the deck's far end its last rows go on
    top = np.percentile(light, 99); light = np.minimum(light, top) + np.clip(1 - a, 0, 1) * top
    # the renderer takes the grain out of a colour but not out of its opacity: a gap's edge was strewn with specks.
    # The two together, and only there: smoothed by itself, the opacity left dark holes in the gaps
    soft = lambda v, k: ndimage.gaussian_filter(v, k * SMEAR * a.shape[1], mode=('nearest', 'wrap'))
    light += (soft(light, 1.) - light) * np.clip(soft(1 - a, 2.) * 1000, 0, 1)
    past = int(np.argmax(a[::-1].mean(1) > .9)); light[len(a) - past:] = light[len(a) - past - 1]
    return np.asarray(Image.fromarray(np.clip(.45 * light / np.median(light), 0, 1).astype(np.float32)).resize((w, h), Image.BICUBIC))

JOIN = 1 / 64   # how much of the overcast's width its two edges fade into each other (clouds.py, joined)

def level(b):
    """the overcast lit alike from side to side. The sun behind it lights one side of the view more, and where
    the plan comes round, its bright edge met its dark one: an upright border that drifted across the sky.
    By a power, not a factor: the gaps stay as white as they were"""
    h, w = b.shape; m = round(w * JOIN); b = np.clip(b, .004, .996); deep = np.log(-np.log(b)); light = lambda v: np.exp(-np.exp(v))
    clean = np.ones(w); clean[:m] = clean[w - m:] = 0
    usual = np.where(b > .8, 0, clean)   # hereabouts, a gap's own light aside
    def wide(v):   # so wide a blur shows no more on every eighth texel
        v = ndimage.gaussian_filter(v.reshape(h // 8, 8, w // 8, 8).mean((1, 3)), (h * .1 / 8, w * .06 / 8), mode='nearest')
        return ndimage.zoom(v, 8, order=1, mode='nearest', grid_mode=True)
    trend = wide(deep * usual) / np.maximum(wide(usual), 1e-6)
    # in the strip where the edges fade into each other their lights are mixed, as joined mixed them
    k = (np.arange(m) + .5) / m / 2; left, right = light(trend[:, m:m + 1]), light(trend[:, w - m - 1:w - m])
    trend[:, :m] = np.log(-np.log(left * (.5 + k) + right * (.5 - k))); trend[:, w - m:] = np.log(-np.log(right * (1 - k) + left * k))
    return light(deep - trend + trend.mean(1, keepdims=True))

def cirrus(w, q, up):
    """high wisps of ice, how much they hide: streaks drawn out across the view by the wind"""
    x, z = np.meshgrid((np.arange(w) + .5) / w, up / q / SPAN)
    v = z + .02 * (vnoise(x * 6, 0., z * 6, 6) - .5)
    n = .6 * vnoise(x * 8, 0., v * 16, 8) + .3 * vnoise(x * 16, 1., v * 45, 16) + .1 * vnoise(x * 32, 2., v * 120, 32)
    field = vnoise(x * 2, 3., z * 4, 2)
    return smooth(.5, .85, n) * smooth(.75 - .5 * CIRRUS, 1., field + .3 * CIRRUS) * .45 * smooth(0, .03, q)[:, None]

SPOT = 17   # texels: lights inside a cloud smaller than this every way are the clear sky through a thin place in it

def unspot(c, al):
    """the clouds' colours without the small lights in their midst, which shone at dusk as lamps. A ridge or a
    rim in the sun is long some way, and stays: what none of four lines, that long, fits under is a spot"""
    l = c @ LUM; best = np.zeros(l.shape)
    lines = [np.ones((1, SPOT), bool), np.ones((SPOT, 1), bool), np.eye(SPOT * 5 // 7, dtype=bool), np.eye(SPOT * 5 // 7, dtype=bool)[::-1]]
    for k in lines: best = np.maximum(best, ndimage.grey_opening(l, footprint=k, mode='wrap'))
    much = ndimage.gaussian_filter(best, 2.) / np.maximum(l, 1e-4)
    deep = smooth(.9, 1., ndimage.minimum_filter(al, 9))   # not at an edge, where the colour is thin with the cloud
    return c * (1 + (np.minimum(much, 1) - 1) * deep)[..., None]

def steady(turn, al):
    """one turn all over a cloud: strays in it, of what lies behind, came before the rest or after, as specks"""
    whole, n = ndimage.label(al > .5); size = np.bincount(whole.ravel()); step = np.round(turn * 40).astype(int)
    part = np.zeros(al.shape, int); last = 0
    for v in np.unique(step[whole > 0]):
        got, m = ndimage.label((step == v) & (whole > 0)); part[got > 0] = got[got > 0] + last; last += m
    each = np.bincount(part.ravel(), minlength=last + 1); of = np.zeros(last + 1, int); of[part.ravel()] = whole.ravel()
    keep = each > .04 * size[of]; keep[0] = False
    at = ndimage.distance_transform_edt(~keep[part], return_distances=False, return_indices=True); part = part[tuple(at)]
    return np.concatenate([[0.], ndimage.median(turn, part, np.arange(1, last + 1))])[part]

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
    for n in ('deck', 'sheet', 'frame', 'depth', 'out'): ap.add_argument(n)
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
    at = ndimage.distance_transform_edt(al < .5, return_distances=False, return_indices=True); turn = steady(np.clip(turn / np.maximum(al, 1e-3), 0, 1)[tuple(at)], al)
    lit = lit * T + haze[:, None] * (1 - T)
    al = al * (1 - smooth(70000, 130000, z))[:, None]   # gone into the haze before the horizon
    # a shred of a few pixels, its cloud nowhere near, was a speck in the sky
    bits, n = ndimage.label(al > .1); al = al * (np.bincount(bits.ravel()) >= 150)[bits]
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
    grey = unpin(level(overcast(a.sheet, w, h)))
    out = np.concatenate([unspot(curve(held(lit * k)) * al[..., None], al), np.dstack([al, turn, grey]), 2 * thin[..., None] * more[:, None]])
    Image.fromarray((np.clip(out, 0, 1) * 255 + .5).astype(np.uint8)).save(a.out)

if __name__ == '__main__':
    main()
