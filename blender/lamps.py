"""The village's street lamps and floodlights from OpenStreetMap, for the Blender scene's evenings and
nights: the warm light on the snow between the houses and up their walls that makes the village glow
in the photographs.
Usage: python3 -I blender/lamps.py DATA NAME NEAR_TAG OSM.json BUILDINGS.npz OUT.npz
OSM.json is Overpass's answer (out geom) for the place's highways, street_lamp nodes and churches.
Few of the lamps are mapped, so the lit streets get one every LAMP_STEP metres, the mapped ones kept
as they are; a street only where it runs among the houses of BUILDINGS.npz (blender/sb3.py), not the
paths up the mountain. Writes OUT.npz: lamps (n, 3) x, y, z in the renderer's metres, at the lamp's
head; church (m, 3) the foot of each church to floodlight, and its height."""
import json, math, os, sys
import numpy as np
from scipy.spatial import cKDTree
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ground import Ground

LIT = {'pedestrian', 'living_street', 'residential', 'unclassified', 'service', 'footway', 'steps', 'tertiary', 'secondary'}
LAMP_STEP = 24.          # metres between lamps along a street
HEAD = 4.5               # the lamp's height over the street
NEAR_HOUSES = 35.        # a street lit only this near a house

def main():
    data, name, tag, osm, bld, outp = sys.argv[1:7]
    g = Ground(data, name, near=tag)
    els = json.load(open(osm))['elements']
    B = np.load(bld); v = B['v'].astype(np.float64)
    houses = cKDTree(v[:, [0, 2]][::7])
    pts = []
    for e in els:
        if e['type'] == 'node' and e.get('tags', {}).get('highway') == 'street_lamp':
            pts.append(g.merc(e['lat'], e['lon']))
    mapped = len(pts)
    for e in els:
        if e['type'] != 'way' or e.get('tags', {}).get('highway') not in LIT: continue
        xy = np.array([g.merc(p['lat'], p['lon']) for p in e['geometry']])
        seg = np.linalg.norm(np.diff(xy, axis=0), axis=1); along = np.concatenate([[0], np.cumsum(seg)])
        if along[-1] < 1: continue
        # each street's first lamp somewhere of its own, so the lamps of crossing streets do not line up
        start = (e['id'] * 7.31) % LAMP_STEP
        for d in np.arange(start, along[-1], LAMP_STEP):
            pts.append((np.interp(d, along, xy[:, 0]), np.interp(d, along, xy[:, 1])))
    p = np.array(pts)
    near, _ = houses.query(p)
    keep = near < NEAR_HOUSES
    keep[:mapped] = True
    p = p[keep]
    # two streets' lamps at a crossing are one
    tree = cKDTree(p); drop = set()
    for i, j in sorted(tree.query_pairs(8.)):
        if i not in drop: drop.add(j)
    p = p[[i for i in range(len(p)) if i not in drop]]
    y = g.bare(p[:, 0], p[:, 1]) + HEAD
    churches = []
    for e in els:
        t = e.get('tags', {})
        if e['type'] == 'way' and (t.get('building') == 'church' or t.get('amenity') == 'place_of_worship'):
            c = np.array([g.merc(q['lat'], q['lon']) for q in e['geometry']]).mean(0)
            hit = (np.abs(v[:, 0] - c[0]) < 12) & (np.abs(v[:, 2] - c[1]) < 12)
            top = v[hit, 1].max() - g.bare(c[:1], c[1:])[0] if hit.any() else 20.
            churches.append((c[0], g.bare(c[:1], c[1:])[0], c[1], top))
    np.savez_compressed(outp, lamps=np.stack([p[:, 0], y, p[:, 1]], 1).astype(np.float32),
                        church=np.array(churches, np.float32).reshape(-1, 4))
    print(len(p), 'lamps,', mapped, 'of them mapped;', len(churches), 'churches')

if __name__ == '__main__':
    main()
