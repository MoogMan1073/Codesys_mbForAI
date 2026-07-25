#!/usr/bin/env python3
"""Check a converted CODESYS help corpus and write CONVERSION_REPORT.md.

Runs automatically at the end of `run_conversion.py`, and standalone against any
corpus directory:

    python3 verify_corpus.py <CORPUS_DIR>

Exit code is non-zero if any MUST-BE-ZERO check found something, so this is
usable as a gate.

The checks fall into two groups.

*Markdown-only checks* read the .md files and need nothing else, so they work on
any corpus, converted whenever, by whatever version of the script:

  chrome canaries        the footer address/slogan and the nav labels appear in
                         every source HTML file, so one hit in markdown means
                         page chrome leaked into the corpus
  undecoded entities     &lt; in the corpus means an IEC operator got mangled -
                         `<=` and `<>` are the most-searched strings we have.
                         Excludes pages whose source was authored double-encoded
                         (`&amp;lt;`), where the help itself displays the entity
  editorial comments     Paligo leaves "<!-- empty footer removed ... -->" behind.
                         Code is exempt: some topics document XML
  raw HTML tags          markup that survived the renderer. Angle-bracket
                         placeholders (`<object>`, `<var>`, `<type>`) are this
                         help's own convention and are reported, not failed
  malformed emphasis     '****' - usually a bold span that closed twice. A row of
                         asterisks (a console banner) is not that
  unbalanced fences      an odd number of ``` in a file swallows the rest of it
  missing provenance     every topic must still say where it came from
  near-empty topics      < 300 bytes; with the manifest, only those whose source
                         topic was longer (many CODESYS topics are section landing
                         pages that are empty in the help itself)

*Manifest checks* additionally read _conversion_manifest.json, written by the
converter, and cover the failures that markdown alone cannot show:

  coverage               source .htm* vs converted vs skipped vs failed, with the
                         skip reasons - a large unexplained gap means the content
                         selector failed on a page template we have not seen
  lost tables            the page's HTML had more text-bearing <table>s than the
                         markdown has pipe tables plus keyed blocks: a reference
                         table went missing, which is the worst silent failure
  content shrinkage      markdown much shorter than the source topic's own text
  unknown markup         elements the renderer has no rule for
  conversion errors      per-file exceptions, with the path
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from pathlib import Path

REPORT_NAME = "CONVERSION_REPORT.md"
MANIFEST_NAME = "_conversion_manifest.json"
INDEX_NAME = "_INDEX.md"

NEAR_EMPTY_BYTES = 300
SHRINK_RATIO = 0.45          # markdown shorter than this fraction of source text
SHRINK_MIN_CHARS = 400       # ... on topics with at least this much source text
MAX_EXAMPLES = 12            # per check, in the report

WINDOWS = os.name == "nt"


# --------------------------------------------------------------------------- #
# platform-safe I/O (deliberately duplicated from codesys_help_to_md.py so the
# verifier can run without beautifulsoup4/lxml installed)
# --------------------------------------------------------------------------- #

def fs(path: Path) -> str:
    if not WINDOWS:
        return str(path)
    raw = os.path.abspath(str(path))
    if raw.startswith("\\\\?\\"):
        return raw
    if raw.startswith("\\\\"):
        return "\\\\?\\UNC\\" + raw[2:]
    return "\\\\?\\" + raw


def read_text(path: Path) -> str:
    with open(fs(path), "r", encoding="utf-8", errors="replace") as fh:
        return fh.read()


def write_text(path: Path, text: str) -> None:
    os.makedirs(fs(path.parent), exist_ok=True)
    with open(fs(path), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


def enable_utf8_console() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
        except Exception:  # pragma: no cover
            pass


def emit(msg: str = "", stream=None) -> None:
    stream = stream or sys.stdout
    try:
        stream.write(msg + "\n")
        stream.flush()
    except UnicodeEncodeError:
        enc = getattr(stream, "encoding", None) or "ascii"
        stream.write(msg.encode(enc, "replace").decode(enc, "replace") + "\n")
        stream.flush()
    except Exception:  # pragma: no cover
        pass


# --------------------------------------------------------------------------- #
# line-level patterns
# --------------------------------------------------------------------------- #

#: Boilerplate that appears in *every* source page. Any hit in markdown is chrome
#: leaking through the content selector.
CANARIES = [
    "Skip to main content",
    "We software Automation",
    "Memminger",
    "Toggle navigation",
    "empty footer removed",
]

ENTITY_RE = re.compile(r"&(?:lt|gt|amp|quot|apos|nbsp|#\d+|#x[0-9a-fA-F]+);")

COMMENT_RE = re.compile(r"<!--")

# Structural tags, which are never words: a bare one of these in prose is leakage.
# Tags that double as ordinary nouns are NOT here, because the CODESYS help writes
# its placeholders the same way - "Dialog: '<object> Permissions'", "Access to
# VAR_IN_OUT <var> forbidden", "Area <i>". Leaked markup of those carries
# attributes or a closing slash, which ATTR_TAG_RE and CLOSE_TAG_RE catch anyway.
HARD_TAGS = (
    "div|span|table|thead|tbody|tfoot|tr|td|th|colgroup|col|ul|ol|li|dl|dt|dd|"
    "section|article|figure|figcaption|img|br|hr|script|style|iframe|svg|"
    "nav|textarea|h1|h2|h3|h4|h5|h6|pre|blockquote|strong|body|html|meta"
)
HARD_TAG_RE = re.compile(rf"</?(?:{HARD_TAGS})(?:\s[^<>]*)?/?>", re.I)
# Any tag carrying a quoted attribute, and any closing tag, whatever its name:
# `<p class="x">` and `</p>` cannot be ST, even though a bare `<p>` might be.
ATTR_TAG_RE = re.compile(r"<[a-zA-Z][\w:.-]*\s+[a-zA-Z-]+\s*=\s*[\"'][^\"']*[\"'][^<>]*>")
CLOSE_TAG_RE = re.compile(r"</[a-zA-Z][\w:.-]*\s*>")
# ... and the ambiguous bare ones, reported but not fatal: `x <a AND b>` is legal
# ST, and `<object>`, `<var>`, `<i>` are how this help writes its placeholders.
SOFT_TAG_RE = re.compile(
    r"</?(?:a|b|i|p|em|u|s|sub|sup|tt|var|font|center|object|embed|form|input|button|"
    r"select|option|label|link|caption|code|main|header|footer)(?:\s[^<>]*)?/?>", re.I)
# a link with a real href is unambiguous leakage whatever the tag
ANCHOR_HREF_RE = re.compile(r"<a\s[^<>]*href\s*=", re.I)

HARD_PATTERNS = (ANCHOR_HREF_RE, HARD_TAG_RE, ATTR_TAG_RE, CLOSE_TAG_RE)

BAD_EMPHASIS_RE = re.compile(r"\*{4}")


def is_asterisk_banner(line: str) -> bool:
    """`***** CmContainers *****` - a console banner, not broken emphasis.

    Broken emphasis from the renderer is always asterisks pressed against words
    (`**a****b**`); a banner is mostly asterisks.
    """
    stripped = line.strip()
    stars = stripped.count("*")
    rest = len(stripped.replace(" ", "")) - stars
    return stars >= 8 and stars >= 3 * rest

#: `inline code`, which is content and not subject to the tag checks
CODE_SPAN_RE = re.compile(r"(`+)[^`]*\1")

# leading '>' so fences inside an admonition blockquote are tracked too
FENCE_RE = re.compile(r"^[ \t>]*(`{3,})(.*)$")

PIPE_SEP_RE = re.compile(r"^\s*\|(?:\s*:?-{3,}:?\s*\|)+\s*$")

SOURCE_RE = re.compile(r"^>\s*\*\*Source:\*\*", re.M)
VERSION_RE = re.compile(r"\*\*Version:\*\*\s*(\S+)")

# a keyed block: '**KEY**' alone on a line (what a block-rendered table row looks like)
KEYED_BLOCK_RE = re.compile(r"^\*\*[^*].*\*\*$")

OPERATORS = ("<=", ">=", "<>", " < ", " > ", ":=", "=>")


# --------------------------------------------------------------------------- #
# result model
# --------------------------------------------------------------------------- #

class Check:
    """One verification rule and what it found."""

    def __init__(self, key: str, title: str, fatal: bool, explain: str = ""):
        self.key = key
        self.title = title
        self.fatal = fatal          # fatal -> MUST BE ZERO -> non-zero exit
        self.explain = explain
        self.hits: list[str] = []   # formatted "path:line: detail"
        self.count = 0
        self.skipped = False        # not evaluated (e.g. needs the manifest)
        self.note = ""

    def add(self, detail: str) -> None:
        self.count += 1
        if len(self.hits) < MAX_EXAMPLES:
            self.hits.append(detail)

    @property
    def ok(self) -> bool:
        return self.count == 0

    @property
    def status(self) -> str:
        if self.skipped:
            return "skipped"
        if self.ok:
            return "ok"
        return "FAIL" if self.fatal else "review"


class Report:
    def __init__(self):
        self.checks: list[Check] = []
        self.stats: dict = {}

    def check(self, key, title, fatal, explain="") -> Check:
        c = Check(key, title, fatal, explain)
        self.checks.append(c)
        return c

    def get(self, key) -> Check:
        for c in self.checks:
            if c.key == key:
                return c
        raise KeyError(key)

    @property
    def failed(self) -> list[Check]:
        return [c for c in self.checks if c.fatal and not c.ok and not c.skipped]

    @property
    def reviews(self) -> list[Check]:
        return [c for c in self.checks if not c.fatal and not c.ok and not c.skipped]


# --------------------------------------------------------------------------- #
# markdown scanning
# --------------------------------------------------------------------------- #

def corpus_files(corpus: Path) -> list[Path]:
    """Every generated topic file. Excludes our own report/index/manifest.

    The report is excluded because it quotes canary strings by design - scanning
    it would make the second run of the verifier fail on the first run's output.
    """
    out = []
    for p in sorted(corpus.rglob("*.md")):
        if p.name in (REPORT_NAME, INDEX_NAME):
            continue
        out.append(p)
    return out


def fence_balance(lines: list[str]) -> bool:
    """True when every ``` opened is closed. Handles ```` fences around ```."""
    marker = None
    for line in lines:
        m = FENCE_RE.match(line)
        if not m:
            continue
        ticks = m.group(1)
        if marker is None:
            marker = ticks
        elif len(ticks) >= len(marker) and not m.group(2).strip():
            marker = None
    return marker is None


def scan_markdown(corpus: Path, report: Report) -> dict:
    canary = report.check(
        "canaries", "Page chrome leaked into markdown", True,
        "The footer address, slogan and nav labels appear in every source page, "
        "so any hit means the content selector let chrome through.")
    entities = report.check(
        "entities", "Undecoded HTML entities", True,
        "`&lt;=` instead of `<=` breaks the most-searched strings in the corpus. "
        "Only counted where the source page was *not* authored double-encoded - "
        "see the note under this check.")
    comments = report.check(
        "comments", "Editorial HTML comments", True,
        "Paligo leaves `<!-- empty footer removed ... -->` in every page.")
    hardtags = report.check(
        "html_tags", "Raw HTML tags in markdown", True,
        "Markup that survived the renderer. Every hit is listed with file and line.")
    softtags = report.check(
        "html_tags_ambiguous", "Tag-shaped text (placeholder or ST, not markup)", False,
        "Grouped by what was matched. The help writes placeholders in angle brackets "
        "(`Dialog: '<object> Permissions'`, `Access to VAR_IN_OUT <var> forbidden`) "
        "and `x <a AND b>` is legal ST, so these are reported, not failed. Leaked "
        "markup carries attributes or a closing slash and fails the check above.")
    emphasis = report.check(
        "emphasis", "Malformed emphasis (`****`)", True)
    fences = report.check(
        "fences", "Unbalanced code fences", True,
        "An unclosed ``` swallows the rest of the file for every markdown reader.")
    provenance = report.check(
        "provenance", "Topics missing the provenance header", True,
        "Extracts get cited by help path, so `**Source:**` must survive on every page.")
    empty = report.check(
        "near_empty", f"Near-empty topics (< {NEAR_EMPTY_BYTES} bytes)", False,
        "Content was dropped, or the source topic really is that short. The "
        "manifest tells the two apart; see the note under this check.")

    files = corpus_files(corpus)
    sections: dict[str, int] = {}
    versions: dict[str, int] = {}
    total_bytes = 0
    pipe_tables = 0
    keyed_blocks = 0
    operator_files = 0
    largest: list[tuple[int, str]] = []
    # filled in by classify_near_empty() once the manifest is known: whether a
    # short topic is short because we dropped its content or because the source
    # topic is a section landing page with no body of its own
    near_empty: list[tuple[str, int]] = []
    # (file, line, entity, text) - classified by classify_entities() once the
    # manifest says whether the source page was authored double-encoded
    entity_hits: list[tuple[str, int, str, str]] = []
    # tag-shaped text -> where it occurred; grouped so 44 hits of the same
    # placeholder read as one line instead of forty-four
    soft_hits: dict[str, list[str]] = {}

    for path in files:
        rel = path.relative_to(corpus).as_posix()
        text = read_text(path)
        size = len(text.encode("utf-8"))
        total_bytes += size
        section = rel.split("/")[0] if "/" in rel else "(root)"
        sections[section] = sections.get(section, 0) + 1
        largest.append((size, rel))

        if size < NEAR_EMPTY_BYTES:
            near_empty.append((rel, size))
        if not SOURCE_RE.search(text):
            provenance.add(rel)
        m = VERSION_RE.search(text)
        if m:
            versions[m.group(1)] = versions.get(m.group(1), 0) + 1
        if any(op in text for op in OPERATORS):
            operator_files += 1

        lines = text.split("\n")
        if not fence_balance(lines):
            fences.add(f"{rel}: unclosed ``` fence")

        in_fence = None
        for n, line in enumerate(lines, 1):
            fm = FENCE_RE.match(line)
            if fm:
                if in_fence is None:
                    in_fence = fm.group(1)
                elif len(fm.group(1)) >= len(in_fence) and not fm.group(2).strip():
                    in_fence = None

            if PIPE_SEP_RE.match(line):
                pipe_tables += 1
            elif KEYED_BLOCK_RE.match(line.strip()) and line.strip() != "**":
                keyed_blocks += 1

            for needle in CANARIES:
                if needle in line:
                    canary.add(f"{rel}:{n}: {needle!r} in {line.strip()[:90]!r}")
            if ENTITY_RE.search(line):
                entity_hits.append((rel, n, ENTITY_RE.search(line).group(0),
                                    line.strip()[:90]))

            # An HTML/XML comment or a row of asterisks inside code is content -
            # the help documents XML, and one page quotes a CodeMeter log banner.
            if in_fence is None:
                prose_line = CODE_SPAN_RE.sub(" ", line)
                if COMMENT_RE.search(prose_line):
                    comments.add(f"{rel}:{n}: {line.strip()[:90]!r}")
                if BAD_EMPHASIS_RE.search(prose_line) and not is_asterisk_banner(line):
                    emphasis.add(f"{rel}:{n}: {line.strip()[:90]!r}")

            # Code legitimately contains '<', '>' and even HTML examples (the
            # web-visualization topics quote markup, and the CNC reference writes
            # placeholders like `G54 I<i> J<j>`), so tag leakage is only checked in
            # prose: outside fenced blocks and outside inline code spans.
            if in_fence is None:
                prose = CODE_SPAN_RE.sub(" ", line)
                hm = next((m for m in (p.search(prose) for p in HARD_PATTERNS) if m), None)
                if hm:
                    hardtags.add(f"{rel}:{n}: {hm.group(0)!r} in {line.strip()[:90]!r}")
                else:
                    sm = SOFT_TAG_RE.search(prose)
                    if sm:
                        soft_hits.setdefault(sm.group(0).lower(), []).append(
                            f"{rel}:{n}")

    for tag, places in sorted(soft_hits.items(), key=lambda kv: -len(kv[1])):
        shown = ", ".join(places[:4])
        more = f", … {len(places) - 4} more" if len(places) > 4 else ""
        softtags.add(f"`{tag}` — {len(places)} occurrence(s): {shown}{more}")

    largest.sort(reverse=True)
    return {
        "files": len(files),
        "bytes": total_bytes,
        "near_empty": near_empty,
        "entity_hits": entity_hits,
        "sections": sections,
        "versions": versions,
        "pipe_tables_md": pipe_tables,
        "keyed_blocks_md": keyed_blocks,
        "operator_files": operator_files,
        "largest": largest[:10],
    }


# --------------------------------------------------------------------------- #
# manifest checks
# --------------------------------------------------------------------------- #

def load_manifest(corpus: Path) -> dict | None:
    path = corpus / MANIFEST_NAME
    if not path.is_file():
        return None
    try:
        return json.loads(read_text(path))
    except (ValueError, OSError) as exc:
        emit(f"warning: {MANIFEST_NAME} unreadable ({exc}); "
             f"running markdown-only checks", sys.stderr)
        return None


def scan_manifest(manifest: dict | None, report: Report, corpus: Path) -> dict:
    errors = report.check(
        "conversion_errors", "Per-file conversion errors", True,
        "Pages that raised an exception. These produced no markdown at all.")
    lost = report.check(
        "lost_tables", "Topics that lost a table", True,
        "The source HTML had more tables (counting only those with rows) than the "
        "markdown has pipe tables plus keyed blocks. A lost reference table is the "
        "worst kind of silent failure: the prose around it still reads fine, so "
        "nothing else would catch it.")
    longpaths = report.check(
        "long_paths", "Files that hit the Windows path length limit", True)
    shrink = report.check(
        "shrinkage", "Topics much shorter than their source text", False,
        f"Markdown under {int(SHRINK_RATIO * 100)}% of the source topic's own text "
        f"length. Some are legitimate (image-only pages); a cluster in one area is "
        f"not.")
    unknown = report.check(
        "unknown_markup", "Markup the renderer has no rule for", False,
        "Elements rendered generically or dropped. Send me a page from each row "
        "and I will add a rule.")

    if manifest is None:
        for c in (errors, lost, longpaths, shrink, unknown):
            c.skipped = True
            c.note = f"needs {MANIFEST_NAME} (not found in {corpus})"
        return {}

    for f in manifest.get("failed", []):
        errors.add(f"{f.get('src')}: {f.get('error')}")
    for rel in manifest.get("long_path_failures", []):
        longpaths.add(rel)

    pages = manifest.get("pages", [])
    for p in pages:
        source_tables = p.get("html_tables", 0)
        rendered = p.get("pipe_tables", 0) + p.get("block_tables", 0)
        if source_tables > rendered:
            lost.add(f"{p.get('md')}: {source_tables} table(s) in source, "
                     f"{rendered} in markdown")
        src_chars, md_chars = p.get("text_chars", 0), p.get("md_chars", 0)
        if src_chars >= SHRINK_MIN_CHARS and md_chars < SHRINK_RATIO * src_chars:
            shrink.add(f"{p.get('md')}: {md_chars} chars markdown vs "
                       f"{src_chars} chars source text "
                       f"({md_chars / max(src_chars, 1):.0%})")

    for u in manifest.get("unhandled", []):
        unknown.add(f"`{u.get('construct')}` — {u.get('kind')} in {u.get('count')} "
                    f"place(s), e.g. {', '.join(u.get('files', [])[:3])}")

    # Grouped by reason *category*, not by the per-page detail: the detail is the
    # page title, so grouping on it would turn 5000 skips into 5000 groups of one.
    skipped = manifest.get("skipped", [])
    reasons: dict[str, list[str]] = {}
    for s in skipped:
        entry = f"`{s.get('src', '?')}`"
        if s.get("detail"):
            entry += f" — {s['detail']}"
        reasons.setdefault(s.get("reason", "?"), []).append(entry)

    counts = manifest.get("counts", {})
    return {
        "counts": counts,
        "totals": manifest.get("totals", {}),
        "skip_reasons": reasons,
        "options": manifest.get("options", {}),
        "source_dir": manifest.get("source_dir", ""),
        "generated_at": manifest.get("generated_at", ""),
        "duration_s": manifest.get("duration_s"),
        "sections": _section_counts(pages),
        "versions": _version_counts(pages),
    }


def classify_entities(report: Report, md_stats: dict, manifest: dict | None) -> int:
    """Fill in the entity check, telling a decoding failure from a faithful copy.

    The parser decodes entities, so `&lt;` can only reach the markdown when the
    source was authored double-encoded (`&amp;lt;`) - which means the help page
    itself displays "&lt;", and reproducing it is correct. The pages that do this
    are the ones documenting XML escaping, and a compile message that quotes
    "'&lt;Token&gt;'". The converter records which sources were double-encoded, so
    those hits are reported rather than failed; a hit on any other page is the
    real thing and still fails.
    """
    check = report.get("entities")
    faithful_pages = set()
    if manifest:
        faithful_pages = {p.get("md") for p in manifest.get("pages", [])
                          if p.get("double_encoded")}
    faithful = 0
    for rel, line_no, entity, text in md_stats.get("entity_hits", []):
        if rel in faithful_pages:
            faithful += 1
            continue
        check.add(f"{rel}:{line_no}: {entity!r} in {text!r}")
    if faithful:
        check.note = (f"{faithful} hit(s) are on pages whose source HTML is "
                      f"double-encoded (`&amp;lt;`), so the help page itself displays "
                      f"the entity and the corpus reproduces it correctly. Those are "
                      f"not counted; the classification is per page, so eyeball them "
                      f"if a page mixes both.")
    elif not manifest and md_stats.get("entity_hits"):
        check.note = ("no manifest, so these could not be checked against the source; "
                      "a page that documents XML escaping will show up here.")
    return faithful


def classify_near_empty(report: Report, md_stats: dict, manifest: dict | None) -> int:
    """Fill in the near-empty check, telling dropped content from real stubs.

    Many CODESYS topics are pure section landing pages: the source body is a
    heading and an *empty* "In this section" div that the help populates from
    toc.html at runtime. Those convert to a title plus provenance and nothing
    else, which is correct - and reporting them next to genuine content loss
    trains the reader to ignore the check. So a short topic only counts when its
    source carried real text.
    """
    check = report.get("near_empty")
    source_chars = {}
    if manifest:
        source_chars = {p.get("md"): p.get("text_chars", 0)
                        for p in manifest.get("pages", [])}
    stubs = 0
    for rel, size in md_stats.get("near_empty", []):
        src_chars = source_chars.get(rel)
        if src_chars is not None and src_chars < NEAR_EMPTY_BYTES:
            stubs += 1                     # the source topic is a stub as well
            continue
        detail = f" (source topic had {src_chars} chars of text)" if src_chars else ""
        check.add(f"{rel}: {size} bytes{detail}")
    if stubs:
        check.note = (f"{stubs} topic(s) are short because the source topic is a "
                      f"section landing page with no body of its own - nothing was "
                      f"dropped, so they are not listed.")
    elif not manifest and md_stats.get("near_empty"):
        check.note = ("no manifest, so these could not be checked against the source "
                      "topic length; some may be section landing pages.")
    return stubs


def _section_counts(pages: list[dict]) -> dict:
    out: dict[str, int] = {}
    for p in pages:
        out[p.get("section", "(root)")] = out.get(p.get("section", "(root)"), 0) + 1
    return out


def _version_counts(pages: list[dict]) -> dict:
    out: dict[str, int] = {}
    for p in pages:
        v = p.get("version") or "(none)"
        out[v] = out.get(v, 0) + 1
    return out


# --------------------------------------------------------------------------- #
# report
# --------------------------------------------------------------------------- #

def human_bytes(n: int) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.1f} {unit}" if unit != "B" else f"{n} B"
        n /= 1024.0
    return f"{n:.1f} GB"


def version_sort_key(v: str):
    """Natural sort for 'V4.20.0.0' style strings, tolerant of odd ones."""
    return [(0, int(x), "") if x.isdigit() else (1, 0, x)
            for x in re.split(r"[.\s]+", v.lstrip("Vv"))]


def build_report(corpus: Path, report: Report, md_stats: dict, mf_stats: dict,
                 manifest_found: bool) -> str:
    failed = report.failed
    verdict = "PASS" if not failed else "FAIL"
    lines: list[str] = []
    add = lines.append

    add("# CODESYS help → markdown — conversion report")
    add("")
    add(f"**Verdict: {verdict}**"
        + ("" if not failed else f" — {len(failed)} must-be-zero check(s) found problems."))
    add("")
    add(f"- corpus: `{corpus}`")
    if mf_stats.get("source_dir"):
        add(f"- source: `{mf_stats['source_dir']}`")
    if mf_stats.get("options"):
        opts = ", ".join(f"{k}={v}" for k, v in mf_stats["options"].items() if v not in (None, False))
        add(f"- options: {opts or 'defaults'}")
    add(f"- verified: {time.strftime('%Y-%m-%d %H:%M:%S')}"
        + (f" (converted {mf_stats['generated_at']})" if mf_stats.get("generated_at") else ""))
    if not manifest_found:
        add(f"- **no `{MANIFEST_NAME}`** — coverage, lost-table and unknown-markup "
            f"checks were skipped. Re-run the conversion to produce one.")
    add("")

    # ---- 1. verdict table -------------------------------------------------- #
    add("## 1. Checks")
    add("")
    add("| Check | Level | Count | Status |")
    add("|---|---|---|---|")
    for c in report.checks:
        level = "must be zero" if c.fatal else "review"
        mark = {"ok": "ok", "FAIL": "**FAIL**", "review": "review", "skipped": "skipped"}[c.status]
        count = "—" if c.skipped else str(c.count)
        add(f"| {c.title} | {level} | {count} | {mark} |")
    add("")
    if failed:
        add("Fix order: coverage/lost tables first (missing content), then leakage "
            "(chrome, entities, tags), then formatting (fences, emphasis).")
        add("")
    # a check can be clean *because* hits were classified as legitimate; say so
    # here, or the reasoning is invisible and the zero looks unexamined
    quiet_notes = [c for c in report.checks if c.note and c.ok and not c.skipped]
    if quiet_notes:
        for c in quiet_notes:
            add(f"- **{c.title}**: {c.note}")
        add("")

    # ---- 2. failures ------------------------------------------------------- #
    add("## 2. Failures")
    add("")
    if not failed:
        add("None. Every must-be-zero check is clean.")
        add("")
    for c in failed:
        add(f"### {c.title} — {c.count}")
        add("")
        if c.explain:
            add(c.explain)
            add("")
        for h in c.hits:
            add(f"- {h}")
        if c.count > len(c.hits):
            add(f"- … and {c.count - len(c.hits)} more")
        if c.note:
            add("")
            add(c.note)
        add("")

    # ---- 3. review --------------------------------------------------------- #
    add("## 3. Review (not failures)")
    add("")
    reviews = report.reviews
    if not reviews:
        add("Nothing flagged.")
        add("")
    for c in reviews:
        add(f"### {c.title} — {c.count}")
        add("")
        if c.explain:
            add(c.explain)
            add("")
        for h in c.hits:
            add(f"- {h}")
        if c.count > len(c.hits):
            add(f"- … and {c.count - len(c.hits)} more")
        if c.note:
            add("")
            add(c.note)
        add("")
    skipped_checks = [c for c in report.checks if c.skipped]
    if skipped_checks:
        add("Checks not run: " + ", ".join(f"{c.title} ({c.note})" for c in skipped_checks))
        add("")

    # ---- 4. coverage ------------------------------------------------------- #
    add("## 4. Coverage")
    add("")
    counts = mf_stats.get("counts") or {}
    if counts:
        considered = counts.get("html_considered", 0)
        found = counts.get("html_found", considered)
        converted = counts.get("converted", 0)
        add("| Source `.htm*` files | Converted `.md` | Skipped | Failed |")
        add("|---|---|---|---|")
        add(f"| {considered} | {converted} | {counts.get('skipped', 0)} | "
            f"{counts.get('failed', 0)} |")
        add("")
        gap = considered - converted
        pct = (converted / considered * 100) if considered else 0
        add(f"{pct:.1f}% of the files considered produced a topic; {gap} did not.")
        if found != considered:
            add("")
            add(f"**This was a partial run**: {considered} of the {found} `.htm*` files "
                f"in the source tree were considered (`--sample` / `--only`). The "
                f"coverage figures above describe that subset only.")
        add("")
        reasons = mf_stats.get("skip_reasons") or {}
        if reasons:
            add("Skipped files by reason — **check these are genuinely non-topic pages** "
                "(index/TOC/search/legal scaffolding). A large group with the same reason "
                "and real-looking filenames means the content selector failed on a page "
                "template.")
            add("")
            for reason, srcs in sorted(reasons.items(), key=lambda kv: -len(kv[1])):
                add(f"- **{len(srcs)}×** {reason}")
                for s in srcs[:8]:
                    add(f"    - {s}")
                if len(srcs) > 8:
                    add(f"    - … and {len(srcs) - 8} more")
            add("")
    else:
        add(f"Not available — no `{MANIFEST_NAME}`. "
            f"{md_stats['files']} markdown files are present.")
        add("")

    # ---- 5. stats ---------------------------------------------------------- #
    add("## 5. Stats")
    add("")
    add(f"- topics: **{md_stats['files']}**")
    add(f"- corpus size: **{human_bytes(md_stats['bytes'])}**"
        + (f" (avg {human_bytes(md_stats['bytes'] // max(md_stats['files'], 1))}/topic)"
           if md_stats["files"] else ""))
    totals = mf_stats.get("totals") or {}
    if totals:
        add(f"- tables: **{totals.get('pipe_tables', 0)} pipe**, "
            f"**{totals.get('block_tables', 0)} keyed blocks** "
            f"(of {totals.get('html_tables', 0)} source tables); "
            f"{totals.get('definition_lists', 0)} definition lists")
    add(f"- markdown scan: {md_stats['pipe_tables_md']} pipe-table headers, "
        f"{md_stats['keyed_blocks_md']} keyed-block lines")
    add(f"- topics containing IEC operators (`<=`, `<>`, `:=`, …): "
        f"{md_stats['operator_files']}")
    if md_stats.get("landing_pages"):
        add(f"- section landing pages (a title and no body in the source, so the "
            f"markdown is a title too): {md_stats['landing_pages']}")
    if mf_stats.get("duration_s") is not None:
        add(f"- conversion took {mf_stats['duration_s']}s")
    add("")

    versions = mf_stats.get("versions") or md_stats.get("versions") or {}
    if versions:
        known = sorted((v for v in versions if v != "(none)"), key=version_sort_key)
        add("### Product versions recorded in provenance headers")
        add("")
        if known:
            add(f"Range: **{known[0]} … {known[-1]}** across {len(known)} distinct values.")
            add("")
        add("| Version | Topics |")
        add("|---|---|")
        for v, n in sorted(versions.items(), key=lambda kv: -kv[1])[:15]:
            add(f"| {v} | {n} |")
        if len(versions) > 15:
            add(f"| … {len(versions) - 15} more | |")
        add("")

    sections = mf_stats.get("sections") or md_stats.get("sections") or {}
    if sections:
        add("### Topics per product area")
        add("")
        add("| Area | Topics |")
        add("|---|---|")
        for s, n in sorted(sections.items(), key=lambda kv: -kv[1]):
            add(f"| {s} | {n} |")
        add("")

    if md_stats.get("largest"):
        add("### Largest topics")
        add("")
        for size, rel in md_stats["largest"]:
            add(f"- {human_bytes(size)} — `{rel}`")
        add("")

    # ---- 6. next steps ----------------------------------------------------- #
    add("## 6. What to send back")
    add("")
    add("Send this report plus, from the corpus, one converted topic (and ideally the "
        "source `.html`) for each of:")
    for area in (
        "the compile-error catalog (numbered C#### messages)",
        "the ST language reference (operator precedence, literal grammar)",
        "the `*_TO_*` conversion matrix (e.g. `REAL_TO_INT`)",
        "SFC implicit variables (`SFCInit`, `SFCReset`, `SFCPause`, `SFCError`, "
        "`SFCCurrentStep`, `SFCTrans`)",
        "task configuration",
        "the Standard/Util library function-block reference",
        "the implicit check POUs (`CheckBounds`, `CheckDivInt`, `CheckRangeSigned`, "
        "`CheckPointer`)",
        "the data-type reference and the attribute pragma list",
    ):
        add(f"- {area}")
    add("")
    add("Plus any file named in sections 2 and 3 above — those are the ones the "
        "renderer is unsure about.")
    add("")
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------- #
# entry points
# --------------------------------------------------------------------------- #

def verify(corpus: Path, report_path: Path | None = None) -> tuple[int, Report, str]:
    """Verify `corpus`, write the report, return (exit_code, report, report_text)."""
    rep = Report()
    md_stats = scan_markdown(corpus, rep)
    manifest = load_manifest(corpus)
    mf_stats = scan_manifest(manifest, rep, corpus)
    md_stats["landing_pages"] = classify_near_empty(rep, md_stats, manifest)
    md_stats["faithful_entities"] = classify_entities(rep, md_stats, manifest)
    text = build_report(corpus, rep, md_stats, mf_stats, manifest is not None)
    out = report_path or (corpus / REPORT_NAME)
    write_text(out, text)
    return (1 if rep.failed else 0), rep, text


def summarize(rep: Report, corpus: Path, report_path: Path) -> None:
    failed = rep.failed
    emit("")
    emit("verdict: " + ("PASS - no must-be-zero check tripped" if not failed
                        else f"FAIL - {len(failed)} must-be-zero check(s) tripped"))
    for c in failed:
        emit(f"  ! {c.title}: {c.count}")
    for c in rep.reviews:
        emit(f"  ~ {c.title}: {c.count}")
    emit(f"report: {report_path}")


def main(argv=None) -> int:
    enable_utf8_console()
    ap = argparse.ArgumentParser(description="Verify a converted CODESYS help corpus.")
    ap.add_argument("corpus", type=Path, help="directory holding the generated markdown")
    ap.add_argument("-o", "--report", type=Path, default=None,
                    help=f"where to write the report (default: <corpus>/{REPORT_NAME})")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)

    if not args.corpus.is_dir():
        emit(f"error: {args.corpus} is not a directory", sys.stderr)
        return 2

    report_path = args.report or (args.corpus / REPORT_NAME)
    code, rep, _ = verify(args.corpus, report_path)
    if not args.quiet:
        summarize(rep, args.corpus, report_path)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
