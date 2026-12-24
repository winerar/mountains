"""Bakes a place's frames for the app, as bake.json describes them: each time of day (and with fresh
snow on the trees, where the place has trees), the depth map, and for each time the plan of the cloud
deck the phone lays over the clear frame (bake.json's deck), rendered by web/terrain.html two browsers at
a time; then the realistic look, and the copy into the app's assets.

Usage: python3 -I bake.py PLACE [--gpu] [--draft] [--only day,night] [--workers N]
  --gpu      on the computer's graphics card (shoot.js GPU=1), one frame at a time: minutes, not hours
  --draft    half size, no antialiasing, into data/bake/PLACE-draft and not into the app: a look first
  --only     just these frames (day, day-snowy, depth, ...)
  --workers  browsers at once (default 2, with --gpu 1); SwiftShader takes some 3 GB each, so more than two rarely fit
  --progress FILE  how far it is, as JSON, instead of the bar in the terminal
  --web, --config, --out  another renderer folder (under this one), bake.json and frames folder

A place whose bake.json has "blender" gets its depth and colour frames from Blender's path tracer
(blender/prep.py, then blender/scene.py), its keys passed on: "samples", and "key" by time of day,
the frame's mean brightness; and the cloud plans (blender/clouds.py, then blender/plan.py), "clouds" by
time of day how bright against the frame.
  --blender-exe  Blender (default: the newest under Program Files, or BLENDER, or blender on the path)

Renders go to data/bake/PLACE/. A frame whose query and renderer are the same as when it was rendered is kept, so
a stopped bake picks up where it was; one whose browser lost the WebGL context is rendered once more."""
import argparse, glob, hashlib, json, os, queue, re, shutil, subprocess, sys, threading, time
import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)   # -I leaves the script's folder out
import look, matte
TIMES = ['day', 'overcast', 'sunrise', 'overcastsunrise', 'evening', 'overcastevening', 'twilight', 'night']
# the frames with no sun on the land, and the clear ones whose sky and deck of clouds they have
CLEAR = {'overcast': 'day', 'overcastsunrise': 'sunrise', 'overcastevening': 'evening'}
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

def jobs(cfg, size, aa, deck):
    w, h = size
    base = f"{cfg['view']}&w={w}&h={h}"
    out = [('depth', f"{base}&{cfg['depth']}&depth=1&aa=0")]
    for t in TIMES:
        out.append((t, f"{base}&aa={aa}&{cfg['times'][t]}"))
        if cfg.get('snowyTrees'): out.append((t + '-snowy', f"{base}&aa={aa}&{cfg['times'][t]}&tsnow=1"))
        if t in CLEAR: continue
        # four rays a texel: the march's jitter averaged out
        out.append((t + '-clouds', f"{cfg['view']}&w={deck[0]}&h={deck[1]}&aa=0&{cfg['times'][t]}&{cfg['deck']}&cloudtex=1&ss=2"))
    return out

def plan(n):
    return n.endswith('-clouds')

GPU = False
WEB = 'web'   # the renderer's folder, under this one: watch.py bakes with a copy from the branch

def shoot(port, out, query, page='terrain.html'):
    env = dict(os.environ, PORT=str(port), PAGE=page, WEB=WEB.replace(os.sep, '/'))
    if WEB != 'web': query += '&data=/data/'
    if GPU: env['GPU'] = '1'
    r = subprocess.run(['node', os.path.join(HERE, 'shoot.js'), out, query], env=env, capture_output=True, text=True)
    return r.returncode, r.stdout + r.stderr

def black(path):
    # a lost context gives an empty canvas, the same few kilobytes every time
    return float(np.asarray(Image.open(path).convert('L').resize((64, 64))).mean()) < 1.

def renderer():
    # a frame drawn by another version of the renderer is stale even if its query is the same
    # and so is one drawn over another winter's snow (drift.py)
    h = hashlib.sha256()
    snow = os.path.join(HERE, WEB, 'snow')
    for p in [os.path.join(HERE, WEB, 'terrain.html')] + sorted(os.path.join(snow, f) for f in (os.listdir(snow) if os.path.isdir(snow) else [])):
        with open(p, 'rb') as f: h.update(f.read())
    return h.hexdigest()[:16]

def data_key(query):
    # and so is one drawn over other data: the buildings' files changed under a cached frame, and the
    # bake shipped frames with the old roofs
    dem = dict(kv.split('=', 1) for kv in query.split('&') if '=' in kv).get('dem', '')
    d = os.path.join(HERE, 'data')
    if not dem or not os.path.isdir(d): return ''
    h = hashlib.sha256()
    for f in sorted(f for f in os.listdir(d) if f.startswith(dem + '-') or f.startswith(dem + '.')):
        st = os.stat(os.path.join(d, f)); h.update(f'{f} {st.st_size} {st.st_mtime_ns}\n'.encode())
    return '\n' + h.hexdigest()[:16]

def render(port, out, query):
    """Renders unless the same query by the same renderer is already there; a lost context gets one more try. True when done."""
    qf = out + '.query'
    key = query + '\n' + renderer() + data_key(query)
    if os.path.exists(out) and os.path.exists(qf) and open(qf).read() == key: return True
    for attempt in (1, 2):
        code, text = shoot(port, out, query)
        open(out + '.log', 'w').write(text)
        if GPU: log(*[l for l in text.splitlines() if l.startswith('renderer ')][:1])
        # a cloud plan is black where the sky is clear
        lost = code != 0 or 'lost' in text.lower() or not os.path.exists(out) or (not plan(os.path.basename(out)[:-4]) and black(out))
        if not lost:
            open(qf, 'w').write(key)
            return True
        log('lost', os.path.basename(out), '' if attempt == 2 else '- once more')
    return False

BLENDER_SRC = os.path.join(HERE, 'blender')

def blender_exe():
    if os.environ.get('BLENDER'): return os.environ['BLENDER']
    found = sorted(glob.glob(r'C:\Program Files\Blender Foundation\Blender *\blender.exe'),
                   key=lambda p: [int(n) for n in re.findall(r'\d+', os.path.basename(os.path.dirname(p)))])
    return found[-1] if found else shutil.which('blender')

def scripts_key():
    h = hashlib.sha256()
    for f in sorted(glob.glob(os.path.join(BLENDER_SRC, '*.py')) + glob.glob(os.path.join(BLENDER_SRC, 'stars', '*.npz'))):
        with open(f, 'rb') as fh: h.update(fh.read())
    return h.hexdigest()[:16]

def blender_args(cfg, n):
    """scene.py's options for frame n (depth, day, day-snowy, ...), from the place's times"""
    t = n.split('-')[0]
    q = dict(kv.split('=', 1) for kv in cfg['times']['day' if n == 'depth' else t].split('&') if '=' in kv)
    b = cfg['blender']
    a = ['--sunaz', q.get('sunaz', '165'), '--sunel', q.get('sunel', '20'), '--haze', q.get('haze', '0.6'),
         '--samples', str(b.get('samples', 256)), '--lights', q.get('lights', '0'), '--moon', q.get('moon', '0.0025'),
         '--ridge', q.get('ridge', '0,0'), '--overcast', q.get('overcast', '0')]
    for k in ('snowline', 'hazetop'):
        if k in b: a += ['--' + k, str(b[k])]
    if n != 'depth': a += ['--key', str(b.get('key', {}).get(t, .18))]
    if n.endswith('-snowy'): a += ['--tsnow', '1']
    return a

def render_blender(exe, prep, cfg, out, n, draft, i=0, of=1):
    """one frame, the depth map (depth) or a deck of clouds' light (OUT an .npz) by Blender, unless the
    same one is already there"""
    dem = dict(kv.split('=', 1) for kv in cfg['view'].split('&'))['dem']
    data = os.path.join(HERE, 'data')
    a = blender_args(cfg, n) + ['--data', data, '--tex', os.path.join(HERE, WEB, 'tex'), '--dem', dem]
    if draft: a += ['--scale', '50']
    sb3 = os.path.join(data, dem + '-sb3.npz')
    if os.path.exists(sb3): a += ['--buildings', sb3]
    if n == 'depth': a += ['--depth', out]
    if plan(n): a += ['--clouds', out, '--plan', '2048x512' if draft else '4096x1024']
    qf = out + '.query'
    key = ' '.join(a) + '\n' + scripts_key() + data_key('dem=' + dem) + '\n' + cfg['view']
    if os.path.exists(out) and os.path.exists(qf) and open(qf).read() == key: return True
    t = time.time()
    # a script that fails must not pass off the last bake's frame as its own
    for f in (out, qf):
        if os.path.exists(f): os.remove(f)
    # a deck's own light, then how deep the clouds are, the ice's light and the clear sky; a frame, then its sky
    code, text = run_blender(exe, ['-P', os.path.join(BLENDER_SRC, 'scene.py'), '--', prep, out, *a], n, i, of, (.88, .97, .99, 1.) if plan(n) else (.95, 1.))
    open(out + '.log', 'w').write(text)
    if code or not os.path.exists(out):
        log('blender failed', n, text[-1500:]); return False
    open(qf, 'w').write(key)
    log(f'blender {n} in {time.time() - t:.0f} s')
    return True

def compose(cfg, out, n, frame, depth, npz):
    """the plan the phone reads, from the deck's light and the frame it goes over (blender/plan.py)"""
    t = n.split('-')[0]; q = dict(kv.split('=', 1) for kv in cfg['times'][t].split('&'))
    r = subprocess.run([sys.executable, '-I', os.path.join(BLENDER_SRC, 'plan.py'), npz, frame, depth, out, '--haze', q.get('haze', '0.6'),
                        '--gain', str(cfg['blender'].get('clouds', {}).get(t, 1.25))], capture_output=True, text=True, timeout=1800)
    log(n, (r.stdout + r.stderr).strip()[-1500:])
    if r.returncode: sys.exit('plan failed: ' + n)

def serve(ports):
    # one server per browser: a page and its dozens of textures from one port are slow to share
    return [subprocess.Popen([sys.executable, '-m', 'http.server', str(p), '--bind', '127.0.0.1', '--directory', HERE],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) for p in ports]

def lift(im):
    # sunlit snow is near white, as in a photo: lift the highlights only, the shadows and the sky stay
    a = np.asarray(im, dtype=np.float32) / 255.
    t = np.clip((a @ LUM - .55) / .3, 0, 1)
    k = 1 + .1 * t * t * (3 - 2 * t)
    return Image.fromarray((np.clip(a * k[..., None], 0, .985) * 255 + .5).astype(np.uint8))

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('place'); ap.add_argument('--draft', action='store_true')
    ap.add_argument('--only', default=''); ap.add_argument('--workers', type=int, default=0)
    ap.add_argument('--gpu', action='store_true')
    ap.add_argument('--web', default='web'); ap.add_argument('--config', default=os.path.join(HERE, 'bake.json'))
    ap.add_argument('--out', default=os.path.join(HERE, 'app', 'src', 'main', 'assets', 'frames'))
    ap.add_argument('--blender-exe', default=''); ap.add_argument('--blender-src', default='')
    ap.add_argument('--progress', default='')
    a = ap.parse_args()
    global GPU, WEB, BLENDER_SRC, PROGRESS
    GPU, WEB, PROGRESS = a.gpu, a.web, a.progress
    if a.blender_src: BLENDER_SRC = a.blender_src
    a.workers = a.workers or (1 if a.gpu else 2)
    cfg = json.load(open(a.config))[a.place]
    # the frame's height is the phone's screen's: shown 1:1 at home, and sharp enough magnified on the lock screen
    size, aa = ((720, 1200), 1) if a.draft else ((1440, 2400), 6)
    # the deck's plan, colour over opacity: a texel is about a frame pixel and a half
    # either way. It wraps round across by itself (terrain.html)
    deck = (1024, 1024) if a.draft else (2048, 2048)
    name = a.place + ('-draft' if a.draft else '')
    out = os.path.join(HERE, 'data', 'bake', name); os.makedirs(os.path.join(out, 'real'), exist_ok=True)
    todo = [j for j in jobs(cfg, size, aa, deck) if not a.only or j[0] in a.only.split(',')]
    if cfg.get('blender'):
        # by the path tracer, one frame after another on the card
        exe = a.blender_exe or blender_exe()
        if not exe: sys.exit('no Blender: install it, or set BLENDER')
        prep = os.path.join(out, 'scene.npz')
        t = time.time(); tell(frame='the ground', i=0, of=len(todo), part=0., what='', since=t)
        r = subprocess.run([sys.executable, '-I', os.path.join(BLENDER_SRC, 'prep.py'), os.path.join(HERE, 'data'), a.place, a.config, prep],
                           capture_output=True, text=True, timeout=3600)
        if r.returncode: sys.exit('prep: ' + r.stdout[-2000:] + r.stderr[-3000:])
        log(f'prep in {time.time() - t:.0f} s')
        for i, (n, _) in enumerate(todo):
            if not render_blender(exe, prep, cfg, os.path.join(out, n + ('.npz' if plan(n) else '.png')), n, a.draft, i, len(todo)): sys.exit('blender failed: ' + n)
        todo_shader = []
    else:
        todo_shader = todo

    # the browser only for what the renderer draws
    ports = [8765 + i for i in range(a.workers if todo_shader else 0)]
    servers = serve(ports)
    if servers: time.sleep(2)
    q = queue.Queue(); [q.put(j) for j in todo_shader]
    failed = []
    def work(port):
        while True:
            try: n, query = q.get_nowait()
            except queue.Empty: return
            log('start', n)
            if render(port, os.path.join(out, n + '.png'), query): log('done', n)
            else: failed.append(n)
    threads = [threading.Thread(target=work, args=(p,)) for p in ports]
    [t.start() for t in threads]; [t.join() for t in threads]

    try:
        if failed: sys.exit('lost twice: ' + ', '.join(failed))
        # the look, frame by frame
        for n, _ in todo:
            if n == 'depth' or plan(n): continue
            look.apply(os.path.join(out, n + '.png'), os.path.join(out, 'depth.png'), os.path.join(out, 'real', n + '.png'))
            log('graded', n)
        for n, _ in todo:
            if not (plan(n) and cfg.get('blender')): continue
            # over the frame as the app shows it: this bake's, or the one it ships
            tell(frame=n, i=len(todo), what='the plan', part=0.)
            t = n[:-len('-clouds')]; now = [j[0] for j in todo]; there = os.path.join(HERE, 'app', 'src', 'main', 'assets', 'frames', a.place + '-')
            compose(cfg, os.path.join(out, n + '.png'), n, os.path.join(out, 'real', t + '.png') if t in now else there + t + '.jpg',
                    os.path.join(out, 'depth.png') if 'depth' in now else there + 'depth.png', os.path.join(out, n + '.npz'))
    finally:
        for s in servers: s.terminate()

    if a.draft: return
    frames = a.out; os.makedirs(frames, exist_ok=True)
    for n, _ in todo:
        if plan(n):
            # numbers, not a picture: no grading, and every channel at full resolution
            Image.open(os.path.join(out, n + '.png')).convert('RGB').save(os.path.join(frames, f'{a.place}-{n}.jpg'), quality=95, subsampling=0, optimize=True)
    if all(plan(n) for n, _ in todo): log('into', frames + ':', ', '.join(n for n, _ in todo)); return
    # the colour frames and the depth go together, all of them, whatever was baked now: the skyline's
    # edge pixels are taken apart from all the frames at once (matte.py)
    looks = {}
    for n, _ in jobs(cfg, size, aa, deck):
        f = os.path.join(out, 'real', n + '.png')
        if n == 'depth' or plan(n) or not os.path.exists(f): continue
        im = Image.open(f).convert('RGB')
        if n.startswith('day'): im = lift(im)
        looks[n] = np.asarray(im, dtype=np.float32) / 255.
    # a place drawn by Blender: how much of each pixel the land covers it says itself, the same at
    # every time (the day's)
    cover = None
    if cfg.get('blender') and os.path.exists(os.path.join(out, 'day.cover.png')):
        cover = np.asarray(Image.open(os.path.join(out, 'day.cover.png')).convert('L'), np.float32) / 255.
        # in a lake it is the lake that covers; what the lake mirrors is the depth map's to say
        d = np.asarray(Image.open(os.path.join(out, 'depth.png')).convert('RGB')).astype(int)
        cover = np.where(d[..., 2] == 255, d[..., 0] + d[..., 1] > 0, cover)
    depth, looks = matte.take_apart(np.asarray(Image.open(os.path.join(out, 'depth.png')).convert('RGB')), looks, cover)
    # the sky over an overcast land is its clear twin's own, in the lake too: the phone lays the same deck over
    # both, and as the one fades to the other only the light on the land may change
    open_sky = (depth[..., 0].astype(int) + depth[..., 1]) == 0
    for n in looks:
        clear = CLEAR.get(n.split('-')[0])
        if clear in looks: looks[n] = np.where(open_sky[..., None], looks[clear], looks[n])
    Image.fromarray(depth).save(os.path.join(frames, f'{a.place}-depth.png'), optimize=True)
    for n, c in looks.items():
        Image.fromarray((c * 255 + .5).astype(np.uint8)).save(os.path.join(frames, f'{a.place}-{n}.jpg'), quality=88, optimize=True, progressive=True)
    log('into', frames + ':', 'depth, ' + ', '.join(looks) + ''.join(', ' + n for n, _ in todo if plan(n)))
    # the artifacts that crept into bakes before, looked for before anyone has to find them by eye
    subprocess.run([sys.executable, '-I', os.path.join(HERE, 'qa.py'), a.place, '--frames', frames])

if __name__ == '__main__':
    main()
