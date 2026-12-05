#!/usr/bin/env python3
"""Living PDF kit, step 2: combine the page map (raw.json) with the document model (model.json)
into the files the viewer needs.

Usage: python3 -I build.py <workdir> [<kitdir>] [--single] [--folder] [--allow-thin]
With --single it also writes <workdir>/out/<name>.html, one self-contained file that opens
in any browser with no server. With --folder it writes <workdir>/out/<name>/ and a zip of it
(index.html, data.js and the images): for large documents and drawing sets.
Reads   <workdir>/raw.json, <workdir>/model.json, <kitdir>/template.html
Writes  <workdir>/site/data.json and <workdir>/site/index.html
Prints a report. Every line that starts with MISSING is something in the model that could not
be found on the pages: fix the wording in model.json (copy it from text/NN.txt) and run again.
"""
import sys, os, re, json, colorsys, collections
from PIL import Image

PALETTE = ['#A4D6D3', '#FAC08E', '#F0A9CB', '#B7B3CE', '#9DB6DD', '#F3A765', '#9ADBC6', '#F7CFAE', '#C9D99A', '#E3B5E0']

def nt(t):
    t = t.replace('‘', "'").replace('’', "'").replace('“', '"').replace('”', '"')
    t = t.strip('.,;:()[]"\'•●')
    m = re.match(r"^([A-Za-z][A-Za-z'\-]*?)\d+$", t)
    return m.group(1) if m else t
alnum = lambda s: re.sub(r'[^a-z0-9]', '', s.lower())

# ---- patterns for what the pages themselves say (used for every section's graph, and to fill a thin model)
DEFN = re.compile(r'^[“"‘\'(]?([A-Z][\w’\'&/-]*(?:\s+(?:(?:of|for|and|the|to|in|or)\s+)?[A-Z][\w’\'&/-]*){0,4})[”"’\')]?\s+(?:means|shall mean|has the meaning|refers to|is defined as)\b[\s:,-]*(.{8,})', re.S)
NUMS = [('amount', re.compile(r'(?:(?:SAR|SR|USD|US\$|AED|EGP|GBP|EUR|QAR|KWD|OMR|BHD)\s?|[£$€])\d[\d,]*(?:\.\d+)?(?:\s?(?:million|billion|bn)\b)?|\b\d[\d,]*(?:\.\d+)?\s?(?:million\s|billion\s)?(?:SAR|USD|AED|EGP|GBP|EUR|QAR|riyals?|dollars?|pounds?|dirhams?)\b', re.I)),
        ('percentage', re.compile(r'\d+(?:\.\d+)?\s?(?:–|-|to)\s?\d+(?:\.\d+)?\s?%|\d+(?:\.\d+)?\s?%')),
        ('period', re.compile(r'\b\d+\s?(?:\([a-z -]+\)\s?)?(?:calendar\s|working\s|business\s)?(?:days?|weeks?|months?|years?|hours?)\b', re.I)),
        ('date', re.compile(r'\b\d{1,2}(?:st|nd|rd|th)?\s(?:January|February|March|April|May|June|July|August|September|October|November|December)\s\d{4}\b'))]
ACT = re.compile(r'\b(?:[Tt]he\s+|[Ee]ach\s+|[Aa]n?\s+)?([A-Z][a-z]+(?:[\s-][A-Z][a-z]+){0,2})\s+(shall|must)\b(?!\s+(?:mean|have the meaning))')
NOTACT = set('Works Work Agreement Contract Date Price Time Certificate Period Notice Payment Payments Amount Sum Clause Section Programme Statement Variation Variations Damages Completion Documents Document Drawings Specification Design Site Materials Plant Goods Tests Insurance Retention It This That These Those There Such Which They Nothing Provisions Requirements Rate Rates Schedule Stage Report Model Information Scope'.split())
DUTY = re.compile(r'\b(shall|must|should|may)\b', re.I)

# ---- tables, specifications, minutes -----------------------------------------------------------------
NUM_CELL = re.compile(r'^\(?-?(?:SAR|SR|USD|AED|EGP|GBP|EUR|QAR|[£$€])?\s?\d[\d,]*(?:\.\d+)?\)?\s?(?:%|m2|m3|m²|m³|m|kg|t|no|nr|nos|item|sum|ls)?$', re.I)
def num(s):
    """A cell that holds one number and nothing else, as a float; otherwise None."""
    s = (s or '').strip()
    if not s or not NUM_CELL.match(s): return None
    neg = s.startswith('(') and s.endswith(')') or s.startswith('-')
    v = re.sub(r'[^\d.]', '', re.sub(r'(?<=\d),(?=\d{3}\b)', '', s))
    try: x = float(v)
    except ValueError: return None
    return -x if neg else x
HEAD = {'qty': re.compile(r'^(?:qty|qty\.|quantity|quant\.?|quantities)(?:\s\(.*\))?$', re.I),  # "No." is usually the item number, never the quantity
        'rate': re.compile(r'^(?:unit\s)?(?:rate|price)(?:\s\(.*\))?$|^unit\s?cost', re.I),
        'amount': re.compile(r'^(?:amount|total|value|sum|cost|extension)(?:\s\(.*\))?$', re.I)}
TOTAL_ROW = re.compile(r'\b(?:sub-?\s?total|total|grand total)\b', re.I)
STD = re.compile(r'\b(?:BS\s?EN(?:\s?ISO)?|EN(?:\s?ISO)?|BS|ISO|IEC|ASTM|ACI|AASHTO|ANSI|NFPA|SBC|SASO|DIN|AISC|ASCE|ASHRAE|CIBSE|UL)\s?[A-Z]?\d{1,5}(?:[-:./]\d{1,4})*(?:\s?[A-Z]\d{1,4})?\b')
SUBMIT = re.compile(r'\bsubmi(?:t|ts|tted|ssion|ttal|ttals)\b', re.I)
ACT_HEAD = {'what': re.compile(r'action|description|item|task|issue', re.I), 'who': re.compile(r'^(?:by|owner|resp\.?|responsible|action\s?by|who|lead)$', re.I), 'due': re.compile(r'due|date|target|deadline|by when', re.I)}

def table_pass(raw, pc, stats):
    """Each ruled table: its rows and, where quantity x rate = amount columns exist, the lines whose arithmetic does not hold."""
    out = {}; checks = []; actions = []
    for pg in raw:
        if pg.get('ocr') or pg.get('kind') == 'drawing': continue  # arithmetic is only checked on a real text layer
        for ti, t in enumerate(pg.get('tables') or []):
            rows = [[(c[0] if c else '') for c in r] for r in t['rows']]
            boxes = [[(c[1] if c else None) for c in r] for r in t['rows']]
            hi = next((i for i, r in enumerate(rows[:3]) if sum(1 for c in r if c and num(c) is None) >= max(2, len([c for c in r if c]) // 2)), None)
            head = rows[hi] if hi is not None else []
            col = {}
            for k, rx in HEAD.items():
                hits = [j for j, h in enumerate(head) if rx.match((h or '').strip())]
                if hits: col[k] = hits[-1] if k == 'amount' else hits[0]
            tab = {'r': pc(pg, *t['bbox'], 1), 'head': head, 'rows': rows[(hi + 1) if hi is not None else 0:], 'flags': []}
            body0 = (hi + 1) if hi is not None else 0
            if {'qty', 'rate', 'amount'} <= set(col):
                run = []
                for i in range(body0, len(rows)):
                    r = rows[i]; q, ra, am = (num(r[col[k]]) if col[k] < len(r) else None for k in ('qty', 'rate', 'amount'))
                    label = ' '.join(c for j, c in enumerate(r) if j not in col.values())
                    if TOTAL_ROW.search(label) and am is not None and run:
                        s = sum(run)
                        if abs(s - am) > max(1, abs(s) * 0.002):
                            tab['flags'].append({'row': i - body0, 'col': col['amount'], 'printed': am, 'computed': round(s, 2), 'kind': 'total', 'r': pc(pg, *boxes[i][col['amount']], 1) if boxes[i][col['amount']] else tab['r']})
                        run = []; continue
                    if q is None or ra is None or am is None:
                        if am is not None: run.append(am)
                        continue
                    run.append(am)
                    if abs(q * ra - am) > max(1, abs(am) * 0.005):
                        tab['flags'].append({'row': i - body0, 'col': col['amount'], 'printed': am, 'computed': round(q * ra, 2), 'kind': 'line', 'r': pc(pg, *boxes[i][col['amount']], 1) if boxes[i][col['amount']] else tab['r']})
                tab['cols'] = col
                checked = sum(1 for i in range(body0, len(rows)) if all(col[k] < len(rows[i]) and num(rows[i][col[k]]) is not None for k in ('qty', 'rate', 'amount')))
                if checked and len(tab['flags']) > max(1, checked / 3):  # most lines failing means the columns were misread, not that the bill is wrong
                    stats['tables whose arithmetic was not checked'] += 1; tab['flags'] = []; tab.pop('cols', None)
            stats['tables'] += 1; stats['table checks flagged'] += len(tab['flags'])
            for f in tab['flags']:
                cells = [c for c in rows[body0 + f['row']][:max(1, col.get('qty', 1))] if c]
                if len(cells) > 1 and len(cells[-1]) <= 3: cells = cells[:-1]  # drop the unit
                checks.append({'p': pg['n'], 't': ti, **f, 'label': ' '.join(cells)[:80]})
            # minutes: a table with an action column and a who column
            aw = next((j for j, h in enumerate(head) if ACT_HEAD['what'].search(h or '')), None); wh = next((j for j, h in enumerate(head) if ACT_HEAD['who'].match((h or '').strip())), None)
            if aw is not None and wh is not None:
                du = next((j for j, h in enumerate(head) if j not in (aw, wh) and ACT_HEAD['due'].search(h or '')), None)
                for i in range(body0, len(rows)):
                    r = rows[i]
                    if aw < len(r) and r[aw] and wh < len(r) and r[wh]:
                        actions.append({'p': pg['n'], 'what': r[aw][:160], 'who': r[wh][:40], 'due': (r[du][:30] if du is not None and du < len(r) else ''), 'r': pc(pg, *boxes[i][aw], 1) if boxes[i][aw] else tab['r']})
            out.setdefault(pg['n'], []).append(tab)
    stats['actions'] += len(actions)
    return out, checks, actions

# ---- drawings: sheet numbers, title blocks and callouts ------------------------------------------
SHEET_RX = re.compile(r'^(?=[A-Z0-9._-]*\d)(?=[A-Z0-9._-]*[A-Z])(?:[A-Z0-9]{1,8}(?:[-_.][A-Z0-9]{1,8}){1,7}|[A-Z]{1,3}\d{2,4})$')
REV_RX = re.compile(r'^(?:[A-Z]|[A-Z]\d{1,2}|\d{1,2}|P\d{1,2}|C\d{1,2}|T\d{1,2})$')
LABELS = {'DRAWING', 'DWG', 'SHEET', 'REV', 'REVISION', 'SCALE', 'TITLE', 'PROJECT', 'CLIENT', 'DRAWN', 'CHECKED', 'APPROVED', 'DATE', 'NO', 'NUMBER', 'STATUS', 'DESCRIPTION'}
CONF = str.maketrans({'O': '0', 'I': '1', 'L': '1', 'S': '5', '$': '5', 'B': '8', 'Z': '2', 'G': '6', 'Q': '0', 'D': '0'})
def tok(t): return re.sub(r'^[^A-Z0-9$]+|[^A-Z0-9]+$', '', t.upper())
def skey(t):
    """Sheet-number key that survives the usual OCR swaps (S/5/$, O/0, I/1, B/8)."""
    return re.sub(r'[-_.\s]', '-', tok(t)).translate(CONF)
def family(t): return re.sub(r'\d', '9', re.sub(r'[-_.]', '-', tok(t)))

def drawing_pass(raw, P, M, pc, stats, miss):
    """Read every drawing sheet: number, title, revision, scale, date; then link callouts between sheets."""
    sheets = {}
    def lh(l): return l['y1'] - l['y0']
    for pg in raw:
        if pg.get('kind') != 'drawing': continue
        W, H = pg['w'], pg['h']
        reg = [b for b in pg['bl'] if not b.get('bubble') and ((b['x0'] > W * 0.6 and b['y0'] > H * 0.7) or b['x0'] > W * 0.82)]  # title block: bottom right, or a strip down the right edge
        words = [(w, l, b) for b in reg for l in b['lines'] for w in l['w']]
        labels = [(w, l) for w, l, b in words if tok(w['t']) in LABELS]
        lab_h = sorted(lh(l) for w, l in labels)[len(labels) // 2] if labels else 0
        cands = [(lh(l), w, b) for w, l, b in words if SHEET_RX.match(tok(w['t'])) and not re.fullmatch(r'\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4}', w['t'])]
        if not cands: continue
        size, nw, nb = max(cands, key=lambda c: (c[0], c[1]['y0'], c[1]['x0']))
        info = {'num': tok(nw['t']), 'block': nb, 'title': '', 'rev': '', 'scale': '', 'date': ''}
        revs = [(lh(l), w) for w, l, b in words if REV_RX.match(tok(w['t'])) and w is not nw and lh(l) > max(lab_h * 1.3, 0.1)]
        rl = [w for w, l in labels if tok(w['t']) in ('REV', 'REVISION')]
        if revs and rl:
            near = [r for r in revs if any(-20 <= r[1]['x0'] - x['x0'] <= 160 and -10 <= r[1]['y0'] - x['y0'] <= 90 for x in rl)]
            if near: info['rev'] = tok(max(near, key=lambda r: r[0])[1]['t'])
        tl = [(w, l) for w, l in labels if tok(w['t']) == 'TITLE']
        if tl:
            lw, ll = tl[0]
            opts = [b for b in reg if b['y0'] >= ll['y0'] - 2 and b['y0'] < ll['y1'] + 70 and b['x0'] >= lw['x0'] - 40 and b is not nb
                    and not ({tok(x) for x in b['text'].split()} <= LABELS) and max(lh(l) for l in b['lines']) >= (lab_h or 0) * 1.25 and re.search(r'[A-Za-z]{3}', b['text'])]
            if opts: info['title'] = min(opts, key=lambda b: (b['y0'], b['x0']))['text']
        txt = ' '.join(b['text'] for b in reg)
        m = re.search(r'\b1\s?:\s?\d{1,4}\b|\bNTS\b', txt); info['scale'] = m.group(0) if m else ''
        m = re.search(r'\b\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}\b|\b\d{1,2}\s(?:JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|OCT|NOV|DEC)[A-Z]*\s\d{4}\b', txt.upper()); info['date'] = m.group(0) if m else ''
        sheets[pg['n']] = info
    for o in M.get('sheets', []):  # the model's reading of a title block wins over the heuristics
        n = o.get('page')
        if n in P and P[n].get('kind') == 'drawing':
            info = sheets.setdefault(n, {'num': '', 'block': None, 'title': '', 'rev': '', 'scale': '', 'date': ''})
            for k in ('num', 'title', 'rev', 'scale', 'date'):
                if o.get(k): info[k] = o[k]
    known = {skey(i['num']): n for n, i in sheets.items() if i['num']}
    fams = {family(i['num']) for i in sheets.values() if i['num']}
    stats['drawing sheets'] = sum(1 for pg in raw if pg.get('kind') == 'drawing'); stats['sheet numbers read'] = len(known)
    for n, i in sheets.items():
        if not i['num']: miss.append(f'MISSING sheet number on drawing page {n}: add it to "sheets" in model.json (read text/tb-{n:02d}.jpg)')
    calls = collections.defaultdict(list); broken = collections.defaultdict(list); links = collections.Counter()
    def target(n, detail):
        """Where detail <detail> sits on sheet page n: a large single label equal to it, plus the title beside it."""
        if not detail: return None
        pg = P[n]; hs = sorted(lh(l) for b in pg['bl'] for l in b['lines']) or [10]; med = hs[len(hs) // 2]
        own = sheets.get(n, {}).get('block')
        names = {detail, 'DETAIL ' + detail, 'SECTION ' + detail, 'SECTION ' + detail + '-' + detail, 'VIEW ' + detail}
        c = [b for b in pg['bl'] if ' '.join(tok(x) for x in b['text'].split()) in names and b is not own and max(lh(l) for l in b['lines']) >= med * 1.3]
        if not c: return None
        side_of = lambda d: [b for b in pg['bl'] if b is not d and 0 <= b['x0'] - d['x1'] < 80 and abs((b['y0'] + b['y1']) / 2 - (d['y0'] + d['y1']) / 2) < 30]
        d = max(c, key=lambda b: (bool(side_of(b)), not b.get('bubble'), max(lh(l) for l in b['lines'])))
        side = side_of(d)
        x1 = max([d['x1']] + [b['x1'] for b in side]); y1 = max([d['y1']] + [b['y1'] for b in side]); y0 = min([d['y0']] + [b['y0'] for b in side])
        return pc(pg, d['x0'], y0, x1, y1, 4)
    for pg in raw:
        if pg.get('kind') != 'drawing': continue
        n = pg['n']; own = sheets.get(n, {}).get('block'); seen = set()
        def add(rect, sid, detail, label):
            key = skey(sid)
            if key in known:
                to = known[key]
                if to == n and not detail: return
                label = (detail + '/' if detail else '') + (sheets[to]['num'] or label)
                calls[n].append([rect, to, detail or '', target(to, detail) if detail else None, label]); stats['callouts linked'] += 1
                if to != n: links[(n, to)] += 1
            elif family(sid) in fams and tok(sid) not in seen:
                seen.add(tok(sid)); broken[n].append([rect, re.sub(r'(^|/)\$', r'\1S', label)]); stats['callouts to sheets not in this set'] += 1
        bl = pg['bl']
        for b in bl:
            if b is own: continue
            toks = [tok(x) for x in b['text'].split()]
            if b.get('bubble'):
                lines = [tok(' '.join(w['t'] for w in l['w'])) for l in b['lines']]
                flat = ' '.join(lines).split()
                sid = next((x for x in flat if SHEET_RX.match(x) or skey(x) in known), None)
                if sid:
                    det = next((x for x in flat if x != sid and re.fullmatch(r'[A-Z0-9]{1,3}', x)), '')
                    add(pc(pg, b['x0'], b['y0'], b['x1'], b['y1'], 3), sid, det, (det + '/' if det else '') + sid)
                continue
            if len(toks) == 1 and (SHEET_RX.match(toks[0]) or skey(toks[0]) in known):
                cx = (b['x0'] + b['x1']) / 2; h = b['y1'] - b['y0']
                above = [a for a in bl if a is not b and re.fullmatch(r'[A-Z0-9]{1,3}', tok(a['text'])) and abs((a['x0'] + a['x1']) / 2 - cx) < max(b['x1'] - b['x0'], 20) * 0.6 and 0 <= b['y0'] - a['y1'] < 3 * h]
                if above:
                    a = min(above, key=lambda a: b['y0'] - a['y1'])
                    add(pc(pg, min(a['x0'], b['x0']), a['y0'], max(a['x1'], b['x1']), b['y1'], 6), toks[0], tok(a['text']), tok(a['text']) + '/' + toks[0])
                else: add(pc(pg, b['x0'], b['y0'], b['x1'], b['y1'], 2), toks[0], '', toks[0])
                continue
            for l in b['lines']:
                for w in l['w']:
                    m = re.fullmatch(r'(?:([A-Z0-9]{1,3})/)?(\S+?)[.,;:)]*', re.sub(r'^\(?\$', 'S', w['t'].upper()).lstrip('('))
                    if not m: continue
                    sid = re.sub(r'^\$', 'S', m.group(2))
                    if SHEET_RX.match(tok(sid)) or skey(sid) in known:
                        add(pc(pg, w['x0'], w['y0'], w['x1'], w['y1'], 1.5), sid, m.group(1) or '', w['t'].strip('.,;:'))
    return sheets, calls, broken, links

def main(work, kit, single=False, allow_thin=False, folder=False, compare_dir=None):
    raw = json.load(open(f'{work}/raw.json', encoding='utf-8'))
    M = json.load(open(f'{work}/model.json', encoding='utf-8'))
    P = {pg['n']: pg for pg in raw}
    miss = []; stats = collections.Counter()
    def pc(pg, x0, y0, x1, y1, pad=0.0):
        W, H = pg['w'], pg['h']
        return [round((x0 - pad) / W * 100, 2), round((y0 - pad) / H * 100, 2), round((x1 - x0 + 2 * pad) / W * 100, 2), round((y1 - y0 + 2 * pad) / H * 100, 2)]
    def line_rects(pg, ws):
        out = []; cur = None
        for w, ln, b in ws:
            if cur and cur[0] is ln: cur[1] = min(cur[1], w['x0']); cur[3] = max(cur[3], w['x1'])
            else: cur = [ln, w['x0'], ln['y0'], w['x1'], ln['y1']]; out.append(cur)
        return [pc(pg, c[1], c[2], c[3], c[4], 0.6) for c in out]
    for pg in raw:
        pg['bl'] = [b for b in pg['blocks'] if not b.get('hf')]
        for b in pg['bl']:
            b['text'] = ' '.join(w['t'] for l in b['lines'] for w in l['w']); b['role'] = None; b['c'] = None
    def stream(pg, blocks):
        chars = []; mp = []
        for b in blocks:
            for l in b['lines']:
                for w in l['w']:
                    for ch in alnum(w['t']): chars.append(ch); mp.append((w, l, b))
        return ''.join(chars), mp
    def find(pg, st, text, start=0):
        s, mp = st; t = alnum(text)
        if not t: return None, start, []
        k = s.find(t, start)
        if k < 0: return None, start, []
        seen = []; last = None
        for q in range(k, k + len(t)):
            if mp[q][0] is not last: seen.append(mp[q]); last = mp[q][0]
        return line_rects(pg, seen), k + len(t), list({id(x[2]): x[2] for x in seen}.values())
    rec = {pg['n']: {'n': pg['n'], 'blocks': [], 'terms': [], 'refs': [], 'tasks': [], 'outs': [], 'rows': [], 'wc': sum(len(b['text'].split()) for b in pg['bl'])} for pg in raw}
    # ---- drawings: every sheet the model does not place in a section becomes a section of its own
    M.setdefault('sections', [])
    sheets, calls, broken, dlinks = drawing_pass(raw, P, M, pc, stats, miss)
    covered = {n for S in M['sections'] for n in range(S['range'][0], S['range'][1] + 1)}
    for pg in raw:
        n = pg['n']
        if pg.get('kind') != 'drawing' or n in covered: continue
        i = sheets.get(n, {}); num = i.get('num') or f'Sheet {n}'
        M['sections'].append({'k': f'sh{n}', 'tab': num.split('-')[-1][-5:] if '-' in num else num[-5:], 'label': num, 'name': (i.get('title') or 'Drawing sheet').title(),
                              'range': [n, n], 'sheet': True, '_block': i.get('block')})
    M['sections'].sort(key=lambda S: S['range'][0])
    for pg in raw:
        r = rec[pg['n']]; r['kind'] = pg.get('kind', 'text')
        if pg.get('zoom'): r['zoom'] = 1
        if pg.get('ocr'): r['ocr'] = 1
        if pg['n'] in sheets:
            i = sheets[pg['n']]; r['sheet'] = {k: i[k] for k in ('num', 'title', 'rev', 'scale', 'date') if i.get(k)}
        if calls.get(pg['n']): r['calls'] = calls[pg['n']]
        if broken.get(pg['n']): r['broken'] = broken[pg['n']]
    rows = M.get('rows', []); tick = M.get('tickRow'); items_row = M.get('itemsRow')
    # ---- sections: titles, row labels, anchored items
    for si, S in enumerate(M['sections']):
        k = S['k']; a, z = S['range']
        if not S.get('colour'): S['colour'] = sample_colour(f"{work}/site/p/{a:02d}.jpg") or PALETTE[si % len(PALETTE)]
        pg0 = P[a]
        if S.get('_block') is not None and not S['_block']['role']:
            S['_block']['role'] = 'title:' + k; stats['titles'] += 1; S.pop('_block')
            continue
        S.pop('_block', None)
        for cand in [S.get('title'), f"{S.get('label','')} {S.get('name','')}", S.get('name')]:
            if not cand: continue
            _, _, bs = find(pg0, stream(pg0, [b for b in pg0['bl'] if not b['role']]), cand)
            bs = [b for b in bs if len(alnum(b['text'])) <= len(alnum(cand)) + 6]
            if bs:
                for b in bs: b['role'] = 'title:' + k
                stats['titles'] += 1; break
        else: miss.append(f'MISSING title for section {k}: "{S.get("title") or S.get("name")}" on page {a}')
        labels = []
        after = (a, -1)
        for r in rows:
            wants = r[2] if len(r) > 2 else r[1]
            wants = [alnum(x) for x in (wants if isinstance(wants, list) else [wants])]
            hit = None
            for n in range(a, z + 1):
                for b in P[n]['bl']:
                    if b['role'] or (n, b['y0']) <= after: continue
                    if re.sub(r'\d+$', '', alnum(b['text'])) in wants: hit = (n, b); break
                if hit: break
            if hit:
                hit[1]['role'] = f'row:{k}:{r[0]}'; labels.append((hit[0], hit[1], r[0])); after = (hit[0], hit[1]['y0']); stats['row labels'] += 1
        def region(rid):
            for i, (n, lb, lid) in enumerate(labels):
                if lid != rid: continue
                y_end = P[n]['h']
                if i + 1 < len(labels) and labels[i + 1][0] == n: y_end = labels[i + 1][1]['y0'] - 2
                bs = [b for b in P[n]['bl'] if not b['role'] and lb['y0'] - 4 <= b['y0'] < y_end]
                return n, lb, sorted(bs, key=lambda b: (round(b['y0']), b['x0']))
            return None
        def anchor(texts, rid, kind):
            reg = region(rid) if rid else None
            pos = {}
            got = []
            for j, text in enumerate(texts):
                found = None
                tries = ([(reg[0], reg[2])] if reg else []) + [(n, [b for b in P[n]['bl'] if not b['role']]) for n in range(a, z + 1)]
                for n, bs in tries:
                    st = stream(P[n], bs); key = (n, id(bs) if reg and bs is reg[2] else 0)
                    rects, p2, hb = find(P[n], st, text, pos.get(key, 0))
                    if rects is None: rects, p2, hb = find(P[n], st, text, 0)
                    if rects is not None:
                        pos[key] = p2; found = (n, rects, hb); break
                if not found: miss.append(f'MISSING {kind} in section {k}: "{text[:70]}"'); got.append(None); continue
                for b in found[2]: b['c'] = f'{k}:{rid or "items"}'
                got.append(found)
            return got
        for lens in M.get('lenses', []):
            its = S.get('items', {}).get(lens[0], [])
            for j, f in enumerate(anchor([it[0] for it in its], items_row, 'item')):
                if not f: continue
                n, rects, _ = f
                for sub in (its[j][2] if len(its[j]) > 2 and its[j][2] else []):
                    g = anchor([sub], items_row, 'sub-item')[0]
                    if g and g[0] == n: rects = rects + g[1]
                rec[n]['tasks'].append([k, lens[0], j, rects]); stats['items'] += 1
        for rid, texts in S.get('rows', {}).items():
            if not any(r[0] == rid for r in rows): continue
            for j, f in enumerate(anchor(texts, rid, 'row text')):
                if f and rid == tick: rec[f[0]]['outs'].append([k, j, f[1]]); stats['tick boxes'] += 1
        for n, lb, lid in labels:
            reg = region(lid); bs = [lb] + (reg[2] if reg else [])
            pgx = P[n]
            rec[n]['rows'].append([k, lid, pc(pgx, lb['x0'], lb['y0'], lb['x1'], lb['y1'], 2), pc(pgx, min(b['x0'] for b in bs), lb['y0'], max(b['x1'] for b in bs), max(b['y1'] for b in bs), 3)])
    # ---- what the pages themselves say
    for pg in raw:
        for i, b in enumerate(pg['bl']): b['id'] = f"{pg['n']}:{i}"
    auto_terms = auto_refs = False
    if not M.get('terms'):
        found = []; seen = set(); where = []
        for pg in raw:
            for b in pg['bl']:
                if b['role']: continue
                m = DEFN.match(re.sub(r'^\s*(?:\d+(?:\.\d+)*\.?|\(?[a-z]\))\s+', '', b['text']))
                if not m or len(m[1]) > 50 or m[1].lower() in seen or m[1].split()[-1] in ('It', 'This', 'That'): continue
                seen.add(m[1].lower()); ws = m[2].split(); where.append(pg['n'])
                found.append([m[1], ' '.join(ws[:28]).rstrip(' ,;:') + ('…' if len(ws) > 28 else ''), [m[1]]])
        if found:
            M['terms'] = found[:80]; auto_terms = True
            if not M.get('glossary'): M['glossary'] = [min(where), max(where)]
    if not M.get('refs'):
        byword = {}
        for S in M['sections']:
            m = re.match(r'^\s*([A-Za-z][A-Za-z-]+)\s+([0-9]+(?:\.[0-9]+)*|[A-Z])\s*$', str(S.get('label', '')))
            if m: byword.setdefault(m[1], {})[m[2]] = S['k']
        M['refs'] = [{'re': '(?:[Ss]ub-?\\s?)?[' + w[0].upper() + w[0].lower() + ']' + re.escape(w[1:]) + 's?\\s+(\\d+(?:\\.\\d+)*|[A-Z]\\b)', 'map': mp} for w, mp in byword.items() if len(mp) >= 2]
        auto_refs = bool(M['refs'])
    sec_of = {}
    for pg in raw:
        n = pg['n']; cover = [S for S in M['sections'] if S['range'][0] <= n <= S['range'][1]]
        titles = sorted((b['y0'], b['role'][6:]) for b in pg['bl'] if (b['role'] or '').startswith('title:'))
        here = {k for _, k in titles}; running = [S for S in cover if S['k'] not in here]
        carry = max(running, key=lambda S: S['range'][0])['k'] if running else (titles[0][1] if titles else (cover[0]['k'] if cover else None))
        for b in pg['bl']:
            k = carry
            for y, tk in titles:
                if y <= b['y0'] + 1: k = tk
            sec_of[b['id']] = k
    A = {S['k']: {'w': 0, 'par': 0, 'nums': [], 'duty': collections.Counter(), 'act': {}, 'terms': collections.Counter()} for S in M['sections']}
    links = collections.Counter(); total_words = 0
    for pg in raw:
        for b in pg['bl']:
            total_words += len(b['text'].split()); k = sec_of[b['id']]
            if not k or (b['role'] or '').startswith('title'): continue
            a = A[k]; a['w'] += len(b['text'].split()); a['par'] += 1; t = b['text']
            for kind, rx in NUMS:
                for m in rx.finditer(t):
                    v = re.sub(r'\s+', ' ', m.group(0)).strip()
                    if any(x[0].lower() == v.lower() for x in a['nums']): continue
                    pre = t[:m.start()].split()[-6:]; post = t[m.end():].split()[:5]
                    ctx = ('… ' if len(t[:m.start()].split()) > 6 else '') + ' '.join(pre + [v] + post) + (' …' if len(t[m.end():].split()) > 5 else '')
                    a['nums'].append([v, kind, b['id'], ctx])
            for m in DUTY.finditer(t): a['duty'][m.group(1).lower()] += 1
            for m in ACT.finditer(t):
                who = m.group(1)
                if who.split()[-1] in NOTACT or who.split()[0] in NOTACT: continue
                e = a['act'].setdefault(who, [0, []]); e[0] += 1
                if b['id'] not in e[1]: e[1].append(b['id'])
    # ---- terms and cross-references
    pats = []
    for i, t in enumerate(M.get('terms', [])):
        for p in set((t[2] if len(t) > 2 and t[2] else []) + [t[0]]):
            toks = [x for x in (nt(x) for x in p.split()) if x]
            if toks: pats.append((toks, i))
    pats.sort(key=lambda p: -len(p[0]))
    gl = M.get('glossary'); defs = {}
    refs = [(re.compile(r['re']), r['map']) for r in M.get('refs', [])]
    for pg in raw:
        r = rec[pg['n']]
        for b in pg['bl']:
            if (b['role'] or '').startswith('title'): continue
            flat = [(w, l, b) for l in b['lines'] for w in l['w']]
            toks = [nt(w['t']) for w, _, _ in flat]; used = [False] * len(toks); j = 0
            while j < len(toks):
                hit = None
                for pt, ti in pats:
                    L = len(pt)
                    if toks[j:j + L] == pt and not any(used[j:j + L]): hit = (L, ti); break
                if hit:
                    L, ti = hit
                    for q in range(j, j + L): used[q] = True
                    r['terms'].append([ti, line_rects(pg, flat[j:j + L])]); stats['term mentions'] += 1
                    if sec_of.get(b['id']): A[sec_of[b['id']]]['terms'][ti] += 1
                    if gl and gl[0] <= pg['n'] <= gl[1] and ti not in defs:
                        rest = [x for q, x in enumerate(toks) if not (j <= q < j + L) and x and not x.isdigit()]
                        if not rest or j == 0: defs[ti] = {'p': pg['n'], 'r': pc(pg, b['x0'], b['y0'], b['x1'], b['y1'])}
                    j += L
                else: j += 1
            if refs and not (b['role'] or '').startswith('row'):
                text = ''; spans = []
                for item in flat:
                    s0 = len(text) + (1 if text else 0); text += (' ' if text else '') + item[0]['t']; spans.append((s0, len(text), item))
                for rx, mp in refs:
                    for m in rx.finditer(text):
                        key = m.group(1) if m.groups() else m.group(0)
                        while key not in mp and '.' in key: key = key.rsplit('.', 1)[0]   # Clause 8.3 belongs to Clause 8
                        if key not in mp: continue
                        ws = [it for s0, s1, it in spans if s0 < m.end() and s1 > m.start()]
                        if ws:
                            r['refs'].append([mp[key], line_rects(pg, ws)]); stats['cross-references'] += 1
                            src = sec_of.get(b['id'])
                            if src and src != mp[key]: links[(src, mp[key])] += 1
        for b in pg['bl']:
            o = {'r': pc(pg, b['x0'], b['y0'], b['x1'], b['y1'], 1.5), 't': b['text'], 'ln': [pc(pg, l['x0'], l['y0'], l['x1'], l['y1'], 0.5) + [' '.join(w['t'] for w in l['w'])] for l in b['lines']]}
            if b['role']: o['role'] = b['role']
            if b['c']: o['c'] = b['c']
            r['blocks'].append(o)
    changes = []
    if compare_dir:
        import importlib.util
        spec = importlib.util.spec_from_file_location('pgl_compare', os.path.join(os.path.dirname(os.path.abspath(__file__)), 'compare.py'))
        cm = importlib.util.module_from_spec(spec); spec.loader.exec_module(cm)
        if not os.path.exists(f'{compare_dir}/site/data.json'): miss.append(f'MISSING previous revision: {compare_dir}/site/data.json not found')
        else:
            changes, overlays, _, _ = cm.compare(compare_dir, work, [rec[pg['n']] for pg in raw])
            for i, c in enumerate(changes):
                c['i'] = i
                if c.get('r'): rec[c['p']].setdefault('chg', []).append({'r': c['r'], 'kind': c['kind'], 'label': c['label'], 'i': i, **({'bar': 1} if c.get('bar') else {})})
            for n in overlays: rec[n]['ovl'] = 1
            stats['changes since previous revision'] = len(changes)
    with open(f'{work}/site/data.json', 'w', encoding='utf-8') as f:
        f.write('[\n' + ',\n'.join(json.dumps(rec[pg['n']], ensure_ascii=False, separators=(',', ':')) for pg in raw) + '\n]\n')
    V = {k: M[k] for k in ('title', 'short', 'publisher', 'start', 'lenses', 'tickRow', 'tags', 'tagTitle', 'itemsTitle', 'itemsRow', 'metric', 'refs', 'pageLabels', 'extras', 'who', 'suggestions', 'hints', 'routeAsk', 'coreLabel', 'guideLabel', 'panelNote', 'arabicAudience', 'host', 'flips') if k in M}
    # prepared rewrites and answers point at blocks by id; drop any that do not exist and say so
    def has(bid):
        m = re.match(r'^(\d+):(\d+)$', str(bid)); return bool(m) and int(m[1]) in rec and int(m[2]) < len(rec[int(m[1])]['blocks'])
    def resolve(x, what):
        """A passage named by its words ({"page": 5, "text": "first words"}) or by a block id ("5:12"); ids only hold for one extract run."""
        if isinstance(x, dict):
            n, t = x.get('page'), alnum(x.get('text', ''))
            if n in P and t:
                for i, bb in enumerate(P[n]['bl']):
                    if t in alnum(bb['text']): return f'{n}:{i}'
            miss.append(f'MISSING {what}: no passage on page {n} contains "{x.get("text", "")[:60]}"'); return None
        if not has(x): miss.append(f'MISSING {what}: block {x} does not exist'); return None
        return str(x)
    if isinstance(M.get('flips'), list):  # rewrites can be listed with the passage named by its words
        V['flips'] = {}
        for f in M['flips']:
            bid = resolve(f, 'flip')
            if bid: V['flips'][bid] = {k: f[k] for k in ('plain', 'ar') if f.get(k)}
    elif 'flips' in V:
        V['flips'] = {bid: v for bid, v in V['flips'].items() if resolve(bid, 'flip')}
    if M.get('answers'):
        V['answers'] = []
        for a in M['answers']:
            ids = [r for r in (resolve(x, f'answer block for "{a.get("q", "")[:40]}"') for x in a.get('blocks', [])) if r]
            V['answers'].append({'q': a['q'], 'a': a['a'], 'blocks': ids})
    V['id'] = re.sub(r'[^a-z0-9]+', '-', (M.get('short') or M['title']).lower()).strip('-')[:40]
    V['rows'] = [[r[0], r[1]] for r in rows]
    V['terms'] = [[t[0], t[1]] for t in M.get('terms', [])]
    V['defs'] = {str(k): v for k, v in defs.items()}
    V['sections'] = [{k: S[k] for k in ('k', 'tab', 'label', 'name', 'range', 'colour', 'overview', 'brief', 'metrics', 'items', 'rows', 'sheet') if k in S} for S in M['sections']]
    page_sec = {n: S['k'] for S in M['sections'] for n in range(S['range'][0], S['range'][1] + 1)}
    for (src, dst), c in dlinks.items():  # a callout from one sheet to another is a link between their sections
        a_, b_ = page_sec.get(src), page_sec.get(dst)
        if a_ and b_ and a_ != b_: links[(a_, b_)] += c
    # every section gets a graph drawn from the pages themselves, whatever the model says
    lens_names = {str(l[1]).lower() for l in M.get('lenses', [])}
    doc_act = collections.Counter()
    for a in A.values():
        for who, e in a['act'].items(): doc_act[who] += e[0]
    keep = {w for w, c in doc_act.items() if c >= 2 or w.lower() in lens_names}
    for sv in V['sections']:
        a = A[sv['k']]; k = sv['k']
        sv['auto'] = {'w': a['w'], 'par': a['par'],
                      'out': sorted([[d, c] for (s, d), c in links.items() if s == k], key=lambda x: -x[1])[:6],
                      'in': sorted([[s, c] for (s, d), c in links.items() if d == k], key=lambda x: -x[1])[:6],
                      'nums': a['nums'][:8], 'duty': dict(a['duty']),
                      'act': sorted([[w, e[0], e[1][:6]] for w, e in a['act'].items() if w in keep], key=lambda x: -x[1])[:5],
                      'terms': [[ti, c] for ti, c in a['terms'].most_common(6)]}
    V['links'] = [[s, d, c] for (s, d), c in sorted(links.items(), key=lambda x: -x[1])]
    V['words'] = total_words
    # ---- tables, specification and minutes signals, and the pulse shown when the document opens
    tables, checks, actions = table_pass(raw, pc, stats)
    for n, ts in tables.items(): rec[n]['tables'] = ts
    subs = []; stds = collections.OrderedDict()
    for pg in raw:
        for b in pg['bl']:
            if (b['role'] or '').startswith('title'): continue
            t = b['text']
            if SUBMIT.search(t) and re.search(r'\b(?:shall|must|required|for (?:approval|review|acceptance))\b', t, re.I):
                subs.append({'b': b['id'], 't': (t[:150] + '…') if len(t) > 150 else t})
            for m in STD.finditer(t):
                k = re.sub(r':(?:19|20)\d\d$', '', re.sub(r'\s+', ' ', m.group(0)).strip())  # BS 7000-4:2013 counts as BS 7000-4
                if re.fullmatch(r'(?:EN|BS|ISO|UL)\s?\d{1,2}', k): continue  # "EN 1" or "UL 5" alone is too often not a standard
                stds.setdefault(k, [])
                if b['id'] not in stds[k]: stds[k].append(b['id'])
        for b in pg['bl']:  # "Action: ..." lines in minutes
            m = re.match(r'^\s*(?:action|act\.)\s*[:\-–]\s*(.{6,})', b['text'], re.I)
            if m: actions.append({'p': pg['n'], 'what': m.group(1)[:160], 'who': '', 'due': '', 'b': b['id']})
    stats['submittals'] = len(subs); stats['standards cited'] = len(stds)
    def ok(ids): return [x for x in ids if has(x)]
    pulse = {'items': [], 'found': []}
    for it in M.get('pulse') or []:
        bl = [r for r in (resolve(x, f'pulse block for "{it.get("label", "")[:40]}"') for x in it.get('blocks', [])) if r]
        pulse['items'].append({'label': it.get('label', ''), 'value': it.get('value', ''), 'must': bool(it.get('must', True)), 'blocks': bl})
    seen_v = set()
    for sv in V['sections']:  # numbers found on the pages, strongest first: deadlines, money, percentages
        for v, kind, bid, ctx in sv['auto']['nums']:
            if (v.lower(), sv['k']) in seen_v or re.search(r'https?://|\[accessed|available at|www\.', ctx, re.I): continue  # reference lists are not key numbers
            seen_v.add((v.lower(), sv['k'])); pulse['found'].append({'value': v, 'kind': kind, 'b': bid, 'ctx': ctx, 'k': sv['k']})
    order = {'period': 0, 'amount': 1, 'percentage': 2, 'date': 3}
    pulse['found'].sort(key=lambda x: order.get(x['kind'], 9)); pulse['found'] = pulse['found'][:24]
    kinds = collections.Counter(pg.get('kind', 'text') for pg in raw)
    pulse['facts'] = {'pages': len(raw), 'words': total_words, 'drawings': kinds.get('drawing', 0), 'ocr': sum(1 for pg in raw if pg.get('ocr')),
                      'tables': sum(len(v) for v in tables.values())}
    pulse['sheets'] = [[n, i.get('num', ''), i.get('title', ''), i.get('rev', '')] for n, i in sorted(sheets.items())]
    pulse['broken'] = [[n, x[1]] for n, xs in sorted(broken.items()) for x in xs]
    pulse['checks'] = checks; pulse['actions'] = actions[:80]; pulse['subs'] = subs[:120]
    pulse['marks'] = [{'p': pg['n'], 'r': [round(100 * m['bbox'][0] / pg['w'], 2), round(100 * m['bbox'][1] / pg['h'], 2), round(100 * (m['bbox'][2] - m['bbox'][0]) / pg['w'], 2), round(100 * (m['bbox'][3] - m['bbox'][1]) / pg['h'], 2)],
                       'type': m['type'], 'who': m['who'], 'text': m['text']} for pg in raw for m in pg.get('marks', [])][:200]
    stats['review marks'] += len(pulse['marks'])
    pulse['stds'] = [[k, v[:12]] for k, v in sorted(stds.items(), key=lambda kv: -len(kv[1]))[:60]]
    pulse['changes'] = [{k: c[k] for k in ('p', 'r', 'kind', 'label', 'old', 'new', 'went', 'came', 'i') if k in c} for c in changes]
    groups = collections.OrderedDict()  # the same change on many sheets (a new revision row) is listed once
    for c in changes:
        key = re.sub(r'^[^:]{1,40}: ', '', c['label']) if c.get('sheet') else c['label']
        g = groups.setdefault((key, c['kind']), {'label': key, 'kind': c['kind'], 'i': c['i'], 'p': c['p'], 'n': 0})
        g['n'] += 1
    pulse['chgList'] = [dict(g, label=(g['label'] if g['n'] == 1 else f"On {g['n']} sheets: {g['label']}")) for g in groups.values()]
    if changes and any(pg.get('ocr') for pg in raw): pulse['chgNote'] = 'Some pages were read from a scan, so small differences can be scanning noise: check each change on the page.'
    V['pulse'] = pulse
    for k in ('revision', 'previous'):
        if M.get(k): V[k] = M[k]
    # a small record of this build, kept with the published files so the next revision can be compared with it
    json.dump({'title': M['title'], 'short': M.get('short', ''), 'revision': M.get('revision', ''), 'pages': len(raw),
               'sheets': [[n, i.get('num', ''), i.get('rev', '')] for n, i in sorted(sheets.items())]}, open(f'{work}/site/meta.json', 'w', encoding='utf-8'), ensure_ascii=False)
    if auto_terms: V['autoTerms'] = True; V['terms'] = [[t[0], t[1]] for t in M['terms']]; V['defs'] = {str(k): v for k, v in defs.items()}
    if 'refs' in M: V['refs'] = M['refs']
    stats['key numbers'] = sum(len(sv['auto']['nums']) for sv in V['sections']); stats['links between sections'] = len(links)
    # ---- quality gate: the build still writes the file, but says plainly when the model is too thin to be worth handing over
    thin = []
    for S in M['sections']:
        if S.get('sheet'): continue
        if not S.get('overview') or len(S.get('brief') or []) < 2: thin.append(f'THIN section {S["k"]} ({S.get("label", "")}): add an overview and 2 to 6 brief points in your own words')
    if len(raw) >= 4 and len(M.get('answers') or []) < 5: thin.append(f'THIN answers: {len(M.get("answers") or [])} prepared, at least 5 are needed (8 to 12 is the target)')
    if M.get('host') and len(M.get('flips') or {}) < 3: thin.append(f'THIN flips: {len(M.get("flips") or {})} prepared rewrites, at least 3 are needed (10 to 20 is the target)')
    if auto_terms: thin.append(f'NOTE terms: the model had none, so {len(M["terms"])} were read from "X means ..." wording on the pages. Write your own list if the document defines terms another way')
    if auto_refs: thin.append('NOTE cross-references: the model had none, so they were derived from the section labels')
    if not stats['cross-references'] and sum(1 for S in M['sections'] if not S.get('sheet')) >= 2 and any(re.search(r'\b(?:Clause|Article)s?\s+\d|\b[Ss]ee\s+(?:Section|Paragraph)\s+\d', b['text']) for pg in raw for b in pg['bl']):
        thin.append('NOTE cross-references: the pages cite clauses or sections but none became a link. Label sections "Clause N" (one number each), or add "refs" to the model (see model-guide.md)')
    # the reader template sits next to this script, or in an assets folder beside the scripts folder
    tpath = next((t for t in (f'{kit}/template.html', os.path.join(kit, '..', 'assets', 'template.html'), f'{kit}/assets/template.html') if os.path.exists(t)), None)
    if not tpath: sys.exit(f'template.html not found in {kit} or in an assets folder next to it')
    tpl = open(tpath, encoding='utf-8').read()
    assert '/*MODEL*/null' in tpl
    html = tpl.replace('/*MODEL*/null', json.dumps(V, ensure_ascii=False, separators=(',', ':')).replace('<', '\\u003c'))
    html = html.replace('<title>Living PDF</title>', '<title>' + (M.get('artifactTitle') or 'Living ' + (M.get('short') or M['title'])).replace('<', '') + '</title>')
    with open(f'{work}/site/data.json', 'w', encoding='utf-8') as f:  # written again: tables and checks are added after the first write
        f.write('[\n' + ',\n'.join(json.dumps(rec[pg['n']], ensure_ascii=False, separators=(',', ':')) for pg in raw) + '\n]\n')
    open(f'{work}/site/index.html', 'w', encoding='utf-8').write(html)
    if single:
        # one file that opens anywhere: page data and images travel inside the HTML
        import base64, io
        def uri(path, width, q):
            im = Image.open(path).convert('RGB')
            if im.size[0] > width: im = im.resize((width, round(width * im.size[1] / im.size[0])), Image.LANCZOS)
            buf = io.BytesIO(); im.save(buf, 'JPEG', quality=q, optimize=True)
            return 'data:image/jpeg;base64,' + base64.b64encode(buf.getvalue()).decode()
        drw = [pg for pg in raw if pg.get('zoom')]
        inline = {'data': [rec[pg['n']] for pg in raw], 'p': [uri(f"{work}/site/p/{pg['n']:02d}.jpg", 1800 if pg.get('zoom') else 1100, 70) for pg in raw], 't': [uri(f"{work}/site/t/{pg['n']:02d}.jpg", 220, 62) for pg in raw]}
        if drw and len(drw) <= 20:  # a lighter deep-zoom image inside the file; larger sets use --folder
            inline['z'] = [uri(f"{work}/site/z/{pg['n']:02d}.jpg", 2800, 62) if pg.get('zoom') else None for pg in raw]
        if os.path.isdir(f'{work}/site/d'):
            inline['d'] = [('data:image/png;base64,' + base64.b64encode(open(f"{work}/site/d/{pg['n']:02d}.png", 'rb').read()).decode()) if os.path.exists(f"{work}/site/d/{pg['n']:02d}.png") else None for pg in raw]
            inline['o'] = [uri(f"{work}/site/o/{pg['n']:02d}.jpg", 1800, 66) if os.path.exists(f"{work}/site/o/{pg['n']:02d}.jpg") else None for pg in raw]
        assert 'const INLINE=/*INLINE*/null;' in html
        # the single file must work with no network at all: drop the web-font links, system fonts take over
        html = '\n'.join(l for l in html.split('\n') if 'fonts.googleapis.com' not in l and 'fonts.gstatic.com' not in l)
        one = html.replace('const INLINE=/*INLINE*/null;', 'const INLINE=' + json.dumps(inline, ensure_ascii=False, separators=(',', ':')).replace('<', '\\u003c') + ';')
        os.makedirs(f'{work}/out', exist_ok=True)
        name = re.sub(r'[^A-Za-z0-9 \-]+', '', M.get('artifactTitle') or 'Living ' + (M.get('short') or M['title'])).strip() or 'Living PDF'
        path = f'{work}/out/{name}.html'
        open(path, 'w', encoding='utf-8').write(one)
        print(f'single file: {path} ({os.path.getsize(path) / 1e6:.1f} MB)')
    if folder:
        # an offline folder for large documents and drawing sets: open index.html from disk, no server needed
        import shutil, zipfile
        name = re.sub(r'[^A-Za-z0-9 \-]+', '', M.get('artifactTitle') or 'Living ' + (M.get('short') or M['title'])).strip() or 'Living PDF'
        dst = f'{work}/out/{name}'
        if os.path.isdir(dst): shutil.rmtree(dst)
        os.makedirs(dst)
        off = '\n'.join(l for l in html.split('\n') if 'fonts.googleapis.com' not in l and 'fonts.gstatic.com' not in l)
        off = off.replace('<!--DATAJS-->', '<script src="data.js"></script>', 1)
        open(f'{dst}/index.html', 'w', encoding='utf-8').write(off)
        open(f'{dst}/data.js', 'w', encoding='utf-8').write('window.LIVE_DATA=' + json.dumps([rec[pg['n']] for pg in raw], ensure_ascii=False, separators=(',', ':')) + ';\n')
        for sub in ('p', 't', 'z', 'd', 'o'):
            if os.path.isdir(f'{work}/site/{sub}') and os.listdir(f'{work}/site/{sub}'): shutil.copytree(f'{work}/site/{sub}', f'{dst}/{sub}')
        zp = f'{work}/out/{name}.zip'
        with zipfile.ZipFile(zp, 'w', zipfile.ZIP_STORED) as z:  # pictures are already compressed
            for root, _, files in os.walk(dst):
                for f in files: z.write(os.path.join(root, f), os.path.relpath(os.path.join(root, f), f'{work}/out'))
        print(f'offline folder: {dst} and {zp} ({os.path.getsize(zp) / 1e6:.1f} MB): unzip, then open index.html')
    print('pages', len(raw), '| sections', len(M['sections']), '|', ', '.join(f'{k} {v}' for k, v in stats.items() if v), '| glossary anchors', len(defs))
    for m in miss: print(m)
    for t in thin: print(t)
    gaps = [t for t in thin if t.startswith('THIN')]
    if miss: print(f'NOT READY: {len(miss)} missing' + (f' and {len(gaps)} thin' if gaps else '') + '. Fix model.json from the text files and build again')
    elif gaps and not allow_thin: print(f'NOT READY: {len(gaps)} thin. The file was written but it is a basic result. Fill the gaps in model.json and build again')
    else: print('OK, nothing missing')

def sample_colour(path):
    """The most common clearly coloured tone on the page, so each section keeps the document's own colour."""
    try: im = Image.open(path).convert('RGB').resize((60, 85))
    except Exception: return None
    c = collections.Counter()
    px = im.tobytes()
    for i in range(0, len(px), 3):
        r, g, b = px[i], px[i + 1], px[i + 2]
        h, s, v = colorsys.rgb_to_hsv(r / 255, g / 255, b / 255)
        if s > 0.18 and v > 0.5: c[(r // 16 * 16 + 8, g // 16 * 16 + 8, b // 16 * 16 + 8)] += 1
    if not c or c.most_common(1)[0][1] < 25: return None
    r, g, b = c.most_common(1)[0][0]
    h, s, v = colorsys.rgb_to_hsv(r / 255, g / 255, b / 255)
    r, g, b = colorsys.hsv_to_rgb(h, min(s, 0.45), max(v, 0.82))
    return '#%02x%02x%02x' % (round(r * 255), round(g * 255), round(b * 255))

if __name__ == '__main__':
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    cmp_ = next((a.split('=', 1)[1] for a in sys.argv[1:] if a.startswith('--compare=')), None)
    main(args[0], args[1] if len(args) > 1 else os.path.dirname(os.path.abspath(__file__)), '--single' in sys.argv[1:], '--allow-thin' in sys.argv[1:], '--folder' in sys.argv[1:], cmp_)
