"""The live wallpaper in a browser: web/parallax.html with the phone's own shader (from Parallax.kt) and
the app's baked frames inside, as one file.

Usage: python3 -I preview.py OUT.html [--plans DIR] [--shots PREFIX [QUERY ...]]
  --plans  the cloud deck's plans from DIR (PLACE-TIME-clouds.png) where there
           is one, instead of the app's
  --shots  also saves the phone's screen for each QUERY, to check a change in the shader without a
           phone: scene (0..9, the order of the scene buttons), stage (0 off, 1 lock, 2 home),
           clouds, fog, wind (0..1), snow, tune (brightness,contrast,saturation,warmth, -1..1), t (seconds on the shader's clock, so frames compare; always given), e.g.
           python3 -I preview.py data/p.html --shots data/clouds "scene=1&stage=2&clouds=0.35&t=100" "scene=2&stage=2&clouds=0.55&t=100"
"""
import base64, io, json, os, subprocess, sys
from urllib.parse import parse_qs
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
FRAMES = os.path.join(HERE, 'app', 'src', 'main', 'assets', 'frames')
# as in Places.kt: how far the camera steps and turns, where the horizon and the eye are, the valley mist,
# where the summit is and how the lock screen sees it
PLACES = {
    'zermatt': dict(peak=10 / 11500, step=15, side=15.5, horizon=-.089, eye=45, mist=[10 / 1500, .06, .09, .85], peakAt=[-.0009, .2925], lockZoom=1.8, lockY=.12, lockSide=-15, pitch=4.05, deckAbove=5200 - 1650),
    'riffelsee': dict(peak=10 / 7300, step=1.5, side=1.2, horizon=-.075, eye=1.8, mist=[10 / 3000, -.066, .045, .55], peakAt=[.0008, .1956], lockZoom=1.5, lockY=.14, lockSide=0, pitch=3.18, deckAbove=5200 - 2758),
    'ararat': dict(peak=10 / 42900, step=.5, side=.4, horizon=-0.0175, eye=1.8, mist=[10 / 25000, -0.0179, 0.0268, .4], peakAt=[0.136, 0.1387], lockX=.05, lockZoom=1.56, lockY=.12, lockSide=0, pitch=.69, deckAbove=2500 - 800, deckRows=[.03, .39], behindDeck=25000, vfov=38.08, murk=.2, summer=True, reeds=[.294, .36], pages=[.25, -.2]),
    'fitzroy': dict(peak=10 / 4260, step=.5, side=.4, horizon=-.1903, eye=2.4, mist=[10 / 2200, .05, .05, .45], peakAt=[.0854, .2154], lockX=.03, lockZoom=1.5, lockY=.14, lockSide=0, pitch=13, deckAbove=4600 - 1163, deckRows=[.2, 1.1], vfov=62.48, skyAt=.24, murk=.3, smeared=True, summer=True),
}
# what Place has by default
for p in PLACES.values(): p.update({k: p.get(k, v) for k, v in dict(deckRows=[.015, .5], behindDeck=0, vfov=43.3, summer=False, reeds=[0, 0], pages=[-1, 1], skyAt=.35, murk=0, smeared=False).items()})
# the mist is thickest at dawn and dusk, as in Parallax.kt; and the scene's own clouds, as Time.clouds
THICK = {'day': .55, 'sunrise': 1, 'evening': 1, 'twilight': .85, 'night': .7, 'overcast': .55, 'overcastsunrise': 1, 'overcastevening': 1, 'storm': .55}
CLOUDS = {'day': 0, 'sunrise': .35, 'evening': .5, 'twilight': 0, 'night': 0, 'overcast': 0, 'overcastsunrise': .35, 'overcastevening': .5, 'storm': 0}
# an overcast's light by the hour, as Time.gloom: the low sun's colour and strength, and the tint
GLOOM = {'sunrise': ([1, .74, .66, .7], [1, 1.03, 1.1]), 'evening': ([.95, .5, .28, .85], [.7, .67, .74]), 'day': ([1, 1, 1, 0], [1.06] * 3)}
# the frames with no sun on the land, and the clear ones whose deck they have
CLEAR = {'overcast': 'day', 'overcastsunrise': 'sunrise', 'overcastevening': 'evening', 'storm': 'day'}
NAMES = {'zermatt': 'Церматт', 'riffelsee': 'Рифельзее', 'ararat': 'Арарат', 'fitzroy': 'Фицрой', 'day': 'день', 'overcast': 'пасмурный день', 'overcastsunrise': 'пасмурный рассвет', 'overcastevening': 'пасмурный вечер', 'storm': 'метель', 'sunrise': 'рассвет', 'evening': 'вечер', 'twilight': 'сумерки', 'night': 'ночь'}

# the scene buttons' order
SCENES = [(place, t) for place in ['riffelsee', 'zermatt', 'ararat', 'fitzroy'] for t in ['sunrise', 'day', 'evening', 'twilight', 'night']] + [(place, t) for t in CLEAR for place in ['riffelsee', 'zermatt', 'ararat', 'fitzroy']]
SCENES = [(p, t) for p, t in SCENES if os.path.exists(os.path.join(FRAMES, f'{p}-{t}.jpg'))]

def url(im, fmt, **kw):
    b = io.BytesIO(); im.save(b, fmt, **kw)
    return f'data:image/{fmt.lower()};base64,' + base64.b64encode(b.getvalue()).decode()

def build(out, plans=None, full=()):
    # a check sees what the phone does: at the page's small size an edge's few pixels were lost, and a
    # halo with them. The page itself stays light
    def size(i): return (1440, 2400) if i in full else (640, 1067)
    kt = open(os.path.join(HERE, 'app', 'src', 'main', 'java', 'io', 'github', 'winerar', 'mountains', 'gl', 'Parallax.kt')).read()
    i = kt.index('const val FRAGMENT = """') + len('const val FRAGMENT = """')
    frag = kt[i:kt.index('"""', i)]
    i = kt.index('const val GLOW = """') + len('const val GLOW = """')
    glow = kt[i:kt.index('"""', i)]
    i = kt.index('const val HOOD = """') + len('const val HOOD = """')
    hood = kt[i:kt.index('"""', i)]
    scenes, depths = [], {}
    for place, t in SCENES:
        dim = Image.open(os.path.join(FRAMES, f'{place}-depth.png')).convert('RGB')
        p = dict(PLACES[place]); p['mist'] = p['mist'][:3] + [p['mist'][3] * THICK[t]]; p['clouds'] = CLOUDS[t]; p['low'], p['tint'] = GLOOM.get(CLEAR.get(t, t), ([1, 1, 1, 0], [1, 1, 1])); p['sunny'] = 0 if t in CLEAR else 1
        deck = CLEAR.get(t, t)
        cf = os.path.join(FRAMES, f'{place}-{deck}-clouds.jpg')
        if plans and os.path.exists(os.path.join(plans, f'{place}-{deck}-clouds.png')): cf = os.path.join(plans, f'{place}-{deck}-clouds.png')
        # the deck's plan as it is: it is numbers, and a clear sky where there is none
        p['plan'] = url(Image.open(cf).convert('RGB') if os.path.exists(cf) else Image.new('RGB', (1, 1)), 'PNG')
        dims = size(len(scenes))
        if (place, dims) not in depths: depths[place, dims] = url(dim.resize(dims, Image.NEAREST), 'PNG', optimize=True)
        color = Image.open(os.path.join(FRAMES, f'{place}-{t}.jpg')).convert('RGB').resize(dims, Image.LANCZOS)
        # the near reeds' strands, with their alpha
        rf = os.path.join(FRAMES, f'{place}-{t}-reeds.webp')
        if os.path.exists(rf): r = Image.open(rf); p['stand'] = url(r.resize((r.width * dims[0] // 1440, r.height * dims[0] // 1440)), 'WEBP', quality=90, exact=True)
        scenes.append(dict(name=f'{NAMES[place]}, {NAMES[t]}', color=url(color, 'JPEG', quality=95 if dims[0] == 1440 else 82), depth=depths[place, dims], **p))
    src = open(os.path.join(HERE, 'web', 'parallax.html')).read()
    open(out, 'w').write(src.replace('"__FRAG__"', json.dumps(frag)).replace('"__GLOW__"', json.dumps(glow)).replace('"__HOOD__"', json.dumps(hood)).replace('__FLAKES__', url(Image.open(os.path.join(HERE, 'app', 'src', 'main', 'assets', 'flakes.png')).convert('RGB'), 'PNG')).replace('__BANKS__', url(Image.open(os.path.join(HERE, 'app', 'src', 'main', 'assets', 'fog.png')).convert('RGB'), 'PNG')).replace('"__SCENES__"', json.dumps(scenes, ensure_ascii=False)))

SHOTS = r'''
const { chromium } = require('playwright');
const [page, prefix, ...queries] = process.argv.slice(1);
(async () => {
  const b = await chromium.launch({ args: ['--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist'] });
  const p = await b.newPage({ viewport: { width: 1000, height: 900 }, deviceScaleFactor: 3.75 });
  const errs = []; p.on('pageerror', e => errs.push(e.message));
  for (const [i, q] of queries.entries()) {
    await p.goto('file://' + page + '?' + q); await p.waitForFunction('window.shot', null, { timeout: 120000 });
    const url = await p.evaluate(() => document.getElementById('cv').toDataURL('image/png'));
    require('fs').writeFileSync(`${prefix}-${i}.png`, Buffer.from(url.split(',')[1], 'base64'));
  }
  if (errs.length) { console.log(errs.join('\n')); process.exit(1); }
  await b.close();
})();
'''

def shots(page, prefix, queries):
    subprocess.run(['node', '-e', SHOTS, os.path.abspath(page), os.path.abspath(prefix), *queries], check=True, cwd=HERE)

if __name__ == '__main__':
    a = sys.argv[1:]
    out = os.path.abspath(a.pop(0))
    plans = None
    if a[:1] == ['--plans']: plans = a[1]; a = a[2:]
    asked = a[2:] if a[:1] == ['--shots'] else []
    build(out, plans, {int(parse_qs(q).get('scene', ['0'])[0]) for q in asked})
    if a[:1] == ['--shots']: shots(out, a[1], a[2:])
