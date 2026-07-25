"""Corpus-wide invariants.

These assert the properties the corpus is *for* - operators searchable verbatim,
provenance intact, no chrome, no entities - and deliberately never assert on
whole-file output, so that a legitimate rendering improvement does not have to
fight the test suite.
"""
from __future__ import annotations

import re

import pytest

from conftest import REAL_PAGES, convert_fragment

CANARIES = ("Skip to main content", "We software Automation", "Memminger",
            "Toggle navigation", "empty footer removed")

ENTITY_RE = re.compile(r"&(?:lt|gt|amp|quot|apos|nbsp|#\d+|#x[0-9a-fA-F]+);")


# --------------------------------------------------------------------------- #
# the corpus converted at all
# --------------------------------------------------------------------------- #

def test_every_fixture_topic_converted(corpus):
    assert len(corpus.docs) >= 7, corpus.docs
    for stem in REAL_PAGES:
        assert corpus.has(stem), f"{stem} missing from the corpus"


def test_non_topic_page_is_skipped_with_a_reason(corpus):
    assert not corpus.has("syn_not_a_topic"), "scaffolding page should not convert"
    hit = [s for s in corpus.manifest["skipped"] if "syn_not_a_topic" in s["src"]]
    assert hit, f"expected a skip record, got {corpus.manifest['skipped']}"
    # the reason groups pages that were skipped the same way ...
    assert "content" in hit[0]["reason"].lower(), hit
    assert "Search" not in hit[0]["reason"], "per-page detail must not fragment the group"
    # ... and the detail says which page it was, without opening the file
    assert "Search" in hit[0]["detail"], hit


# --------------------------------------------------------------------------- #
# IEC operators stay literal - the single most important property
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("operator", ["<=", ">=", "<>", "<", ">", ":="])
def test_operators_survive_verbatim(corpus, operator):
    assert any(operator in body for _, body in corpus.bodies), \
        f"{operator!r} appears nowhere in the corpus"


def test_no_html_entities_anywhere(corpus):
    for rel, body in corpus.bodies:
        for n, line in enumerate(body.split("\n"), 1):
            m = ENTITY_RE.search(line)
            assert not m, f"{rel}:{n} entity {m.group(0)!r} in {line.strip()[:80]!r}"


def test_operators_in_code_blocks_are_not_escaped(corpus):
    body = corpus.text("syn_st_code_links")
    assert "IF pAxis <> 0 THEN" in body
    assert "stepTime >= limit AND retries <> 0" in body
    assert "SFCReset := TRUE;" in body


def test_operators_in_table_cells_are_not_escaped(corpus):
    body = corpus.text("syn_pipe_table")
    for cell in ("| `<=` |", "| `<>` |", "| `>=` |"):
        assert cell in body, f"{cell!r} not in\n{body}"


def test_prose_is_not_markdown_escaped(corpus):
    """Only `|` inside pipe cells is escaped; nothing else picks up backslashes."""
    body = corpus.text("syn_st_code_links")
    assert "\\<" not in body and "\\_" not in body and "\\*" not in body
    assert "REAL_TO_INT" in body, "underscores must not be escaped"


# --------------------------------------------------------------------------- #
# chrome, comments, structure
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("canary", CANARIES)
def test_no_chrome_leaks(corpus, canary):
    for rel, body in corpus.bodies:
        assert canary not in body, f"{canary!r} leaked into {rel}"


def test_no_html_comments(corpus):
    for rel, body in corpus.bodies:
        assert "<!--" not in body, rel


def test_no_malformed_emphasis(corpus):
    for rel, body in corpus.bodies:
        assert "****" not in body, rel


def test_code_fences_are_balanced(corpus):
    from verify_corpus import fence_balance

    for rel, body in corpus.bodies:
        assert fence_balance(body.split("\n")), f"unbalanced ``` in {rel}"


def test_no_raw_html_tags(corpus):
    from verify_corpus import HARD_TAG_RE

    for rel, body in corpus.bodies:
        m = HARD_TAG_RE.search(body)
        assert not m, f"{rel}: raw tag {m.group(0)!r}"


def test_no_near_empty_topics(corpus):
    for rel, body in corpus.bodies:
        assert len(body.encode("utf-8")) >= 300, f"{rel} is {len(body)} bytes - content lost"


# --------------------------------------------------------------------------- #
# provenance
# --------------------------------------------------------------------------- #

def test_every_topic_has_a_provenance_header(corpus):
    for rel, body in corpus.bodies:
        lines = body.split("\n")
        assert lines[0].startswith("# "), f"{rel} does not start with a title"
        assert any(l.startswith("> **Source:**") for l in lines[:6]), \
            f"{rel} has no Source line:\n{body[:200]}"


def test_provenance_records_help_path_and_version(corpus):
    body = corpus.text(REAL_PAGES[0])
    assert "> **Help path:** CODESYS Offline Help" in body
    assert "**Version:** V" in body
    assert "_sm_basic_common_errors.html" in body


def test_provenance_survives_non_ascii(corpus):
    """The breadcrumb separator is non-ASCII on purpose: it proves utf-8 I/O."""
    body = corpus.text(REAL_PAGES[0])
    assert "›" in body
    assert "I²t" in body, "superscript two lost - the file was not read as utf-8"


def test_index_lists_every_topic(corpus):
    index = (corpus.root / "_INDEX.md").read_text(encoding="utf-8")
    for rel in corpus.docs:
        assert rel in index, f"{rel} missing from _INDEX.md"


# --------------------------------------------------------------------------- #
# links
# --------------------------------------------------------------------------- #

def test_library_reference_keeps_its_library(corpus):
    body = corpus.text(REAL_PAGES[0])
    assert "[SMC_ERROR](lib:SM3_Error/SMC_ERROR.html)" in body


def test_alt_only_link_without_library_prefix_degrades_to_text():
    md = convert_fragment('<p>See <a alt="Some other alt">Widget</a> for details.</p>')
    assert "See Widget for details." in md
    assert "](" not in md.split("**Source:**")[1].split("\n\n", 1)[1]


def test_intra_help_links_point_at_markdown(corpus):
    body = corpus.text("syn_st_code_links")
    assert "](_cds_sfc_flags.md)" in body
    for rel, text in corpus.bodies:
        stale = re.findall(r"\]\((?!lib:)[^)\s]*\.html[^)]*\)", text)
        assert not stale, f"{rel}: intra-help link left as .html: {stale[:3]}"


def test_library_links_are_not_rewritten_to_md(corpus):
    """lib: targets name a library file, not a corpus file - they stay .html."""
    body = corpus.text(REAL_PAGES[0])
    assert "(lib:SM3_Error/SMC_ERROR.html)" in body


# --------------------------------------------------------------------------- #
# code blocks and admonitions
# --------------------------------------------------------------------------- #

def test_st_code_block_keeps_its_language(corpus):
    body = corpus.text("syn_st_code_links")
    assert "```st" in body


def test_code_block_content_is_verbatim(corpus):
    body = corpus.text("syn_st_code_links")
    block = body.split("```st", 1)[1].split("```", 1)[0]
    assert "SFCInit : BOOL;" in block
    assert "(* reset the chain to the init step *)" in block
    assert "&" not in block


@pytest.mark.parametrize("label", ["Note", "Tip", "Warning"])
def test_admonitions_render_as_labelled_blockquotes(corpus, label):
    body = corpus.text("syn_admonitions")
    assert f"> **{label}**" in body, body


def test_admonition_keeps_its_block_content(corpus):
    body = corpus.text("syn_admonitions")
    tip = body.split("> **Tip**", 1)[1].split("> **Warning**", 1)[0]
    assert "> - EtherCAT: interval >= bus cycle" in tip, tip
    assert "> ```st" in tip, tip
    assert "> IF taskJitter > taskInterval / 2 THEN" in tip, tip


def test_definition_list_is_keyed(corpus):
    body = corpus.text("syn_admonitions")
    assert "**Freewheeling**" in body
    assert "The task restarts as soon as it finishes." in body
    assert "Use it only for tasks that do not touch the bus." in body


# --------------------------------------------------------------------------- #
# inline content inside blocks
# --------------------------------------------------------------------------- #

def test_inline_run_stays_one_paragraph():
    """Text interleaved with <code> is one sentence, not three blocks."""
    md = convert_fragment(
        "<p>Cannot convert <code>&lt;type&gt;</code> to <code>&lt;type&gt;</code></p>"
        "<div>Bare <code>a &lt;= b</code> text in a div</div>")
    assert "Cannot convert `<type>` to `<type>`" in md
    assert "Bare `a <= b` text in a div" in md


def test_a_page_that_renders_to_nothing_is_skipped_not_stubbed():
    """A title-only stub reads like a real topic; a skip record does not."""
    import pytest as _pytest

    from codesys_help_to_md import Ctx, SkippedPage, convert_page

    html = ('<html><head><title>Ghost</title></head><body>'
            '<article id="content-wrapper"><div class="topic-content">'
            '<div class="section-toc">only in-page navigation lives here</div>'
            "</div></article></body></html>")
    with _pytest.raises(SkippedPage) as excinfo:
        convert_page(html, "ghost.html", Ctx())
    assert "empty markdown" in excinfo.value.reason
    assert "Ghost" in excinfo.value.detail


# --------------------------------------------------------------------------- #
# nested emphasis - the help nests <strong> and span.guilabel freely, and
# markdown has no nested bold
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("html", [
    '<p><strong>Button: <span class="guilabel">Update CODESYS</span></strong></p>',
    '<p><span class="guilabel">Button: <strong>Update CODESYS</strong></span></p>',
    '<p><strong><span class="guilabel">Update CODESYS</span></strong></p>',
    '<p><strong>Times<span class="guilabel">Minimum active</span>'
    '<span class="guilabel">Maximum active</span></strong></p>',
])
def test_nested_bold_never_produces_four_asterisks(html):
    md = convert_fragment(html)
    assert "****" not in md, md


def test_nested_bold_keeps_the_inner_label_emphasised():
    md = convert_fragment(
        '<p><strong>Button: <span class="guilabel">Update CODESYS</span></strong></p>')
    assert "**Update CODESYS**" in md


def test_plain_bold_still_bolds():
    md = convert_fragment("<p><strong>Just bold</strong> and <em>italic</em>.</p>")
    assert "**Just bold**" in md and "*italic*" in md


def test_nested_lists_indent_two_spaces_per_level():
    """Four spaces per level would make level three read as a code block."""
    md = convert_fragment("""
    <div class="itemizedlist"><ul><li><p>one</p>
      <div class="itemizedlist"><ul><li><p>two</p>
        <div class="itemizedlist"><ul><li><p>three <code>a &lt;= b</code></p></li></ul></div>
      </li></ul></div>
    </li></ul></div>""")
    assert "\n- one" in md
    assert "\n  - two" in md
    assert "\n    - three `a <= b`" in md
    assert "\n      - " not in md, f"over-indented nesting:\n{md}"


# --------------------------------------------------------------------------- #
# constructs taken from real help pages (fixtures/synthetic/syn_real_constructs)
# --------------------------------------------------------------------------- #

def test_triple_nested_bold_in_a_table_key(corpus):
    """<span class="bold"><strong>…<span class="guilabel">…</span></strong></span>."""
    body = corpus.text("syn_real_constructs")
    assert "****" not in body
    assert "**Driver: **" not in body
    assert "CmpHilscherCIFX" in body


def test_inline_chrome_span_is_dropped(corpus):
    """`<span class="formal-label">` holds only the ". " of an auto-number."""
    body = corpus.text("syn_real_constructs")
    assert "General rules:" in body
    for line in body.split("\n"):
        assert not line.startswith(". "), f"stray title delimiter: {line!r}"


def test_mathml_renders_as_its_tex_annotation(corpus):
    body = corpus.text("syn_real_constructs")
    assert "`J_{per}=T_{per}−T_0`" in body
    # not the flattened presentation markup, and not both
    assert "J p e r" not in body
    assert body.count("J_{per}") == 1


def test_mathml_without_an_annotation_still_keeps_the_formula():
    md = convert_fragment(
        "<p><math><mrow><msub><mi>J</mi><mi>r</mi></msub><mo>=</mo>"
        "<mn>2</mn></mrow></math></p>")
    assert "J r = 2" in md


def test_inline_icon_keeps_its_identity(corpus):
    """The icon says whether the option row is the activated or deactivated one."""
    body = corpus.text("syn_real_constructs")
    assert "_cds_icon_option_activated_copy" in body
    assert "_cds_icon_option_deactivated" in body
    # and it no longer strands the colon that followed it
    for line in body.split("\n"):
        assert not line.startswith(": "), f"stranded delimiter: {line!r}"


def test_image_label_prefers_alt_but_keeps_a_differing_title():
    from codesys_help_to_md import image_label
    from bs4 import BeautifulSoup

    def img(html):
        return BeautifulSoup(html, "lxml").find("img")

    assert image_label(img('<img alt="standard icon" title="_cds_icon_on.png">')) \
        == "standard icon (_cds_icon_on)"
    assert image_label(img('<img alt="_cds_icon_on.png" title="_cds_icon_on.png">')) \
        == "_cds_icon_on"
    assert image_label(img('<img alt="Axis dialog" src="img/axis.png">')) == "Axis dialog"
    assert image_label(img('<img src="image/uuid-6dd8.png">')) == ""


def test_bare_image_keeps_its_alt_text():
    md = convert_fragment('<div><img src="img/axis.png" alt="Axis dialog"></div>')
    assert "*[image: Axis dialog]*" in md


def test_guilabel_span_becomes_bold(corpus):
    body = corpus.text(REAL_PAGES[1])
    assert "**System**" in body or "**Input string**" in body
