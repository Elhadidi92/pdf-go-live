#!/usr/bin/env python3
"""Living PDF kit, step 1: turn a PDF into page images plus a map of where every word sits.

Usage: python3 -I extract.py <file.pdf> <workdir> [auto|poppler|mupdf] [--pages=A-B] [--lang=eng] [--budget=SECONDS] [--split=auto|always|never]
Uses the poppler tools when they are installed, otherwise the PyMuPDF library (pip install pymupdf).
--pages keeps only that range of PDF pages (for one appendix of a long document).
A page with no text layer (a scan) is read with the tesseract OCR program when it is installed;
--lang sets its language, for example --lang=ara+eng. OCR is slow, so finished pages are kept in
<workdir>/ocr and never read twice. With --budget the script stops starting new OCR after that many
seconds and ends with a line starting "PARTIAL": run the same command again to carry on.
Drawing sheets (a frame and a title block) are recognised and get a sharp deep-zoom image; two-page
spreads are split only when nothing crosses the fold (--split overrides); ruled tables are read cell by cell.
Writes  <workdir>/site/p/NN.jpg   page images (spreads are split into single pages)
        <workdir>/site/z/NN.jpg   deep-zoom images, drawing sheets only
        <workdir>/text/tb-NN.jpg  the title-block corner of each drawing sheet, for reading
        <workdir>/site/t/NN.jpg   thumbnails for the wall view
        <workdir>/raw.json        blocks, lines and words per page, in PDF points
        <workdir>/text/NN.txt     the text of each page, one block per line, as "[page:index] text"
"""
import sys, os, re, json, subprocess, collections, shutil, time
import xml.etree.ElementTree as ET
from PIL import Image
NS = '{http://www.w3.org/1999/xhtml}'

def run(*a):
    return subprocess.run(a, check=True, capture_output=True, text=True).stdout

def pages_poppler(pdf, work, first=1, last=10**9):
    """Each PDF page as (width, height, image, blocks), using the poppler command-line tools."""
    run('pdftotext', '-bbox-layout', '-f', str(first), *(['-l', str(last)] if last < 10**9 else []), pdf, f'{work}/bbox.html')
    raw = open(f'{work}/bbox.html', encoding='utf-8', errors='replace').read()
    raw = re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ufffd]', '', raw)
    for pi, pg in enumerate(ET.fromstring(raw).iter(NS + 'page'), start=first):
        subprocess.run(['pdftoppm', '-r', '144', '-jpeg', '-jpegopt', 'quality=82', '-f', str(pi), '-l', str(pi), '-singlefile', pdf, f'{work}/_pg'], check=True)
        im = Image.open(f'{work}/_pg.jpg').convert('RGB')
        blocks = []
        for bl in pg.iter(NS + 'block'):
            lines = []
            for ln in bl.iter(NS + 'line'):
                ws = [{'t': w.text or '', 'x0': float(w.get('xMin')), 'y0': float(w.get('yMin')), 'x1': float(w.get('xMax')), 'y1': float(w.get('yMax'))} for w in ln.iter(NS + 'word') if (w.text or '').strip()]
                if ws: lines.append({'x0': float(ln.get('xMin')), 'y0': float(ln.get('yMin')), 'x1': float(ln.get('xMax')), 'y1': float(ln.get('yMax')), 'w': ws})
            if lines: blocks.append({'x0': float(bl.get('xMin')), 'y0': float(bl.get('yMin')), 'x1': float(bl.get('xMax')), 'y1': float(bl.get('yMax')), 'lines': lines})
        yield pi, float(pg.get('width')), float(pg.get('height')), im, blocks

def pages_mupdf(pdf, work, first=1, last=10**9):
    """The same, using the PyMuPDF library alone. For machines without poppler."""
    import pymupdf
    for page in pymupdf.open(pdf):
        if not (first <= page.number + 1 <= last): continue
        pix = page.get_pixmap(dpi=144, alpha=False)
        im = Image.frombytes('RGB', (pix.width, pix.height), pix.samples)
        groups = collections.OrderedDict()
        for x0, y0, x1, y1, word, bno, lno, wno in page.get_text('words', sort=False):
            if word.strip(): groups.setdefault(bno, collections.OrderedDict()).setdefault(lno, []).append({'t': word, 'x0': x0, 'y0': y0, 'x1': x1, 'y1': y1})
        blocks = []
        for lines in groups.values():
            parts = [row for col in split_gutters([ws for ws in lines.values()]) for row in split_rows(col)]
            blocks.extend(sorted(parts, key=lambda p: (round(p['y0'] / 4), p['x0'])))
        yield page.number + 1, page.rect.width, page.rect.height, im, blocks

def mk_block(lines):
    ls = [{'x0': min(w['x0'] for w in ws), 'y0': min(w['y0'] for w in ws), 'x1': max(w['x1'] for w in ws), 'y1': max(w['y1'] for w in ws), 'w': ws} for ws in lines if ws]
    for l in ls:  # OCR words carry the text size tesseract measured; glyph boxes alone are too uneven to tell a heading
        if 'sz' in l['w'][0]: l['sz'] = sorted(w['sz'] for w in l['w'])[len(l['w']) // 2]
    return {'x0': min(l['x0'] for l in ls), 'y0': min(l['y0'] for l in ls), 'x1': max(l['x1'] for l in ls), 'y1': max(l['y1'] for l in ls), 'lines': ls}

def split_rows(block, tol=0.12, by_gap=True):
    """PyMuPDF sometimes joins a paragraph and the heading under it. Split a block between two lines when
    the text size changes, or when the space between them is clearly wider than the block's normal leading."""
    ls = sorted(block['lines'], key=lambda l: (l['y0'], l['x0']))
    rows = []  # visual rows: lines that share a baseline stay together
    for l in ls:
        if rows and l['y0'] < rows[-1]['y1'] - 0.5 * (l['y1'] - l['y0']): rows[-1]['ls'].append(l); rows[-1]['y1'] = max(rows[-1]['y1'], l['y1'])
        else: rows.append({'y0': l['y0'], 'y1': l['y1'], 'ls': [l]})
    if len(rows) < 2: return [block]
    hs = [max(l.get('sz', 0) for l in r['ls']) or r['y1'] - r['y0'] for r in rows]; gaps = [rows[i + 1]['y0'] - rows[i]['y1'] for i in range(len(rows) - 1)]
    base = min(gaps); out = [[rows[0]]]
    for i in range(1, len(rows)):
        h = max(hs[i], hs[i - 1])
        if abs(hs[i] - hs[i - 1]) > tol * h or (by_gap and gaps[i - 1] > base + 0.35 * h): out.append([])
        out[-1].append(rows[i])
    if len(out) == 1: return [block]
    return [mk_block([l['w'] for r in grp for l in r['ls']]) for grp in out]

def split_clauses(block):
    """OCR tends to run short numbered clauses together. Start a new block at each line that opens with a clause number like 14.3."""
    out = [[]]
    for l in sorted(block['lines'], key=lambda l: (l['y0'], l['x0'])):
        if out[-1] and re.fullmatch(r'\d{1,3}(\.\d{1,3}){1,3}\.?', l['w'][0]['t']): out.append([])
        out[-1].append(l['w'])
    return [block] if len(out) == 1 else [mk_block(g) for g in out]

def split_gutters(lines, gap=9.0):
    """PyMuPDF often returns a table row (label and cell) as one block. Split a block wherever an
    empty vertical gutter runs through all of its lines, so a label becomes a block of its own."""
    words = sorted((w for ws in lines for w in ws), key=lambda w: w['x0'])
    if len(words) < 2: return [mk_block(lines)]
    reach = words[0]['x1']
    for w in words[1:]:
        if w['x0'] - reach >= gap:
            cut = (reach + w['x0']) / 2
            left = [[x for x in ws if x['x1'] <= cut] for ws in lines]; right = [[x for x in ws if x['x0'] >= cut] for ws in lines]
            return [mk_block([l for l in left if l])] + split_gutters([r for r in right if r], gap)
        reach = max(reach, w['x1'])
    return [mk_block(lines)]

def ocr_prepare(im, path):
    """Save the page as a grey image for tesseract; returns the enlargement used."""
    iw, ih = im.size; k = 1.5 if iw < 2200 else 1.0
    (im.resize((round(iw * k), round(ih * k)), Image.LANCZOS) if k != 1.0 else im).convert('L').save(path)
    return k

def ocr_read(path, cache, iw, ih, k, W, H, lang):
    """Read one prepared page with tesseract and keep the result in the cache file. Runs in a worker thread."""
    env = dict(os.environ, OMP_THREAD_LIMIT='1')
    hocr = subprocess.run(['tesseract', path, 'stdout', '-l', lang, '--psm', '3', 'hocr'], check=True, capture_output=True, text=True, encoding='utf-8', errors='replace', env=env).stdout
    blocks = ocr_parse(hocr, iw, ih, k, W, H)
    tmp = cache + '.tmp'
    json.dump(blocks, open(tmp, 'w', encoding='utf-8'), ensure_ascii=False); os.replace(tmp, cache)
    try: os.remove(path)
    except OSError: pass
    return blocks

def ocr_parse(hocr, iw, ih, k, W, H):
    hocr = re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ufffd]', '', hocr); hocr = re.sub(r'<!DOCTYPE[^>]*>', '', hocr)
    sx = W / (iw * k); sy = H / (ih * k); blocks = []
    num = lambda title, key: [float(v) for v in re.search(key + r'((?:\s+-?[\d.]+)+)', title).group(1).split()]
    for par in ET.fromstring(hocr).iter(NS + 'p'):
        lines = []
        for ln in par.iter(NS + 'span'):
            title = ln.get('title') or ''
            if 'x_size' not in title: continue
            sz = num(title, 'x_size')[0] * sy; ws = []
            for w in ln.iter(NS + 'span'):
                t = ''.join(w.itertext()).strip(); wt = w.get('title') or ''
                if 'ocrx_word' not in (w.get('class') or '') or not t or 'bbox' not in wt: continue
                if 'x_wconf' in wt and num(wt, 'x_wconf')[0] < 25: continue
                x0, y0, x1, y1 = num(wt, 'bbox')[:4]
                ws.append({'t': t, 'x0': x0 * sx, 'y0': y0 * sy, 'x1': x1 * sx, 'y1': y1 * sy, 'sz': sz})
            if ws: lines.append(ws)
        if not lines: continue
        parts = [cl for col in split_gutters(lines, gap=14.0) for row in split_rows(col, tol=0.18, by_gap=False) for cl in split_clauses(row)]
        blocks.extend(sorted(parts, key=lambda p: (round(p['y0'] / 4), p['x0'])))
    return blocks

def pick_engine(want):
    if want in ('auto', 'poppler') and shutil.which('pdftotext') and shutil.which('pdftoppm'): return 'poppler', pages_poppler
    if want in ('auto', 'mupdf'):
        try:
            import pymupdf  # noqa: F401
            return 'mupdf', pages_mupdf
        except ImportError: pass
    sys.exit('No PDF engine found. Install one: "pip install pymupdf", or the poppler tools (pdftotext, pdftoppm).')


# ---- what kind of page is this? -----------------------------------------------------------------
TB_LABELS = {'DRAWING', 'DWG', 'SHEET', 'REV', 'REVISION', 'SCALE', 'TITLE', 'PROJECT', 'CLIENT', 'DRAWN', 'CHECKED', 'APPROVED', 'DATE', 'NO', 'NUMBER', 'STATUS', 'SUITABILITY'}

def page_signals(W, H, im, blocks):
    """Cheap measurements that tell a drawing sheet, a two-page spread and an ordinary page apart."""
    import numpy as np
    small = im.convert('L').resize((480, max(1, round(480 * im.size[1] / im.size[0]))))
    a = np.asarray(small, dtype=np.int16); h, w = a.shape; bg = int(np.median(a))
    ink = np.abs(a - bg) > 40
    # a scanned sheet is slightly skewed, so a frame line wanders over a few pixel rows: thicken before measuring
    tall = ink.copy(); wide = ink.copy()
    for d in (1, 2, 3):
        tall[d:] |= ink[:-d]; tall[:-d] |= ink[d:]; wide[:, d:] |= ink[:, :-d]; wide[:, :-d] |= ink[:, d:]
    rows = tall.mean(axis=1); cols = wide.mean(axis=0)
    band = lambda v, lo, hi: bool((v[int(lo * len(v)):max(int(lo * len(v)) + 1, int(hi * len(v)))] > 0.75).any())
    frame = (band(rows, 0, 0.1) or band(rows, 0.9, 1)) and (band(cols, 0, 0.1) or band(cols, 0.9, 1))
    # ink crosses the fold only where it runs on both sides of the centre line (a colour change at the fold does not)
    # a line crossing the fold is a thin dark run that continues on both sides of the centre; a colour change at the fold is not
    def thin(col):
        v = a[:, col]; up = np.r_[v[2:], v[-2:]]; dn = np.r_[v[:2], v[:-2]]
        return v < np.minimum(up, dn) - 30
    c = w // 2; centre = float((thin(c - 3) & thin(c) & thin(c + 3)).mean())
    words = [wd for b in blocks for l in b['lines'] for wd in l['w']]
    tb = {re.sub(r'[^A-Z]', '', wd['t']) for wd in words if wd['x0'] > W * 0.45 and wd['y0'] > H * 0.5 and wd['t'].isupper()} & TB_LABELS
    lines = [l for b in blocks for l in b['lines']]
    crossing = sum(1 for l in lines if l['x0'] < W / 2 - 3 and l['x1'] > W / 2 + 3)
    return {'frame': frame, 'centre': centre, 'tb': len(tb), 'words': len(words), 'crossing': crossing, 'long': max(W, H), 'ratio': W / H}

def page_kind(sig, scanned):
    """'drawing' for a sheet with a frame and title block, otherwise 'text'."""
    big = sig['long'] > 1300                       # larger than A3
    if sig['frame'] and sig['tb'] >= 2: return 'drawing'
    if big and (sig['frame'] or sig['tb'] >= 3): return 'drawing'
    if scanned and sig['frame'] and sig['long'] >= 1150: return 'drawing'
    return 'text'

def is_spread(sig, kind, mode):
    """Two printed pages side by side: landscape about 1.41, nothing crosses the fold, not a drawing."""
    if mode in ('always', 'never'): return mode == 'always' and sig['ratio'] > 1.15
    return kind != 'drawing' and 1.3 <= sig['ratio'] <= 1.52 and sig['long'] <= 1300 and sig['centre'] <= 0.004 and sig['crossing'] == 0

def render(pdf, pi, scale):
    """Render one PDF page at <scale> pixels per point."""
    try:
        import pymupdf
        doc = pymupdf.open(pdf); pix = doc[pi - 1].get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False)
        return Image.frombytes('RGB', (pix.width, pix.height), pix.samples)
    except ImportError:
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            subprocess.run(['pdftoppm', '-r', str(round(scale * 72)), '-jpeg', '-f', str(pi), '-l', str(pi), '-singlefile', pdf, f'{td}/x'], check=True)
            return Image.open(f'{td}/x.jpg').convert('RGB')

# ---- OCR for drawings: full sheet, then each callout bubble on its own ---------------------------
def ocr_drawing(path, W, H, lang, dpi):
    """Sparse-text OCR for a drawing sheet plus a second pass inside every circle (callout bubbles)."""
    import numpy as np
    from scipy import ndimage
    env = dict(os.environ, OMP_THREAD_LIMIT='1')
    hocr = subprocess.run(['tesseract', path, 'stdout', '-l', lang, '--psm', '11', 'hocr'], check=True, capture_output=True, text=True, encoding='utf-8', errors='replace', env=env).stdout
    im = Image.open(path).convert('L'); iw, ih = im.size
    blocks = ocr_parse(hocr, iw, ih, 1.0, W, H)
    a = np.asarray(im) < 150
    lab, n = ndimage.label(a)
    px = dpi / 25.4; found = []
    for k, sl in enumerate(ndimage.find_objects(lab), start=1):
        if sl is None: continue
        hh = sl[0].stop - sl[0].start; ww = sl[1].stop - sl[1].start
        if not (6 * px <= ww <= 32 * px) or not (0.85 <= ww / max(hh, 1) <= 1.18): continue
        ys, xs = np.nonzero(lab[sl] == k); cy, cx = hh / 2, ww / 2; R = (ww + hh) / 4
        d = np.hypot(ys - cy, xs - cx)
        if (np.abs(d - R) < 0.12 * R).mean() < 0.45: continue          # most ink must sit on the rim: a ring
        found.append((sl[1].start, sl[0].start, ww, hh, R))
    keep = []
    for (x, y, ww, hh, R) in found:
        crop = np.asarray(im.crop((x, y, x + ww, y + hh)), dtype=np.uint8).copy()
        yy, xx = np.mgrid[0:hh, 0:ww]; outside = np.hypot(yy - hh / 2, xx - ww / 2) > 0.8 * R
        crop[outside] = 255
        dark = (crop < 150).mean(axis=1); div = [r for r in range(int(hh * 0.3), int(hh * 0.7)) if dark[r] > 0.45]
        parts = [(0, min(div) - 1), (max(div) + 2, hh)] if div else [(0, hh)]
        texts = []
        for (y0, y1) in parts:
            if y1 - y0 < 6: texts.append(''); continue
            piece = Image.fromarray(crop[y0:y1]).resize((ww * 3, (y1 - y0) * 3), Image.LANCZOS)
            pp = path + f'.b{x}_{y}_{y0}.png'; piece.save(pp)
            t = subprocess.run(['tesseract', pp, 'stdout', '--psm', '7', '-c', 'tessedit_char_whitelist=ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-./'], capture_output=True, text=True, env=env).stdout.strip()
            os.remove(pp); texts.append(re.sub(r'\s+', '', t))
        if not any(texts): continue
        sx = W / iw; sy = H / ih; lines = []
        for (y0, y1), t in zip(parts, texts):
            if t: lines.append([{'t': t, 'x0': (x + ww * 0.15) * sx, 'y0': (y + y0) * sy, 'x1': (x + ww * 0.85) * sx, 'y1': (y + y1) * sy, 'sz': (y1 - y0) * sy * 0.6}])
        b = mk_block(lines); b['bubble'] = True; keep.append(b)
    # a revision letter alone in its title-block box is often skipped by sparse OCR: read the box under each REV label on its own
    px_pt = iw / W
    for bl in list(blocks):
        for l in bl['lines']:
            for wd in l['w']:
                if re.sub(r'[^A-Z]', '', wd['t'].upper()) not in ('REV', 'REVISION') or wd['x0'] < W * 0.55 or wd['y0'] < H * 0.6: continue
                x0, y0 = wd['x0'] * px_pt, wd['y1'] * px_pt + 2; x1, y1 = x0 + 55 * px, min(ih, y0 + 22 * px)
                piece = im.crop((int(x0), int(y0), int(min(iw, x1)), int(y1)))
                if piece.size[0] < 10 or piece.size[1] < 10: continue
                pp = path + f'.rev{int(x0)}.png'; clean_box(piece).save(pp)
                t = subprocess.run(['tesseract', pp, 'stdout', '--psm', '7', '-c', 'tessedit_char_whitelist=ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789'], capture_output=True, text=True, env=env).stdout.strip()
                os.remove(pp)
                if re.fullmatch(r'(?:[A-Z]|[A-Z]\d{1,2}|\d{1,2}|P\d{1,2}|C\d{1,2}|T\d{1,2})', t):
                    hh = (y1 - y0) / px_pt
                    blocks.append(mk_block([[{'t': t, 'x0': wd['x0'] + 2, 'y0': wd['y1'] + 2, 'x1': wd['x0'] + 2 + hh * 0.7, 'y1': wd['y1'] + 2 + hh * 0.8, 'sz': hh * 0.8}]]))
    if keep:  # words read inside a bubble by the first pass are replaced by the bubble's own reading
        inside = lambda wd: any(b['x0'] - 2 <= wd['x0'] and wd['x1'] <= b['x1'] + 2 and b['y0'] - 2 <= wd['y0'] and wd['y1'] <= b['y1'] + 2 for b in keep)
        clean = []
        for b in blocks:
            ls = [[wd for wd in l['w'] if not inside(wd)] for l in b['lines']]
            ls = [l for l in ls if l]
            if ls: clean.append(mk_block(ls))
        blocks = clean + keep
    return blocks

def clean_box(piece):
    """A title-block cell holds one value between ruled lines: drop the lines and keep the glyphs on the main text row."""
    import numpy as np
    from scipy import ndimage
    from PIL import ImageOps
    a = np.asarray(piece.convert('L')).copy(); dark = a < 150
    a[dark.mean(axis=1) > 0.5, :] = 255; a[:, dark.mean(axis=0) > 0.5] = 255
    lab, n = ndimage.label(a < 150)
    if n:
        sizes = ndimage.sum(np.ones_like(lab), lab, range(1, n + 1)); objs = ndimage.find_objects(lab)
        ys = objs[int(np.argmax(sizes))][0]; mask = np.zeros(a.shape, bool)
        for k, sl in enumerate(objs, start=1):
            if sl and sl[0].start < ys.stop and sl[0].stop > ys.start and sizes[k - 1] > 20: mask |= lab == k
        a = np.where(mask, a, 255)
    return ImageOps.expand(Image.fromarray(a.astype(np.uint8)), 30, fill=255)

def ocr_job(path, cache, iw, ih, k, W, H, lang, kind, dpi):
    """One OCR task for the pool: text pages read as paragraphs, drawings as sparse text plus bubbles."""
    if kind == 'drawing': blocks = ocr_drawing(path, W, H, lang, dpi)
    else:
        env = dict(os.environ, OMP_THREAD_LIMIT='1')
        hocr = subprocess.run(['tesseract', path, 'stdout', '-l', lang, '--psm', '3', 'hocr'], check=True, capture_output=True, text=True, encoding='utf-8', errors='replace', env=env).stdout
        blocks = ocr_parse(hocr, iw, ih, k, W, H)
    tmp = cache + '.tmp'
    json.dump(blocks, open(tmp, 'w', encoding='utf-8'), ensure_ascii=False); os.replace(tmp, cache)
    try: os.remove(path)
    except OSError: pass
    return blocks

# ---- tables on pages with a text layer -----------------------------------------------------------
def page_tables(pdf, pi):
    """Ruled tables found by PyMuPDF: each as its box and rows of [text, box] cells, in PDF points."""
    try:
        import pymupdf
    except ImportError: return []
    out = []
    try:
        page = pymupdf.open(pdf)[pi - 1]
        for t in page.find_tables().tables:
            if t.row_count < 2 or t.col_count < 2: continue
            rows = []
            for r in t.rows:
                cells = []
                for c in r.cells:
                    if c is None: cells.append(None); continue
                    txt = page.get_textbox(pymupdf.Rect(c)).strip().replace('\n', ' ')
                    cells.append([txt, [round(v, 2) for v in c]])
                rows.append(cells)
            out.append({'bbox': [round(v, 2) for v in t.bbox], 'rows': rows})
    except Exception: return []
    return out

# ---- review marks: comments, clouds and markups saved as PDF annotations -----------------------
SKIP_ANNOTS = {'Link', 'Widget', 'Popup'}
def page_annots(pdf, pi):
    """Each markup on the page as its type, author, text and box in PDF points (top-left origin, as drawn)."""
    try:
        import pymupdf
    except ImportError: return []
    out = []
    try:
        page = pymupdf.open(pdf)[pi - 1]
        for a in page.annots() or []:
            kind = a.type[1]
            if kind in SKIP_ANNOTS: continue
            info = a.info or {}
            text = (info.get('content') or '').strip()
            if not text and kind in ('Highlight', 'Underline', 'StrikeOut', 'Squiggly'):  # say what was marked
                try:  # whole words whose centre lies inside the marked area
                    R = a.rect; text = ' '.join(w[4] for w in page.get_text('words') if R.x0 <= (w[0] + w[2]) / 2 <= R.x1 and R.y0 <= (w[1] + w[3]) / 2 <= R.y1)
                except Exception: text = ''
            r = a.rect * page.rotation_matrix
            out.append({'type': kind, 'who': (info.get('title') or '').strip()[:60], 'text': ' '.join(text.split())[:600],
                        'bbox': [round(v, 2) for v in (min(r.x0, r.x1), min(r.y0, r.y1), max(r.x0, r.x1), max(r.y0, r.y1))]})
    except Exception: return []
    return out

def main(pdf, work, want='auto', lang='eng', first=1, last=10**9, budget=0, split='auto'):
    t0 = time.time()
    for d in ('site/p', 'site/t', 'site/z', 'text', 'ocr'): os.makedirs(f'{work}/{d}', exist_ok=True)
    # OCR results are kept per PDF page; a different PDF in the same folder must not reuse them
    stamp = f'{os.path.basename(pdf)} {os.path.getsize(pdf)} {lang} v2'; sp = f'{work}/ocr/source.txt'
    if not os.path.exists(sp) or open(sp, encoding='utf-8').read() != stamp:
        for f in os.listdir(f'{work}/ocr'): os.remove(f'{work}/ocr/{f}')
        open(sp, 'w', encoding='utf-8').write(stamp)
    for f in os.listdir(f'{work}/site/z'): os.remove(f'{work}/site/z/{f}')
    name, engine = pick_engine(want)
    count = lambda bs: sum(len(l['w']) for b in bs for l in b['lines'])
    can_ocr = bool(shutil.which('tesseract')); pool = None
    staged = []; n = 0; npages = 0; ocr = 0; blank = 0; pending = 0; fresh = 0; kinds = collections.Counter()
    for pi, W, H, im, blocks in engine(pdf, work, first, last):
        npages += 1
        scanned = count(blocks) < 8
        sig = page_signals(W, H, im, blocks); kind = page_kind(sig, scanned); kinds[kind] += 1
        if kind == 'drawing':  # a sharp image for deep zoom; the page image itself stays light
            im = render(pdf, pi, 4000 / max(W, H))
        iw, ih = im.size
        tables = page_tables(pdf, pi) if not scanned and kind == 'text' else []
        if scanned:  # no text layer on this page
            cache = f'{work}/ocr/{pi:04d}.json'
            if os.path.exists(cache):
                blocks = json.load(open(cache, encoding='utf-8')); ocr += count(blocks) >= 8
            elif not can_ocr: blank += 1
            elif budget and fresh and time.time() - t0 > budget: pending += 1  # every run reads at least one page, so repeating always finishes
            else:
                if pool is None:
                    from concurrent.futures import ThreadPoolExecutor
                    pool = ThreadPoolExecutor(max_workers=max(1, min(4, os.cpu_count() or 2)))
                path = f'{work}/ocr/{pi:04d}.png'
                if kind == 'drawing':
                    dpi = min(170, 6000 / max(W, H) * 72); src = render(pdf, pi, dpi / 72).convert('L'); src.save(path); k = 1.0
                    blocks = pool.submit(ocr_job, path, cache, src.size[0], src.size[1], 1.0, W, H, lang, kind, dpi)
                else:
                    k = ocr_prepare(im, path)
                    blocks = pool.submit(ocr_job, path, cache, iw, ih, k, W, H, lang, kind, 0)
                fresh += 1
        halves = []
        for (xa, xb) in ([(0, W / 2), (W / 2, W)] if is_spread(sig, kind, split) else [(0, W)]):
            n += 1
            crop = im.crop((round(xa / W * iw), 0, round(xb / W * iw), ih))
            if kind == 'drawing':
                crop.save(f'{work}/site/z/{n:02d}.jpg', quality=60, optimize=True)
                pw = 2000 if crop.size[0] >= crop.size[1] else round(2000 * crop.size[0] / crop.size[1])
                page_im = crop.resize((pw, round(pw * crop.size[1] / crop.size[0])), Image.LANCZOS)
                page_im.save(f'{work}/site/p/{n:02d}.jpg', quality=78, optimize=True)
                tb = crop.crop((round(crop.size[0] * 0.55), round(crop.size[1] * 0.6), crop.size[0], crop.size[1]))
                tb.save(f'{work}/text/tb-{n:02d}.jpg', quality=80)
            else:
                crop.save(f'{work}/site/p/{n:02d}.jpg', quality=78, optimize=True)
            tw = 280; crop.resize((tw, round(tw * crop.size[1] / crop.size[0])), Image.LANCZOS).save(f'{work}/site/t/{n:02d}.jpg', quality=72, optimize=True)
            halves.append((n, xa, xb))
        staged.append((pi, W, H, halves, blocks, kind, scanned, tables))
    out = []; failed = 0
    for pi, W, H, halves, blocks, kind, scanned, tables in staged:
        marks = page_annots(pdf, pi)
        if not isinstance(blocks, list):  # an OCR job still running in the pool
            try:
                blocks = blocks.result(); ocr += count(blocks) >= 8
            except Exception: blocks = []; failed += 1
        for (pn, xa, xb) in halves:
            mine = []
            for b in blocks:
                if not (xa - 1 <= b['x0'] < xb - 1): continue
                nb = json.loads(json.dumps(b))
                for o in [nb] + nb['lines'] + [w for l in nb['lines'] for w in l['w']]:
                    o['x0'] -= xa; o['x1'] -= xa
                mine.append(nb)
            mine.sort(key=lambda b: (round(b['y0']), b['x0']))
            tb = []
            for t in tables:
                if not (xa - 1 <= t['bbox'][0] < xb - 1): continue
                t = json.loads(json.dumps(t)); t['bbox'][0] -= xa; t['bbox'][2] -= xa
                for r in t['rows']:
                    for c in r:
                        if c: c[1][0] -= xa; c[1][2] -= xa
                tb.append(t)
            mk = []
            for a in marks:
                cx = (a['bbox'][0] + a['bbox'][2]) / 2
                if not (xa - 1 <= cx < xb + 1): continue
                mk.append(dict(a, bbox=[a['bbox'][0] - xa, a['bbox'][1], a['bbox'][2] - xa, a['bbox'][3]]))
            out.append({'n': pn, 'w': xb - xa, 'h': H, 'src': pi, 'kind': kind, 'ocr': scanned and count(blocks) >= 8, 'zoom': kind == 'drawing', 'tables': tb, 'marks': mk, 'blocks': mine})
    if pool: pool.shutdown()
    try: os.remove(f'{work}/_pg.jpg')
    except OSError: pass
    # running headers and footers: the same words at the same height on many pages, and bare page numbers at the edges
    seen = collections.Counter()
    def sig(b, pg):
        t = re.sub(r'\d+', '#', ' '.join(w['t'] for l in b['lines'] for w in l['w'])).strip().lower()
        return (t, round(b['y0'] / pg['h'] * 50))
    for pg in out:
        for b in pg['blocks']: seen[sig(b, pg)] += 1
    limit = max(3, len(out) * 0.3)
    for pg in out:
        for b in pg['blocks']:
            t = ' '.join(w['t'] for l in b['lines'] for w in l['w']).strip()
            edge = b['y1'] < pg['h'] * 0.07 or b['y0'] > pg['h'] * 0.93
            b['hf'] = pg['kind'] != 'drawing' and bool(edge and (seen[sig(b, pg)] >= limit or re.fullmatch(r'[\divxlc\-–\s|]{1,8}', t, re.I)))  # a title block is not a running footer
        pg['blocks'] = [b for b in pg['blocks'] if not b['hf']] + [b for b in pg['blocks'] if b['hf']]
    for pg in out:
        for b in pg['blocks']:
            for l in b['lines']:
                for w in l['w']: w.pop('sz', None)
    json.dump(out, open(f'{work}/raw.json', 'w', encoding='utf-8'), ensure_ascii=False)
    words = 0
    for pg in out:
        with open(f"{work}/text/{pg['n']:02d}.txt", 'w', encoding='utf-8') as f:
            f.write(f"# page {pg['n']} · {pg['kind']}" + (' · read by OCR' if pg['ocr'] else '') + (f" · {len(pg['tables'])} table(s)" if pg['tables'] else '') + (f" · title block image: text/tb-{pg['n']:02d}.jpg" if pg['kind'] == 'drawing' else '') + (f" · {len(pg['marks'])} review mark(s)" if pg.get('marks') else '') + '\n')
            for a in pg.get('marks', []):
                f.write(f"[mark] {a['type']}" + (f" by {a['who']}" if a['who'] else '') + (f": {a['text']}" if a['text'] else '') + '\n')
            i = 0
            for b in pg['blocks']:
                if b['hf']: continue
                t = ' '.join(w['t'] for l in b['lines'] for w in l['w'])
                size = round(sum(l.get('sz', l['y1'] - l['y0']) for l in b['lines']) / len(b['lines']), 1)
                f.write(f"[{pg['n']}:{i}] (size {size}){' (bubble)' if b.get('bubble') else ''} {t}\n"); i += 1; words += len(t.split())
    print(f'{npages} PDF pages' + (f' ({first} to {first + npages - 1})' if first > 1 else '') + f' -> {len(out)} single pages, {words} words, images in {work}/site/p (engine: {name})')
    print('kinds: ' + ', '.join(f'{v} {k}' for k, v in kinds.items()) + f" | spreads split: {len(out) - npages} | tables: {sum(len(p['tables']) for p in out)} | review marks: {sum(len(p.get('marks', [])) for p in out)}" + (f" | deep-zoom images: {kinds['drawing']}" if kinds['drawing'] else ''))
    if ocr: print(f'OCR: {ocr} of {npages} PDF pages had no text layer and were read with tesseract ({lang}). Read errors are possible: check names, numbers and dates against the page images.')
    if blank and blank >= max(1, npages // 3): print(f'WARNING: {blank} of {npages} PDF pages have no text layer and tesseract is not installed. This looks like a scan; it needs OCR before the kit can map it.')
    elif words < 15 * len(out) and not ocr and not pending: print('WARNING: almost no text was found. This looks like a scan; it needs OCR before the kit can map it.')
    if failed: print(f'WARNING: OCR failed on {failed} pages; they have no clickable text.')
    if pending:
        print(f'PARTIAL: {pending} scanned pages are still unread after {round(time.time() - t0)} seconds ({fresh} read in this run, kept in {work}/ocr). Run the same command again to carry on. Do not write the model yet.')
        sys.exit(3)

if __name__ == '__main__':
    pos = [a for a in sys.argv[1:] if not a.startswith('--')]
    opt = lambda k, d: next((a.split('=', 1)[1] for a in sys.argv[1:] if a.startswith(f'--{k}=')), d)
    rng = re.fullmatch(r'(\d+)\s*-\s*(\d+)', opt('pages', '') or '')
    main(pos[0], pos[1], pos[2] if len(pos) > 2 else 'auto', opt('lang', 'eng'), int(rng[1]) if rng else 1, int(rng[2]) if rng else 10**9, float(opt('budget', '0') or 0), opt('split', 'auto'))
