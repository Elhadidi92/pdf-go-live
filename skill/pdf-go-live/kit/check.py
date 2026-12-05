#!/usr/bin/env python3
"""Living PDF kit, step 3: open the built page in a headless browser and exercise it.

Usage: python3 -I check.py <workdir> [--offline]
With --offline it opens the single file in <workdir>/out straight from disk, with no stand-ins,
which is how the file behaves outside Claude.
Serves <workdir>/site locally with stand-in replies for the Claude features (ask, read aloud,
dictation), clicks through every kind of interaction and saves screenshots to <workdir>/shots.
Prints a JSON report; "errors" must be empty. Stand-in replies prove the plumbing, not the
quality of real answers.
"""
import sys, os, json, subprocess, time, socket
from playwright.sync_api import sync_playwright
STUB = """
window.claude={use:async(n)=>{
 if(n==='sample'){return async(input,opts)=>{
   if(input.includes('JSON object')){const ids=[...input.matchAll(/\\[(\\d+:\\d+)\\]/g)].map(x=>x[1]);return {text:'Here you go: '+JSON.stringify({answer:'Stand-in answer for the test.',blocks:ids.slice(0,3)})};}
   if(opts&&opts.onText)opts.onText({text:'…'});
   return {text: input.includes('Arabic')?'نص عربي تجريبي يحل محل الفقرة الأصلية في مكانها.':'Stand-in plain rewrite. Short sentences. Same meaning.'};};}
 if(n==='tts')return {speak:async()=>{},stop(){},onState(){},onLine(){}};
 if(n==='dictation')return {start:async()=>{},stop:async()=>{},onPartial(){},onFinal(){},onState(){}};
 return null;}};
"""
def main(work, offline=False, folder=False):
    global MODEL
    work = os.path.abspath(work)
    MODEL = json.load(open(os.path.join(work, 'model.json'), encoding='utf-8'))
    os.makedirs(f'{work}/shots', exist_ok=True)
    srv = None
    if offline:
        import glob
        import pathlib
        if folder: url = pathlib.Path(sorted(glob.glob(f'{work}/out/*/index.html'))[0]).as_uri()
        else: url = pathlib.Path(sorted(glob.glob(f'{work}/out/*.html'))[0]).as_uri()
    else:
        s = socket.socket(); s.bind(('127.0.0.1', 0)); port = s.getsockname()[1]; s.close()
        srv = subprocess.Popen([sys.executable, '-m', 'http.server', str(port), '--bind', '127.0.0.1'], cwd=f'{work}/site', stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(1); url = f'http://127.0.0.1:{port}/index.html'
    errs = []; info = {'mode': 'single file, no Claude features' if offline else 'served, stand-in Claude features'}
    try:
        with sync_playwright() as p:
            b = p.chromium.launch(); pg = b.new_page(viewport={'width': 1360, 'height': 940}, reduced_motion='reduce')
            if not offline: pg.add_init_script(STUB)
            pg.on('console', lambda m: errs.append(m.text) if m.type == 'error' else None)
            pg.on('pageerror', lambda e: errs.append('PAGEERROR ' + str(e)))
            outside = []; pg.on('request', lambda r: outside.append(r.url[:80]) if offline and not r.url.startswith(('file:', 'data:', 'blob:')) else None)
            pg.goto(url); pg.wait_for_timeout(1200)
            shot = lambda name: pg.screenshot(path=f'{work}/shots/{"offline-" if offline else ""}{name}.png')
            count = lambda sel: pg.locator(sel).count()
            info['counts'] = {k: count(v) for k, v in {'pages': '.pg', 'paragraphs': '.blk', 'terms': '.term', 'links': '.ref', 'titles': '.title', 'row labels': '.rowlab', 'tick boxes': '.tick', 'painted items': '.task', 'tabs': '#tabs button'}.items()}
            shot('1-open')
            info['started'] = pg.evaluate('!!window.__booted'); info['not started notice'] = count('#nojs')
            if not info['started']: errs.append('the page did not start')
            v2 = {k: count(v) for k, v in {'pulse boxes': '#pulse .pbox', 'callouts': '.callout', 'missing-sheet marks': '.brk', 'zoomable sheets': '.zbtn', 'tables': '.tbtn', 'amounts to check': '.chk', 'change marks': '.chgm,.chgbar', 'submittal ticks': 'input[data-tick^="sub_"]'}.items()}
            info['live layer'] = v2
            if v2['callouts']:
                before = pg.evaluate('scrollY'); el = pg.locator('.callout').first; el.scroll_into_view_if_needed(); el.click(force=True); pg.wait_for_timeout(900)
                info['callout jumped'] = abs(pg.evaluate('scrollY') - before) > 50; shot('v2-callout')
            if v2['zoomable sheets']:
                pg.locator('.zbtn').first.click(force=True); pg.wait_for_timeout(1200); info['zoom opened'] = not pg.locator('#zoom').is_hidden()
                img = pg.evaluate("(()=>{const i=document.querySelector('#zimg');return i?[i.naturalWidth,i.naturalHeight]:null})()"); info['zoom image px'] = img
                if count('#zlayer .callout'): pg.locator('#zlayer .callout').first.click(); pg.wait_for_timeout(1200); info['zoom followed callout to'] = pg.inner_text('.zhead b')
                pg.click('[data-act="zpinmode"]'); st = pg.locator('#zstage').bounding_box(); pg.mouse.click(st['x'] + st['width'] * 0.4, st['y'] + st['height'] * 0.4); pg.wait_for_timeout(300)
                if count('#zcmp'): pg.fill('#zcmp', 'Check test pin'); pg.click('[data-act="zsave"]'); pg.wait_for_timeout(300)
                info['pin placed'] = count('#zlayer .pindot'); shot('v2-zoom'); pg.click('[data-act="zclose"]'); pg.wait_for_timeout(300)
            if v2['tables']:
                pg.locator('.tbtn').first.click(force=True); pg.wait_for_timeout(500); info['table rows shown'] = count('#tsheet tbody tr'); pg.locator('[data-act="tsort"]').last.click(); pg.wait_for_timeout(200)
                info['flagged cells'] = count('td.flag'); shot('v2-table'); pg.click('[data-act="tclose"]')
            if v2['change marks']:
                pg.locator('.chgm,.chgbar').first.click(force=True); pg.wait_for_timeout(300); info['change popup'] = pg.inner_text('#pop h4') if count('#pop h4') else None; shot('v2-change'); pg.keyboard.press('Escape')
            pg.evaluate('scrollTo(0,0)'); pg.wait_for_timeout(200)
            def show(sel):
                pg.evaluate("s=>{const e=document.querySelector(s);const r=e.getBoundingClientRect();window.scrollTo(0,r.top+scrollY-innerHeight*0.3)}", sel); pg.wait_for_timeout(250)
            if info['counts']['titles']:
                show('.title'); pg.click('.title'); pg.wait_for_timeout(300); info['graph'] = count('.spanel'); shot('2-title-graph'); pg.click('[data-act="close-panel"]')
            if info['counts']['terms']:
                show('.term'); pg.click('.term'); pg.wait_for_timeout(200); info['term'] = pg.inner_text('#pop h4'); pg.click('[data-act="follow"]'); pg.wait_for_timeout(500); shot('3-follow'); pg.click('[data-act="follow-done"]')
            if info['counts']['links']:
                show('.ref'); pg.click('.ref'); pg.wait_for_timeout(250); info['link'] = pg.inner_text('#pop h4'); shot('4-link-peek'); pg.keyboard.press('Escape')
            if info['counts']['row labels']:
                show('.rowlab'); pg.click('.rowlab'); pg.wait_for_timeout(250); info['row'] = pg.inner_text('#pop h4'); pg.keyboard.press('Escape')
            if info['counts']['tick boxes']:
                show('.tick input'); pg.check('.tick input')
            # talk
            pg.click('#d-talk'); sug = pg.locator('.sug button')
            q = sug.first.inner_text() if sug.count() else 'What is this document about?'
            pg.fill('#talkq', q); pg.click('#talkform button[type=submit]'); pg.wait_for_timeout(900)
            info['talk'] = {'question': q, 'answer': pg.inner_text('#anst'), 'lit': count('.amn')}; shot('5-talk')
            if count('[data-act="ans-pin"]'): pg.click('[data-act="ans-pin"]')
            pg.click('[data-act="ans-close"]')
            # answers prepared at conversion (model.answers): asked in other words, must still be found
            if offline and MODEL.get('answers'):
                pa = MODEL['answers'][-1]; pg.click('#d-talk'); pg.fill('#talkq', pa['q'].rstrip('?').lower() + ' please?'); pg.click('#talkform button[type=submit]'); pg.wait_for_timeout(700)
                info['prepared answer'] = {'asked': pa['q'], 'matched': pg.inner_text('#anst') == pa['a'], 'lit': count('.amn')}; shot('5b-prepared-answer'); pg.click('[data-act="ans-close"]')
            # a long paragraph for note, highlight and flip
            target = pg.evaluate("""()=>{let best=null;(document.querySelectorAll('.pg:not([data-kind="drawing"]) .blk').length?document.querySelectorAll('.pg:not([data-kind="drawing"]) .blk'):document.querySelectorAll('.blk')).forEach(e=>{const r=e.getBoundingClientRect();const a=r.width*r.height;if(!best||a>best.a)best={a,id:e.dataset.blk};});return best.id}""")
            sel = f'.blk[data-blk="{target}"]'
            def tap():
                show(sel)
                pt = pg.evaluate("""s=>{const e=document.querySelector(s),r=e.getBoundingClientRect();for(let fy=0.1;fy<1;fy+=0.1)for(let fx=0.05;fx<1;fx+=0.05){const x=r.left+r.width*fx,y=r.top+r.height*fy;if(document.elementFromPoint(x,y)===e)return [x,y];}return null}""", sel)
                if pt: pg.mouse.click(pt[0], pt[1])
                else: pg.locator(sel).click(force=True)
                pg.wait_for_timeout(120)
            tap(); info['bubble'] = pg.inner_text('#bubble').split('\n')
            pg.click('[data-act="note-blk"]'); pg.fill('#cmp', 'Test note from the kit check'); pg.click('[data-act="save-note"]'); pg.wait_for_timeout(200)
            tap(); pg.click('[data-act="hl-blk"]')
            if 'Flip' in info['bubble']:
                tap(); pg.click('[data-act="flip-menu"]'); pg.click('#bubble [data-m]'); pg.wait_for_timeout(400)
            info['flip'] = count('.flip'); info['notes'] = count('.sn'); shot('6-flip-note')
            if info['flip']: pg.click('.flip [data-m="orig"]'); pg.wait_for_timeout(150)
            # rewrites prepared at conversion (model.flips) must work with no AI behind the page
            baked = pg.evaluate('Object.keys((typeof M!=="undefined"&&M.flips)||{})')  # the rewrites as the build resolved them
            if baked:
                sel = f'.blk[data-blk="{baked[0]}"]'
                if count(sel):
                    tap(); pb = pg.inner_text('#bubble').split('\n')
                    if 'Flip' in pb:
                        pg.click('[data-act="flip-menu"]'); modes = pg.locator('#bubble [data-m]').all_inner_texts(); pg.click('#bubble [data-m]'); pg.wait_for_timeout(300)
                        info['prepared flip'] = {'block': baked[0], 'modes': modes, 'shown': pg.inner_text('.flip .fx')[:90]}; shot('6b-prepared-flip')
                        pg.click('.flip [data-m="orig"]'); pg.wait_for_timeout(150)
                    else: info['prepared flip'] = {'block': baked[0], 'error': 'no Flip button', 'bubble': pb}
                else: info['prepared flip'] = {'block': baked[0], 'error': 'block not on page'}
            # wall and route
            pg.click('#d-wall'); pg.wait_for_timeout(500); info['wall pages'] = count('.wp')
            if count('#wterm option') > 1: pg.select_option('#wterm', index=1); pg.wait_for_timeout(400)
            shot('7-wall'); pg.click('[data-act="wall-close"]')
            pg.click('#d-route'); pg.wait_for_timeout(200); info['route'] = pg.inner_text('#slot .big >> nth=1'); shot('8-route')
            pg.click('[data-act="rt-apply"]'); pg.wait_for_timeout(500)
            if offline:
                # notes travel as a small file: save, wipe, load back
                pg.click('#d-notes'); pg.wait_for_timeout(200)
                if count('[data-act="export-notes"]'):
                    with pg.expect_download() as dl: pg.click('[data-act="export-notes"]')
                    nf = os.path.join(work, 'shots', dl.value.suggested_filename); dl.value.save_as(nf)
                    before = len(json.load(open(nf, encoding='utf-8'))['state']['pins'])
                    pg.evaluate('localStorage.clear()'); pg.reload(); pg.wait_for_timeout(1200)
                    pg.click('#d-notes'); pg.wait_for_timeout(200); wiped = count('.dn')
                    pg.set_input_files('#notesfile', nf); pg.wait_for_timeout(500)
                    info['notes file'] = {'saved notes': before, 'after wipe': wiped, 'after load': count('.dn')}
                pg.click('[data-act="drawer-close"]')
                info['outside requests'] = outside
                if outside: errs.append('single file made outside requests: ' + ', '.join(outside[:3]))
            info['open after fold'] = pg.evaluate("[...document.querySelectorAll('.pg')].filter(e=>!e.hidden).length")
            shot('9-folded')
            info['sideways scroll'] = pg.evaluate("document.documentElement.scrollWidth>document.documentElement.clientWidth")
            b.close()
    finally:
        if srv: srv.terminate()
    info['errors'] = errs
    print(json.dumps(info, indent=1, ensure_ascii=False))

if __name__ == '__main__':
    main(sys.argv[1], '--offline' in sys.argv[2:] or '--folder' in sys.argv[2:], '--folder' in sys.argv[2:])
