"""Keeps watch.py going: pulls the branch, starts it, and does both again when the branch has moved on or
the watcher fell over. Ctrl+C stops both. On Windows a double click on keep.cmd starts this.

It runs whatever the branch holds, with this computer's rights, and nobody looks at it first: for a
branch only its owner can push to.

Usage: py -3.12 -I keep.py [--branch NAME] [watch.py's options]"""
import os, subprocess, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))

def main():
    rest = sys.argv[1:]
    branch = rest[rest.index('--branch') + 1] if '--branch' in rest else 'ccr-219d86be-hura8c'
    while True:
        # never over changes made here: a pull that can't simply move ahead is left to its owner
        pulled = subprocess.run(['git', 'pull', '--ff-only', 'origin', branch], cwd=HERE).returncode == 0
        if not pulled: print('could not pull: working with what is here', flush=True)
        code = subprocess.run([sys.executable, '-I', os.path.join(HERE, 'watch.py'), *(['--renew'] if pulled else []), *rest], cwd=HERE).returncode
        if code != 3:
            if code == 0: return   # stopped by hand
            print('the watcher ended with', code, '- again in half a minute', flush=True); time.sleep(30)

if __name__ == '__main__':
    try: main()
    except KeyboardInterrupt: pass
