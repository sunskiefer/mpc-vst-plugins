#!/usr/bin/env python3
"""Build the catalog site prototype (v2 browse model) from catalog data.

Usage: build.py <data_dir> <shots_dir> <out_dir>
  data_dir may also hold counts.json, a snapshot of the community service's GET /api/counts
  (likes, Works for me, recent reports); without it the cards show no community counts.
  data_dir  holds catalog.json and catalog-closed.json (as published on the site)
  shots_dir holds one downloaded screenshot per plugin id (file named <id>)
  out_dir   receives browse.json and sheets/s<N>.jpg; copy index.html, app.js and
            app.css from this folder beside them.

browse.json is the "browse index" the plan proposes: one compact file that the site,
the Plugin Manager's web page and the MPC screen could all read.
"""
import hashlib
import json
import os
import re
import sys

try:
    from PIL import Image
except ImportError:   # the nightly build goes on without thumbnails (cards then show their art glyph)
    Image = None

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TW, TH, COLS, PER = 320, 200, 10, 100   # thumbnail size, sheet columns, thumbs per sheet (a card is up to 400 CSS px: 240 was visibly soft)
HERO_W = 960   # the detail page's picture: its own image, as the sheet's thumbnail is too small to fill the page
# The MPC Plugin Manager's pictures (3.0): per plugin two raw tiles it draws with no image decoder, tiles/<id>.<hash>.pmt (the hash names
# the bytes, so a changed screenshot is a new file) and tiles/index.json. A tile: "PMT1", width and height as 16-bit little endian, then
# width x height pixels of RGB565 little endian. The picture is cropped to 2:1 from the middle and scaled to the size.
TILE_S, TILE_L = (136, 68), (224, 112)


# the tip jars the catalog accepts (docs/CATALOG.md, `tip`): the same list the current site checks
TIP_RE = re.compile(r'^https://(ko-fi\.com|www\.buymeacoffee\.com|buymeacoffee\.com|github\.com/sponsors|www\.patreon\.com|patreon\.com|liberapay\.com|paypal\.me|www\.paypal\.me|opencollective\.com)/\S+$')


def download_options(p):
    """The zips a person can pick for a plugin's newest stable release, as the current site's Download menu offers them
    (tools/catalog_site/index.template.html, dlButtons): MPC OS 3.10.1 or later (the Akai SDK zip) first, then the older-OS builds by
    generation. [{url, main, sub, tip}]; empty when the release has no zip to offer."""
    vs = [x for x in p.get('versions', []) if not x.get('yanked')]
    v = next((x for x in vs if x.get('channel') == 'stable'), vs[0] if vs else None)
    if not v:
        return []
    devs = ['MPC Sample' for d in p.get('devices') or [] if d == 'mpc-sample']
    assets = v.get('assets') or {}
    gen1_only = p.get('source') == 'closed' and not v.get('gen2') and not v.get('gen2_only')
    closed = p.get('source') == 'closed'   # offered on MPC OS 3.10.1 or later only (docs/POLICY.md)
    opts = []
    if v.get('vst2') and assets.get('sdk'):
        opts.append({'url': assets['sdk']['url'], 'main': 'MPC OS 3.10.1 or later',
                     'sub': 'Gen2 MPCs only (Live III, One G2, Key G2, XL)' if v.get('gen2_only') else 'Gen1 MPCs and the Force only' if gen1_only else 'All MPCs',
                     'tip': 'Unzip and copy the folder into VST2 Plugins on a drive, then restart MPC. Not needed with the Plugin Manager.'})
    if closed:
        return opts
    if not v.get('gen2_only') and not devs and v.get('url'):
        opts.append({'url': v['url'], 'main': 'Gen1, MPC OS 3.10 or earlier', 'sub': 'Live, Live II, One, X, Key 61/37, Force',
                     'tip': 'MPC Live/One/X/Key and Force (32-bit ARM)'})
    if v.get('gen2') and assets.get('aarch64'):
        opts.append({'url': assets['aarch64']['url'], 'main': (', '.join(devs) if devs else 'Gen2') + ', MPC OS 3.10 or earlier',
                     'sub': '' if devs else 'Live III, One G2, Key G2, XL',
                     'tip': ('For the %s (aarch64)' % ' and '.join(devs)) if devs else 'Gen2 MPC devices (aarch64, MPC OS 3.x)'})
    return opts


def notes_of(md, limit=4000):
    text = (md or '').strip()
    return text if len(text) <= limit else text[:limit].rsplit('\n', 1)[0] + '\n…'


def tile_bytes(im, size):
    """One picture as a PMT1 tile of the given (w, h): cropped to 2:1 from the middle, scaled, RGB565."""
    w, h = size
    im = im.convert('RGB')
    iw, ih = im.size
    if iw > 2 * ih:
        x = (iw - 2 * ih) // 2
        im = im.crop((x, 0, x + 2 * ih, ih))
    else:
        y = (ih - iw // 2) // 2
        im = im.crop((0, y, iw, y + iw // 2))
    im = im.resize((w, h), Image.LANCZOS)
    out = bytearray(b'PMT1' + w.to_bytes(2, 'little') + h.to_bytes(2, 'little'))
    for r, g, b in im.getdata():
        v = (r >> 3) << 11 | (g >> 2) << 5 | (b >> 3)
        out += v.to_bytes(2, 'little')
    return bytes(out)


def write_tiles(out, thumbs):
    """tiles/<id>.<hash>.pmt (small and large) for every screenshot, and tiles/index.json {id: [small hash, large hash]}. A screenshot that
    cannot be read is left out (the Manager shows initials). -> the index."""
    os.makedirs(os.path.join(out, 'tiles'), exist_ok=True)
    index = {}
    for path in thumbs:
        pid = os.path.basename(path)
        try:
            im = Image.open(path)
            im.load()
            names = []
            for size, ext in ((TILE_S, 's'), (TILE_L, 'l')):
                data = tile_bytes(im, size)
                h = hashlib.sha256(data).hexdigest()[:12]
                with open(os.path.join(out, 'tiles', '%s.%s.%s.pmt' % (pid, ext, h)), 'wb') as f:
                    f.write(data)
                names.append(h)
            index[pid] = names
        except Exception as ex:   # noqa: BLE001  one bad image never stops the build
            print('warning: tile of %s: %s' % (pid, ex), file=sys.stderr)
    with open(os.path.join(out, 'tiles', 'index.json'), 'w') as f:
        json.dump({'format': 'PMT1', 'small': list(TILE_S), 'large': list(TILE_L), 'tiles': index}, f, separators=(',', ':'), sort_keys=True)
    return index


def main(data, shots, out, extra=None):
    cat = json.load(open(os.path.join(data, 'catalog.json')))
    closed = json.load(open(os.path.join(data, 'catalog-closed.json')))
    styles = json.load(open(os.path.join(REPO, 'catalog/styles.json')))['styles']
    tags = json.load(open(os.path.join(REPO, 'catalog/tags.json')))['groups']
    os.makedirs(os.path.join(out, 'sheets'), exist_ok=True)
    cpath = os.path.join(data, 'counts.json')
    counts = json.load(open(cpath)).get('counts', {}) if os.path.exists(cpath) else {}

    entries, thumbs = [], []
    for src, plugins in (('open', cat['plugins']), ('closed', closed['plugins'])):
        for p in plugins:
            if not p.get('versions'):
                continue
            v = p['versions'][0]
            kind = 'midi' if p.get('role') == 'midi' else p['kind']
            c = counts.get(p['id'], {})
            shot = os.path.join(shots, p['id'])
            ti = -1
            if os.path.exists(shot):
                ti = len(thumbs)
                thumbs.append(shot)
            entries.append({
                'id': p['id'], 'n': p['name'], 'a': p['author'], 'k': kind, 'st': p['style'],
                'tg': p.get('tags', []), 'sum': p.get('summary', ''), 'src': p.get('source') or src,
                'tier': p.get('tier', 'listed'), 'vo': p.get('verified_on', []), 'bm': p.get('bar_missing', []),
                'dl': p.get('downloads', 0), 'up': p.get('updated'), 'ad': p.get('added'),
                'ver': p.get('latest'), 'g2': bool(v.get('gen2')),
                'cpu': (v.get('cpu') or {}).get('verdict'),
                'iss': (p.get('maintenance') or {}).get('open_issues', 0),
                'arch': (p.get('maintenance') or {}).get('archived', False),
                'dev': p.get('devices') or [], 'col': p.get('collection'), 'ft': bool(p.get('featured')),
                'tip': p['tip'] if isinstance(p.get('tip'), str) and TIP_RE.match(p['tip']) else '',
                'lic': p.get('license'), 'repo': p.get('repo'), 'min_os': p.get('min_os'),
                'notes': notes_of(v.get('notes')), 'url': v.get('url'), 'dl_opts': download_options(p),
                'lk': c.get('likes', 0), 'wf': c.get('working', 0), 'rc': c.get('recent', 0), 'rl': c.get('recent_likes', 0),
                'wfv': (c.get('versions') or {}).get(p.get('latest') or '', 0),
                'hist': [{'v': x.get('version'), 'd': x.get('date'), 'dl': x.get('downloads', 0)}
                         for x in p['versions'][:6]],
                't': ti,
            })
            if src == 'closed' and v.get('flags'):   # risky calls found in the binary: shown, not reviewed (docs/POLICY.md)
                entries[-1]['fl'] = v['flags']

    # Sprite sheets: thumbnails letterboxed on the MPC screen's near-black.
    if Image is None:
        for en in entries:
            en['t'] = -1
        thumbs = []
    for s in range(0, len(thumbs), PER):
        chunk = thumbs[s:s + PER]
        rows = (len(chunk) + COLS - 1) // COLS
        sheet = Image.new('RGB', (COLS * TW, rows * TH), (24, 25, 28))
        for i, path in enumerate(chunk):
            try:
                im = Image.open(path).convert('RGB')
            except Exception:
                continue
            im.thumbnail((TW, TH), Image.LANCZOS)
            x = (i % COLS) * TW + (TW - im.width) // 2
            y = (i // COLS) * TH + (TH - im.height) // 2
            sheet.paste(im, (x, y))
        sheet.save(os.path.join(out, 'sheets', 's%d.jpg' % (s // PER)), quality=80, optimize=True)

    # The detail page's picture: one WebP per screenshot, HERO_W wide at most (a few tens of KB each), loaded only when a plugin is opened.
    if Image is not None:
        os.makedirs(os.path.join(out, 'shots'), exist_ok=True)
        for path in thumbs:
            try:
                im = Image.open(path).convert('RGB')
                im.thumbnail((HERO_W, HERO_W * 5 // 8), Image.LANCZOS)
                im.save(os.path.join(out, 'shots', os.path.basename(path) + '.webp'), 'WEBP', quality=80, method=4)
            except Exception as ex:   # noqa: BLE001  the sheet still shows the plugin
                print('warning: detail picture of %s: %s' % (os.path.basename(path), ex), file=sys.stderr)

    # Tiles for the Plugin Manager also cover its Apps and Controllers cards; the page's own sheets and pictures stay plugins only.
    have = {os.path.basename(t) for t in thumbs}
    others = [os.path.join(shots, x['id']) for k in ('systems', 'controllers') for x in (extra or {}).get(k, [])
              if x['id'] not in have and os.path.exists(os.path.join(shots, x['id']))]
    tiles = write_tiles(out, thumbs + others) if Image is not None else {}

    index = {
        'generated': cat.get('generated'),
        'counts': bool(counts),
        'thumb': {'w': TW, 'h': TH, 'cols': COLS, 'per': PER},
        'bar': cat.get('bar', {}),
        'styles': {k: [{'id': x['id'], 'label': x['label']} for x in v] for k, v in styles.items()},
        'tagGroups': [{'id': g['id'], 'label': g['label'], 'tags': g['tags']} for g in tags],
        'collections': [{k: c[k] for k in ('id', 'title', 'author', 'summary', 'members', 'downloads',
                                           'updated', 'added', 'tier')} | {'repo': c.get('repo')} for c in cat.get('collections', [])],
        'entries': entries,
    }
    index.update(extra or {})   # support (the funding goal) and pages (the guides), from tools/catalog_browse.py
    with open(os.path.join(out, 'browse.json'), 'w') as f:
        json.dump(index, f, separators=(',', ':'), ensure_ascii=False)
    print(len(entries), 'entries,', len(thumbs), 'thumbs,', len(tiles), 'tiles,', (len(thumbs) + PER - 1) // PER, 'sheets')


if __name__ == '__main__':
    main(*sys.argv[1:4])
