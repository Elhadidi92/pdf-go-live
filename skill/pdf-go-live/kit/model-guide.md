# PDF Go Live: the model guide

`model.json` is where a document gets its shapes. The scripts find a lot on their own: drawing sheets, sheet numbers and callouts, tables and their arithmetic, submittals, standards cited, actions in minutes, key numbers, defined terms written as "X means …", and links between sections. Your job is what only a reader can do: name the parts, say what matters, and prepare answers and rewrites.

Ask what a reader of this document wishes they had, then express it with the fields below. Leave out anything the document does not have. `example-model.json` beside this guide is a complete model for `example-package.pdf`: a specification, a bill of quantities, minutes and five drawing sheets.

## Reading the text files

`extract.py` writes one text file per page. The first line says what kind of page it is:

```
# page 5 · drawing · read by OCR · title block image: text/tb-05.jpg
[5:51] (size 7.4) FOR TYPICAL BEAM TO COLUMN CONNECTION SEE DETAIL 3/S-501.
[5:60] (size 12.0) (bubble) 3 S-501
```

- `drawing` pages are sheets with a frame and a title block. They get deep zoom, a sheet section of their own, and callout links.
- `read by OCR` means the text was machine-read from a scan. Expect some misread characters.
- `(bubble)` marks text read inside a circle on a scanned drawing: usually a callout.
- `table(s)` means ruled tables were read cell by cell.
- `[mark] Cloud by Consultant A: …` lines are review marks saved in the PDF (comments, clouds, notes, highlights). The pulse lists them all on its own; cite one in `pulse.items` only when it changes what the reader must do.
- `[5:51]` is the block id: page 5, block 51. Ids only hold for one extract run.

## Naming a passage

Answers, rewrites and pulse items point at passages. Name a passage by its words wherever you can:

```json
{"page": 5, "text": "FOR TYPICAL BEAM TO COLUMN CONNECTION"}
```

The build finds the block on that page whose text contains those words. This survives a re-extract with another engine; a block id such as `"5:51"` does not. Copy the words from the text file exactly, OCR misreadings included, and use the first six to ten words of the block.

## Top-level fields

| Field | What it is | Notes |
|---|---|---|
| `title`, `short`, `publisher` | Names shown in the reader | `artifactTitle` optionally sets the file name |
| `sections` | The parts a reader navigates by: clauses, stages, chapters, documents in a package | See section fields. Keep to about 20. Drawing sheets you leave out become sheet sections by themselves |
| `start` | Key of the section to open first | Pick a rich one |
| `pulse` | What the reader must know, shown first: `[{"label", "value", "must": true or false, "blocks": [passages]}]` | 4 to 8 items. `must: true` for what changes a decision: deadlines, money, conflicts between documents, missing items. Every item cites its passages |
| `answers` | `[{"q", "a", "blocks": [passages]}]` | 8 to 12. Answer in at most 40 words, provable from the passages it cites |
| `flips` | `[{"page", "text", "plain", "ar"}]` | 10 to 20 of the hardest paragraphs, in plain English; Arabic when the reader wants it |
| `revision`, `previous` | Labels such as `"R01"` and `"R00"` | Set both when building with `--compare` |
| `sheets` | `[{"page", "num", "title", "rev"}]` | Only to correct what the build read from a title block, or to fill one it could not read |
| `host` | `"claude"`, `"copilot"` or another assistant | For offline files: names the "Ask …" button that copies a passage and a prompt. With `"copilot"` the own-key option in Talk is hidden |
| `liveKey` | `false` | Optional. Hides the own-key option in Talk in any offline file, for documents that must not leave the reader's machine |
| `terms` | `[name, short definition, [spellings]]` | Definition in your own words, under 30 words. Leave out to let the build find "X means …" definitions |
| `glossary` | `[first page, last page]` of the definitions | Lets a term jump to its full wording |
| `refs` | `[{"re": regex, "map": {captured text: section key}}]` | Group 1 is looked up in `map`. Leave out to derive from section labels such as "Clause 8". A grouped label such as "Clauses 7-9" gives no links on its own: add `refs`, for example `{"re": "Clause (\\d+)", "map": {"7": "pay", "8": "pay", "9": "pay"}}` |
| `lenses` | Up to five `[id, name]` kinds of item to paint across the document | Who must act in a contract; task types in a plan |
| `itemsTitle` | Heading for the item count in a section graph | "Obligations", "Core tasks" |
| `tags`, `tagTitle` | `[code, name, headline]` classes for items | Your interpretation: say so in `panelNote` |
| `rows`, `itemsRow`, `tickRow` | Labels that repeat in every section: `[id, name, label as printed]` | Only for documents with a repeating table |
| `metric` | One number that changes by section, shown as a track | `{id, row, max, unit, title, note, base}` |
| `suggestions` | Up to three extra questions for Talk | Prepared answers are listed automatically |
| `hints`, `extras`, `who`, `routeAsk`, `coreLabel`, `guideLabel`, `pageLabels`, `panelNote`, `arabicAudience` | Fine-tuning | Optional |

## Section fields

`k` (key), `tab` (short label on the tab), `label` ("Clause 8", "Specification"), `name`, `title` (the heading as printed), `range` `[first page, last page]` (whole pages: two sections that share a page share its side tab), `overview` (one sentence), `brief` (two to six points in your own words), `metrics` (`[{id, label, value, lo, hi}]`), `items` (`{lens id: [[text, tag code, [sub-items]]]}`), `rows` (`{row id: [text]}`), optional `colour`.

Every section's graph also shows what the build found on its pages: links to and from other sections, key numbers with their sentence, who must act, defined terms used, and duty words. Your `overview` and `brief` sit on top. A section without them is reported as `THIN`.

## Shapes by document type

| Document | Sections | Pulse: must know | Also |
|---|---|---|---|
| Contract | Clauses or clause groups | Notice periods, time bars, caps, payment periods, conflicts | Lenses: who must act. Prepared answers on deadlines and money |
| Specification | Sections | Submittals and their triggers, grades, tolerances, conflicts with drawings | Submittals and standards are listed automatically |
| Drawing set | Leave out: each sheet becomes its own section | Callouts to missing sheets, revision changes, notes that conflict with the spec | Correct `sheets` only where the build misread a title block |
| Bill of quantities or schedule | One per bill or schedule | Lines whose arithmetic fails, provisional sums, large items | Tables and checks are automatic |
| Minutes or report | One per meeting or chapter | Open actions with owner and date, decisions, delays | Actions in an Action / By / Due table are listed automatically |
| Plan or guide with stages | Stages | What changes at each stage | Repeating rows, tick boxes, a metric track |
| Mixed package | One per document in the package; sheets by themselves | Conflicts between the documents | All of the above |

## Rules

1. **Anchors are copied.** Section `title`, row labels, items and passage words must be the document's own words from the text files.
2. **Your words are yours.** Overviews, briefs, definitions, tags, pulse labels, answers and rewrites are your reading. Keep them short and never state a number, date or party the document does not state.
3. **Everything you claim cites its passage.** A pulse item or an answer with no passage behind it does not go in.
4. **Rewrites lose nothing.** A plain-English or Arabic rewrite keeps every obligation, number, deadline and condition. If it cannot, leave the paragraph out.
5. **Conflicts are the best pulse items.** Two documents that disagree (21 days in the specification, 28 days on a drawing note) are what a reader most needs to see first.
6. **On scans, check numbers against the page image** before putting them in a pulse item or an answer.

## Before you build

- Every section `title` is copied from a text file, and every `range` uses the output page numbers.
- Every passage in `pulse`, `answers` and `flips` names its page and its words.
- At least 5 answers; at least 3 rewrites when the result is an offline file.
- No field invented that is not in the tables above.
