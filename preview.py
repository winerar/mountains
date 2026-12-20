"""The live wallpaper in a browser: web/parallax.html with the phone's own shader (from Parallax.kt) and
the app's baked frames inside, as one file.

Usage: python3 -I preview.py OUT.html [--plans DIR] [--shots PREFIX [QUERY ...]]
  --plans  the cloud deck's plans from DIR (PLACE-TIME-clouds.png, as lab.py renders them) where there
           is one, instead of the app's
  --shots  also saves the phone's screen for each QUERY, to check a change in the shader without a
           phone: scene (0..9, the order of the scene buttons), stage (0 off, 1 lock, 2 home),
           clouds, fog (0..1), snow, t (seconds on the shader's clock, so frames compare), e.g.
           python3 -I preview.py data/p.html --shots data/clouds "scene=1&stage=2&clouds=0.35&t=100" "scene=2&stage=2&clouds=0.55&t=100"
"""
import base64, io, json, os, subprocess, sys
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
FRAMES = os.path.join(HERE, 'app', 'src', 'main', 'assets', 'frames')
W, H = 640, 1067
# as in Places.kt: how far the camera steps and turns, where the horizon and the eye are, the valley mist,
# where the summit is and how the lock screen sees it
PLACES = {
    'zermatt': dict(peak=10 / 11500, step=15, side=11, horizon=-.089, eye=45, mist=[10 / 1500, .06, .09, .85], peakAt=[-.0009, .2925], lockZoom=1.8, lockY=.12, lockSide=-15, pitch=4.05, deckAbove=5200 - 1650),
    'riffelsee': dict(peak=10 / 7300, step=2, side=2.1, horizon=-.075, eye=1.8, mist=[10 / 3000, -.066, .045, .55], peakAt=[.0008, .1956], lockZoom=1.5, lockY=.14, lockSide=0, pitch=3.18, deckAbove=5200 - 2758),
}
# the mist is thickest at dawn and dusk, as in Parallax.kt; and the scene's own clouds, as Time.clouds
THICK = {'day': .55, 'sunrise': 1, 'evening': 1, 'twilight': .85, 'night': .7}
CLOUDS = {'day': 0, 'sunrise': .35, 'evening': .5, 'twilight': 0, 'night': 0}
NAMES = {'zermatt': 'Церматт', 'riffelsee': 'Рифельзее', 'day': 'день', 'sunrise': 'рассвет', 'evening': 'вечер', 'twilight': 'сумерки', 'night': 'ночь'}

def url(im, fmt, **kw):
    b = io.BytesIO(); im.save(b, fmt, **kw)
    return f'data:image/{fmt.lower()};base64,' + base64.b64encode(b.getvalue()).decode()

def build(out, plans=None):
    kt = open(os.path.join(HERE, 'app', 'src', 'main', 'java', 'io', 'github', 'winerar', 'mountains', 'gl', 'Parallax.kt')).read()
    i = kt.index('const val FRAGMENT = """') + len('const val FRAGMENT = """')
    frag = kt[i:kt.index('"""', i)]
    scenes = []
    for place in ['riffelsee', 'zermatt']:
        depth = url(Image.open(os.path.join(FRAMES, f'{place}-depth.png')).convert('RGB').resize((W, H), Image.NEAREST), 'PNG', optimize=True)
        for t in ['sunrise', 'day', 'evening', 'twilight', 'night']:
            p = dict(PLACES[place]); p['mist'] = p['mist'][:3] + [p['mist'][3] * THICK[t]]; p['clouds'] = CLOUDS[t]
            cf = os.path.join(FRAMES, f'{place}-{t}-clouds.jpg')
            if plans and os.path.exists(os.path.join(plans, f'{place}-{t}-clouds.png')): cf = os.path.join(plans, f'{place}-{t}-clouds.png')
            # the deck's plan as it is: it is numbers, and a clear sky where there is none
            p['plan'] = url(Image.open(cf).convert('RGB') if os.path.exists(cf) else Image.new('RGB', (1, 1)), 'PNG')
            color = Image.open(os.path.join(FRAMES, f'{place}-{t}.jpg')).convert('RGB').resize((W, H), Image.LANCZOS)
            scenes.append(dict(name=f'{NAMES[place]}, {NAMES[t]}', color=url(color, 'JPEG', quality=82), depth=depth, **p))
    src = open(os.path.join(HERE, 'web', 'parallax.html')).read()
    open(out, 'w').write(src.replace('"__FRAG__"', json.dumps(frag)).replace('"__SCENES__"', json.dumps(scenes, ensure_ascii=False)))

SHOTS = r'''
const { chromium } = require('playwright');
const [page, prefix, ...queries] = process.argv.slice(1);
(async () => {
  const b = await chromium.launch({ args: ['--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist'] });
  const p = await b.newPage({ viewport: { width: 1000, height: 900 }, deviceScaleFactor: 3 });
  const errs = []; p.on('pageerror', e => errs.push(e.message));
  for (const [i, q] of queries.entries()) {
    await p.goto('file://' + page + '?' + q); await p.waitForTimeout(3500);
    await p.locator('#cv').screenshot({ path: `${prefix}-${i}.png` });
  }
  if (errs.length) { console.log(errs.join('\n')); process.exit(1); }
  await b.close();
})();
'''

# the scene buttons' order, as build lays them out
SCENES = [(place, t) for place in ['riffelsee', 'zermatt'] for t in ['sunrise', 'day', 'evening', 'twilight', 'night']]

def shots(page, prefix, queries):
    subprocess.run(['node', '-e', SHOTS, os.path.abspath(page), os.path.abspath(prefix), *queries], check=True, cwd=HERE)

if __name__ == '__main__':
    a = sys.argv[1:]
    out = os.path.abspath(a.pop(0))
    plans = None
    if a[:1] == ['--plans']: plans = a[1]; a = a[2:]
    build(out, plans)
    if a[:1] == ['--shots']: shots(out, a[1], a[2:])
