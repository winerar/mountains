"""Bakes a place's frames for the app, as bake.json describes them: each time of day (and with fresh
snow on the trees, where the place has trees), the depth map, and for each time the plan of the cloud
deck the phone lays over the clear frame (bake.json's deck), rendered by web/terrain.html two browsers at
a time; then the sunset sky on the evening, the realistic look, and the copy into the app's assets.

Usage: python3 -I bake.py PLACE [--gpu] [--draft] [--only day,night] [--workers N]
  --gpu      on the computer's graphics card (shoot.js GPU=1), one frame at a time: minutes, not hours
  --draft    half size, no antialiasing, into data/bake/PLACE-draft and not into the app: a look first
  --only     just these frames (day, day-snowy, depth, ...)
  --workers  browsers at once (default 2, with --gpu 1); SwiftShader takes some 3 GB each, so more than two rarely fit
  --web, --config, --out  another renderer folder (under this one), bake.json and frames folder

A place whose bake.json has "blender" gets its depth and colour frames from Blender's path tracer
(blender/prep.py, then blender/scene.py), its keys passed on: "samples", and "key" by time of day,
the frame's mean brightness; the cloud plans still come from the renderer.
  --blender-exe  Blender (default: the newest under Program Files, or BLENDER, or blender on the path)

Renders go to data/bake/PLACE/. A frame whose query and renderer are the same as when it was rendered is kept, so
a stopped bake picks up where it was; one whose browser lost the WebGL context is rendered once more."""
import argparse, glob, hashlib, json, os, queue, re, shutil, subprocess, sys, threading, time
import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)   # -I leaves the script's folder out
import matte
TIMES = ['day', 'sunrise', 'evening', 'twilight', 'night']
LUM = np.array([.2126, .7152, .0722], np.float32)

def log(*a):
    print(time.strftime('%H:%M:%S'), *a, flush=True)

def jobs(cfg, size, aa, deck):
    w, h = size
    base = f"{cfg['view']}&w={w}&h={h}"
    out = [('depth', f"{base}&{cfg['depth']}&depth=1&aa=0")]
    for t in TIMES:
        out.append((t, f"{base}&aa={aa}&{cfg['times'][t]}"))
        if cfg.get('snowyTrees'): out.append((t + '-snowy', f"{base}&aa={aa}&{cfg['times'][t]}&tsnow=1"))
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
    for f in sorted(glob.glob(os.path.join(BLENDER_SRC, '*.py'))):
        with open(f, 'rb') as fh: h.update(fh.read())
    return h.hexdigest()[:16]

def blender_args(cfg, n):
    """scene.py's options for frame n (depth, day, day-snowy, ...), from the place's times"""
    t = n.split('-')[0]
    q = dict(kv.split('=', 1) for kv in cfg['times']['day' if n == 'depth' else t].split('&') if '=' in kv)
    b = cfg['blender']
    a = ['--sunaz', q.get('sunaz', '165'), '--sunel', q.get('sunel', '20'), '--haze', q.get('haze', '0.6'),
         '--samples', str(b.get('samples', 256)), '--lights', q.get('lights', '0'), '--moon', q.get('moon', '0.0025')]
    if n != 'depth': a += ['--key', str(b.get('key', {}).get(t, .18)), '--transparent']
    if n.endswith('-snowy'): a += ['--tsnow', '1']
    return a

def render_blender(exe, prep, cfg, out, n, draft):
    """one frame (or the depth map) by Blender, unless the same one is already there"""
    dem = dict(kv.split('=', 1) for kv in cfg['view'].split('&'))['dem']
    data = os.path.join(HERE, 'data')
    a = blender_args(cfg, n) + ['--data', data, '--tex', os.path.join(HERE, WEB, 'tex'), '--dem', dem]
    if draft: a += ['--scale', '50']
    sb3 = os.path.join(data, dem + '-sb3.npz')
    if os.path.exists(sb3): a += ['--buildings', sb3]
    if n == 'depth': a += ['--depth', out]
    qf = out + '.query'
    key = ' '.join(a) + '\n' + scripts_key() + data_key('dem=' + dem) + '\n' + cfg['view']
    if os.path.exists(out) and os.path.exists(qf) and open(qf).read() == key: return True
    t = time.time()
    r = subprocess.run([exe, '-b', '--factory-startup', '-P', os.path.join(BLENDER_SRC, 'scene.py'), '--', prep, out, *a],
                       capture_output=True, text=True, timeout=3 * 3600)
    text = '\n'.join(l for l in (r.stdout + r.stderr).splitlines() if not l.startswith('Fra:'))
    open(out + '.log', 'w').write(text)
    if r.returncode or not os.path.exists(out):
        log('blender failed', n, text[-1500:]); return False
    open(qf, 'w').write(key)
    log(f'blender {n} in {time.time() - t:.0f} s')
    return True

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

def seamless(im, k=160):
    """A deck's plan as one that wraps round: the phone draws it drifting across, round and round, but
    the render's two sides are two ends of the sky, and where they met a straight edge went by. Its
    last k columns fade into its first, and it is stretched back to its width, round the circle."""
    a = np.asarray(im.convert('RGB'), dtype=np.float32)
    h, w, _ = a.shape
    s = np.linspace(0., 1., k, endpoint=False) + .5 / k
    s = (s * s * (3 - 2 * s))[None, :, None]
    ring = np.concatenate([a[:, w - k:] * (1 - s) + a[:, :k] * s, a[:, k:w - k]], 1)
    n = ring.shape[1]
    three = Image.fromarray(np.clip(np.concatenate([ring] * 3, 1) + .5, 0, 255).astype(np.uint8))
    return three.resize((3 * w, h), Image.LANCZOS).crop((w, 0, 2 * w, h))

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('place'); ap.add_argument('--draft', action='store_true')
    ap.add_argument('--only', default=''); ap.add_argument('--workers', type=int, default=0)
    ap.add_argument('--gpu', action='store_true')
    ap.add_argument('--web', default='web'); ap.add_argument('--config', default=os.path.join(HERE, 'bake.json'))
    ap.add_argument('--out', default=os.path.join(HERE, 'app', 'src', 'main', 'assets', 'frames'))
    ap.add_argument('--blender-exe', default=''); ap.add_argument('--blender-src', default='')
    a = ap.parse_args()
    global GPU, WEB, BLENDER_SRC
    GPU, WEB = a.gpu, a.web
    if a.blender_src: BLENDER_SRC = a.blender_src
    a.workers = a.workers or (1 if a.gpu else 2)
    cfg = json.load(open(a.config))[a.place]
    # the frame's height is the phone's screen's: shown 1:1 at home, and sharp enough magnified on the lock screen
    size, aa = ((720, 1200), 1) if a.draft else ((1440, 2400), 6)
    # the deck's plan, colour over opacity: a texel across about a frame pixel and a half at the top, three at the horizon
    deck = (1024, 512) if a.draft else (2048, 1024)
    name = a.place + ('-draft' if a.draft else '')
    out = os.path.join(HERE, 'data', 'bake', name); os.makedirs(os.path.join(out, 'real'), exist_ok=True)
    todo = [j for j in jobs(cfg, size, aa, deck) if not a.only or j[0] in a.only.split(',')]
    if cfg.get('blender'):
        # the ground, the houses and the trees by the path tracer, one frame after another on the card;
        # the clouds' plans are the sky's alone and stay the renderer's
        exe = a.blender_exe or blender_exe()
        if not exe: sys.exit('no Blender: install it, or set BLENDER')
        prep = os.path.join(out, 'scene.npz')
        t = time.time()
        r = subprocess.run([sys.executable, '-I', os.path.join(BLENDER_SRC, 'prep.py'), os.path.join(HERE, 'data'), a.place, a.config, prep],
                           capture_output=True, text=True, timeout=3600)
        if r.returncode: sys.exit('prep: ' + r.stdout[-2000:] + r.stderr[-3000:])
        log(f'prep in {time.time() - t:.0f} s')
        for n, _ in todo:
            if plan(n): continue
            if not render_blender(exe, prep, cfg, os.path.join(out, n + '.png'), n, a.draft): sys.exit('blender failed: ' + n)
        # the sky's own frame from the renderer, its sunset colours and its stars, for each time: Blender's
        # frames leave the sky out and are laid over it by their alpha, so no rim of another sky stays
        todo_shader = [j for j in todo if plan(j[0])] + [(n + '.sky', q) for n, q in todo if n in TIMES]
    else:
        todo_shader = todo

    ports = [8765 + i for i in range(a.workers)]
    servers = serve(ports); time.sleep(2)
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
        if cfg.get('blender'):
            for n, _ in todo:
                if n == 'depth' or plan(n): continue
                f = np.asarray(Image.open(os.path.join(out, n + '.png')).convert('RGBA'), np.float32) / 255.
                sky = np.asarray(Image.open(os.path.join(out, n.split('-')[0] + '.sky.png')).convert('RGB'), np.float32) / 255.
                al = f[..., 3:]
                c = f[..., :3] * al + sky * (1 - al)
                Image.fromarray((c * 255 + .5).astype(np.uint8)).save(os.path.join(out, n + '.lay.png'))
        # the sunset sky, then the look, frame by frame
        for n, _ in todo:
            if n == 'depth' or plan(n): continue
            src = n + ('.lay.png' if cfg.get('blender') else '.png')
            if n.startswith('evening') and cfg.get('dusk'):
                subprocess.run([sys.executable, '-I', os.path.join(HERE, 'dusk.py'), os.path.join(out, src),
                                os.path.join(out, 'depth.png'), os.path.join(out, n + '.dusk.png'), str(cfg['dusk'])], check=True)
                src = n + '.dusk.png'
            code, text = shoot(ports[0], os.path.join(out, 'real', n + '.png'),
                               f"img=bake/{name}/{src}&dep=bake/{name}/depth.png&w={size[0]}&h={size[1]}&look=realistic", page='grade.html')
            if code: sys.exit(f'grading {n}: {text}')
            log('graded', n)
    finally:
        for s in servers: s.terminate()

    if a.draft: return
    frames = a.out; os.makedirs(frames, exist_ok=True)
    for n, _ in todo:
        if plan(n):
            # numbers, not a picture: no grading, and every channel at full resolution
            seamless(Image.open(os.path.join(out, n + '.png'))).save(os.path.join(frames, f'{a.place}-{n}.jpg'), quality=92, subsampling=0, optimize=True)
    # the colour frames and the depth go together, all of them, whatever was baked now: the skyline's
    # edge pixels are taken apart from all the frames at once (matte.py)
    looks = {}
    for n, _ in jobs(cfg, size, aa, deck):
        f = os.path.join(out, 'real', n + '.png')
        if n == 'depth' or plan(n) or not os.path.exists(f): continue
        im = Image.open(f).convert('RGB')
        if n.startswith('day'): im = lift(im)
        looks[n] = np.asarray(im, dtype=np.float32) / 255.
    # a place drawn by Blender: how much of each pixel the land covers is its frames' alpha, the
    # same at every time (the day's)
    cover = None
    if cfg.get('blender') and os.path.exists(os.path.join(out, 'day.png')):
        cover = np.asarray(Image.open(os.path.join(out, 'day.png')).convert('RGBA'), np.float32)[..., 3] / 255.
    depth, looks = matte.take_apart(np.asarray(Image.open(os.path.join(out, 'depth.png')).convert('RGB')), looks, cover)
    Image.fromarray(depth).save(os.path.join(frames, f'{a.place}-depth.png'), optimize=True)
    for n, c in looks.items():
        Image.fromarray((c * 255 + .5).astype(np.uint8)).save(os.path.join(frames, f'{a.place}-{n}.jpg'), quality=88, optimize=True, progressive=True)
    log('into', frames + ':', 'depth, ' + ', '.join(looks) + ''.join(', ' + n for n, _ in todo if plan(n)))
    # the artifacts that crept into bakes before, looked for before anyone has to find them by eye
    subprocess.run([sys.executable, '-I', os.path.join(HERE, 'qa.py'), a.place, '--frames', frames])

if __name__ == '__main__':
    main()
