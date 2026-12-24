"""Noise for the clouds (clouds.py, plan.py) that repeats across, as the deck does."""
import numpy as np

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
