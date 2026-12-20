"""A quick look at the cloud deck on the phone, without a bake: renders the deck's plans small and deck
only (cloudtex compiles just the sky and the clouds: seconds on SwiftShader, not the hour a frame takes),
lays them over the app's clear frames in the phone's own shader, and puts the screens side by side.

Usage: python3 -I lab.py PLACE:TIME [PLACE:TIME ...] [--size 1024x512] [--clouds 0.6] [--out data/lab]
  --clouds  how cloudy the phone's scene is (0..1); the deck's own coverage is bake.json's
Writes OUT/PLACE-TIME-clouds.png, the screens OUT/shot-N.png and the sheet OUT/lab.jpg (their upper
halves, where the sky is). The app's assets are left alone: bake.py puts the full plans there."""
import argparse, json, os, sys
from concurrent.futures import ThreadPoolExecutor
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)   # -I leaves the script's folder out
import bake, preview

ap = argparse.ArgumentParser()
ap.add_argument('items', nargs='+')
ap.add_argument('--size', default='1024x512')
ap.add_argument('--clouds', default='0.6')
ap.add_argument('--out', default=os.path.join(HERE, 'data', 'lab'))
args = ap.parse_args()
W, H = map(int, args.size.split('x'))
items = [tuple(i.split(':')) for i in args.items]
cfg = json.load(open(os.path.join(HERE, 'bake.json')))
os.makedirs(args.out, exist_ok=True)
PORTS = [8790 + k for k in range(min(4, len(items)))]

def one(k):
    place, t = items[k]
    c = cfg[place]
    out = os.path.join(args.out, f'{place}-{t}-clouds.png')
    code, text = bake.shoot(PORTS[k % len(PORTS)], out, f"{c['view']}&w={W}&h={H}&aa=0&{c['times'][t]}&{c['deck']}&cloudtex=1&ss=1")
    if code: sys.exit(f'{place} {t}: {text[-400:]}')

servers = bake.serve(PORTS)
try:
    with ThreadPoolExecutor(len(PORTS)) as ex: list(ex.map(one, range(len(items))))
finally:
    for s in servers: s.terminate()
page = os.path.join(args.out, 'preview.html')
preview.build(page, args.out)
preview.shots(page, os.path.join(args.out, 'shot'), [f'scene={preview.SCENES.index(i)}&stage=2&t=100&clouds={args.clouds}' for i in items])
ims = [Image.open(os.path.join(args.out, f'shot-{k}.png')).convert('RGB') for k in range(len(items))]
ims = [im.crop((0, 0, im.width, im.height // 2)) for im in ims]
sheet = Image.new('RGB', (sum(im.width for im in ims), ims[0].height))
x = 0
for im in ims: sheet.paste(im, (x, 0)); x += im.width
sheet.save(os.path.join(args.out, 'lab.jpg'), quality=90)
print(os.path.join(args.out, 'lab.jpg'))
