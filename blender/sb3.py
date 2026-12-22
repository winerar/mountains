"""swisstopo's swissBUILDINGS3D 3.0 for the Blender scene: every building's roof and walls as
triangles, in the renderer's frame and set on its ground.
Usage: python3 -I blender/sb3.py DATA NAME NEAR_TAG OUT.npz SHEET.csv [SHEET.csv ...]
Each SHEET.csv is one layer (Roof or Wall, by its name) of one sheet's FileGDB, as GDAL writes it:
  ogr2ogr -f CSV -lco GEOMETRY=AS_WKT 1348-11-Roof.csv swissBUILDINGS3D_3-0_1348-11.gdb -sql "SELECT UUID FROM Roof"
Its TINs and multipatches are plain text there; the Python bindings of GDAL read neither.
Writes OUT.npz: v (n, 3) float32 x, y, z in the renderer's metres (y up), t (m, 3) int32
triangles, roof (m,) bool, bid (m,) int32 the building's number.
Each building is moved up or down as one, so no corner of its walls' level foot floats above the
renderer's bare ground: on a slope the uphill side goes into it, as a basement does. Houses built
against each other move together, by the most any of them needs: moved apart, one's roof went
through the other's. Roofs with no
walls are left out."""
import csv, os, re, sys
import numpy as np
from pyproj import Transformer
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ground import Ground

csv.field_size_limit(1 << 30)
RING = re.compile(r'\(\(([^()]*)\)')

def rings(wkt):
    for r in RING.findall(wkt):
        p = np.array([[float(a) for a in q.split()] for q in r.split(',')])
        if len(p) > 3 and np.allclose(p[0], p[-1]): p = p[:-1]
        if len(p) >= 3: yield p

def triangles(p):
    """a planar ring as triangles: by ear clipping, in its own plane, since walls with doors and
    roofs round dormers are not convex"""
    if len(p) == 3: return [(0, 1, 2)]
    nrm = np.cross(p[1:] - p[0], np.roll(p[1:] - p[0], -1, 0)).sum(0)
    k = np.argmax(np.abs(nrm)); ax = [i for i in range(3) if i != k]
    q = p[:, ax]
    if nrm[k] < 0: q = q[:, ::-1]
    idx = list(range(len(p))); out = []
    def cross(a, b, c): return (q[b, 0] - q[a, 0]) * (q[c, 1] - q[a, 1]) - (q[b, 1] - q[a, 1]) * (q[c, 0] - q[a, 0])
    guard = 0
    while len(idx) > 3 and guard < 10000:
        guard += 1
        for n in range(len(idx)):
            a, b, c = idx[n - 1], idx[n], idx[(n + 1) % len(idx)]
            if cross(a, b, c) <= 0: continue
            if any(cross(a, b, d) > 0 and cross(b, c, d) > 0 and cross(c, a, d) > 0 for d in idx if d not in (a, b, c)): continue
            out.append((a, b, c)); idx.pop(n); break
        else: break
    if len(idx) == 3: out.append(tuple(idx))
    return out

def main():
    data, name, tag, outp = sys.argv[1:5]
    g = Ground(data, name, near=tag)
    to84 = Transformer.from_crs('EPSG:2056', 'EPSG:4326', always_xy=True)
    n = 2 ** g.meta['z'] * 256
    verts, tris, roof, bids, ids = [], [], [], [], {}
    for path in sys.argv[5:]:
        is_roof = 'roof' in os.path.basename(path).lower()
        for row in csv.DictReader(open(path, newline='')):
            b = ids.setdefault(row['UUID'], len(ids))
            for p in rings(row['SHAPE']):
                lon, lat = to84.transform(p[:, 0], p[:, 1])
                s = np.sin(np.radians(lat))
                x = ((lon + 180) / 360 * n - g.meta['ox']) * g.m
                z = ((0.5 - np.log((1 + s) / (1 - s)) / (4 * np.pi)) * n - g.meta['oy']) * g.m
                base = sum(len(v) for v in verts)
                verts.append(np.stack([x, p[:, 2], z], 1))
                for t in triangles(p):
                    tris.append((base + t[0], base + t[1], base + t[2])); roof.append(is_roof); bids.append(b)
    v = np.concatenate(verts); t = np.array(tris, np.int32); roof = np.array(roof); bid = np.array(bids, np.int32)
    vb = np.full(len(v), -1, np.int64)
    vb[t[~roof].ravel()] = np.repeat(bid[~roof], 3)
    lift = np.zeros(len(ids))
    for b in range(len(ids)):
        k = np.where(vb == b)[0]
        if not len(k): k = np.unique(t[bid == b].ravel())
        # the walls' foot is level and the ground slopes under it: sunk until no corner of it floats
        lo = k[v[k, 1] < v[k, 1].min() + .3]
        lift[b] = np.min(g.bare(v[lo, 0], v[lo, 2]) - v[lo, 1])
    # houses wall to wall: their walls' corners in the same place, a few centimetres apart
    parent = np.arange(len(ids))
    def find(a):
        while parent[a] != a: parent[a] = parent[parent[a]]; a = parent[a]
        return a
    w = t[~roof].ravel(); wb = np.repeat(bid[~roof], 3)
    key = np.round(v[w][:, [0, 2]] / .3).astype(np.int64)
    _, cell = np.unique(key, axis=0, return_inverse=True); cell = cell.ravel()
    first = np.full(cell.max() + 1, -1)
    for c, b in zip(cell, wb):
        if first[c] < 0: first[c] = b
        else:
            ra, rb = find(first[c]), find(b)
            if ra != rb: parent[ra] = rb
    root = np.array([find(b) for b in range(len(ids))])
    low = np.full(len(ids), np.inf); np.minimum.at(low, root, lift)
    lift = low[root]
    # a roof with no walls in the survey is a car port's or a slip of the survey's: it hung in the air
    walled = np.zeros(len(ids), bool); walled[bid[~roof]] = True
    keep = walled[bid]; t, roof, bid = t[keep], roof[keep], bid[keep]
    vbid = np.zeros(len(v), np.int64); vbid[t.ravel()] = np.repeat(bid, 3)
    v[:, 1] += lift[vbid]
    np.savez_compressed(outp, v=v.astype(np.float32), t=t, roof=roof, bid=bid)
    print(len(ids), 'buildings,', len(t), 'triangles, lift', np.percentile(lift, [5, 50, 95]).round(2))

if __name__ == '__main__':
    main()
