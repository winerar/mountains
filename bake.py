"""Bakes a place's frames for the app, as bake.json describes them, in Blender's path tracer: the depth
map, each time of day (and with fresh snow on the trees, where the place has trees), and for each time
the plan of the cloud deck the phone lays over the clear frame; then the realistic look, and the copy
into the app's assets.

Usage: python3 -I bake.py PLACE [--draft] [--only day,night]
  --draft    half size, into data/bake/PLACE-draft and not into the app: a look first
  --only     just these frames (day, day-snowy, depth, day-clouds, ...)
  --progress FILE  how far it is, as JSON, instead of the bar in the terminal
  --config, --out  another bake.json and frames folder
  --blender-exe  Blender (default: the newest under Program Files, or BLENDER, or blender on the path)

blender/prep.py makes the scene of the place's data, blender/scene.py draws it, blender/clouds.py the
deck, which blender/plan.py makes a plan of. A place's keys in bake.json's "blender": "samples"; "key" by
time of day, the frame's mean brightness; "clouds" by time of day, how bright they are against the frame;
"deck", where its clouds are if not as over the Alps: the base over the sea and the plan's rows; "band",
the metres ahead between which they keep to a belt before the mountain; "polariser", how much of look.py's
(default 1). The reeds within 60 m, if any, come as a layer of their own (reeds).

Renders go to data/bake/PLACE/. A frame whose options, scripts and data are the same as when it was
rendered is kept, so a stopped bake picks up where it was."""
import argparse, ast, glob, hashlib, json, os, re, shutil, subprocess, sys, threading, time
import numpy as np
from PIL import Image
from scipy import ndimage

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)   # -I leaves the script's folder out
import look, matte
TIMES = ['day', 'overcast', 'storm', 'sunrise', 'overcastsunrise', 'evening', 'overcastevening', 'twilight', 'night']
# the frames with no sun on the land, and the clear ones whose sky and deck of clouds they have
CLEAR = {'overcast': 'day', 'storm': 'day', 'overcastsunrise': 'sunrise', 'overcastevening': 'evening'}
LUM = np.array([.2126, .7152, .0722], np.float32)

def log(*a):
    if sys.stdout.isatty(): print('\r' + ' ' * 100, end='\r')   # over the bar
    print(time.strftime('%H:%M:%S'), *a, flush=True)

PROGRESS = ''   # a file with how far the bake is, for watch.py to read
STATE = {}
CHILD = None    # the Blender at work, for whoever has to stop it
TALK = threading.Lock()

def tell(**now):
    """how far the bake is: to the file, if someone asked for one, else as a bar in the terminal"""
    with TALK:
        STATE.update(now)
        if PROGRESS:
            try:
                with open(PROGRESS + '.part', 'w') as f: json.dump(STATE, f)
                os.replace(PROGRESS + '.part', PROGRESS)
            except OSError: pass   # being read just now, on Windows: the next one will do
        elif sys.stdout.isatty(): print('\r' + bar(STATE), end='', flush=True)

def bar(s):
    done = min(1., (s.get('i', 0) + s.get('part', 0.)) / max(s.get('of', 1), 1)); n = int(done * 24)
    text = f"[{'#' * n}{'.' * (24 - n)}] {done * 100:3.0f}%  {s.get('frame', '')} {min(s.get('i', 0) + 1, s.get('of', 1))}/{s.get('of', 1)}"
    if s.get('what'): text += '  ' + s['what']
    if s.get('since'): text += f"  {(time.time() - s['since']) / 60:.0f} min"
    return text[:100].ljust(100)

# Blender run in the background says nothing until a render is saved: its own status line, printed
SAY = "import bpy; bpy.app.handlers.render_stats.append(bpy.app.handlers.persistent(lambda *a: print('@', a[0], flush=True)))"

def run_blender(exe, args, name, i, of, renders):
    """Blender with its progress told as it goes: (its exit code, what it printed). RENDERS: how much of
    the frame's time is behind once each of its renders is saved"""
    p = subprocess.Popen([exe, '-b', '--factory-startup', '--python-exit-code', '1', '--python-expr', SAY, *args], stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT, text=True, errors='replace', env=dict(os.environ, PYTHONUNBUFFERED='1'))
    global CHILD
    CHILD = p; late = threading.Timer(3 * 3600, p.kill); late.start()
    ends, saved, lines = [0., *renders], 0, []
    tell(frame=name, i=i, of=of, part=0., what='preparing', since=time.time(), device=STATE.get('device', ''))
    try:
        for l in p.stdout:
            l = l.rstrip()
            m = re.match(r'@ .*Sample (\d+)/(\d+)', l)
            if m:
                a, b = ends[min(saved, len(ends) - 1)], ends[min(saved + 1, len(ends) - 1)]
                tell(part=a + (b - a) * int(m[1]) / max(int(m[2]), 1), what=f'sample {m[1]}/{m[2]}')
            elif l.startswith('@'):
                what = l[1:].split('|')[-1].strip()
                if what and what[:4] not in ('Mem:', 'Time'): tell(what=what[:40])
            else:
                if 'Saved:' in l: saved += 1; tell(part=ends[min(saved, len(ends) - 1)])
                if l.startswith('device '): tell(device=l[7:60])
                if not l.startswith('Fra:'): lines.append(l)
        code = p.wait()
    finally:
        late.cancel()
        if p.poll() is None: p.kill()
    return code, '\n'.join(lines)

def jobs(cfg):
    """the names of a place's frames"""
    out = ['depth']
    for t in TIMES:
        # a light it has no frame for is left out
        if t not in cfg['times']: continue
        out.append(t)
        if cfg.get('snowyTrees'): out.append(t + '-snowy')
        if t not in CLEAR: out.append(t + '-clouds')
    return out

def plan(n):
    return n.endswith('-clouds')

def data_key(dem):
    # a frame drawn over other data is stale: the buildings' files changed under a cached one, and the
    # bake shipped frames with the old roofs
    d = os.path.join(HERE, 'data')
    if not os.path.isdir(d): return ''
    h = hashlib.sha256()
    for f in sorted(f for f in os.listdir(d) if f.startswith(dem + '-') or f.startswith(dem + '.')):
        st = os.stat(os.path.join(d, f)); h.update(f'{f} {st.st_size} {st.st_mtime_ns}\n'.encode())
    return '\n' + h.hexdigest()[:16]

BLENDER_SRC = os.path.join(HERE, 'blender')

def blender_exe():
    if os.environ.get('BLENDER'): return os.environ['BLENDER']
    found = sorted(glob.glob(r'C:\Program Files\Blender Foundation\Blender *\blender.exe'),
                   key=lambda p: [int(n) for n in re.findall(r'\d+', os.path.basename(os.path.dirname(p)))])
    return found[-1] if found else shutil.which('blender')

# what of the scripts a render runs: its own files' names to begin from, the rest is what those come to (reached).
# By all the scripts at once, a word changed in one had every frame of every place drawn again
SCENE = ['args', 'ground', 'buildings', 'trees', 'reeds', 'sky', 'far_ridge', 'lamps', 'camera', 'clear', 'local']
DECK = ['args', 'clear', 'sky', 'device', 'local']
WHOLE = ['prep.py', 'ground.py', 'pond.py', 'tarn.py', 'lattice.py', 'lamps.py']   # they make what the scene is built from

def reached(path, names):
    """the source of what NAMES of a script come to: its functions and values, those they use, and so on; and
    the lines it runs as it starts"""
    with open(path, encoding='utf-8') as f: text = f.read()
    has, always = {}, []
    for n in ast.parse(text).body:
        own = [n.name] if isinstance(n, (ast.FunctionDef, ast.ClassDef)) else [t.id for a in getattr(n, 'targets', []) for t in ast.walk(a) if isinstance(t, ast.Name)]
        for k in own: has.setdefault(k, []).append(n)
        if not own and not (isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant)): always.append(n)
    left, seen = list(names), set()
    while left:
        k = left.pop()
        if k in seen or k not in has: continue
        seen.add(k); left += [m.id for n in has[k] for m in ast.walk(n) if isinstance(m, ast.Name)]
    missing = [k for k in names if k not in has]
    if missing: raise KeyError(f'{os.path.basename(path)} has no {missing}: bake.py names what each render begins from')
    # as a tree: comments and line breaks change no picture
    return ''.join(ast.dump(n) for n in always + [n for k in sorted(seen) for n in has[k]])

def scripts_key(n):
    """what frame N's render runs, in short"""
    src = lambda f: os.path.join(BLENDER_SRC, f); deck = plan(n) or n == 'sheet'; h = hashlib.sha256()
    h.update(reached(src('scene.py'), DECK if deck else SCENE + ['depth' if n == 'depth' else 'render']).encode())
    if deck: h.update(reached(src('clouds.py'), ['overcast' if n == 'sheet' else 'deck']).encode())
    files = [src('lattice.py')] if deck else [src(f) for f in WHOLE] + sorted(glob.glob(src(os.path.join('snow', '*.png'))))
    for f in files + sorted(glob.glob(src(os.path.join('stars', '*.npz')))):
        with open(f, 'rb') as fh: h.update(fh.read())
    return h.hexdigest()[:16]

def view_key(prep):
    """where the camera stands and looks: all that a deck of clouds takes from the ground"""
    with np.load(prep) as p: return ' '.join(p[k].tobytes().hex() for k in ('eye', 'target', 'fov'))

def blender_args(cfg, n):
    """scene.py's options for frame n (depth, day, day-snowy, ...), from the place's times"""
    t = n.split('-')[0]
    q = dict(kv.split('=', 1) for kv in cfg['times']['day' if n in ('depth', 'sheet') else t].split('&') if '=' in kv)
    b = cfg['blender']
    a = ['--sunaz', q.get('sunaz', '165'), '--sunel', q.get('sunel', '20'), '--haze', q.get('haze', '0.6'),
         '--samples', str(b.get('deckSamples', b.get('samples', 256)) if plan(n) else b.get('samples', 256)), '--lights', q.get('lights', '0'), '--moon', q.get('moon', '0.0025'),
         '--ridge', q.get('ridge', '0,0'), '--overcast', q.get('overcast', '0'), '--dim', q.get('dim', '1')]
    for k in ('snowline', 'hazetop', 'ice', 'dusted', 'dice') + (('deck', 'band') if plan(n) else ('deck',) if n == 'sheet' else ()):
        if k in b: a += ['--' + k, str(b[k])]
    if 'stars' in b: a += ['--stars=' + ','.join(map(str, b['stars']))]   # in one word: a southern latitude looks like an option
    if 'water' in b: a += ['--water', ','.join(map(str, b['water']))]
    if 'flour' in b: a += ['--flour', ','.join(map(str, b['flour']))]
    if n != 'depth': a += ['--key', str(b.get('key', {}).get(t, .18))]
    if n.endswith('-snowy'): a += ['--tsnow', '1']
    return a

def render_blender(exe, prep, cfg, out, n, draft, i=0, of=1):
    """one frame, the depth map (depth) or a deck of clouds' light (OUT an .npz) by Blender, unless the
    same one is already there"""
    dem = dict(kv.split('=', 1) for kv in cfg['view'].split('&'))['dem']
    data = os.path.join(HERE, 'data')
    a = blender_args(cfg, n) + ['--data', data, '--tex', os.path.join(BLENDER_SRC, 'tex'), '--dem', dem]
    if draft: a += ['--scale', '50']
    sb3 = os.path.join(data, dem + '-sb3.npz')
    if os.path.exists(sb3): a += ['--buildings', sb3]
    if n == 'depth': a += ['--depth', out]
    deck = plan(n) or n == 'sheet'; ground = view_key(prep) if deck else data_key(dem)
    if plan(n):
        a += ['--clouds', out, '--plan', '2048x512' if draft else '4096x1024']
        # the clouds are the same at every hour, only their light is not: which hides how much is drawn once
        b = cfg['blender']; same = hashlib.sha256('\n'.join([scripts_key(n), ground, a[-1], str(b.get('deck')), str(b.get('band'))]).encode()).hexdigest()[:16]
        a += ['--mask', os.path.join(os.path.dirname(out), f'mask-{same}.npz')]
    # soft all over: a third as fine is enough
    if n == 'sheet': a += ['--clouds', out, '--sheet', '1', '--plan', '768x384' if draft else '1536x768']
    qf = out + '.query'
    key = ' '.join(a) + '\n' + scripts_key(n) + '\n' + ground + '\n' + cfg['view']
    if os.path.exists(out) and os.path.exists(qf) and open(qf).read() == key: return True
    t = time.time()
    # a script that fails must not pass off the last bake's frame as its own
    for f in (out, qf):
        if os.path.exists(f): os.remove(f)
    # a deck's own light, then how deep the clouds are, the ice's light and the clear sky; a frame, then its sky
    code, text = run_blender(exe, ['-P', os.path.join(BLENDER_SRC, 'scene.py'), '--', prep, out, *a], n, i, of, (.88, .97, .99, 1.) if plan(n) else (1.,) if n == 'sheet' else (.95, 1.))
    open(out + '.log', 'w').write(text)
    if code or not os.path.exists(out):
        log('blender failed', n, text[-1500:]); return False
    open(qf, 'w').write(key)
    log(f'blender {n} in {time.time() - t:.0f} s')
    return True

def compose(cfg, out, n, frame, depth, npz, sheet):
    """the plan the phone reads, from the deck's light and the frame it goes over (blender/plan.py)"""
    t = n.split('-')[0]; q = dict(kv.split('=', 1) for kv in cfg['times'][t].split('&'))
    r = subprocess.run([sys.executable, '-I', os.path.join(BLENDER_SRC, 'plan.py'), npz, sheet, frame, depth, out, '--haze', q.get('haze', '0.6'),
                        '--gain', str(cfg['blender'].get('clouds', {}).get(t, 1.25))], capture_output=True, text=True, timeout=1800)
    log(n, (r.stdout + r.stderr).strip()[-1500:])
    if r.returncode: sys.exit('plan failed: ' + n)

def lift(im):
    # sunlit snow is near white, as in a photo: lift the highlights only, the shadows and the sky stay
    a = np.asarray(im, dtype=np.float32) / 255.
    t = np.clip((a @ LUM - .55) / .3, 0, 1)
    k = 1 + .1 * t * t * (3 - 2 * t)
    return Image.fromarray((np.clip(a * k[..., None], 0, .985) * 255 + .5).astype(np.uint8))

# the near reeds' picture: six strands of them, two by two, each the frame's left and right ends side by side, so wide,
# between these rows, all as shares of the frame: Parallax.kt has the same (reedAt)
SIDE, ROWS = .26, (.53, .84)

LOOSE = 400   # pixels: a bit of a leaf, never a stem with its leaves

def held(a):
    """a strand's coverage without what hangs in the air: a flat leaf turned edge on is thinner than a pixel at
    its foot, and its tip was left alone. What the picture's side cuts off is held beyond it"""
    l, _ = ndimage.label(a > 12, np.ones((3, 3))); size = np.bincount(l.ravel()); loose = size < LOOSE; loose[0] = False
    loose[np.unique(l[:, [0, -1]])] = False
    return np.where(loose[l], np.uint8(0), a)

def reeds(out, frames, place, n):
    """the near reeds' strands (scene.py, stand) as the phone reads them: the frame's look on their own
    colours, spread out past their edges so no other colour runs in between the pixels, and their
    coverage as the picture's alpha"""
    f = os.path.join(out, n + '.stand%d'); cells = []
    if not os.path.exists(f % 0 + '.png'): return
    for k in range(6):
        c = np.asarray(Image.open(f % k + '.png').convert('RGB'), np.float32) / 255; a = np.asarray(Image.open(f % k + '.cover.png').convert('L'))
        H, W = a.shape; y0, y1 = (round(H * s) for s in ROWS); w = round(W * SIDE)
        if a[:y0].any() or a[y1:].any() or a[:, w:W - w].any(): sys.exit(f'{n}: the reeds reach out of their room: rows {np.nonzero(a.any(1))[0][[0, -1]]} of {H}, columns {np.nonzero(a[:, :W // 2].any(0))[0].max()}, {W // 2 + np.nonzero(a[:, W // 2:].any(0))[0].min()} of {W}')
        a = held(a)
        away, (y, x) = ndimage.distance_transform_edt(a < 100, return_indices=True)
        im = Image.fromarray((look.realistic(c[y, x], np.full(c.shape, 255, np.uint8)) * 255 + .5).astype(np.uint8))
        im = np.dstack([np.where((away > 6)[..., None], np.uint8(60), lift(im) if n.startswith('day') else im), a])[y0:y1]; cells.append(np.hstack([im[:, :w], im[:, W - w:]]))
    sheet = np.vstack([np.hstack(cells[k:k + 2]) for k in (0, 2, 4)])
    Image.fromarray(sheet, 'RGBA').save(os.path.join(frames, f'{place}-{n}-reeds.webp'), quality=75, alpha_quality=80, method=6, exact=True)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('place'); ap.add_argument('--draft', action='store_true')
    ap.add_argument('--only', default='')
    ap.add_argument('--config', default=os.path.join(HERE, 'bake.json'))
    ap.add_argument('--out', default=os.path.join(HERE, 'app', 'src', 'main', 'assets', 'frames'))
    ap.add_argument('--blender-exe', default=''); ap.add_argument('--blender-src', default='')
    ap.add_argument('--progress', default='')
    a = ap.parse_args()
    global BLENDER_SRC, PROGRESS
    PROGRESS = a.progress
    if a.blender_src: BLENDER_SRC = a.blender_src
    cfg = json.load(open(a.config))[a.place]
    name = a.place + ('-draft' if a.draft else '')
    out = os.path.join(HERE, 'data', 'bake', name); os.makedirs(os.path.join(out, 'real'), exist_ok=True)
    todo = [n for n in jobs(cfg) if not a.only or n in a.only.split(',')]
    exe = a.blender_exe or blender_exe()
    if not exe: sys.exit('no Blender: install it, or set BLENDER')
    prep = os.path.join(out, 'scene.npz')
    t = time.time(); tell(frame='the ground', i=0, of=len(todo), part=0., what='', since=t)
    r = subprocess.run([sys.executable, '-I', os.path.join(BLENDER_SRC, 'prep.py'), os.path.join(HERE, 'data'), a.place, a.config, prep],
                       capture_output=True, text=True, timeout=3600)
    if r.returncode: sys.exit('prep: ' + r.stdout[-2000:] + r.stderr[-3000:])
    log(f'prep in {time.time() - t:.0f} s')
    # the closed overcast, one for all the times
    sheet = os.path.join(out, 'sheet.npz')
    if any(plan(n) for n in todo) and not render_blender(exe, prep, cfg, sheet, 'sheet', a.draft, 0, len(todo)): sys.exit('blender failed: the overcast')
    for i, n in enumerate(todo):
        if not render_blender(exe, prep, cfg, os.path.join(out, n + ('.npz' if plan(n) else '.png')), n, a.draft, i, len(todo)): sys.exit('blender failed: ' + n)
    # the look, frame by frame
    for n in todo:
        if n == 'depth' or plan(n): continue
        look.apply(os.path.join(out, n + '.png'), os.path.join(out, 'depth.png'), os.path.join(out, 'real', n + '.png'), cfg['blender'].get('polariser', 1.))
        log('graded', n)
    for n in todo:
        if not plan(n): continue
        # over the frame as the app shows it: this bake's, or the one it ships
        tell(frame=n, i=len(todo), what='the plan', part=0.)
        t = n[:-len('-clouds')]; there = os.path.join(HERE, 'app', 'src', 'main', 'assets', 'frames', a.place + '-')
        compose(cfg, os.path.join(out, n + '.png'), n, os.path.join(out, 'real', t + '.png') if t in todo else there + t + '.jpg',
                os.path.join(out, 'depth.png') if 'depth' in todo else there + 'depth.png', os.path.join(out, n + '.npz'), sheet)

    if a.draft: return
    frames = a.out; os.makedirs(frames, exist_ok=True)
    for n in todo:
        if plan(n):
            # numbers, not a picture: no grading, and every channel at full resolution
            Image.open(os.path.join(out, n + '.png')).convert('RGB').save(os.path.join(frames, f'{a.place}-{n}.jpg'), quality=95, subsampling=0, optimize=True)
    if all(plan(n) for n in todo): log('into', frames + ':', ', '.join(n for n in todo)); return
    # the colour frames and the depth go together, all of them, whatever was baked now: the skyline's
    # edge pixels are taken apart from all the frames at once (matte.py)
    looks = {}
    for n in jobs(cfg):
        f = os.path.join(out, 'real', n + '.png')
        if n == 'depth' or plan(n) or not os.path.exists(f): continue
        im = Image.open(f).convert('RGB')
        if n.startswith('day'): im = lift(im)
        looks[n] = np.asarray(im, dtype=np.float32) / 255.
    # how much of each pixel the land covers Blender says itself, the same at every time (the day's)
    cover = None
    if os.path.exists(os.path.join(out, 'day.cover.png')):
        cover = np.asarray(Image.open(os.path.join(out, 'day.cover.png')).convert('L'), np.float32) / 255.
        # in a lake it is the lake that covers; how much land the lake mirrors is the depth map's to say
        d = np.asarray(Image.open(os.path.join(out, 'depth.png')).convert('RGB')).astype(int)
        cover = np.where(d[..., 2] > 127, (d[..., 2] - 128) / 127., cover)
    depth, looks = matte.take_apart(np.asarray(Image.open(os.path.join(out, 'depth.png')).convert('RGB')), looks, cover)
    # the sky over an overcast land is its clear twin's own, in the lake too: the phone lays the same deck over
    # both, and as the one fades to the other only the light on the land may change
    open_sky = (depth[..., 0].astype(int) + depth[..., 1]) == 0
    for n in looks:
        clear = CLEAR.get(n.split('-')[0])
        if clear in looks: looks[n] = np.where(open_sky[..., None], looks[clear], looks[n])
    Image.fromarray(depth).save(os.path.join(frames, f'{a.place}-depth.png'), optimize=True)
    for n, c in looks.items():
        reeds(out, frames, a.place, n)
        # not progressive: a phone takes three times as long to unpack one, and the wallpaper waits for it
        # full colour: at half of it the sky's blue ran into the reeds and the thin branches beside it
        Image.fromarray((c * 255 + .5).astype(np.uint8)).save(os.path.join(frames, f'{a.place}-{n}.jpg'), quality=88, subsampling=0, optimize=True)
    log('into', frames + ':', 'depth, ' + ', '.join(looks) + ''.join(', ' + n for n in todo if plan(n)))
    # the artifacts that crept into bakes before, looked for before anyone has to find them by eye
    subprocess.run([sys.executable, '-I', os.path.join(HERE, 'qa.py'), a.place, '--frames', frames])

if __name__ == '__main__':
    main()
