"""Bakes on request, on a computer with a graphics card left to run on its own: every minute it
fetches a branch, and when the branch's bake-request.json carries a new id it renders what that
asks for and pushes the frames, as one commit with no history, to the branch bake-results.

Usage: py -3.12 -I watch.py [--branch NAME] [--every SECONDS] [--cpu]

Only the renderer (web/) and bake.json come from the branch, and they run inside the browser. The
Python that runs here (this file, bake.py, dusk.py) is what this folder holds: a request cannot
change it; a git pull by hand can.

A request is either a bake of a place, as bake.py does it:
  {"id": "1", "bake": {"place": "zermatt", "only": "day,night", "draft": true}}
or frames with their own queries, each saved as it comes from the renderer:
  {"id": "2", "frames": [{"name": "hotel-night", "query": "dem=matterhorn&w=480&h=800&..."}]}"""
import argparse, io, json, os, re, shutil, subprocess, sys, tarfile, time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)   # -I leaves this folder off the path; bake.py beside this file is ours
import bake

WORK = os.path.join(HERE, 'data', 'watch')
SRC = os.path.join(WORK, 'src')     # the branch's renderer and bake.json
OUT = os.path.join(WORK, 'out')     # what goes to bake-results
NAME = re.compile(r'^[A-Za-z0-9._-]{1,64}$')
FRAMES = re.compile(r'^[a-z0-9-]{1,40}(,[a-z0-9-]{1,40})*$')
RESULTS = 'bake-results'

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
    # the branch's web/ and bake.json only, and nothing that would land outside SRC
    shutil.rmtree(SRC, ignore_errors=True); os.makedirs(SRC)
    with tarfile.open(fileobj=io.BytesIO(git('archive', '--format=tar', ref, 'web', 'bake.json', binary=True))) as t:
        t.extractall(SRC, filter='data')

def run_bake(b, log):
    place, only = str(b.get('place', '')), str(b.get('only', ''))
    if place not in json.load(open(os.path.join(SRC, 'bake.json'))): raise ValueError('no place ' + place)
    if only and not FRAMES.match(only): raise ValueError('bad frame list')
    cmd = [sys.executable, '-I', os.path.join(HERE, 'bake.py'), place, *(['--gpu'] if bake.GPU else []),
           '--web', os.path.relpath(os.path.join(SRC, 'web'), HERE), '--config', os.path.join(SRC, 'bake.json'),
           '--out', os.path.join(OUT, 'frames')]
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
                    if 'bake' in req: ok = run_bake(req['bake'], log)
                    elif 'frames' in req: ok = run_frames(req['frames'], log)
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
