# Converting a vendor help system into a greppable markdown corpus

A method, not a script. It came out of converting the CODESYS offline help — 4,084
Paligo-generated pages — into 4,080 markdown topics, and it is written to be repeated
against a different vendor whose page template you have never seen.

The tooling in the parent directory is the worked example. This document is what to do
when the schema is different.

---

## 0. What you are actually building

Not "HTML to markdown". Three things, and the order matters:

1. **A renderer** that turns one page into markdown. The easy part.
2. **A verifier** that decides whether a run of ten thousand pages was any good — as
   code, that runs on the machine holding the help, not as a checklist someone performs.
3. **A profile** of the vendor's page template that both of those are parameterised by.

The renderer is a day. The verifier is what makes the corpus trustworthy, and the profile
is what makes the whole thing portable to the next vendor.

**Decide what the corpus is for before you write any of it.** Every ambiguous call —
tables, images, links, headings — resolves differently depending on whether the answer is
"a human reads this", "a search engine indexes this", or "an engineer greps this for an
exact string". For an engineering reference it is almost always the third, and that
single decision drives most of what follows.

---

## 1. Get the source into a directory of HTML

**CHM.** Decompile before anything else:

```
7z x "vendor.chm" -oextracted
hh.exe -decompile extracted vendor.chm      # Windows built-in, no install
```

Keep `.hhc` (table of contents) and `.hhk` (index). CHM topics usually carry **no
breadcrumb**, so the `.hhc` is the only record of the topic hierarchy — parse it into a
path per file and you have provenance the pages themselves cannot give you.

**Other shapes.** WebHelp and modern doc sites are already HTML on disk. A doc site with
no offline build is a different problem (crawl, rate limits, JS rendering) — out of scope
here, and worth pushing back on before you accept it.

**Check the encoding early.** Anything from the CHM era is cp1252 or Shift-JIS, not
UTF-8, and the failure is silent: `²`, `–` and `ß` turn into mojibake that no check
notices because the file still parses.

---

## 2. Profile the help before writing a converter

```
python inspect_help.py "C:\path\to\extracted help" -o HELP_PROFILE.md
```

This is the step that replaces guessing. It samples pages across the tree and measures:

| What it finds | How | Why you need it |
|---|---|---|
| **Chrome** | text appearing on ≥85% of sampled pages | these become the verifier's canary strings — a single hit proves the content selector leaked |
| **Content container** | the *smallest* element holding nearly all of the page's non-repeated text | the one decision the whole conversion rests on |
| **Chrome wrappers** | addressable elements whose text is *only* chrome | the drop list |
| **Breadcrumb / title / version** | class-name patterns, meta tags whose value looks like a version | the provenance header |
| **Admonitions, code blocks, tables, links** | class and attribute conventions in the markup | the renderer's rules |
| **Generator** | fingerprints for Paligo, Flare, Sphinx, DITA, RoboHelp, Doxygen, HTML Help… | tells you what the rest of the template will look like |

It writes a `PROFILE = {...}` skeleton. **That is a starting point, not an answer.**
Verify every line against two real pages before you trust it.

Two things in its output are worth dwelling on:

* **A content selector present on less than ~95% of pages means more than one page
  template.** Find the odd pages now. This is the failure that silently empties a whole
  product area, and it is far cheaper to find here than in a report three days later.
* **Short repeated strings are content, not chrome.** `Operand`, `Note`, `INT` repeat on
  every reference page. Using one as a canary fails every run forever. The tool splits
  them out; do not promote them.

---

## 3. Write the renderer against the profile

Order the work by what breaks the corpus worst:

**Content selection first.** Everything else is cosmetic next to selecting the wrong
element. Convert twenty pages, read all twenty.

**Then tables.** In an engineering reference the tables *are* the reference — error
codes, function-block signatures, enum values, dialog fields. Two shapes:

* header row, simple cells → a pipe table, one row per line, so a `rg` hit returns a
  whole row;
* anything whose cells hold block content (several paragraphs, nested lists, code) → one
  **keyed block per row**, so `rg -A6 SOME_SYMBOL` still returns the whole entry.

A markdown pipe table cannot hold a bullet list. Flattening one destroys it, and the
prose around it still reads fine — which is exactly why nothing catches it later. Pick by
measuring the cells, not by hoping.

**Then the things that carry meaning you would not think of as content:**

* *Which library / module a symbol belongs to.* CODESYS encodes it in an href-less
  `<a alt="Library 'X': path">`. Every vendor has some equivalent, and losing it makes the
  corpus answer questions wrongly rather than incompletely.
* *Icons in dialog references.* An option row reading "☑: enabled / ☐: disabled" becomes
  two identical rows if you drop the images. We shipped that bug and only caught it at
  4,000 pages.
* *Formulas.* MathML flattens to `J p e r = T p e r − T 0` — one letter per `<mi>` — and
  then repeats itself, because the generator appends the TeX it was authored from. Take
  the annotation.

**Do not markdown-escape prose.** In an IEC corpus `<=` and `<>` are the most-searched
strings there are; escaping them to `&lt;=` is the single most destructive thing you can
do. Escape only what genuinely breaks structure — `|` inside a pipe cell.

**Make unknown markup loud.** When the renderer meets an element it has no rule for,
record it — tag, classes, the files it appeared in — instead of silently flattening.
Then have the verifier report it. This is the highest-value 30 lines in the whole
project: it is what surfaced MathML on a page nobody had thought to look at, and it means
an unseen page template arrives as a report line rather than as missing text.

---

## 4. Write the verifier at the same time, not after

It must run on the machine holding the help, emit a report, and exit non-zero when a
must-be-zero check trips. Two groups:

**Markdown-only** — works on any corpus, whenever converted:

- chrome canaries (from step 2) — must be zero
- undecoded entities — must be zero
- editorial comments the generator leaves behind — must be zero
- raw HTML tags — must be zero
- malformed emphasis, unbalanced code fences — must be zero
- missing provenance header — must be zero
- near-empty topics — review

**Manifest-driven** — the converter writes a per-page record, and these are the checks
that catch what markdown alone cannot show:

- **coverage**: source files vs converted vs skipped vs failed, with **every skip reason
  and example filenames**. A gap is fine; an *unexplained* gap is the worst-case silent
  failure.
- **lost tables**: the page's HTML had more text-bearing tables than the markdown has
  table-shaped things. Catches a vanished reference table without knowing which page it
  was on. This is the most valuable check in the set.
- **content shrinkage**: markdown much shorter than the source topic's own text.
- **unknown markup**: from step 3.
- **per-file errors**, with the exception and path.

Then stats — topic count, corpus size, table shapes, version range, topics per area — so
a bad run is visible as a number that moved, not only as a failed check.

### The discipline that makes it work

**Every check gets a test that feeds it a corpus with exactly that defect and requires it
to fail.** A verifier that always says PASS is worse than no verifier, and you will not
notice on your own output, because your own output passes.

**And every false positive gets a test too.** Which brings us to the thing that cost the
most time:

---

## 5. Expect the first real run to fail on your checks, not on your converter

On the full CODESYS run, **all four must-be-zero failures were the checks being wrong**:

| Reported | Actually |
|---|---|
| `<object>` ×44 — raw HTML tag | the vendor's placeholder convention: "Dialog: '`<object>` Permissions'", like `<type>`, `<name>`, `<Token>` |
| `&lt;` ×5 — undecoded entity | the source is double-encoded (`&amp;lt;`), so the help page itself displays `&lt;` and reproducing it is *correct* |
| `<!--` ×5 — editorial comment | XML examples inside code blocks, on pages documenting XML |
| `****` ×1 — malformed emphasis | a console log banner, `**** CmContainers ****` |

The lesson is not "loosen the checks". It is that **documentation contains examples of
the thing you are checking for**, and the fix is precision, not tolerance:

* **Exempt code from prose checks.** Fenced blocks and inline spans are content. A page
  documenting XML will contain `<!--`; a page quoting a log will contain a row of
  asterisks.
* **Distinguish reproduction from corruption using the source.** A parser decodes
  entities, so an entity in the *output* can only come from a double-encoded *input* —
  which means the page itself displays it. Record that fact per page in the manifest and
  the check stays strict for the real failure.
* **Angle brackets are a documentation convention.** `<name>`, `<type>`, `<i>` are
  placeholders in nearly every vendor's writing. Fail on tags that carry attributes or a
  closing slash — real leaked markup always does — and merely report bare word-shaped
  ones.
* **Group repeated review hits.** Forty-four lines of the same placeholder train the
  reader to skip the section; one line saying "`<object>` — 44 occurrences" does not.

Budget for a round of this. It is not wasted: each false positive that becomes a test is
a check that will never cry wolf again.

---

## 6. Ship it as one command

The person running it should not be assembling flags:

```
python run_conversion.py "<HELP_DIR>"                 # everything
python run_conversion.py "<HELP_DIR>" --sample 200    # first thing they run
```

Non-negotiables, all learned the hard way:

* **Preflight the input.** Confirm the directory really is this vendor's help — sample
  pages for the content marker — and fail with a message naming what you found instead.
  Converting the wrong folder produces ten thousand empty files and a confident report.
* **A stratified sample mode.** ~200 topics spread across product areas, not the first
  200 alphabetically, which all land in one area. If the help is flat (CODESYS ships
  4,084 files in one directory), the area is in the filename prefix — use it, or the
  sample is worthless and so are the per-area stats.
* **Progress with an ETA.** Minutes of silence reads as a hang.
* **Run the verifier automatically** and print the verdict. The report is the deliverable
  as much as the corpus is.
* **A collector** that pulls the pages the report named, plus a capped sample of each
  reference area, into one folder to send back. Diagnosis needs the source HTML, and
  "please send me some pages" is not a workable instruction.

### If you are on Windows, and for a vendor tool you will be

* `encoding="utf-8"` explicitly on **every** read and write. The platform default is not
  UTF-8 and the corruption is silent.
* Route file access through the `\\?\` prefix so a deep hierarchy does not hit `MAX_PATH`;
  detect the error and print the fix rather than dying with an opaque `OSError`.
* Wrap progress output so a `UnicodeEncodeError` on a cp437 console cannot kill a
  fifteen-minute run.
* Prefer Python with a thin `.bat` wrapper over PowerShell for anything you cannot test.
  A `.ps1` you never ran is a liability; the wrapper only has to find an interpreter.

---

## 7. The loop

```
sample run  ->  read the report  ->  send back the pages it names
            ->  fix, add a test for each finding  ->  full run
```

What we actually got, per round, on ~4,000 pages:

| Round | Pages | Real defects | False positives |
|---|---|---|---|
| Fixtures only | 9 | 4 | — |
| First sample | 200 | 1 | 3 |
| Nine reference areas | 219 | 4 | — |
| Full run | 4,084 | 0 | 4 |

The defects found late were found *because* the checks existed, and every one of them was
invisible in the prose: a table hidden behind a wrapper class, icons whose loss made two
rows identical, formulas duplicated in flattened form. None would have been caught by
reading the output, because the output read fine.

**Convert what your consumers will actually search for, first.** Name the eight or ten
areas that matter (for an IEC toolchain: compile errors, the language reference, the
conversion matrix, SFC/task/POU references, the standard library, data types, pragmas),
convert those as a sample, and read them. That is worth more than a hundred random pages.

---

## 8. What to keep out of version control

The corpus is derived from copyrighted vendor documentation, it is tens of megabytes of
churn, and it is reproducible from one command. Commit the tooling, the fixtures and a
couple of example outputs. Keep the corpus and the source HTML out, and say so in the
README so the next person does not have to infer it.

---

## 9. Reusing this

Copy `inspect_help.py`, the parent directory's `run_conversion.py`,
`verify_corpus.py`, `collect_samples.py` and the converter into a new private repo per
vendor, then work through:

- [ ] decompile / locate the HTML; note the encoding
- [ ] `inspect_help.py` → `HELP_PROFILE.md`; verify the content selector on two pages
      from *each* top-level area
- [ ] fill in the profile: content selector, drop list, breadcrumb, version meta,
      admonition classes, code-language attribute, canaries
- [ ] renderer: content → tables → the vendor's own conventions
- [ ] make unknown markup loud
- [ ] verifier: canaries + the universal checks + the manifest checks
- [ ] a test per check, with the defect injected
- [ ] one-command runner with preflight, stratified sample, progress, auto-verify
- [ ] sample run → report → fix → full run
- [ ] a test per false positive, so it never cries wolf again

The parts that transfer unchanged are the verifier's universal checks, the manifest
contract, the sampling, the collector and the Windows defences. The parts that must be
re-derived per vendor are the ones `inspect_help.py` measures — which is the point of
running it first.
