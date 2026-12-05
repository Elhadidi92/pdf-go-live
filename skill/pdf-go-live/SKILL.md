---
name: "pdf-go-live"
description: "Turn any PDF into a living document: the real pages made clickable, with a must-know pulse, answers that light up their passage, drawings with callouts and zoom, live tables and revision compare. Use when someone asks to make a PDF live, interactive or easier to read, or says PDF Go Live or living PDF."
---

# PDF Go Live

PDF Go Live turns a PDF into a living document. The reader sees the real pages exactly as printed, and everything live happens on the page:

- It opens with a **pulse** card of what matters.
- Titles open into graphs.
- Terms and cross-references answer where they sit.
- A question makes the document turn to the answer and light it up.
- Drawing callouts jump to the detail they call.
- Tables sort, total and flag their own arithmetic.
- A new revision shows what changed.

Works on contracts, specifications, drawing sets (CAD exports, scans and marked-up sheets), bills of quantities, schedules, minutes, reports, and mixed packages of all of these.

Two designs were tried and dropped, and they are the easy mistakes:

- **Rebuilding the document as a dashboard.** Any chatbot can turn a PDF into a new HTML page. The pages themselves must stay.
- **Putting a toolbar and pop-ups on top of the pages.** The page is the only thing on screen, with one floating dock.

So do not redesign the reader and do not summarise the document into a new layout. Use the kit as it is. Your real work is step 2: reading the document and deciding what matters in it.

## The kit

The kit is the `kit` folder beside this file. Below, `KIT` means its full path (for example `~/.claude/skills/pdf-go-live/kit`). It holds `extract.py`, `build.py`, `compare.py`, `check.py`, `template.html`, `model-guide.md` and `example-model.json`.

Keep the working folder (`work` below) separate from the kit folder. If the kit is missing, stop and say so. Do not rebuild the reader from memory: the template is about 115 KB of tested code, and a rewrite will drift from the design.

`KIT/model-guide.md` holds every model field, how to name passages by their words, and shapes by document type. `KIT/example-model.json` is a complete model for `examples/example-package.pdf` in the repository: a specification, a bill of quantities, minutes and five drawing sheets.

## What you need

- Python with Pillow, numpy and scipy, plus either the poppler tools (`pdftotext`, `pdftoppm`) or PyMuPDF. PyMuPDF is also what reads ruled tables and review marks.
- The `tesseract` program, for scanned pages.
- Playwright, for step 4. Without it, say the result was not click-tested.

Before you start, settle two things with the user in one short message at most:

- **Size.** Above about 150 pages, or 60 drawing sheets, say it will take a while and ask which part matters most. `--pages=A-B` extracts a range.
- **Confidentiality.** The result holds the whole document, as page images and text. If the PDF is marked confidential, say so and ask whether to go on. Otherwise carry on without asking.

## Step 1: extract

```
python3 -I KIT/extract.py "<file.pdf>" work [--pages=A-B] [--lang=eng] [--budget=SECONDS]
```

This writes page images, thumbnails, deep-zoom images for drawing sheets (`site/z`), a word-position map (`raw.json`) and one text file per page (`text/NN.txt`). Each text file starts with a line giving the page's kind:

- `drawing`: a sheet with a frame and title block.
- `read by OCR`: the page was a scan.
- `table(s)`: ruled tables were read.
- `review mark(s)`: the PDF carries comments or markups. Each is listed on a `[mark]` line with its type, author and text; cite them in the model where they matter (for example a must-know item for an open consultant comment).

Two-page spreads are split only when nothing crosses the fold, so page numbers in the output can differ from the PDF's own: always use the output numbers.

**Scans.** A line starting `OCR:` means scanned pages were read with tesseract. A line starting `WARNING:` means this session has no OCR: stop and ask for a version with a text layer. For a scan in another language use `--lang=ara+eng`. A line starting `PARTIAL` means the time budget ran out: run the same command again and it carries on where it stopped. Every run reads at least one more page, so repeating always finishes.

Read every text file. For drawing sheets, also look at `text/tb-NN.jpg`, the title-block corner, so you can correct a sheet number, title or revision the build misreads. Look at a few page images too.

## Step 2: write the model

Read `KIT/model-guide.md` in full, then write `work/model.json`. Use `KIT/example-model.json` to see the shape.

Always include:

- **`pulse`:** 4 to 8 items a reader must know before anything else, each citing its passages. Conflicts between documents, deadlines, money, open review comments and missing items come first.
- **`answers`:** 8 to 12 questions a real reader would ask, each answer at most 40 words and citing the passages that prove it.
- **`sections`** with an `overview` and two to six `brief` points each. Leave drawing sheets out: they become sections of their own.

Name passages by their words (`{"page": 5, "text": "first words of the block"}`), not by block id.

If the user wants a file they can send (step 5B), also set `"host": "claude"` and add `flips`: plain-English rewrites of the 10 to 20 hardest paragraphs, with Arabic when the reader wants it.

Rules that keep it honest:

- **Anchors are copied, not written.** Titles and passage words are the document's own, copied from the text files.
- **Every claim cites the passage that proves it**, not a nearby one.
- **Your words are labelled as yours.** Never state a number, date or party the document does not state. On scans, check numbers against the page image.
- **A rewrite keeps every obligation, number and condition** of the original.

## Step 3: build

```
python3 -I KIT/build.py work [--single] [--folder] [--compare=<previous work folder>]
```

- `--single` writes one HTML file for documents up to about 40 pages.
- `--folder` writes a folder and a zip (`index.html`, `data.js`, images) that opens from disk. Use it for large documents and drawing sets.
- `--compare` shows what changed since a previous revision. See step 6.

Read the report:

- `MISSING` lines name something in the model that was not found. Fix them from the text files.
- `THIN` lines name what is too thin to hand over.
- `NOTE` lines say what the build supplied itself.
- `tables whose arithmetic was not checked` means most lines failed, so the columns were probably misread; check that table by eye before saying anything about its sums.

Build again until the last line reads `OK, nothing missing`. If something truly cannot be anchored, remove it from the model and say so.

## Step 4: check

```
python3 -I KIT/check.py work            # the artifact version, with stand-in Claude replies
python3 -I KIT/check.py work --offline  # the single file
python3 -I KIT/check.py work --folder   # the offline folder
```

`errors` must be empty, `started` must be true, and `live layer` should show what you expect: callouts on drawings, tables, change marks. Look at the screenshots in `work/shots` and fix what is visibly wrong. The check uses stand-in replies for Claude, so it proves the plumbing, not the quality of real answers.

## Step 5: deliver

Choose one. If the user has not said, use B, which works everywhere. Use A only when this session can publish Claude artifacts from files.

**B. Offline file or folder.** For email, a shared drive or a laptop with no Claude. Build with `--single` for up to about 40 pages, otherwise `--folder` and hand over the zip; the reader unzips it and opens `index.html`.

In the file, prepared answers light up their passages, other questions point to the closest passages, Flip works on the prepared paragraphs, and "Ask Claude" copies the passage and a prompt. In Talk, the reader can also paste their own Claude API key for live answers. The key is held in the page's memory only and sent only to api.anthropic.com. Set `"liveKey": false` in the model to hide this option for a document that must not leave the reader's machine (it is always hidden when `host` is `copilot`). Say that live answers depend on the reader's key and are charged to their account.

**A. Live Claude artifact.** The full experience: Claude answers any question and the document points to the answer, any paragraph can be rewritten on the spot, voice in and out, and notes are saved to the reader's account.

1. Publish everything in `work/site` as an artifact from files: `index.html`, `data.json`, `meta.json` and the image folders `p`, `t`, `z`, `d`, `o` (whichever exist). Title it `Living <short name>` so the next revision can find it. Send large sets in batches to the same artifact.
2. Then declare its capabilities: `{"db": {}, "user": {}, "dictation": {}, "tts": {}, "sample": {}}`. A new page is published first and declared second.

The artifact is private to the user until they share it. Talk, Ask and Flip send the passages involved to Claude.

## Step 6: a new revision of the same document

When the user brings a document that has been made live before (same name, new revision):

1. Find the earlier build. If its work folder is still on disk, use it. If the user still has the earlier PDF, extract and build it into its own folder first. Confirm with the user that this is a new revision of the same document before changing anything: a name match can be a different document.
2. Set `revision` and `previous` in the model, starting from the earlier `site/meta.json` revision (`R00` becomes `R01`). Build with `--compare=<earlier work folder>`.
3. Deliver as in step 5, including the new `d` and `o` folders.

If the earlier version was published as a Claude artifact, fetch its compare pack (`data.json`, `meta.json` and every `p/NN.jpg`) into `prev/site/` with the artifacts file-reading tool, check each file's sha256 against the artifact's file list, build with `--compare=prev`, and republish into the same artifact.

Revisions are kept in the build folders or the artifact, not in Claude's memory: say so if asked.

## What to tell the user

Keep it short and scannable, result first:

- A small table of what to click and what happens, using examples from this document.
- What was checked and what was not. Real answers, the Arabic, voice input and read-aloud are untested until someone opens it.
- Which parts are your interpretation: pulse labels, briefs, answers, rewrites.
- Anything left out because it could not be anchored, and any sheet the build could not read.
- If pages were read by OCR: names, numbers and dates should be checked against the page.
- If the PDF is someone else's publication, one line that they should check with the publisher before showing it publicly.

## What the reader does

| Where | What happens |
|---|---|
| Pulse, before page 1 | Must know, worth knowing, key numbers, changes since the last revision, sheet index, arithmetic to check, review marks, actions, submittals, standards. Every line opens its passage |
| Section title or sheet number | A graph of that section: links in and out, key numbers, who must act, terms, and your brief |
| Dotted term | Definition, every page it appears on, Follow, See it on the wall |
| Cross-reference | Preview of the target and a jump |
| Repeating row label | That row across every section; the metric row becomes a track and calculator |
| Callout bubble on a drawing | Jumps to the sheet and lights the detail. A dashed red box marks a sheet not in the set |
| Review mark in the pulse | Jumps to the cloud, note or comment and zooms to it on a drawing; a tick closes it out |
| Zoom on a drawing | Deep zoom, pinned notes, callouts that fly to their detail, and the before-and-after fade between revisions |
| Table button | Sort, filter, totals, copy as CSV. Red cells are printed amounts that do not add up |
| Paragraph | Listen, Flip (plain English, Arabic, original), Ask, Note, Highlight |
| Dock | Pulse, Talk, Wall, My route, Highlight, Notes |

## Improving the kit

If you change a kit file, run the build and the check on `examples/example-package.pdf` and on one real document before you share the change.

## Limits to state honestly

- Tested on:
  - a 32-page guidance document in two-page spreads with tables
  - short contracts in two layouts, plus a scanned contract
  - a synthetic eight-page package with a specification, BOQ, minutes and A1 drawing sheets, as CAD export and as scan, in two revisions
  - the same sheets with a cloud, a note, a comment and a sketch saved as PDF markups
- Review marks: comments, clouds, notes and highlights saved in the PDF as annotations are listed in the pulse with their author, a tick and a jump to the spot. Markups flattened into the drawing, or on a scan, show on the page but are not listed.
- Arithmetic is checked only on ruled tables with a text layer and columns headed Qty (or Quantity), Rate and Amount. When most lines of a table fail, the columns were misread, so that table is left unchecked and the build prints a note.
- Real drawing sets and real consultant mark-ups are untested. Dense linework, rotated text and unusual title blocks will lower the callout and sheet-index rates. The build links a callout only to a sheet it found, so misses show as plain drawing, not as wrong links.
- Scans: a clean scanned contract came through complete, and scanned tables with small print about nine words in ten. Arithmetic is never checked on scanned tables.
- Compare works best when both revisions are the same kind of PDF. A scan compared with a CAD export shows scanning noise as changes.
- Right-to-left documents are untested.