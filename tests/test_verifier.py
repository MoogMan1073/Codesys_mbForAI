"""The verifier has to fail on a bad corpus.

A verifier that always says PASS is worse than none, so every must-be-zero check
gets a corpus with exactly that defect injected and is required to notice, name
the file and the line, and return a non-zero exit code.
"""
from __future__ import annotations

import json

import pytest

import verify_corpus

GOOD_TOPIC = """# Comparison Operators

> **Help path:** CODESYS Offline Help › ST Reference › Comparison Operators
> **Source:** `st/_st_comparison.html` · **Version:** V3.5.20.0

The comparison operators of the ST language.

| Operator | Meaning |
|---|---|
| `<=` | Less than or equal to |
| `<>` | Not equal to |

```st
IF a <> b THEN
    c := TRUE;
END_IF
```
"""


@pytest.fixture
def corpus_dir(tmp_path):
    """A minimal clean corpus with a manifest, ready to be spoiled."""
    root = tmp_path / "corpus"
    (root / "st").mkdir(parents=True)
    (root / "st" / "_st_comparison.md").write_text(GOOD_TOPIC, encoding="utf-8")
    manifest = {
        "schema": 1,
        "source_dir": "C:\\help",
        "counts": {"html_considered": 2, "converted": 1, "skipped": 1, "failed": 0},
        "totals": {"pipe_tables": 1, "block_tables": 0, "html_tables": 1,
                   "definition_lists": 0},
        "pages": [{"md": "st/_st_comparison.md", "src": "st/_st_comparison.html",
                   "section": "st", "title": "Comparison Operators",
                   "version": "V3.5.20.0", "crumbs": [], "html_tables": 1,
                   "pipe_tables": 1, "block_tables": 0,
                   "text_chars": 300, "md_chars": 320}],
        "skipped": [{"src": "index.html", "reason": "no topic content element"}],
        "failed": [],
        "long_path_failures": [],
        "unhandled": [],
    }
    (root / verify_corpus.MANIFEST_NAME).write_text(json.dumps(manifest),
                                                    encoding="utf-8")
    return root


def run(corpus_dir):
    code, rep, text = verify_corpus.verify(corpus_dir)
    return code, rep, text


def spoil(corpus_dir, extra: str, name: str = "st/_st_comparison.md"):
    path = corpus_dir / name
    path.write_text(path.read_text(encoding="utf-8") + extra, encoding="utf-8")


# --------------------------------------------------------------------------- #
# clean corpus
# --------------------------------------------------------------------------- #

def test_clean_corpus_passes(corpus_dir):
    code, rep, text = run(corpus_dir)
    assert code == 0
    assert "**Verdict: PASS**" in text
    assert rep.failed == []


def test_report_is_written_next_to_the_corpus(corpus_dir):
    run(corpus_dir)
    assert (corpus_dir / verify_corpus.REPORT_NAME).is_file()


def test_verifying_twice_still_passes(corpus_dir):
    """The report quotes canary strings; scanning it would fail the next run."""
    run(corpus_dir)
    code, _, text = run(corpus_dir)
    assert code == 0, text


def test_report_is_ordered_verdict_failures_stats(corpus_dir):
    _, _, text = run(corpus_dir)
    for earlier, later in (("# CODESYS help", "## 1. Checks"),
                           ("## 1. Checks", "## 2. Failures"),
                           ("## 2. Failures", "## 3. Review"),
                           ("## 3. Review", "## 4. Coverage"),
                           ("## 4. Coverage", "## 5. Stats"),
                           ("## 5. Stats", "## 6. What to send back")):
        assert text.index(earlier) < text.index(later), f"{earlier} after {later}"


# --------------------------------------------------------------------------- #
# must-be-zero checks
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("canary", [
    "Skip to main content", "We software Automation",
    "Memminger Straße 151, 87439 Kempten", "Toggle navigation",
])
def test_chrome_canaries_fail(corpus_dir, canary):
    spoil(corpus_dir, f"\n{canary}\n")
    code, rep, text = run(corpus_dir)
    assert code != 0
    assert rep.get("canaries").count == 1
    assert "st/_st_comparison.md:" in "\n".join(rep.get("canaries").hits)


@pytest.mark.parametrize("entity", ["&lt;=", "&gt;", "&amp;", "&quot;", "&nbsp;", "&#178;"])
def test_undecoded_entities_fail(corpus_dir, entity):
    spoil(corpus_dir, f"\nA value {entity} B\n")
    code, rep, _ = run(corpus_dir)
    assert code != 0
    assert rep.get("entities").count == 1


def test_editorial_comments_fail(corpus_dir):
    spoil(corpus_dir, "\n<!-- empty footer removed from here -->\n")
    code, rep, _ = run(corpus_dir)
    assert code != 0
    assert rep.get("comments").count == 1
    assert rep.get("canaries").count == 1  # 'empty footer removed' is a canary too


@pytest.mark.parametrize("tag", ["<div class=\"x\">", "<td>", "<span>", "<table>",
                                 "<p class=\"y\">x</p>", "<a href=\"z.html\">z</a>"])
def test_raw_html_tags_fail(corpus_dir, tag):
    spoil(corpus_dir, f"\n{tag}\n")
    code, rep, _ = run(corpus_dir)
    assert code != 0, f"{tag} not reported"
    hits = rep.get("html_tags").hits
    assert any("st/_st_comparison.md:" in h for h in hits), hits


def test_malformed_emphasis_fails(corpus_dir):
    spoil(corpus_dir, "\n****bold****\n")
    code, rep, _ = run(corpus_dir)
    assert code != 0
    assert rep.get("emphasis").count >= 1


def test_unbalanced_fence_fails(corpus_dir):
    spoil(corpus_dir, "\n```st\nIF a THEN\n")
    code, rep, _ = run(corpus_dir)
    assert code != 0
    assert rep.get("fences").count == 1


def test_missing_provenance_fails(corpus_dir):
    (corpus_dir / "st" / "orphan.md").write_text(
        "# Orphan\n\n" + "Body text. " * 40, encoding="utf-8")
    code, rep, _ = run(corpus_dir)
    assert code != 0
    assert "st/orphan.md" in rep.get("provenance").hits


def test_conversion_errors_fail(corpus_dir):
    path = corpus_dir / verify_corpus.MANIFEST_NAME
    manifest = json.loads(path.read_text(encoding="utf-8"))
    manifest["failed"] = [{"src": "sm/x.html", "error": "AttributeError: 'NoneType'"}]
    path.write_text(json.dumps(manifest), encoding="utf-8")
    code, rep, text = run(corpus_dir)
    assert code != 0
    assert "sm/x.html" in "\n".join(rep.get("conversion_errors").hits)
    assert "AttributeError" in text


def test_lost_table_fails(corpus_dir):
    """A topic whose HTML had a table but whose markdown has neither shape."""
    path = corpus_dir / verify_corpus.MANIFEST_NAME
    manifest = json.loads(path.read_text(encoding="utf-8"))
    manifest["pages"][0].update(html_tables=3, pipe_tables=0, block_tables=0)
    path.write_text(json.dumps(manifest), encoding="utf-8")
    code, rep, text = run(corpus_dir)
    assert code != 0
    assert rep.get("lost_tables").count == 1
    assert "st/_st_comparison.md" in "\n".join(rep.get("lost_tables").hits)


def test_long_path_failures_fail(corpus_dir):
    path = corpus_dir / verify_corpus.MANIFEST_NAME
    manifest = json.loads(path.read_text(encoding="utf-8"))
    manifest["long_path_failures"] = ["deep/very/long/path.html"]
    path.write_text(json.dumps(manifest), encoding="utf-8")
    code, rep, _ = run(corpus_dir)
    assert code != 0
    assert rep.get("long_paths").count == 1


# --------------------------------------------------------------------------- #
# checks that report but do not fail
# --------------------------------------------------------------------------- #

def add_page(corpus_dir, md: str, text_chars: int):
    """Register a topic in the manifest with a given source-text length."""
    path = corpus_dir / verify_corpus.MANIFEST_NAME
    manifest = json.loads(path.read_text(encoding="utf-8"))
    manifest["pages"].append({"md": md, "src": md.replace(".md", ".html"),
                              "section": "st", "title": "T", "version": "V1",
                              "crumbs": [], "html_tables": 0, "pipe_tables": 0,
                              "block_tables": 0, "text_chars": text_chars,
                              "md_chars": 100})
    path.write_text(json.dumps(manifest), encoding="utf-8")


def test_near_empty_topic_is_reported_but_not_fatal(corpus_dir):
    (corpus_dir / "st" / "tiny.md").write_text(
        "# Tiny\n\n> **Source:** `st/tiny.html`\n", encoding="utf-8")
    add_page(corpus_dir, "st/tiny.md", text_chars=4000)      # source had real text
    code, rep, text = run(corpus_dir)
    assert code == 0
    assert rep.get("near_empty").count == 1
    assert "st/tiny.md" in "\n".join(rep.get("near_empty").hits)
    assert "## 3. Review" in text


def test_a_landing_page_is_not_reported_as_near_empty(corpus_dir):
    """Many CODESYS topics are a heading plus an empty 'In this section' div.

    Nothing was dropped, so listing them next to real content loss would train
    the reader to ignore the check.
    """
    (corpus_dir / "st" / "landing.md").write_text(
        "# Window\n\n> **Source:** `st/landing.html`\n", encoding="utf-8")
    add_page(corpus_dir, "st/landing.md", text_chars=6)      # source is a stub too
    code, rep, text = run(corpus_dir)
    assert code == 0
    assert rep.get("near_empty").count == 0
    assert "section landing pages" in text
    assert "landing page" in rep.get("near_empty").note


def test_near_empty_without_a_manifest_still_reports(corpus_dir):
    (corpus_dir / "st" / "tiny.md").write_text(
        "# Tiny\n\n> **Source:** `st/tiny.html`\n", encoding="utf-8")
    (corpus_dir / verify_corpus.MANIFEST_NAME).unlink()
    code, rep, _ = run(corpus_dir)
    assert code == 0
    assert rep.get("near_empty").count == 1
    assert "no manifest" in rep.get("near_empty").note


def test_unknown_markup_is_reported_but_not_fatal(corpus_dir):
    path = corpus_dir / verify_corpus.MANIFEST_NAME
    manifest = json.loads(path.read_text(encoding="utf-8"))
    manifest["unhandled"] = [{"construct": "<paligo-widget class=matrix>",
                              "kind": "dropped", "count": 12,
                              "files": ["st/a.html", "st/b.html"]}]
    path.write_text(json.dumps(manifest), encoding="utf-8")
    code, rep, text = run(corpus_dir)
    assert code == 0
    assert rep.get("unknown_markup").count == 1
    assert "paligo-widget" in text


def test_shrinkage_is_reported_but_not_fatal(corpus_dir):
    path = corpus_dir / verify_corpus.MANIFEST_NAME
    manifest = json.loads(path.read_text(encoding="utf-8"))
    manifest["pages"][0].update(text_chars=8000, md_chars=400)
    path.write_text(json.dumps(manifest), encoding="utf-8")
    code, rep, _ = run(corpus_dir)
    assert code == 0
    assert rep.get("shrinkage").count == 1


def test_ambiguous_tags_are_reported_but_not_fatal(corpus_dir):
    spoil(corpus_dir, "\nIF x <a AND b> THEN done := TRUE; END_IF\n")
    code, rep, _ = run(corpus_dir)
    assert code == 0
    assert rep.get("html_tags_ambiguous").count == 1


# --------------------------------------------------------------------------- #
# false positives
# --------------------------------------------------------------------------- #

def test_operators_in_prose_are_not_reported_as_tags(corpus_dir):
    spoil(corpus_dir, "\nThe check is `position <= limit` and `count <> 0`.\n")
    code, rep, _ = run(corpus_dir)
    assert code == 0
    assert rep.get("html_tags").count == 0
    assert rep.get("html_tags_ambiguous").count == 0


def test_html_inside_a_code_block_is_not_reported(corpus_dir):
    """The web-visualization topics quote markup; that is content, not leakage."""
    spoil(corpus_dir, "\n```html\n<div class=\"visu\"><span>x</span></div>\n```\n")
    code, rep, _ = run(corpus_dir)
    assert code == 0, "\n".join(rep.get("html_tags").hits)


def test_placeholders_in_inline_code_are_not_reported_as_tags(corpus_dir):
    """The CNC reference writes `G54 I<i> J<j> K<k>`; that is content."""
    spoil(corpus_dir, "\nSyntax: `G54 I<i> J<j> K<k>`\n")
    code, rep, _ = run(corpus_dir)
    assert code == 0
    assert rep.get("html_tags").count == 0
    assert rep.get("html_tags_ambiguous").count == 0


def test_a_tag_outside_the_code_span_on_the_same_line_is_still_reported(corpus_dir):
    spoil(corpus_dir, '\nSyntax: `G54 I<i>` and <div class="leak">x</div>\n')
    code, rep, _ = run(corpus_dir)
    assert code != 0
    assert rep.get("html_tags").count == 1


# --------------------------------------------------------------------------- #
# false positives seen on the full 4084-page run. Each of these failed the whole
# run on content that had converted correctly.
# --------------------------------------------------------------------------- #

def test_angle_bracket_placeholders_are_not_reported_as_markup(corpus_dir):
    """The help writes placeholders as `<object>`, `<var>`, `<i>`, `<type>`."""
    spoil(corpus_dir, "\n" + "\n".join([
        "For more information, see: [<object> Permissions](_cas_dlg.md)",
        "**Access to VAR_IN_OUT <var> forbidden**",
        "- **Area <i>**: Memory areas of the PLC, starts at `Area 0`.",
        "Cannot convert `<type 1>` to `<type 2>`",
    ]) + "\n")
    code, rep, _ = run(corpus_dir)
    assert code == 0, "\n".join(rep.get("html_tags").hits)
    assert rep.get("html_tags").count == 0


def test_placeholder_hits_are_grouped_by_tag(corpus_dir):
    """44 hits of `<object>` must read as one line, not forty-four."""
    spoil(corpus_dir, "\n" + "\n".join(
        f"Dialog: '<object> Permissions' number {i}" for i in range(20)) + "\n")
    _, rep, text = run(corpus_dir)
    hits = rep.get("html_tags_ambiguous").hits
    assert len(hits) == 1, hits
    assert "20 occurrence(s)" in hits[0]
    assert "`<object>`" in hits[0]


def test_real_markup_with_attributes_still_fails_for_those_tags(corpus_dir):
    """Moving `<object>` to the ambiguous list must not blind the check."""
    spoil(corpus_dir, '\n<object type="application/x-shockwave" data="x.swf">\n')
    code, rep, _ = run(corpus_dir)
    assert code != 0
    assert rep.get("html_tags").count == 1


def test_xml_comments_in_examples_are_not_editorial_comments(corpus_dir):
    """Pages documenting XML quote comments; the help's own are never in code."""
    spoil(corpus_dir, "\n```xml\n<!--This is a simple xml example -->\n<a>1</a>\n```\n"
                      "\n- Comments: `<!-- Comment -->`\n")
    code, rep, _ = run(corpus_dir)
    assert code == 0, "\n".join(rep.get("comments").hits)
    assert rep.get("comments").count == 0


def test_paligos_editorial_comment_in_prose_still_fails(corpus_dir):
    spoil(corpus_dir, "\n<!-- empty footer removed from here -->\n")
    code, rep, _ = run(corpus_dir)
    assert code != 0
    assert rep.get("comments").count == 1


def test_asterisk_banner_is_not_malformed_emphasis(corpus_dir):
    """A CodeMeter log dump quoted in the licensing topics."""
    spoil(corpus_dir, "\n```\n"
                      "**************************** CmContainers ****************************\n"
                      "```\n")
    code, rep, _ = run(corpus_dir)
    assert code == 0
    assert rep.get("emphasis").count == 0


def test_asterisk_banner_outside_code_is_also_tolerated(corpus_dir):
    spoil(corpus_dir, "\n******************************** CmContainers "
                      "**************************************\n")
    code, rep, _ = run(corpus_dir)
    assert code == 0, "\n".join(rep.get("emphasis").hits)


def test_broken_bold_is_still_malformed_emphasis(corpus_dir):
    spoil(corpus_dir, "\n**Button: **Update CODESYS****\n")
    code, rep, _ = run(corpus_dir)
    assert code != 0
    assert rep.get("emphasis").count == 1


def test_entities_from_a_double_encoded_source_are_not_failures(corpus_dir):
    """`&amp;lt;` in the source means the help page itself displays `&lt;`."""
    path = corpus_dir / verify_corpus.MANIFEST_NAME
    manifest = json.loads(path.read_text(encoding="utf-8"))
    manifest["pages"][0]["double_encoded"] = True
    path.write_text(json.dumps(manifest), encoding="utf-8")
    spoil(corpus_dir, "\nLesser than: &lt; Greater than: &gt; And: &amp;\n")
    code, rep, text = run(corpus_dir)
    assert code == 0
    assert rep.get("entities").count == 0
    assert "double-encoded" in rep.get("entities").note
    assert "double-encoded" in text


def test_entities_on_a_normal_page_still_fail(corpus_dir):
    spoil(corpus_dir, "\nA value &lt;= B\n")
    code, rep, _ = run(corpus_dir)
    assert code != 0
    assert rep.get("entities").count == 1


def test_fence_inside_an_admonition_is_balanced(corpus_dir):
    spoil(corpus_dir, "\n> **Tip**\n>\n> ```st\n> a := 1;\n> ```\n")
    code, rep, _ = run(corpus_dir)
    assert code == 0
    assert rep.get("fences").count == 0


# --------------------------------------------------------------------------- #
# coverage reporting
# --------------------------------------------------------------------------- #

def test_coverage_section_lists_skip_reasons(corpus_dir):
    _, _, text = run(corpus_dir)
    assert "## 4. Coverage" in text
    assert "no topic content element" in text
    assert "`index.html`" in text


def test_missing_manifest_degrades_gracefully(corpus_dir):
    (corpus_dir / verify_corpus.MANIFEST_NAME).unlink()
    code, rep, text = run(corpus_dir)
    assert code == 0
    assert "no `_conversion_manifest.json`" in text
    assert rep.get("lost_tables").skipped
    assert rep.get("conversion_errors").skipped


def test_stats_report_versions_and_sections(corpus_dir):
    _, _, text = run(corpus_dir)
    assert "V3.5.20.0" in text
    assert "Topics per product area" in text


def test_standalone_cli_returns_nonzero_on_failure(corpus_dir):
    spoil(corpus_dir, "\nSkip to main content\n")
    assert verify_corpus.main([str(corpus_dir), "--quiet"]) != 0


def test_standalone_cli_on_the_fixture_corpus(corpus):
    assert verify_corpus.main([str(corpus.root), "--quiet"]) == 0
