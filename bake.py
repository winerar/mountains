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

Renders go to data/bake/PLACE/. A frame whose query and renderer are the same as when it was rendered is kept, so
a stopped bake picks up where it was; one whose browser lost the WebGL context is rendered once more."""
import argparse, hashlib, json, os, queue, subprocess, sys, threading, time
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
    a = ap.parse_args()
    global GPU, WEB
    GPU, WEB = a.gpu, a.web
    a.workers = a.workers or (1 if a.gpu else 2)
    cfg = json.load(open(a.config))[a.place]
    # the frame's height is the phone's screen's: shown 1:1 at home, and sharp enough magnified on the lock screen
    size, aa = ((720, 1200), 1) if a.draft else ((1440, 2400), 6)
    # the deck's plan, colour over opacity: a texel across about a frame pixel and a half at the top, three at the horizon
    deck = (1024, 512) if a.draft else (2048, 1024)
    name = a.place + ('-draft' if a.draft else '')
    out = os.path.join(HERE, 'data', 'bake', name); os.makedirs(os.path.join(out, 'real'), exist_ok=True)
    todo = [j for j in jobs(cfg, size, aa, deck) if not a.only or j[0] in a.only.split(',')]

    ports = [8765 + i for i in range(a.workers)]
    servers = serve(ports); time.sleep(2)
    q = queue.Queue(); [q.put(j) for j in todo]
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
        # the sunset sky, then the look, frame by frame
        for n, _ in todo:
            if n == 'depth' or plan(n): continue
            src = n + '.png'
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
    depth, looks = matte.take_apart(np.asarray(Image.open(os.path.join(out, 'depth.png')).convert('RGB')), looks)
    Image.fromarray(depth).save(os.path.join(frames, f'{a.place}-depth.png'), optimize=True)
    for n, c in looks.items():
        Image.fromarray((c * 255 + .5).astype(np.uint8)).save(os.path.join(frames, f'{a.place}-{n}.jpg'), quality=88, optimize=True, progressive=True)
    log('into', frames + ':', 'depth, ' + ', '.join(looks) + ''.join(', ' + n for n, _ in todo if plan(n)))
    # the artifacts that crept into bakes before, looked for before anyone has to find them by eye
    subprocess.run([sys.executable, '-I', os.path.join(HERE, 'qa.py'), a.place, '--frames', frames])

if __name__ == '__main__':
    main()
