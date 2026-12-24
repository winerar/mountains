"""Bakes on request, on a computer with a graphics card left to run on its own: every minute it
fetches a branch, and when the branch's bake-request.json carries a new id it renders what that
asks for and pushes the frames, as one commit with no history, to the branch bake-results.

Usage: py -3.12 -I watch.py [--branch NAME] [--every SECONDS] [--cpu]

The renderer (web/), blender/ and bake.json come from the branch. The Python that runs here (this file,
bake.py, look.py, matte.py) is what this folder holds: a request cannot change it, a git pull can. By hand,
or by keep.py, which starts this, and pulls and starts it anew when the branch has moved on (--renew: this
ends with code 3 then, between requests).

A request taken off the branch, or another in its place, stops the one at work.

A request is either a bake of a place, as bake.py does it:
  {"id": "1", "bake": {"place": "zermatt", "only": "day,night", "draft": true}}
or frames with their own queries, each saved as it comes from the renderer:
  {"id": "2", "frames": [{"name": "hotel-night", "query": "dem=matterhorn&w=480&h=800&..."}]}
or frames of a place drawn by Blender's path tracer (blender/: prep.py, then scene.py in Blender),
at a time of day of bake.json, with a few of scene.py's options:
  {"id": "3", "blender": {"place": "zermatt", "frames": [{"name": "bl-day", "time": "day",
   "samples": 256, "scale": 100, "crop": "0,0,1440,2400", "exposure": 0, "key": 0.18, "tsnow": 1}]}}
Blender is the newest under Program Files, or the one BLENDER names; the scripts it runs are the
branch's blender/, as the renderer is its web/: run here, with this computer's rights.

Any request may first bring data files (a place's buildings, say) from the branch bake-data into
data/, by name only, the one before kept as data/watch/prev/:
  {"id": "4", "data": ["matterhorn-bldstep.png"], "frames": [...]}

While it works a bar here shows how far it is, and once a minute the same goes to the branch
bake-status, status.json: the request, the frame, the share done, and how busy the card is."""
import argparse, glob, io, json, os, re, shutil, subprocess, sys, tarfile, threading, time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)   # -I leaves this folder off the path; bake.py beside this file is ours
import bake

WORK = os.path.join(HERE, 'data', 'watch')
SRC = os.path.join(WORK, 'src')     # the branch's renderer and bake.json
OUT = os.path.join(WORK, 'out')     # what goes to bake-results
NAME = re.compile(r'^[A-Za-z0-9._-]{1,64}$')
FRAMES = re.compile(r'^[a-z0-9-]{1,40}(,[a-z0-9-]{1,40})*$')
RESULTS = 'bake-results'
STATUS = 'bake-status'
PROGRESS = os.path.join(WORK, 'progress.json')   # bake.py's
BAKE = None                         # bake.py at work
DATA_BRANCH = 'bake-data'
DATA_NAME = re.compile(r'^[a-z0-9]+(-[a-z0-9]+)*\.(png|json|npz)$')

def git(*args, binary=False, env=None, stdin=None, timeout=None):
    r = subprocess.run(['git', *args], cwd=HERE, capture_output=True, env=env, input=stdin, timeout=timeout)
    if r.returncode: raise RuntimeError('git ' + ' '.join(args) + ': ' + r.stderr.decode(errors='replace').strip())
    return r.stdout if binary else r.stdout.decode().strip()

def request(ref):
    try: req = json.loads(git('show', ref + ':bake-request.json'))
    except (RuntimeError, ValueError): return None
    if not isinstance(req, dict) or not NAME.match(str(req.get('id', ''))): return None
    return req

def card():
    """how busy the graphics card is: a scene too big for its memory shows here"""
    try:
        r = subprocess.run(['nvidia-smi', '--query-gpu=utilization.gpu,memory.used,memory.total,temperature.gpu', '--format=csv,noheader,nounits'],
                           capture_output=True, text=True, timeout=20)
        # a laptop's card doesn't tell everything: what it keeps to itself is none
        use, mem, of, warm = [int(v) if v.strip().isdigit() else None for v in r.stdout.strip().splitlines()[0].split(',')]
        return {'busy': use, 'memory_mb': mem, 'of_mb': of, 'celsius': warm}
    except (OSError, ValueError, IndexError, subprocess.TimeoutExpired): return None

def report(rid, state):
    """what goes on here, to the status branch: one commit without history, as the results. A bake
    doesn't stop for a lost network"""
    p = {}
    if state == 'working':
        try:
            with open(PROGRESS) as f: p = json.load(f)
        except (OSError, ValueError): pass
    s = {'id': rid, 'state': state, 'at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()), 'card': card()}
    if p: s.update(frame=p.get('frame'), number=p.get('i', 0) + 1, of=p.get('of'), percent=round(100 * (p.get('i', 0) + p.get('part', 0)) / max(p.get('of', 1), 1)),
                   doing=p.get('what'), minutes=round((time.time() - p.get('since', time.time())) / 60, 1), device=p.get('device'))
    try:
        blob = git('hash-object', '-w', '--stdin', stdin=json.dumps(s, indent=1).encode())
        tree = git('mktree', stdin=f'100644 blob {blob}\tstatus.json\n'.encode())
        git('push', '-q', '-f', 'origin', git('commit-tree', tree, '-m', 'status') + ':refs/heads/' + STATUS, timeout=50)
    except (RuntimeError, OSError, subprocess.TimeoutExpired) as e: return str(e)

def end(p):
    """a process and all it started: Blender goes on by itself when only bake.py is stopped"""
    if not p or p.poll() is not None: return
    if os.name == 'nt': subprocess.run(['taskkill', '/T', '/F', '/PID', str(p.pid)], capture_output=True)
    else:
        for c in subprocess.run(['pgrep', '-P', str(p.pid)], capture_output=True, text=True).stdout.split(): subprocess.run(['pkill', '-P', c]); subprocess.run(['kill', c])
        p.kill()

class Reporter(threading.Thread):
    """while a request is worked on: the bar in the terminal, and once a minute the status, and a look
    whether the request still stands"""
    def __init__(self, rid, ref, fetch):
        super().__init__(daemon=True); self.rid, self.ref, self.fetch = rid, ref, fetch
        self.over, self.dropped = threading.Event(), False
    def stands(self):
        try: git(*self.fetch, timeout=50); return (request(self.ref) or {}).get('id') == self.rid
        except (RuntimeError, subprocess.TimeoutExpired): return True
    def run(self):
        sent = 0.
        while not self.over.wait(1):
            try:
                with open(PROGRESS) as f: print('\r' + bake.bar(json.load(f)), end='', flush=True)
            except (OSError, ValueError): pass
            if time.time() - sent > 60:
                if not self.stands(): self.dropped = True; end(BAKE); end(bake.CHILD)
                report(self.rid, 'working'); sent = time.time()
    def stop(self):
        self.over.set(); self.join(); print()

def unpack(ref):
    # the branch's web/, blender/ and bake.json only, and nothing that would land outside SRC
    shutil.rmtree(SRC, ignore_errors=True); os.makedirs(SRC)
    with tarfile.open(fileobj=io.BytesIO(git('archive', '--format=tar', ref, 'web', 'blender', 'bake.json', binary=True))) as t:
        t.extractall(SRC, filter='data')

def get_data(names, log):
    # files too big for the branch's history, and data, not code: written beside the others, by name
    if not isinstance(names, list) or not 0 < len(names) <= 20 or not all(DATA_NAME.match(str(n)) for n in names):
        raise ValueError('data: 1 to 20 plain file names')
    git('fetch', '-q', 'origin', '+refs/heads/' + DATA_BRANCH + ':refs/remotes/origin/' + DATA_BRANCH)
    prev = os.path.join(WORK, 'prev'); os.makedirs(prev, exist_ok=True)
    for n in names:
        body = git('show', 'refs/remotes/origin/' + DATA_BRANCH + ':' + n, binary=True)
        dst = os.path.join(HERE, 'data', n)
        if os.path.exists(dst): shutil.copy2(dst, os.path.join(prev, n))
        with open(dst + '.part', 'wb') as f: f.write(body)
        os.replace(dst + '.part', dst)
        log.append(f'data {n} {len(body)} bytes')

def run_bake(b, log):
    place, only = str(b.get('place', '')), str(b.get('only', ''))
    if place not in json.load(open(os.path.join(SRC, 'bake.json'))): raise ValueError('no place ' + place)
    if only and not FRAMES.match(only): raise ValueError('bad frame list')
    cmd = [sys.executable, '-I', os.path.join(HERE, 'bake.py'), place, *(['--gpu'] if bake.GPU else []),
           '--web', os.path.relpath(os.path.join(SRC, 'web'), HERE), '--config', os.path.join(SRC, 'bake.json'),
           '--out', os.path.join(OUT, 'frames'), '--blender-src', os.path.join(SRC, 'blender'),
           '--progress', PROGRESS]
    exe = blender_exe()
    if exe: cmd += ['--blender-exe', exe]
    if b.get('draft'): cmd.append('--draft')
    if only: cmd += ['--only', only]
    global BAKE
    BAKE = subprocess.Popen(cmd, cwd=HERE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors='replace')
    try: text, _ = BAKE.communicate(timeout=4 * 3600)
    except subprocess.TimeoutExpired: end(BAKE); text, _ = BAKE.communicate(); text += '\nstopped: four hours'
    log.append(text)
    name = place + ('-draft' if b.get('draft') else '')
    renders = os.path.join(HERE, 'data', 'bake', name)
    # a draft is for looking at: its renders and their graded look; a full bake gives the app's frames
    if b.get('draft'):
        names = only.split(',') if only else [f[:-4] for f in os.listdir(renders) if f.endswith('.png') and '.' not in f[:-4]]
        for n in names:
            for src, dst in ((os.path.join(renders, n + '.png'), n + '.png'), (os.path.join(renders, 'real', n + '.png'), n + '.real.png')):
                if os.path.exists(src): shutil.copy(src, os.path.join(OUT, dst))
    return BAKE.returncode == 0

def run_frames(frames, log):
    if not isinstance(frames, list) or not 0 < len(frames) <= 40: raise ValueError('1 to 40 frames')
    for f in frames:
        if not FRAMES.match(str(f.get('name', ''))) or not isinstance(f.get('query'), str) or len(f['query']) > 4000 or '\n' in f['query']:
            raise ValueError('bad frame ' + str(f.get('name')))
    bake.WEB = os.path.relpath(os.path.join(SRC, 'web'), HERE)
    servers = bake.serve([8765]); time.sleep(2)
    ok = True
    try:
        for i, f in enumerate(frames):
            t = time.time(); bake.tell(frame=f['name'], i=i, of=len(frames), since=t)
            done = bake.render(8765, os.path.join(OUT, f['name'] + '.png'), f['query'])
            text = open(os.path.join(OUT, f['name'] + '.png.log')).read() if os.path.exists(os.path.join(OUT, f['name'] + '.png.log')) else ''
            log.append(f"{f['name']}: {'done' if done else 'lost'} in {time.time() - t:.0f} s\n{text}")
            ok = ok and done
    finally:
        for s in servers: s.terminate()
    return ok

def blender_exe():
    if os.environ.get('BLENDER'): return os.environ['BLENDER']
    found = sorted(glob.glob(r'C:\Program Files\Blender Foundation\Blender *\blender.exe'),
                   key=lambda p: [int(n) for n in re.findall(r'\d+', os.path.basename(os.path.dirname(p)))])
    return found[-1] if found else shutil.which('blender')

def run_blender(b, log):
    conf = json.load(open(os.path.join(SRC, 'bake.json')))
    place = str(b.get('place', ''))
    if place not in conf: raise ValueError('no place ' + place)
    frames = b.get('frames')
    if not isinstance(frames, list) or not 0 < len(frames) <= 10: raise ValueError('1 to 10 frames')
    exe = blender_exe()
    if not exe: raise ValueError('no Blender: install it, or set BLENDER')
    q = dict(kv.split('=', 1) for kv in conf[place]['view'].split('&'))
    data = os.path.join(HERE, 'data'); prep = os.path.join(data, 'blender', place + '.npz')
    os.makedirs(os.path.dirname(prep), exist_ok=True)
    t = time.time()
    r = subprocess.run([sys.executable, '-I', os.path.join(SRC, 'blender', 'prep.py'), data, place, os.path.join(SRC, 'bake.json'), prep],
                       cwd=HERE, capture_output=True, text=True, timeout=3600)
    log.append(f'prep in {time.time() - t:.0f} s\n' + r.stdout + r.stderr[-3000:])
    if r.returncode: return False
    ok = True
    for i, f in enumerate(frames):
        name, when = str(f.get('name', '')), str(f.get('time', ''))
        if not FRAMES.match(name) or when not in conf[place]['times']: raise ValueError('bad frame ' + name)
        tq = dict(kv.split('=', 1) for kv in conf[place]['times'][when].split('&'))
        cmd = ['-P', os.path.join(SRC, 'blender', 'scene.py'), '--',
               prep, os.path.join(OUT, name + '.png'), '--data', data, '--tex', os.path.join(SRC, 'web', 'tex'), '--dem', q['dem'],
               '--sunaz', tq.get('sunaz', '165'), '--sunel', tq.get('sunel', '20'), '--haze', tq.get('haze', '0.6')]
        sb3 = os.path.join(data, q['dem'] + '-sb3.npz')
        if os.path.exists(sb3): cmd += ['--buildings', sb3]
        for k, kind in (('lights', float), ('moon', float), ('overcast', int)):
            if k in tq: cmd += ['--' + k, str(kind(tq[k]))]
        for k, kind in (('samples', int), ('scale', int), ('exposure', float), ('key', float), ('tsnow', int)):
            if k in f: cmd += ['--' + k, str(kind(f[k]))]
        if 'crop' in f:
            if not re.match(r'^\d+,\d+,\d+,\d+$', str(f['crop'])): raise ValueError('bad crop')
            cmd += ['--crop', str(f['crop'])]
        t = time.time()
        code, text = bake.run_blender(exe, cmd, name, i, len(frames), (.95, 1.))
        log.append(f'{name}: {"done" if code == 0 else "failed"} in {time.time() - t:.0f} s\n{text[-4000:]}')
        ok = ok and code == 0 and os.path.exists(os.path.join(OUT, name + '.png'))
        # the linear frame is for a look on this computer: too big to send
        exr = os.path.join(OUT, name + '.exr')
        if os.path.exists(exr): shutil.move(exr, os.path.join(WORK, name + '.exr'))
    return ok

def publish(rid, ok, log, at):
    with open(os.path.join(OUT, 'result.json'), 'w') as f:
        json.dump({'id': rid, 'ok': ok, 'renderer_from': at, 'log': ''.join(log)[-20000:]}, f, indent=1)
    # a commit of its own, built in a separate index so the working tree and its index stay as they are
    env = dict(os.environ, GIT_INDEX_FILE=os.path.join(WORK, 'index'))
    if os.path.exists(env['GIT_INDEX_FILE']): os.remove(env['GIT_INDEX_FILE'])
    for root, _, files in os.walk(OUT):
        for fn in files:
            path = os.path.join(root, fn)
            blob = git('hash-object', '-w', path)
            git('update-index', '--add', '--cacheinfo', '100644,' + blob + ',' + os.path.relpath(path, OUT).replace(os.sep, '/'), env=env)
    tree = git('write-tree', env=env)
    commit = git('commit-tree', tree, '-m', 'bake ' + rid)
    # one commit and no history: the frames of the last request, not a growing pile of old ones
    git('push', '-f', 'origin', commit + ':refs/heads/' + RESULTS)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--branch', default='ccr-219d86be-hura8c'); ap.add_argument('--every', type=int, default=60)
    ap.add_argument('--cpu', action='store_true', help='SwiftShader instead of the card: to try the watcher anywhere')
    ap.add_argument('--renew', action='store_true', help='end with code 3 when the branch has moved on')
    a = ap.parse_args()
    bake.GPU, bake.PROGRESS = not a.cpu, PROGRESS
    ref = 'refs/remotes/origin/' + a.branch
    fetch = ('fetch', '-q', 'origin', '+refs/heads/' + a.branch + ':' + ref)
    os.makedirs(WORK, exist_ok=True)
    last_file = os.path.join(WORK, 'last')
    bake.log('watching', a.branch, '- Ctrl+C stops')
    e = report('', 'waiting')
    if e: bake.log('no status:', e)
    while True:
        try:
            git(*fetch); at = git('rev-parse', ref)
            if a.renew and git('rev-list', '--count', 'HEAD..' + ref) != '0':
                bake.log('the branch has moved on'); sys.exit(3)
            req = request(ref)
            last = open(last_file).read().strip() if os.path.exists(last_file) else ''
            if req and req['id'] != last:
                rid = req['id']
                bake.log('request', rid)
                shutil.rmtree(OUT, ignore_errors=True); os.makedirs(OUT)
                log, ok = [], False
                if os.path.exists(PROGRESS): os.remove(PROGRESS)
                bar = Reporter(rid, ref, fetch); bar.start()
                try:
                    unpack(ref)
                    if 'data' in req: get_data(req['data'], log)
                    if 'bake' in req: ok = run_bake(req['bake'], log)
                    elif 'frames' in req: ok = run_frames(req['frames'], log)
                    elif 'blender' in req: ok = run_blender(req['blender'], log)
                    else: log.append('nothing asked')
                except (ValueError, RuntimeError, OSError, subprocess.TimeoutExpired) as e:
                    log.append('failed: ' + str(e))
                finally: bar.stop()
                if bar.dropped:
                    bake.log('dropped', rid); open(last_file, 'w').write(rid); report(rid, 'dropped'); continue
                publish(rid, ok, log, at)
                open(last_file, 'w').write(rid); report(rid, 'done' if ok else 'failed')
                bake.log('sent', rid, 'ok' if ok else 'failed')
        except RuntimeError as e:
            bake.log(str(e))
        time.sleep(a.every)

if __name__ == '__main__':
    try: main()
    except KeyboardInterrupt: pass
