"""Bakes on request, on a computer with a graphics card left to run on its own: every minute it
fetches a branch, and when the branch's bake-request.json carries a new id it renders what that
asks for and pushes the frames, as one commit with no history, to the branch bake-results.

Usage: py -3.12 -I watch.py [--branch NAME] [--every SECONDS] [--cpu]

Only the renderer (web/) and bake.json come from the branch, and they run inside the browser. The
Python that runs here (this file, bake.py, look.py, matte.py) is what this folder holds: a request cannot
change it; a git pull by hand can.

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
  {"id": "4", "data": ["matterhorn-bldstep.png"], "frames": [...]}"""
import argparse, glob, io, json, os, re, shutil, subprocess, sys, tarfile, time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)   # -I leaves this folder off the path; bake.py beside this file is ours
import bake

WORK = os.path.join(HERE, 'data', 'watch')
SRC = os.path.join(WORK, 'src')     # the branch's renderer and bake.json
OUT = os.path.join(WORK, 'out')     # what goes to bake-results
NAME = re.compile(r'^[A-Za-z0-9._-]{1,64}$')
FRAMES = re.compile(r'^[a-z0-9-]{1,40}(,[a-z0-9-]{1,40})*$')
RESULTS = 'bake-results'
DATA_BRANCH = 'bake-data'
DATA_NAME = re.compile(r'^[a-z0-9]+(-[a-z0-9]+)*\.(png|json|npz)$')

def git(*args, binary=False, env=None):
    r = subprocess.run(['git', *args], cwd=HERE, capture_output=True, env=env)
    if r.returncode: raise RuntimeError('git ' + ' '.join(args) + ': ' + r.stderr.decode(errors='replace').strip())
    return r.stdout if binary else r.stdout.decode().strip()

def request(ref):
    try: req = json.loads(git('show', ref + ':bake-request.json'))
    except (RuntimeError, ValueError): return None
    if not isinstance(req, dict) or not NAME.match(str(req.get('id', ''))): return None
    return req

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
           '--out', os.path.join(OUT, 'frames'), '--blender-src', os.path.join(SRC, 'blender')]
    exe = blender_exe()
    if exe: cmd += ['--blender-exe', exe]
    if b.get('draft'): cmd.append('--draft')
    if only: cmd += ['--only', only]
    r = subprocess.run(cmd, cwd=HERE, capture_output=True, text=True, timeout=4 * 3600)
    log.append(r.stdout + r.stderr)
    name = place + ('-draft' if b.get('draft') else '')
    renders = os.path.join(HERE, 'data', 'bake', name)
    # a draft is for looking at: its renders and their graded look; a full bake gives the app's frames
    if b.get('draft'):
        names = only.split(',') if only else [f[:-4] for f in os.listdir(renders) if f.endswith('.png') and '.' not in f[:-4]]
        for n in names:
            for src, dst in ((os.path.join(renders, n + '.png'), n + '.png'), (os.path.join(renders, 'real', n + '.png'), n + '.real.png')):
                if os.path.exists(src): shutil.copy(src, os.path.join(OUT, dst))
    return r.returncode == 0

def run_frames(frames, log):
    if not isinstance(frames, list) or not 0 < len(frames) <= 40: raise ValueError('1 to 40 frames')
    for f in frames:
        if not FRAMES.match(str(f.get('name', ''))) or not isinstance(f.get('query'), str) or len(f['query']) > 4000 or '\n' in f['query']:
            raise ValueError('bad frame ' + str(f.get('name')))
    bake.WEB = os.path.relpath(os.path.join(SRC, 'web'), HERE)
    servers = bake.serve([8765]); time.sleep(2)
    ok = True
    try:
        for f in frames:
            t = time.time()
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
    for f in frames:
        name, when = str(f.get('name', '')), str(f.get('time', ''))
        if not FRAMES.match(name) or when not in conf[place]['times']: raise ValueError('bad frame ' + name)
        tq = dict(kv.split('=', 1) for kv in conf[place]['times'][when].split('&'))
        cmd = [exe, '-b', '--factory-startup', '-P', os.path.join(SRC, 'blender', 'scene.py'), '--',
               prep, os.path.join(OUT, name + '.png'), '--data', data, '--tex', os.path.join(SRC, 'web', 'tex'), '--dem', q['dem'],
               '--sunaz', tq.get('sunaz', '165'), '--sunel', tq.get('sunel', '20'), '--haze', tq.get('haze', '0.6')]
        sb3 = os.path.join(data, q['dem'] + '-sb3.npz')
        if os.path.exists(sb3): cmd += ['--buildings', sb3]
        for k, kind in (('lights', float), ('moon', float)):
            if k in tq: cmd += ['--' + k, str(kind(tq[k]))]
        for k, kind in (('samples', int), ('scale', int), ('exposure', float), ('key', float), ('tsnow', int)):
            if k in f: cmd += ['--' + k, str(kind(f[k]))]
        if 'crop' in f:
            if not re.match(r'^\d+,\d+,\d+,\d+$', str(f['crop'])): raise ValueError('bad crop')
            cmd += ['--crop', str(f['crop'])]
        t = time.time()
        r = subprocess.run(cmd, cwd=HERE, capture_output=True, text=True, timeout=3 * 3600)
        text = '\n'.join(l for l in (r.stdout + r.stderr).splitlines() if not l.startswith('Fra:'))
        log.append(f'{name}: {"done" if r.returncode == 0 else "failed"} in {time.time() - t:.0f} s\n{text[-4000:]}')
        ok = ok and r.returncode == 0 and os.path.exists(os.path.join(OUT, name + '.png'))
        # the linear frame is for a look on this computer: too big to send
        exr = os.path.join(OUT, name + '.exr')
        if os.path.exists(exr): shutil.move(exr, os.path.join(WORK, name + '.exr'))
    return ok

def publish(rid, ok, log, ref):
    with open(os.path.join(OUT, 'result.json'), 'w') as f:
        json.dump({'id': rid, 'ok': ok, 'renderer_from': git('rev-parse', ref), 'log': ''.join(log)[-20000:]}, f, indent=1)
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
    a = ap.parse_args()
    bake.GPU = not a.cpu
    ref = 'refs/remotes/origin/' + a.branch
    os.makedirs(WORK, exist_ok=True)
    last_file = os.path.join(WORK, 'last')
    bake.log('watching', a.branch, '- Ctrl+C stops')
    while True:
        try:
            git('fetch', '-q', 'origin', '+refs/heads/' + a.branch + ':' + ref)
            req = request(ref)
            last = open(last_file).read().strip() if os.path.exists(last_file) else ''
            if req and req['id'] != last:
                rid = req['id']
                bake.log('request', rid)
                shutil.rmtree(OUT, ignore_errors=True); os.makedirs(OUT)
                log, ok = [], False
                try:
                    unpack(ref)
                    if 'data' in req: get_data(req['data'], log)
                    if 'bake' in req: ok = run_bake(req['bake'], log)
                    elif 'frames' in req: ok = run_frames(req['frames'], log)
                    elif 'blender' in req: ok = run_blender(req['blender'], log)
                    else: log.append('nothing asked')
                except (ValueError, RuntimeError, OSError, subprocess.TimeoutExpired) as e:
                    log.append('failed: ' + str(e))
                publish(rid, ok, log, ref)
                open(last_file, 'w').write(rid)
                bake.log('sent', rid, 'ok' if ok else 'failed')
        except RuntimeError as e:
            bake.log(str(e))
        time.sleep(a.every)

if __name__ == '__main__':
    try: main()
    except KeyboardInterrupt: pass
