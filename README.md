# CODESYS offline help → markdown

Turns the CODESYS offline HTML help (Paligo-generated DocBook HTML5, ~200 MB) into a
markdown corpus you can `rg` across, and then checks its own work.

The corpus is optimised for **searchability and fidelity**, not appearance. It exists so
that a team building a headless IEC 61131-3 / CODESYS interpreter can answer questions
like *"what is the exact compile error when X"*, *"does `REAL_TO_INT` round or
truncate"*, *"what are the SFC implicit variables"* — from a `rg` hit, with a help path
to cite.

---

## Run it

Windows, from a clone of this repo:

```
python -m pip install beautifulsoup4 lxml
```

**Start here** — a spread of ~200 topics from across the whole help, converted and
verified in well under a minute:

```
python run_conversion.py "C:\ProgramData\CODESYS\Offline Help\en" --sample 200
```

Then the full corpus:

```
python run_conversion.py "C:\ProgramData\CODESYS\Offline Help\en"
```

That is the whole interface. No other flags are needed for the normal case.

If `python` is not on your PATH, `py -3 run_conversion.py …` works identically. That
path is where the offline help installs; if yours is elsewhere, point at the folder
holding the topic pages. Pointing one level too high is fine — the scan is recursive.

The help ships **flat**: ~4,000 `.htm` files in one directory, with the product area in
the filename prefix (`_cds_…` engineering, `_sm_…` SoftMotion, `_visu_…` visualization,
`_tm_…` Test Manager, `sil3_…`, and so on). The tooling groups by that prefix, so
`--sample` covers small areas instead of drowning in the biggest one, and the report's
per-area stats mean something.

### What it does, in order

1. checks `beautifulsoup4` and `lxml` are installed, and prints the exact install
   command if not;
2. **preflights the input** — samples pages and confirms they carry the CODESYS topic
   marker (`id="content-wrapper"`). If they do not, it stops immediately and tells you
   what it found instead, rather than producing 10,000 empty files;
3. converts, with a progress counter and an ETA;
4. writes the corpus, `_INDEX.md` and `_conversion_manifest.json`;
5. runs the verifier and writes `CONVERSION_REPORT.md`;
6. exits non-zero if any must-be-zero check failed.

### Expected runtime

The converter handles a few hundred pages per second on a normal laptop, so a full help
tree is **single-digit minutes**, dominated by parsing. The `--sample 200` run is the
honest estimator: it prints its own rate, and the full run shows a live ETA.

### Other options

| Flag | Why |
|---|---|
| `--sample N` | ~N topics spread across product areas (not the first N alphabetically — those all land in one area) |
| `--only GLOB` | convert one area, e.g. `--only "_cds_sfc_*"`, `--only "*_st_*"`, `--only "*error*"` |
| `-o DIR` | output directory (default: `.\output\corpus`, or `.\output\sample`) |
| `--table-mode` | `auto` (default) / `pipe` / `blocks` — **leave it on `auto`**, see below |
| `--keep-images` | emit `![alt](path)` instead of an `*[image: caption]*` placeholder |
| `--force` | write into a non-empty output directory that this tool did not create |
| `--no-verify` | skip the report |

The verifier also runs standalone against any existing corpus:

```
python verify_corpus.py .\output\corpus
```

---

## What you get

```
output\corpus\
  _sm_basic_common_errors.md                 one .md per help topic, same layout as the help
  _cds_sfc_implicit_variables.md
  _INDEX.md                                  one greppable line per topic
  _conversion_manifest.json                  machine-readable record of the run
  CONVERSION_REPORT.md                       the verdict
```

Every topic starts with its title and a provenance header — the help path comes from the
breadcrumb, so the hierarchy the flat filenames lack is still there to cite:

```markdown
# Common Errors

> **Help path:** CODESYS Offline Help › SoftMotion › … › Diagnosis › Common Errors
> **Source:** `_sm_basic_common_errors.html` · **Version:** V4.20.0.0
```

Two full examples of converted output are in [`examples/`](examples/). They were
generated before the renderer fixes listed under
[Converter changes](#converter-changes), so regenerating them will show
small differences — that is the point: generated markdown is disposable, the script is
the artefact.

### The invariants the output is built around

These are deliberate. The test suite pins all of them.

* **IEC operators stay literal.** `<=`, `<>`, `<`, `>` are raw characters, never
  `&lt;=`. Prose is *not* markdown-escaped, apart from `|` inside table cells.
* **Tables render by shape.** A header-row table whose cells are simple becomes a pipe
  table, one row per line, so a `rg` hit returns a whole row. A table whose cells hold
  block content — several paragraphs, nested bullet lists — becomes one **keyed block
  per row**, so `rg -A6 SMC_DI_AXIS_ERROR` still returns the whole entry. Help tables
  routinely contain nested lists and `colspan` rows, and flattening those into pipes
  destroys them. This is why `--table-mode` stays on `auto`.
* **Library cross-references keep their library.** The help writes them as
  `<a alt="Library 'X': path">` with no href; they become `[name](lib:X/path)`, because
  which library a symbol lives in is load-bearing.
* **Provenance survives on every page**, so extracts can be cited by help path.
* **Generated markdown is never hand-edited.** A defect gets fixed in the script and the
  corpus regenerated, so it stays reproducible across CODESYS help releases.

---

## Reading `CONVERSION_REPORT.md`

Top-down; the first line is the verdict.

**Section 1 — Checks.** One row per check. `must be zero` rows failing means the run is
bad; `review` rows are informational.

**Section 2 — Failures.** Only the must-be-zero checks that found something, each with
file and line:

| Check | What a hit means |
|---|---|
| Page chrome leaked | The footer address, the slogan or a nav label reached the markdown — the content selector let chrome through. These strings are in *every* source page, so one hit is a real bug. |
| Undecoded HTML entities | `&lt;=` instead of `<=`. Breaks the most-searched strings in the corpus. Pages whose source is double-encoded are excluded — there the help itself displays the entity. |
| Editorial HTML comments | Paligo's `<!-- empty footer removed … -->` survived. Code is exempt: several topics document XML. |
| Raw HTML tags | Markup the renderer did not handle. Angle-bracket placeholders (`<object>`, `<var>`, `<type>`) are this help's own convention and are reported in section 3 instead. |
| Malformed emphasis / unbalanced fences | Formatting damage; an unclosed ``` swallows the rest of a file. |
| Missing provenance header | A topic cannot be cited. |
| **Topics that lost a table** | The source HTML had more text-bearing `<table>`s than the markdown has pipe tables plus keyed blocks. **This is the one to care about most** — a lost reference table leaves plausible prose behind, so nothing else would catch it. Image-layout tables (`div.mediaobject`) are excluded; they are rendered as figures on purpose. |
| Per-file conversion errors | A page raised; it produced no markdown at all. |
| Windows path length | See below. |

**Section 3 — Review.** Not failures, but worth a look: near-empty topics (< 300 bytes
**whose source topic had more text than that** — section landing pages, which are empty
in the help itself, are counted in the stats instead), topics much shorter than their
source text, tag-like text that might be legal ST (`x <a AND b>`), and **markup the
renderer has no rule for**.
That last one is the deliberate loud-not-silent mechanism: this converter has seen a few
hundred of the ~4,000 pages, so anything it does not recognise is recorded with the
files it appeared in instead of quietly flattening. It is what surfaced the MathML in
the jitter-definition topics.

**Section 4 — Coverage.** Source `.htm*` count vs converted vs skipped vs failed, plus
**every skip reason with example files and their `<title>`**. A gap is expected —
index/TOC/search/legal scaffolding is skipped on purpose. What matters is that the
skipped files *look* like scaffolding. A large group of real-looking topic filenames
sharing one skip reason means the content selector failed on a page template, which is
the worst-case silent failure this whole report exists to catch.

**Section 5 — Stats.** Topic count, corpus size, pipe vs keyed-block table counts,
product-version range, topics per product area, largest topics.

**Section 6 — What to send back.**

---

## What to send me after the run

I have only ever seen two help pages, so the topics your team cares most about may use
markup neither of them hits. I deliberately did **not** guess at that markup. Instead the
converter records anything it does not recognise, and the verifier reports it.

There is a script for exactly this. It copies the pages named in the report, plus a
capped sample of each reference area, into one folder:

```
collect_samples.bat "C:\ProgramData\CODESYS\Offline Help\en" --zip
```

(or `python collect_samples.py "<HELP_DIR>" --zip` — the `.bat` is just a wrapper that
finds a Python). It writes `.\samples\` plus `_COLLECTED.md` recording which area each
file came from, and never touches the help directory. Useful flags: `--corpus
output\corpus` to include each page's converted `.md` next to its source,
`--max-per-area 40` to widen it, `--pattern "*foo*"` to add an area.

Sending the whole thing by hand instead:

1. `CONVERSION_REPORT.md` (the whole file);
2. any source `.html` named in the report's sections 2 and 3;
3. one converted `.md` **and its source `.html`** from each of these eight areas, which
   are the ones most likely to use markup I have not handled:
   * the compile-error catalogue (numbered `C####` messages)
   * the ST language reference (operator precedence, literal grammar)
   * the `*_TO_*` conversion matrix (e.g. `REAL_TO_INT`)
   * SFC implicit variables (`SFCInit`, `SFCReset`, `SFCPause`, `SFCError`,
     `SFCCurrentStep`, `SFCTrans`)
   * task configuration
   * the Standard / Util library function-block reference
   * the implicit check POUs (`CheckBounds`, `CheckDivInt`, `CheckRangeSigned`,
     `CheckPointer`)
   * the data-type reference and the attribute pragma list

`--only` makes those easy to pull individually, e.g.
`python run_conversion.py "<HELP_DIR>" --only "*sfc*" -o .\output\sfc`.

---

## Converter changes

### From the full run (4084 pages)

The run itself was clean where it counts: **4080 topics, 0 conversion errors, 0 lost
tables, 0 unknown markup, 0 shrinkage, 9.7 MB in 39 seconds**, and the only 4 skips were
`foss.html`, `general-terms.html`, `legal-notice.html` and `toc.html`. All four
must-be-zero failures were **checks misfiring on genuine content**, so all four checks
were made precise rather than relaxed:

* **`<object>` ×44 — the help's placeholder convention.** "Dialog: `'<object>
  Permissions'`" means the permissions dialog for the selected object, exactly like
  `<type>`, `<name>` and `<Token>` elsewhere. Tags that double as ordinary nouns are now
  reported, not failed — leaked markup of those carries attributes or a closing slash,
  which is still fatal. The review entry is grouped by tag, so 44 hits read as one line.
* **`&lt;` ×5 — faithful, not mangled.** The parser decodes entities, so an entity can
  only reach the markdown when the *source* was authored double-encoded (`&amp;lt;`) —
  meaning the help page itself displays `&lt;`, and reproducing it is correct. The pages
  are the ones documenting XML escaping ("Lesser than: `&lt;`") and a compile message
  quoting `'&lt;Token&gt;'`. The converter now records which sources were double-encoded
  and the verifier only fails hits that cannot be explained that way.
* **`<!--` ×5 — XML examples.** Every hit was inside a code block or an inline code span
  on a page documenting XML. Paligo's own editorial comment never appears in code, so
  code is now exempt — the same exemption the tag check already had.
* **`****` ×1 — a console banner.** `**** CmContainers ****` from a quoted CodeMeter log.
  Broken emphasis is asterisks pressed against words; a banner is mostly asterisks.

Two smaller things the full run exposed: one page's `keywords` meta is
`searchresult_toplevel`, which was being recorded as a product version (it is now
ignored unless it looks like one), and eight reused-publication pages named
`1064796-1858041-…` each became their own "area" (they now share `(other)`).

### From the second sample round (219 pages, all nine reference areas)

* **`****` again, in 30 topics.** The first fix covered the inline path; the wrap also
  happens when a table row is keyed on its first cell, and on definition-list terms,
  table captions, admonition labels and index entries. Every bold wrap now goes through
  one function. The trigger was real markup:
  `<span class="bold"><strong>Driver: <span class="guilabel">CmpHilscherCIFX</span></strong></span>`
  — three levels of nesting inside a key cell.
* **MathML.** The "markup the renderer has no rule for" section reported `<math>` in the
  task-configuration jitter page. Presentation MathML flattens to `J p e r = T p e r − T 0`
  and *then* repeats itself, because Paligo appends the TeX the formula was authored
  from. The TeX annotation is now what gets emitted: `` `J_{per}=T_{per}−T_0` ``.
* **Inline chrome bypassed the drop rule** — a regression from the inline-run change.
  `<span class="formal-label">`, which holds only the ". " delimiter of an auto-numbered
  title, was being treated as inline content and left lines starting with ". ".
* **186 inline icons were silently dropped across 51 pages**, 59 of them stranding the
  colon that followed (`: Delete`, `: If you have set the Scaling type to Fixed…`). In
  the dialog references the icon *is* the fact — it says whether the row describes the
  activated or the deactivated option, and two rows were indistinguishable without it.
  Inline images now render like block ones, labelled from `alt` plus the `title`
  filename when they differ: `*[image: standard icon (_cds_icon_option_activated_copy)]*`.

All 219 pages now convert with a clean PASS and an empty review section, and the
constructs above are pinned by `fixtures/synthetic/syn_real_constructs.html`, which is
assembled from the real markup that caused each one.

### From the first real run (200-topic sample, 4084-page help)

The sample run found two must-be-zero failures. One was a real defect, one was a bad
check:

* **`****` in 10 topics — real defect.** The help nests emphasis freely
  (`<strong>Button: <span class="guilabel">Update CODESYS</span></strong>`) and markdown
  has no nested bold, so the second wrap produced literal asterisks. Bold is no longer
  applied to content that already carries bold — the inner, more specific label keeps its
  emphasis — and two adjacent bold runs are separated rather than fused into `****`.
* **"Topics that lost a table" ×5 — false positive, check fixed.** Every one was a
  one-cell layout table inside `div.mediaobject` that Paligo uses to position a
  screenshot; they were correctly rendered as image placeholders. Only tables that carry
  *text* now count as source tables.
* **13 "near-empty topics" — not a defect.** These are section landing pages whose
  source body is a heading and an *empty* "In this section" div that the help fills in
  from `toc.html` at runtime. Nothing was dropped. The verifier now checks a short topic
  against its source text length and reports genuine loss separately from stubs, which
  are counted in the stats instead.
* **`<i>` flagged in `` `G54 I<i> J<j> K<k>` `` — false positive, check fixed.** Inline
  code spans are content, and are now exempt from the tag scan like fenced blocks
  already were.
* **The help ships flat** — 4084 files in one directory — so every topic landed in a
  single `(root)` section, which made the per-section stats useless and left `--sample`
  with nothing to stratify by. The area now comes from the filename prefix (`_cds_`,
  `_sm_`, `_visu_`, `sil3_`, …) when the tree is flat, so a sample covers small areas
  instead of drowning in the biggest one.

After these changes the 14 real pages you sent convert with a clean PASS and nothing in
the review section.

### From building the fixtures

Four rendering defects, all pinned by tests:

* **Inline content interleaved with text was split into separate blocks.** A cell like
  `Cannot convert <code>&lt;type&gt;</code> to <code>&lt;type&gt;</code>` came out as
  three paragraphs with the code spans stripped of their backticks. Runs of inline
  content are now rendered as one paragraph. This one would have hit the compile-message
  catalogue hard.
* **Cells with interleaved text were misclassified as "not simple"**, pushing tables
  that should have been pipe tables into keyed blocks. Only block children count now.
* **Nested lists were over-indented** — Paligo wraps a nested `<ul>` in
  `<div class="itemizedlist">`, which defeated the existing compensation, so a
  third-level bullet landed at eight spaces and read as a code block. Nesting indent now
  comes only from the parent item's continuation.
* **A table inside a wrapper class treated as chrome disappeared silently.** It is now
  both counted as a lost table and reported by name (`<div class=table-responsive-break>`)
  in the report.

Also: `<caption>` and `<tfoot>` rows are no longer dropped, a bare `<img>` keeps its alt
text like a wrapped one, and a page whose content renders to nothing is reported as a
skip with a distinct reason instead of being written out as a title-only stub that reads
like a real topic.

---

## Windows notes

CODESYS is Windows-only, so this is written defensively for it — and honestly, it is the
one platform I could not test on:

* every read and write is explicitly UTF-8, never the platform default (cp1252 would
  mangle `²`, `›`, `–`, `ß`);
* all paths go through `pathlib` and, on Windows, the `\\?\` prefix, so the deep help
  hierarchy does not hit the 260-character `MAX_PATH` limit;
* if a path limit is hit anyway, the run keeps going, the affected files are listed in
  the report, and the fix is printed rather than an opaque `OSError`. The cheapest fix
  is a short output directory (`-o C:\cds\md`); the permanent one is enabling long paths
  in the registry, which the message spells out;
* progress messages cannot die on a console that cannot encode a character — a
  `UnicodeEncodeError` in a status line will not kill a 15-minute run.

---

## Tests

```
python -m pip install pytest
python -m pytest
```

205 tests, all offline, ~2 seconds. They cover:

* **invariants** — operators verbatim, no entities, no chrome, provenance present,
  library links keyed to their library, code fences balanced, admonitions intact;
* **table shape** — simple header table → pipe table; nested-list cells → keyed blocks
  (asserted *not* to be a pipe table); `colspan` intro rows; nested tables; the
  `--table-mode` overrides;
* **the verifier itself** — every must-be-zero check gets a corpus with exactly that
  defect injected and must catch it, name the file and line, and exit non-zero. Plus the
  false-positive cases: `position <= limit` in prose and `<div>` inside a fenced code
  block must *not* be reported;
* **the runner** — preflight accepts the fixtures and rejects non-help directories,
  sampling spreads across areas of a *flat* help and is deterministic, `--only`
  matching, the output-directory guard, UTF-8 I/O, and the long-path detection;
* **the collector** — report-named pages are always taken and never capped, each
  reference area is represented, unrelated pages are left behind.

Tests assert on invariants, never on whole-file output, so a legitimate rendering
improvement does not have to fight the suite.

### Fixtures

```
fixtures/
  _sm_basic_common_errors.html                    SoftMotion error table
  _tm_test_action_system_filterregularexpression.html   Test Manager reference
  synthetic/
    syn_pipe_table.html                simple header table   → must become pipe
    syn_block_table_nested_lists.html  nested lists in cells → must become keyed blocks
    syn_colspan_intro.html             colspan intro row
    syn_st_code_links.html             <pre data-language="st">, alt-only library link
    syn_admonitions.html               note / tip / warning, definition list
    syn_not_a_topic.html               scaffolding page, must be skipped with a reason
    syn_unknown_markup.html            markup with no rule, must be reported not dropped
    syn_real_constructs.html           markup lifted from real pages that broke it:
                                       triple-nested bold in a key cell, inline chrome
                                       spans, MathML with a TeX annotation, inline icons
```

⚠️ The two top-level fixtures are **structural reconstructions** I built from the
converted markdown in `examples/` — I did not have the real HTML. They reproduce the
committed output byte-for-byte apart from the source path, so they are faithful, but
they are not the originals. **Drop the real help pages in over them, keeping the same
filenames**, and the tests will exercise the real markup with no other change.

---

## Repo hygiene

**Keep this repo private.** The CODESYS help is copyrighted by CODESYS Group.

**The generated corpus should not be committed here.** `.gitignore` already excludes it,
along with any source HTML/CSS/JS/images you drop in. Reasons: it is derived copyrighted
material, it is tens of megabytes of churn, and it is reproducible from one command —
which is the point of keeping the converter honest. If the interpreter team needs the
corpus in a repo, put it in a separate private one that records the CODESYS help version
it was generated from (the report's version range gives you that).

Committed here: the three scripts, the fixtures, the tests, two example outputs.

---

## Doing this for another vendor

[`seed/`](seed/) holds the vendor-neutral half of this work: a **playbook** for
converting any large HTML or CHM help system, and `inspect_help.py`, which profiles a
help tree whose page template you have never seen — it measures the chrome, the content
container, the provenance sources and the markup conventions instead of asking you to
read pages and guess.

```
python seed/inspect_help.py "C:\path\to\some vendor help" -o HELP_PROFILE.md
```

It is tested against MadCap Flare, Sphinx and a decompiled CHM as well as the Paligo
pages here, and has to find the right content container in all four without being told
anything about any of them. [`seed/PLAYBOOK.md`](seed/PLAYBOOK.md) is the method,
including what each round of this project actually cost.

---

## Known limitations

Stated plainly, because a documented limitation is cheap and a silent one is not:

* **The whole help has now been converted** — 4080 topics, no conversion errors, no lost
  tables, nothing the renderer failed to recognise. What has *not* happened is a reading
  of 4080 topics: the checks say no content went missing and no markup leaked, and I have
  read a few hundred pages closely, but a rendering that is wrong in a way no check
  models would still be sitting there. The most likely place is a table whose shape the
  heuristic calls wrongly — it converts, it just reads badly. `rg` a few of your own
  questions against the corpus; that is the test the checks cannot run.
* **Windows behaviour is untested by me.** The long-path and console-encoding defences
  are written from the failure modes, not from a failing run; their *decisions* are unit
  tested, their platform behaviour is not. Your sample run reported no path-length
  failures, so the flat help layout appears to keep well clear of `MAX_PATH`.
* **`collect_samples.bat` is a wrapper, not the logic.** I cannot run a `.bat` or `.ps1`
  here, so the collector is Python (covered by tests) and the batch file only locates a
  Python interpreter. If the wrapper misbehaves, run `python collect_samples.py …`
  directly — same arguments.
* **Images are placeholders by default.** `*[image: caption]*` keeps the caption text
  searchable; `--keep-images` emits real links but the corpus then depends on the help's
  image files.
* **`<dl>` definition lists render as keyed blocks** (`**term**` + definition) rather
  than as HTML-faithful definition lists, matching the keyed-block table shape. This is
  the one rendering decision I made without seeing a real page that uses it.
* **The "lost table" check needs the manifest.** Running `verify_corpus.py` against a
  corpus converted by an older version of the script skips the manifest-based checks and
  says so at the top of the report.
