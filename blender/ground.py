"""The ground as the renderer has it, for the Blender scene: the place's heights from its three
surveys (the DEM, the 2 m detail and the half metre survey round the camera) and the winter's drifted
snow, each where the renderer takes it. Plain numpy and Pillow: prep.py and sb3.py use it outside
Blender. Metres in the renderer's frame: x east, z south, from the DEM's corner."""
import json, math, os
import numpy as np
from PIL import Image

Image.MAX_IMAGE_PIXELS = None
EARTH = 6371000.

def terrarium(path):
    c = np.asarray(Image.open(path).convert('RGB')).astype(np.float64)
    return (c[..., 0] * 256 + c[..., 1] + c[..., 2] / 256 - 32768).astype(np.float32)

def bilinear(a, u, v):
    """a at fractional texel coordinates u (columns) and v (rows), texel centres at whole numbers"""
    h, w = a.shape
    u = np.clip(u, 0, w - 1.001); v = np.clip(v, 0, h - 1.001)
    i = np.floor(u).astype(np.int64); j = np.floor(v).astype(np.int64); fu = u - i; fv = v - j
    return ((a[j, i] * (1 - fu) + a[j, i + 1] * fu) * (1 - fv) + (a[j + 1, i] * (1 - fu) + a[j + 1, i + 1] * fu) * fv)

def ramp(e0, e1, x):
    t = np.clip((x - e0) / (e1 - e0), 0, 1)
    return t * t * (3 - 2 * t)

class Ground:
    def __init__(self, data, name, near=None, snow_dir=None):
        self.meta = json.load(open(os.path.join(data, name + '.json')))
        self.m = self.meta['m']
        self.dem = terrarium(os.path.join(data, name + '.png'))
        self.det = None
        p = os.path.join(data, name + '-detail.json')
        if os.path.exists(p):
            self.detm = json.load(open(p))
            self.det = terrarium(os.path.join(data, name + '-detail.png'))
            w = np.asarray(Image.open(os.path.join(data, name + '-detail-w.png')).convert('RGB')).astype(np.float32) / 255
            self.detw = w[..., 0]
            # its lakes: how much of a texel is still water, each lake's level (the median of the
            # survey inside it: the survey's water is flat to a few centimetres) and metres to its shore
            self.lakew = w[..., 1]
            from scipy import ndimage
            lab, n = ndimage.label(self.lakew > .5)
            med = ndimage.median(self.det, lab, np.arange(1, n + 1)) if n else []
            self.level = np.concatenate([[np.nan], np.asarray(med, np.float32)])[lab].astype(np.float32)
            self.shore = (ndimage.distance_transform_edt(lab > 0) * self.m / self.detm['step']).astype(np.float32)
        self.near = None
        if near:
            self.nearm = json.load(open(os.path.join(data, f'{name}-near-{near}.json')))
            self.near = terrarium(os.path.join(data, f'{name}-near-{near}.png'))
            self.snow = None
            p = os.path.join(snow_dir or '', f'{name}-near-{near}.png')
            if snow_dir and os.path.exists(p):
                # drift.py: depth over the mean of four survey texels (mm, 16 bits) and a thin cover (cm)
                c = np.asarray(Image.open(p).convert('RGB')).astype(np.float32)
                self.snow = ((c[..., 0] * 256 + c[..., 1]) / 1000, c[..., 2] / 100)

    def merc(self, lat, lon):
        n = 2 ** self.meta['z'] * 256; s = math.sin(math.radians(lat))
        return (((lon + 180) / 360 * n - self.meta['ox']) * self.m,
                ((0.5 - math.log((1 + s) / (1 - s)) / (4 * math.pi)) * n - self.meta['oy']) * self.m)

    def lake(self, x, z):
        """the survey's still water at x, z: how much of it is water, the lake's level (NaN off it) and
        metres in from its shore"""
        if self.det is None: return np.zeros_like(x), np.full_like(x, np.nan), np.zeros_like(x)
        mpp = self.m / self.detm['step']
        u = (x - self.detm['x0'] * self.m) / mpp - .5; v = (z - self.detm['y0'] * self.m) / mpp - .5
        inside = (u >= 0) & (v >= 0) & (u < self.detm['w'] - 1) & (v < self.detm['h'] - 1)
        i = np.clip(np.round(u), 0, self.detm['w'] - 1).astype(np.int64); j = np.clip(np.round(v), 0, self.detm['h'] - 1).astype(np.int64)
        return (np.where(inside, bilinear(self.lakew, u, v), 0.), np.where(inside, self.level[j, i], np.nan),
                np.where(inside, bilinear(self.shore, u, v), 0.))

    def bare(self, x, z):
        """the ground without snow"""
        h = bilinear(self.dem, x / self.m - .5, z / self.m - .5)
        if self.det is not None:
            mpp = self.m / self.detm['step']
            u = (x - self.detm['x0'] * self.m) / mpp; v = (z - self.detm['y0'] * self.m) / mpp
            inside = (u >= 0) & (v >= 0) & (u < self.detm['w']) & (v < self.detm['h'])
            w = np.where(inside, bilinear(self.detw, u - .5, v - .5), 0)
            h = h + (bilinear(self.det, u - .5, v - .5) - h) * w
        if self.near is not None:
            mpp = self.m / self.nearm['step']
            u = (x - self.nearm['x0'] * self.m) / mpp; v = (z - self.nearm['y0'] * self.m) / mpp
            w = ramp(0, .1, np.minimum(np.minimum(u / self.nearm['w'], v / self.nearm['h']),
                                        np.minimum(1 - u / self.nearm['w'], 1 - v / self.nearm['h'])))
            # on a lake it gives way to the 2 m survey, as in the renderer: the half metre survey's water is
            # a mesh of flat triangles that breaks through the surface
            if self.det is not None: w = w * (1 - self.lake(x, z)[0])
            h = h + (bilinear(self.near, u - .5, v - .5) - h) * w
        return h

    def surface(self, x, z):
        """the ground with the drifted snow, where drift.py laid it"""
        h = self.bare(x, z)
        if self.near is not None and self.snow is not None:
            mpp = 2 * self.m / self.nearm['step']
            u = (x - self.nearm['x0'] * self.m) / mpp; v = (z - self.nearm['y0'] * self.m) / mpp
            sw, sh = self.snow[0].shape[1], self.snow[0].shape[0]
            w = ramp(0, .1, np.minimum(np.minimum(u / sw, v / sh), np.minimum(1 - u / sw, 1 - v / sh)))
            d = np.maximum(bilinear(self.snow[0], u - .5, v - .5), bilinear(self.snow[1], u - .5, v - .5))
            # no drift on open water
            if self.det is not None: w = w * (1 - self.lake(x, z)[0])
            h = h + d * w
        return h
