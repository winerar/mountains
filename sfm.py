"""Photogrammetry: a point cloud of the mountain from many photos, set on the earth by where they were
taken, for mvs.py to lay into the height map. Runs COLMAP (its CUDA build: the dense step needs an
NVIDIA card) on the computer with the card.

Usage: py -3.12 -I sfm.py DATA NAME PHOTOS [--colmap PATH] [--refs refs.csv] [--size 2400] [--sparse]
  PHOTOS    a folder of photos, subfolders too (commons.py fills one)
  --colmap  COLMAP's program: COLMAP.bat in the unpacked Windows release, or colmap where it is on PATH
  --refs    where photos were taken, as lines name,lat,lon (name as under PHOTOS, e.g. commons/x.jpg).
            Photos with GPS in their EXIF need none; commons.py writes PHOTOS/refs.csv from the places
            Commons gives; pose.py finds one from a clear skyline. At least three, some hundreds of
            metres apart, must be among the photos COLMAP joins up.
  --size    the longest side photos are matched and measured at: 2400 fits an 8 GB card
  --cpu     features and matching on the processor (slower; the dense step needs the card all the same)
  --sparse  stops after the cameras and the sparse points (DATA/NAME-sparse.ply): a quick look at
            whether the photos join up and where the cameras stand
Writes DATA/NAME-mvs.ply (earth-centred metres) and DATA/sfm/NAME/ (COLMAP's work, safe to delete).

Each camera is set at the ground under its place in the height map plus 1.7 m: phones' GPS heights
are tens of metres out, the map's are not. The steps are COLMAP's own: features, matching every
photo with every other, the cameras and sparse points, the turn onto the earth from the camera
places, then the depth of every pixel and their fusion into one cloud."""
import argparse, csv, json, os, shutil, struct, subprocess, sys
import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)   # -I leaves the script's folder out
from pose import Place

EXT = ('.jpg', '.jpeg', '.png', '.tif', '.tiff')

def exif_place(path):
    """Latitude and longitude from a photo's EXIF GPS, or None."""
    try:
        g = Image.open(path).getexif().get_ifd(0x8825)
        def deg(v, ref): return (float(v[0]) + float(v[1]) / 60 + float(v[2]) / 3600) * (-1 if ref in ('S', 'W') else 1)
        return deg(g[2], g[1]), deg(g[4], g[3])
    except Exception:
        return None

def registered(model):
    """How many photos a COLMAP model holds."""
    with open(os.path.join(model, 'images.bin'), 'rb') as f:
        return struct.unpack('<Q', f.read(8))[0]

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('data'); ap.add_argument('name'); ap.add_argument('photos')
    ap.add_argument('--colmap', default='colmap'); ap.add_argument('--refs')
    ap.add_argument('--size', type=int, default=2400); ap.add_argument('--sparse', action='store_true')
    ap.add_argument('--cpu', action='store_true')
    a = ap.parse_args()
    work = os.path.join(a.data, 'sfm', a.name); os.makedirs(work, exist_ok=True)
    log = open(os.path.join(work, 'log.txt'), 'a')
    def colmap(*args):
        print('colmap', args[0], flush=True)
        r = subprocess.run([a.colmap, *args], stdout=log, stderr=subprocess.STDOUT)
        if r.returncode: sys.exit(f'colmap {args[0]} failed: see {log.name}')

    names = sorted(os.path.relpath(os.path.join(r, f), a.photos).replace(os.sep, '/')
                   for r, _, fs in os.walk(a.photos) for f in fs if f.lower().endswith(EXT))
    if len(names) < 3: sys.exit(f'{a.photos}: fewer than three photos')
    places = {}
    for n in names:
        p = exif_place(os.path.join(a.photos, n))
        if p: places[n] = p
    refs = a.refs or os.path.join(a.photos, 'refs.csv')
    if os.path.exists(refs):
        for row in csv.reader(open(refs, encoding='utf-8')):
            if len(row) >= 3 and row[0] in names:
                try: places[row[0]] = (float(row[1]), float(row[2]))
                except ValueError: pass   # the header
    place = Place(a.data, a.name)
    with open(os.path.join(work, 'refs.txt'), 'w') as f:
        for n, (lat, lon) in places.items():
            g = place.ground(lat, lon)
            if g == g: f.write(f'{n} {lat:.7f} {lon:.7f} {g + 1.7:.1f}\n')
    print(f'{len(names)} photos, {len(places)} with a place', flush=True)

    db, sparse = os.path.join(work, 'db.db'), os.path.join(work, 'sparse')
    if not os.path.exists(db):
        colmap('feature_extractor', '--database_path', db, '--image_path', a.photos,
               '--ImageReader.camera_model', 'SIMPLE_RADIAL', '--SiftExtraction.max_image_size', str(a.size),
               '--SiftExtraction.use_gpu', str(int(not a.cpu)))
        colmap('exhaustive_matcher', '--database_path', db, '--SiftMatching.guided_matching', '1',
               '--SiftMatching.use_gpu', str(int(not a.cpu)))
    if not os.path.isdir(sparse):
        os.makedirs(sparse)
        colmap('mapper', '--database_path', db, '--image_path', a.photos, '--output_path', sparse)
    models = [os.path.join(sparse, m) for m in os.listdir(sparse) if os.path.exists(os.path.join(sparse, m, 'images.bin'))]
    if not models: sys.exit('the photos did not join up: more photos of the same faces from nearer places')
    best = max(models, key=registered)
    print(f'{registered(best)} of {len(names)} photos joined up', flush=True)

    if len(places) < 3: sys.exit('fewer than three photos have a place: add them to refs.csv (pose.py finds one)')
    aligned = os.path.join(work, 'aligned'); shutil.rmtree(aligned, ignore_errors=True); os.makedirs(aligned)
    colmap('model_aligner', '--input_path', best, '--output_path', aligned, '--ref_images_path',
           os.path.join(work, 'refs.txt'), '--ref_is_gps', '1', '--alignment_type', 'ecef',
           '--alignment_max_error', '100')
    if not os.path.exists(os.path.join(aligned, 'images.bin')):
        sys.exit('could not set the cameras on the earth: at least three joined photos need a place')
    if a.sparse:
        out = os.path.join(a.data, a.name + '-sparse.ply')
        colmap('model_converter', '--input_path', aligned, '--output_path', out, '--output_type', 'PLY')
        print('wrote', out); return

    dense = os.path.join(work, 'dense'); shutil.rmtree(dense, ignore_errors=True)
    colmap('image_undistorter', '--image_path', a.photos, '--input_path', aligned, '--output_path', dense,
           '--max_image_size', str(a.size))
    colmap('patch_match_stereo', '--workspace_path', dense, '--PatchMatchStereo.geom_consistency', '1')
    out = os.path.join(a.data, a.name + '-mvs.ply')
    colmap('stereo_fusion', '--workspace_path', dense, '--input_type', 'geometric', '--output_path', out)
    print('wrote', out, '; then: python3 -I mvs.py', a.data, a.name, '--peaks peaks/' + a.name + '.txt')

if __name__ == '__main__':
    main()
