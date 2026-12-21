"""Photos for sfm.py from Wikimedia Commons: the full-size originals of a category's files under a free
licence, with where each was taken when Commons knows it.

Usage: py -3.12 -I commons.py OUT CATEGORY [CATEGORY ...] [--depth 1] [--min 2000] [--max 300]
  OUT       the folder: photos go to OUT/commons/, their authors and licences to OUT/sources.csv,
            the places they were taken from to OUT/refs.csv (sfm.py reads it)
  CATEGORY  e.g. "Monte Fitz Roy" (without "Category:")
  --depth   how deep into subcategories
  --min     the shortest long side taken, in pixels: smaller photos measure nothing at a distance
  --max     at most this many photos
Only photos under CC0, CC BY, CC BY-SA or in the public domain are taken; the photos are only measured
and never shipped, but sources.csv keeps each author and licence. Commons asks bots to go slowly:
one request at a time, and a pause when it says so."""
import argparse, csv, json, os, re, sys, time, urllib.error, urllib.parse, urllib.request

API = 'https://commons.wikimedia.org/w/api.php'
UA = 'mountains-wallpaper/1.0 (terrain photogrammetry)'
FREE = re.compile(r'^(cc0|cc[ -]by(-sa)?([ -][\d.]+)?|public domain|pd)', re.I)

def get(url, tries=6):
    for k in range(tries):
        try:
            return urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': UA}), timeout=60).read()
        except urllib.error.HTTPError as e:
            if e.code not in (429, 500, 502, 503, 504) or k == tries - 1: raise
            wait = int(e.headers.get('Retry-After') or 0) or 10 * 2 ** k
            print(f'  Commons says wait ({e.code}): {wait} s', flush=True); time.sleep(wait)

def api(**q):
    q.update(format='json', formatversion=2, maxlag=5)
    return json.loads(get(API + '?' + urllib.parse.urlencode(q)))

def members(cat, kind):
    q = dict(action='query', list='categorymembers', cmtitle='Category:' + cat, cmtype=kind, cmlimit=500)
    while True:
        r = api(**q)
        yield from (m['title'] for m in r['query']['categorymembers'])
        if 'continue' not in r: return
        q.update(r['continue'])

def plain(html):
    return re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', '', html or '')).strip()

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('out'); ap.add_argument('cats', nargs='+')
    ap.add_argument('--depth', type=int, default=1); ap.add_argument('--min', type=int, default=2000)
    ap.add_argument('--max', type=int, default=300)
    a = ap.parse_args()
    os.makedirs(os.path.join(a.out, 'commons'), exist_ok=True)
    files, seen, todo = [], set(), [(c, 0) for c in a.cats]
    while todo:
        cat, d = todo.pop(0)
        if cat in seen: continue
        seen.add(cat)
        files += [t for t in members(cat, 'file') if t not in files]
        if d < a.depth: todo += [(t.split(':', 1)[1], d + 1) for t in members(cat, 'subcat')]
    print(f'{len(files)} files in {len(seen)} categories', flush=True)

    src_path, ref_path = os.path.join(a.out, 'sources.csv'), os.path.join(a.out, 'refs.csv')
    have = {r[0] for r in csv.reader(open(src_path, encoding='utf-8'))} if os.path.exists(src_path) else set()
    src = open(src_path, 'a', newline='', encoding='utf-8'); sw = csv.writer(src)
    ref = open(ref_path, 'a', newline='', encoding='utf-8'); rw = csv.writer(ref)
    if not have: sw.writerow(['name', 'author', 'licence', 'page'])
    taken = len(have) - (1 if have else 0)
    for k in range(0, len(files), 50):
        if taken >= a.max: break
        r = api(action='query', titles='|'.join(files[k:k + 50]), prop='imageinfo|coordinates',
                iiprop='url|size|mime|extmetadata', coprop='type', coprimary='all')
        for p in r['query'].get('pages', []):
            if taken >= a.max: break
            ii = (p.get('imageinfo') or [{}])[0]
            meta = ii.get('extmetadata', {})
            lic = (meta.get('LicenseShortName') or {}).get('value', '')
            if ii.get('mime') != 'image/jpeg' or max(ii.get('width', 0), ii.get('height', 0)) < a.min or not FREE.match(lic):
                continue
            name = 'commons/' + re.sub(r'[^\w.-]', '_', p['title'].split(':', 1)[1])
            if name in have: continue
            try: body = get(ii['url'])
            except (urllib.error.URLError, TimeoutError) as e:
                print(f'  {name}: {e}', flush=True); continue
            open(os.path.join(a.out, name), 'wb').write(body)
            sw.writerow([name, plain((meta.get('Artist') or {}).get('value')), lic, ii.get('descriptionurl', '')]); src.flush()
            # Commons marks where the camera stood as the file's own place; an object's place is another kind
            cam = [c for c in p.get('coordinates', []) if c.get('type', 'camera') == 'camera' and c.get('primary', True)]
            if cam: rw.writerow([name, cam[0]['lat'], cam[0]['lon']]); ref.flush()
            taken += 1; have.add(name)
            print(f'{taken:4} {name}{"  (place known)" if cam else ""}', flush=True)
            time.sleep(1)
    print(f'{taken} photos in {a.out}')

if __name__ == '__main__':
    main()
