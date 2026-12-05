#!/usr/bin/env python3
"""PDF Go Live kit: what changed between two revisions of the same document.

Used by build.py when it is given --compare=<previous workdir>. The previous workdir needs only
site/data.json and site/p/NN.jpg from an earlier build (the "compare pack"); it can be the folder of
an earlier run, or those files fetched back from a published artifact.

Text pages: paragraphs are matched in order and marked added, changed (with the old wording) or removed.
Drawing sheets: sheets are matched by sheet number; each pair is aligned and compared pixel by pixel,
and the result is a transparent overlay (red removed, green added) plus a box around each changed area.
Writes site/d/NN.png (overlays) and site/o/NN.jpg (the previous sheet, for before and after).
Needs numpy, scipy and Pillow.
"""
import os, re, json, difflib
from PIL import Image

norm = lambda s: re.sub(r'[^a-z0-9]+', ' ', (s or '').lower()).strip()

def word_diff(old, new):
    """The words that went and the words that came, as two short strings."""
    a, b = old.split(), new.split(); went, came = [], []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if op in ('replace', 'delete'): went.append(' '.join(a[i1:i2]))
        if op in ('replace', 'insert'): came.append(' '.join(b[j1:j2]))
    return ' … '.join(went)[:200], ' … '.join(came)[:200]

def text_changes(old_pages, new_pages):
    """Paragraph-level differences across all text pages, in reading order."""
    ob = [(pg['n'], i, b) for pg in old_pages for i, b in enumerate(pg['blocks']) if not (b.get('role') or '').startswith('title') and len(norm(b['t'])) > 2]
    nb = [(pg['n'], i, b) for pg in new_pages for i, b in enumerate(pg['blocks']) if not (b.get('role') or '').startswith('title') and len(norm(b['t'])) > 2]
    sm = difflib.SequenceMatcher(None, [norm(x[2]['t']) for x in ob], [norm(x[2]['t']) for x in nb], autojunk=False)
    out = []
    def removed_at(j, olds):
        """A removed paragraph is shown as a red bar just above the paragraph that now follows it."""
        if not olds: return
        n, i, b = nb[j] if j < len(nb) else nb[-1]
        r = [b['r'][0], max(0, b['r'][1] - 1.6), b['r'][2], 1.4]
        txt = ' '.join(x[2]['t'] for x in olds)
        out.append({'p': n, 'r': r, 'kind': 'removed', 'bar': True, 'label': 'Removed: ' + (txt[:90] + ('…' if len(txt) > 90 else '')), 'old': txt[:1200], 'new': ''})
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        if op == 'equal': continue
        olds, news = ob[i1:i2], nb[j1:j2]
        if op == 'replace':
            pairs = []; used = set()
            for jj, (n, i, b) in enumerate(news):
                best = max(((difflib.SequenceMatcher(None, norm(o[2]['t']), norm(b['t'])).ratio(), k) for k, o in enumerate(olds) if k not in used), default=(0, -1))
                if best[0] >= 0.5: used.add(best[1]); pairs.append((jj, best[1]))
            paired = dict(pairs)
            for jj, (n, i, b) in enumerate(news):
                if jj in paired:
                    o = olds[paired[jj]][2]; went, came = word_diff(o['t'], b['t'])
                    out.append({'p': n, 'r': b['r'], 'b': f'{n}:{i}', 'bar': True, 'kind': 'changed', 'label': ('Changed: ' + (f'{went} → {came}' if went and came and len(went) + len(came) < 90 else (came or went)))[:110], 'old': o['t'][:1200], 'new': b['t'][:1200], 'went': went, 'came': came})
                else: out.append({'p': n, 'r': b['r'], 'b': f'{n}:{i}', 'bar': True, 'kind': 'added', 'label': 'Added: ' + b['t'][:90], 'old': '', 'new': b['t'][:1200]})
            gone = [o for k, o in enumerate(olds) if k not in used]
            removed_at(j1 + len(news) if j2 < len(nb) else len(nb) - 1, gone) if gone else None
        elif op == 'insert':
            for n, i, b in news: out.append({'p': n, 'r': b['r'], 'b': f'{n}:{i}', 'bar': True, 'kind': 'added', 'label': 'Added: ' + b['t'][:90], 'old': '', 'new': b['t'][:1200]})
        elif op == 'delete': removed_at(j1, olds)
    return out

def sheet_changes(old_site, new_site, on, nn, new_pg, old_pg):
    """Pixel comparison of two revisions of one sheet. Returns change boxes and writes the overlay."""
    import numpy as np
    from scipy import ndimage
    A = Image.open(f'{old_site}/p/{on:02d}.jpg').convert('L'); B = Image.open(f'{new_site}/p/{nn:02d}.jpg').convert('L')
    if A.size != B.size: A = A.resize(B.size, Image.LANCZOS)
    a = np.asarray(A, dtype=np.float32); b = np.asarray(B, dtype=np.float32)
    scanned = bool(old_pg.get('ocr') or new_pg.get('ocr'))
    if scanned:  # a scan is usually turned a fraction of a degree: find the turn that makes the linework overlap best
        k = 4; sb_ = (b[::k, ::k] < 170)
        def score(deg):
            ra = ndimage.rotate(a[::k, ::k], deg, reshape=False, order=0, cval=255) < 170
            return (ndimage.binary_dilation(ra, iterations=1) & sb_).sum() / max(1, ra.sum())
        best = max((score(d / 10), d / 10) for d in range(-12, 13))[1]
        best = max((score(best + d / 50), best + d / 50) for d in range(-5, 6))[1]
        if abs(best) > 0.01 and score(best) > score(0) + 0.03: a = ndimage.rotate(a, best, reshape=False, order=1, cval=255)
    # align the previous sheet to the new one (a rescanned sheet sits a few pixels off): phase correlation on a reduced image
    k = 4; sa = a[::k, ::k]; sb = b[::k, ::k]
    F = np.fft.fft2(255 - sa) * np.conj(np.fft.fft2(255 - sb)); R = np.fft.ifft2(F / (np.abs(F) + 1e-6)).real
    dy, dx = np.unravel_index(np.argmax(R), R.shape)
    if dy > sa.shape[0] // 2: dy -= sa.shape[0]
    if dx > sa.shape[1] // 2: dx -= sa.shape[1]
    dy, dx = -dy * k, -dx * k
    if abs(dy) < 60 and abs(dx) < 60: a = ndimage.shift(a, (dy, dx), order=0, mode='constant', cval=255)
    ia = a < 170; ib = b < 170
    grow = lambda m, r: ndimage.binary_dilation(m, iterations=r)
    tol = 4 if scanned else 2
    gone = ia & ~grow(ib, tol); came = ib & ~grow(ia, tol)
    h, w = b.shape; ov = np.zeros((h, w, 4), dtype=np.uint8)
    ov[grow(gone, 1)] = (226, 40, 40, 230); ov[grow(came, 1)] = (30, 150, 70, 230)
    boxes = []
    lab, n = ndimage.label(grow(gone | came, max(6, w // 220)))
    for i, sl in enumerate(ndimage.find_objects(lab), start=1):
        if sl is None: continue
        region = lab[sl] == i; g = (gone[sl] & region).sum(); c = (came[sl] & region).sum()
        if g + c < max(30, (w * h) // 400000): continue  # specks and scan noise
        y0, y1, x0, x1 = sl[0].start, sl[0].stop, sl[1].start, sl[1].stop
        kind = 'changed' if g and c and min(g, c) > 0.15 * max(g, c) else ('removed' if g > c else 'added')
        boxes.append({'r': [round(x0 / w * 100 - 0.8, 2), round(y0 / h * 100 - 0.8, 2), round((x1 - x0) / w * 100 + 1.6, 2), round((y1 - y0) / h * 100 + 1.6, 2)], 'kind': kind, 'px': int(g + c)})
    if boxes:
        os.makedirs(f'{new_site}/d', exist_ok=True); os.makedirs(f'{new_site}/o', exist_ok=True)
        Image.fromarray(ov, 'RGBA').save(f'{new_site}/d/{nn:02d}.png', optimize=True)
        A.convert('RGB').save(f'{new_site}/o/{nn:02d}.jpg', quality=75)
    return boxes

def near_text(pg, r):
    """The words closest to a changed area, to name it in the list."""
    cx, cy = r[0] + r[2] / 2, r[1] + r[3] / 2; best = None
    for b in pg['blocks']:
        if (b.get('role') or '').startswith('title'): continue
        bx, by = b['r'][0] + b['r'][2] / 2, b['r'][1] + b['r'][3] / 2
        inside = r[0] <= bx <= r[0] + r[2] and r[1] <= by <= r[1] + r[3]
        d = 0 if inside else ((bx - cx) ** 2 + (by - cy) ** 2) ** 0.5
        if d < 12 and (best is None or d < best[0]): best = (d, b['t'])
    return best[1][:60] if best else ''

def compare(old_work, new_work, new_pages):
    """All changes between the previous build in old_work and the new pages (data.json records)."""
    old_site = f'{old_work}/site'; new_site = f'{new_work}/site'
    old = json.load(open(f'{old_site}/data.json', encoding='utf-8'))
    for sub in ('d', 'o'):
        if os.path.isdir(f'{new_site}/{sub}'):
            for f in os.listdir(f'{new_site}/{sub}'): os.remove(f'{new_site}/{sub}/{f}')
    changes = []
    ot = [p for p in old if p.get('kind') != 'drawing']; nt_ = [p for p in new_pages if p.get('kind') != 'drawing']
    if ot and nt_: changes += text_changes(ot, nt_)
    od = {p['sheet']['num']: p for p in old if p.get('kind') == 'drawing' and p.get('sheet', {}).get('num')}
    nd = {p['sheet']['num']: p for p in new_pages if p.get('kind') == 'drawing' and p.get('sheet', {}).get('num')}
    overlays = set(); added_sheets = []; removed_sheets = []
    for num, np_ in nd.items():
        if num not in od: added_sheets.append([np_['n'], num]); changes.append({'p': np_['n'], 'r': None, 'kind': 'added', 'label': f'New sheet {num}'}); continue
        op = od[num]; boxes = sheet_changes(old_site, new_site, op['n'], np_['n'], np_, op)
        if boxes: overlays.add(np_['n'])
        orev, nrev = op.get('sheet', {}).get('rev', ''), np_.get('sheet', {}).get('rev', '')
        for bx in sorted(boxes, key=lambda x: -x['px'])[:12]:
            what = near_text(np_, bx['r']) or near_text(op, bx['r'])
            changes.append({'p': np_['n'], 'r': bx['r'], 'kind': bx['kind'], 'label': f"{num}: {'drawn' if bx['kind'] == 'added' else 'removed' if bx['kind'] == 'removed' else 'changed'} near {what}" if what else f"{num}: {bx['kind']} area", 'sheet': num})
        # the words on the sheet too: notes and the revision table
        for c in text_changes([op], [np_]):
            c['label'] = f'{num}: ' + c['label']; c['sheet'] = num; changes.append(c)
        if orev and nrev and orev != nrev: changes.append({'p': np_['n'], 'r': None, 'kind': 'changed', 'label': f'{num}: revision {orev} → {nrev}', 'sheet': num})
    for num, op in od.items():
        if num not in nd: removed_sheets.append(num); changes.append({'p': 1, 'r': None, 'kind': 'removed', 'label': f'Sheet {num} is no longer in the set'})
    changes.sort(key=lambda c: (c['p'], (c['r'] or [0, 0])[1]))
    return changes, overlays, added_sheets, removed_sheets
