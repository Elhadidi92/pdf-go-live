# PDF Go Live

**A Claude skill that turns any PDF into a living document.** You keep the real pages, exactly as they were printed, and the pages answer back.

Acrobat lets you annotate a PDF. PDF Go Live lets the PDF answer you: ask a question and the document turns to the page and lights up the passage that answers it. Click a section title and it opens as a graph. Click a callout on a drawing and you land on the detail it points to. A bill of quantities checks its own arithmetic.

![The pulse: what you must know before page 1](docs/1-open.png)

It works on contracts, specifications, drawing sets (CAD exports, scans and marked-up sheets), bills of quantities, schedules, minutes, reports, and mixed packages of all of these.

**Try it now:** download [`examples/living-steel-package.html`](examples/living-steel-package.html) and open it in any browser. It was built from [`examples/example-package.pdf`](examples/example-package.pdf), an 8-page synthetic tender package (specification, BOQ, minutes and five drawing sheets).

## What the reader gets

| Where | What happens |
|---|---|
| **Pulse**, before page 1 | Must know, worth knowing, key numbers, sheet index, arithmetic to check, review marks, actions, submittals and standards. Every line opens its passage |
| **Talk** | Ask a question. The document turns to the answer and lights it up on the page |
| **Section title or sheet number** | A graph of that section: links in and out, key numbers, who must act, and a short brief |
| **Callout bubble on a drawing** | Jumps to the sheet and lights the detail. A dashed red box marks a sheet that isn't in the set |
| **Zoom on a drawing** | Deep zoom, pinned notes, and a before-and-after fade between revisions |
| **Table** | Sort, filter, totals, copy as CSV. Red cells are printed amounts that don't add up |
| **Paragraph** | Listen, Flip (plain English, Arabic, original), Ask, Note, Highlight |
| **Wall** | Every page at once |
| **My route** | Fold the document down to the pages you care about |
| **New revision** | What changed since the last one: text changes marked in place, drawings overlaid in red and green |

| Answer lit on the page | A BOQ line that doesn't add up | Flip a clause into plain English or Arabic |
|---|---|---|
| ![](docs/5b-prepared-answer.png) | ![](docs/v2-table.png) | ![](docs/6b-prepared-flip.png) |

## How it works

Claude does the reading. The scripts do the rest.

1. **Extract** (`extract.py`): page images, a word-position map, tables, review marks, OCR for scans, and deep-zoom images for drawing sheets.
2. **Model** (Claude): reads every page and writes `model.json`, which holds the pulse, prepared answers, section briefs and plain-English or Arabic rewrites. Every claim must cite the passage that proves it.
3. **Build** (`build.py`): one HTML file (up to about 40 pages) or a folder plus zip for bigger sets. The build refuses to finish quietly: it lists anything in the model it couldn't find on the page.
4. **Check** (`check.py`, optional): opens the result in a headless browser, clicks through it and takes screenshots.

The output is a self-contained page with no server and no account. Nothing is uploaded unless the reader chooses to paste their own Claude API key for live answers.

## Install

### Claude Code

```bash
git clone https://github.com/Elhadidi92/pdf-go-live
cp -r pdf-go-live/skill/pdf-go-live ~/.claude/skills/
pip install -r pdf-go-live/requirements.txt
python3 -m playwright install chromium   # optional: only for the click-test (check.py)
```

Downloaded the ZIP from GitHub instead of cloning? The folder is called `pdf-go-live-main`, so use that name in place of `pdf-go-live` above.

Then ask Claude: *"Make this PDF live: contract.pdf"*.

### Claude.ai (Settings → Capabilities → Skills)

Download the ready-made skill zip from [Google Drive](https://drive.google.com/drive/folders/1oeDA8ekM9LznjZt0S6x-YDYS5HIh39Y6) (or zip the `skill/pdf-go-live` folder yourself) and upload it. Code execution must be on.

### Other agents

`SKILL.md` is plain Markdown instructions and the kit is plain Python, so any agent that can read files and run Python can follow it.

### Requirements

- Python 3.10+ with `pymupdf` (or the poppler tools `pdftotext` / `pdftoppm`), `pillow`, `numpy` and `scipy`
- `tesseract`, only for scanned PDFs (`--lang=ara+eng` for Arabic scans)
- `playwright`, only for the optional click-test

## Run the kit by hand

```bash
KIT=skill/pdf-go-live/kit
python3 -I $KIT/extract.py examples/example-package.pdf work
cp $KIT/example-model.json work/model.json        # normally Claude writes this
python3 -I $KIT/build.py work --single             # -> work/out/Living Steel package.html
python3 -I $KIT/check.py work --offline            # optional: screenshots in work/shots
```

`examples/make_example.py` regenerates the sample PDF (needs `reportlab`).

## Privacy

- The output contains the whole document, as page images and text. Treat it like the PDF itself.
- When you build it, Claude reads the document. Follow your organisation's rules before you run it on confidential material.
- Set `"liveKey": false` in the model to remove the "paste your own API key" option from a file that must stay offline.

## Limits

- Arithmetic is checked only on ruled tables with a text layer and Qty / Rate / Amount columns, never on scanned tables.
- Large real drawing sets and real consultant mark-ups have had little testing. Dense linework, rotated text and unusual title blocks lower the callout hit rate. A callout is linked only to a sheet the build found, so a miss shows as plain drawing, never as a wrong link.
- Review marks saved as PDF annotations are listed. Markups flattened into the drawing are not.
- Right-to-left source documents haven't been tested. Arabic rewrites (Flip) work.
- Live answers in the offline file use the reader's own Claude API key and are charged to their account.

## Licence

MIT. See [LICENSE](LICENSE).
