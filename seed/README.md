# seed — starting the same conversion for another vendor

Everything here is vendor-neutral. The CODESYS pipeline in the parent directory is the
worked example; this is what to copy when the next help system has a different schema.

```
seed/
  PLAYBOOK.md        the method: what to do, in what order, and what it costs
  inspect_help.py    profiles a help tree whose template you have never seen
  fixtures/          three other toolchains, used by the tests
```

## Start here

```
python -m pip install beautifulsoup4 lxml
python seed/inspect_help.py "C:\path\to\some vendor help" -o HELP_PROFILE.md
```

It samples pages across the tree and measures the page template rather than asking you to
read pages and guess:

- **chrome** — text on ≥85% of pages, which becomes the verifier's canary strings
- **the content container** — the smallest element holding nearly all of each page's
  non-repeated text; the one decision the whole conversion rests on
- **drop candidates** — wrappers containing only chrome
- **provenance** — breadcrumb selector, `<title>`, meta tags that look like versions
- **renderer rules** — admonition classes, code-block conventions, table shapes, and
  link shapes including href-less links that carry metadata
- **the generator** — Paligo, MadCap Flare, Sphinx, DITA, RoboHelp, Doxygen, HTML Help…

Output is a readable report plus a `PROFILE = {...}` skeleton to paste into a converter.
Nothing in the help directory is touched.

A `.chm` must be decompiled first; the tool says so, with the command.

## Then read the playbook

[`PLAYBOOK.md`](PLAYBOOK.md) is the substance: the order to build in, the traps that cost
this project time (tables that flatten, icons that carry meaning, the first real run
failing on your *checks* rather than your converter), and a checklist to work through.

## Fixtures

`fixtures/` holds three toolchains that are **not** CODESYS — MadCap Flare, Sphinx, and a
decompiled CHM from the HTML Help Workshop era, one of them deliberately cp1252-encoded.
`tests/test_inspect_help.py` requires the profiler to find the right content container in
all three plus Paligo, without being told anything about any of them. If you add support
for another generator, add a fixture for it.

```
python -m pytest tests/test_inspect_help.py
```
