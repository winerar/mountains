"""The winter's snow on the half metre survey round a camera (near.py), which was flown in summer:
its boulders and banks are bare lumps, and on their slopes the renderer showed rock, the 10 m
satellite colour smeared over them. Snow falls on it, the wind takes it off what faces it and lays
it in the lee (Winstral's upwind slope), it slides off what is too steep, and it lies smooth over
what is under it: hollows filled, boulders pillows, a bank of snow over the shore.
In a village (NAME-bld.json from buildings.py) the houses stand in the wind as the ground does, a
drift in their lee and a heap where their roofs shed under the eaves; the streets are cleared to a
packed crust, the snow thrown up in banks along them.
Usage: python3 -I drift.py DATA NAME TAG [--depth M] [--wind AZIMUTH] [--shade]
Writes blender/snow/NAME-near-TAG.png at twice the survey's spacing: the snow's depth over the mean of
the four survey texels under each (red and green, 16 bits, millimetres: any place's height fits) and the cover it keeps everywhere, even on a crest (blue, cm).
The page takes it with snowcover=1: each survey texel becomes the higher of its ground with the
thin cover and the top. --shade also writes a hillshade of the ground and the snow beside it."""
import argparse, json, os
import numpy as np
from PIL import Image
from scipy import ndimage

HERE = os.path.dirname(os.path.abspath(__file__))
ap = argparse.ArgumentParser()
ap.add_argument('data'); ap.add_argument('name'); ap.add_argument('tag')
ap.add_argument('--depth', type=float, default=.9)     # a winter's settled snow at 2700 m, by the Riffelsee
ap.add_argument('--wind', type=float, default=290.)    # where the storms blow from: the west and north west
ap.add_argument('--shade', action='store_true')
a = ap.parse_args()

m = json.load(open(os.path.join(a.data, a.name + '.json')))
nm = json.load(open(os.path.join(a.data, f'{a.name}-near-{a.tag}.json')))
c = np.asarray(Image.open(os.path.join(a.data, f'{a.name}-near-{a.tag}.png')).convert('RGB')).astype(np.float64)
g05 = (c[..., 0] * 256 + c[..., 1] + c[..., 2] / 256 - 32768).astype(np.float32)
H, W = g05.shape
# the sim at twice the spacing: a metre is fine enough for snow, and four times quicker
h2, w2 = (H + 1) // 2, (W + 1) // 2
pad = np.pad(g05, ((0, h2 * 2 - H), (0, w2 * 2 - W)), mode='edge')
G = pad.reshape(h2, 2, w2, 2).mean((1, 3))
cell = m['m'] / nm['step'] * 2

yy, xx = np.mgrid[0:h2, 0:w2].astype(np.float64)
bx = nm['x0'] + (xx * 2 + 1) / nm['step']; by = nm['y0'] + (yy * 2 + 1) / nm['step']   # base texels
# the lake, from the 2 m survey's water weight, on this grid
lake = np.zeros_like(G)
dj = os.path.join(a.data, a.name + '-detail.json')
if os.path.exists(dj):
    dm = json.load(open(dj))
    wg = np.asarray(Image.open(os.path.join(a.data, a.name + '-detail-w.png')).convert('RGB'))[..., 1].astype(np.float32) / 255
    lake = ndimage.map_coordinates(wg, [(by - dm['y0']) * dm['step'] - .5, (bx - dm['x0']) * dm['step'] - .5], order=1, mode='constant')
# the water as the 2 m survey has it, to its half weight: the renderer's half metre survey reaches as
# far (nearWeight), so the bank it draws is the one snowed on here
land = lake < .5

# the village: each house's roof and how far its walls are, the streets 1 and the paths about .6
house = np.zeros_like(land); out = np.full_like(G, 99.); lane = np.zeros_like(G); Gw = G
bj = os.path.join(a.data, a.name + '-bld.json')
if os.path.exists(bj):
    bm = json.load(open(bj))
    b = np.asarray(Image.open(os.path.join(a.data, a.name + '-bld.png')).convert('RGB')).astype(np.float32)
    at = [(by * m['m'] - bm['z0']) / bm['step'] - .5, (bx * m['m'] - bm['x0']) / bm['step'] - .5]
    out = ndimage.map_coordinates(b[..., 2] / 16. - 4., at, order=1, mode='constant', cval=99.)
    roof = ndimage.map_coordinates((b[..., 0] * 256 + b[..., 1]) / 64. + 1000., at, order=0, mode='constant')
    ln = np.asarray(Image.open(os.path.join(a.data, a.name + '-lane.png')).convert('L')).astype(np.float32) / 255
    lane = ndimage.map_coordinates(ln, at, order=1, mode='constant')
    house = out < 0.
    # the wind meets a house as it would a knoll of its height
    Gw = np.where(house, np.maximum(G, roof), G)
street = np.clip((lane - .3) / .5, 0., 1.)
# the snow lies on open ground, not in the houses, which stand in it
open_ = land & ~house

def smooth(z, s):
    return ndimage.gaussian_filter(z, s / cell, mode='nearest')

Gs = smooth(G, 2.)
Gws = smooth(Gw, 2.)
gy, gx = np.gradient(Gs, cell)
slope = np.degrees(np.arctan(np.hypot(gx, gy)))

# Winstral's Sx: the steepest rise upwind within 60 m. Above zero the ground is in the lee
az = np.radians(a.wind)
ux, uy = np.sin(az), np.cos(az)   # towards the wind's source: east, and south (rows run south)
uy = -uy
sx = np.full_like(G, -np.pi / 2)
for d in np.arange(2., 61., 2.):
    sh = ndimage.shift(Gws, (-uy * d / cell, -ux * d / cell), order=1, mode='nearest')
    sx = np.maximum(sx, np.arctan((sh - Gs) / d))
lee = np.clip(sx / np.radians(20.), -1., 1.)
# and close by, round each boulder and bank: scooped bare to windward, a tail of snow in its lee
sx = np.full_like(G, -np.pi / 2)
for d in np.arange(1., 13., 1.):
    sh = ndimage.shift(Gw, (-uy * d / cell, -ux * d / cell), order=1, mode='nearest')
    sx = np.maximum(sx, np.arctan((sh - G) / d))
lee2 = np.clip(sx / np.radians(25.), -1., 1.)

D = a.depth * np.clip(1. + 1.2 * lee + .8 * lee2, .15, 3.)
D *= 1. - .9 * np.clip((slope - 35.) / 15., 0., 1.)          # it slides off what is steeper
# what the roofs shed lies in a heap under their eaves, a metre or so out from the walls
D += a.depth * 1.3 * np.clip(1. - out / 2.5, 0., 1.) * (out > 0.)
# the streets are cleared to a packed crust, the snow thrown up in a bank along each side; a path is
# trodden, not cleared
side = ndimage.distance_transform_edt(street < .5) * cell
D += a.depth * 1.2 * np.clip(1. - abs(side - 1.2) / 1.2, 0., 1.) * (street < .5) * (side > 0.)
D = D * (1. - street) + .06 * street
D[~open_] = 0.
keep = D * .3                                                  # what even a crest keeps

# lying smooth: the top relaxes as a blanket does, never below the ground with its thin cover; the
# water is no support, so the bank keeps its edge
S = np.where(open_, G + D, G)
lw = open_.astype(np.float32)
for _ in range(5):
    num = ndimage.gaussian_filter(S * lw, 1. / cell); den = ndimage.gaussian_filter(lw, 1. / cell)
    S = np.where(open_, np.maximum(num / np.maximum(den, 1e-3), G + keep), G)
    S = np.minimum(S, G + np.maximum(D * 2.5, keep))         # a hollow fills, a crevasse does not
# by the water the shore's stones stay under a cushion half a metre deep at least, which rounds over
# into the water within its last half metre: with less, the stones came through as a grey smear
dw = ndimage.distance_transform_edt(land) * cell
S = np.maximum(S, np.where(open_ & (dw < 4.), G + .5, -1e9))
# snow drifts against a bank or a step until it lies at its own angle, 35 degrees, up to 2.5 m deep:
# a ramp at the foot of each, where the bank alone was too steep to hold snow and showed its rock
# smeared down it. A real cliff, higher, stays rock above its ramp
rise = np.tan(np.radians(35.)) * cell * 1.2
for _ in range(8):
    S = np.where(open_, np.maximum(S, np.minimum(G + 2.5, ndimage.grey_dilation(S, size=3) - rise)), G)
S = G + (S - G) * np.sqrt(np.clip(dw / .6, 0., 1.))
# a cleared street stays cleared, whatever its banks would spill into it
S = np.where(street > .5, np.minimum(S, G + .08), S)
top = np.where(open_, S, G)

os.makedirs(os.path.join(HERE, 'blender', 'snow'), exist_ok=True)
v = np.clip(np.round((top - G) * 1000.), 0, 65535).astype(np.uint32)
img = np.stack([v >> 8, v & 255, np.clip(np.round(keep * 100.), 0, 255).astype(np.uint32)], -1).astype(np.uint8)
out = os.path.join(HERE, 'blender', 'snow', f'{a.name}-near-{a.tag}.png')
Image.fromarray(img, 'RGB').save(out, optimize=True)
print(out, (w2, h2), f'{cell:.2f} m', f'snow {np.mean((top - G)[open_]):.2f} m on average, {np.percentile((top - G)[open_], 95):.2f} m in the drifts')

if a.shade:
    def hill(z):
        y, x = np.gradient(z, cell); n = np.dstack([-x, -y, np.ones_like(z)]); n /= np.linalg.norm(n, axis=2, keepdims=True)
        return np.clip(n @ np.array([-.5, -.5, .7]) / np.linalg.norm([-.5, -.5, .7]), 0, 1)
    sh = np.hstack([hill(G), hill(top)])
    Image.fromarray((sh * 255).astype(np.uint8)).save(os.path.join(a.data, f'{a.name}-near-{a.tag}-drift.png'))
