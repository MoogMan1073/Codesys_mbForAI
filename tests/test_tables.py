"""Tables render by shape.

Header-row tables of simple cells become pipe tables (one row per line, so
`rg` returns a whole row). Anything whose cells hold block content - several
paragraphs, nested bullet lists - becomes one keyed block per row, so
`rg -A6 SOME_SYMBOL` still returns the whole entry. Flattening those into pipes
destroys them, which is the failure these tests exist to prevent.
"""
from __future__ import annotations

import re

import pytest

from conftest import REAL_PAGES, convert_fragment

PIPE_SEP_RE = re.compile(r"^\s*\|(?:\s*:?-{3,}:?\s*\|)+\s*$", re.M)


def is_pipe_table(md: str) -> bool:
    return bool(PIPE_SEP_RE.search(md))


SIMPLE_TABLE = """
<div class="informaltable"><table>
  <thead><tr><th>Operator</th><th>Meaning</th><th>Example</th></tr></thead>
  <tbody>
    <tr><td><code>&lt;=</code></td><td>Less or equal</td><td><code>a &lt;= b</code></td></tr>
    <tr><td><code>&lt;&gt;</code></td><td>Not equal</td><td><code>a &lt;&gt; b</code></td></tr>
  </tbody>
</table></div>
"""

NESTED_LIST_TABLE = """
<div class="informaltable"><table>
  <thead><tr><th>Symbol</th><th>Description</th></tr></thead>
  <tbody>
    <tr>
      <td><p><code>SMC_DI_AXIS_ERROR</code></p></td>
      <td>
        <p>The drive has reported an error.</p>
        <p>Possible causes:</p>
        <div class="itemizedlist"><ul>
          <li><p>Position lag</p></li>
          <li><p>Limit switch</p></li>
        </ul></div>
      </td>
    </tr>
  </tbody>
</table></div>
"""


# --------------------------------------------------------------------------- #
# shape selection
# --------------------------------------------------------------------------- #

def test_simple_header_table_becomes_a_pipe_table():
    md = convert_fragment(SIMPLE_TABLE)
    assert is_pipe_table(md), md
    assert "| Operator | Meaning | Example |" in md
    # one row per line is the point: the whole row must be greppable in one hit
    assert "| `<=` | Less or equal | `a <= b` |" in md


def test_table_with_nested_lists_does_not_become_a_pipe_table():
    md = convert_fragment(NESTED_LIST_TABLE)
    assert not is_pipe_table(md), f"nested-list table was flattened into pipes:\n{md}"
    assert "**`SMC_DI_AXIS_ERROR`**" in md
    assert "- Position lag" in md
    assert "- Limit switch" in md


def test_multi_paragraph_cell_does_not_become_a_pipe_table():
    md = convert_fragment("""
    <div class="informaltable"><table><thead><tr><th>K</th><th>V</th></tr></thead>
    <tbody><tr><td><p>Key</p></td>
    <td><p>First paragraph.</p><p>Second paragraph.</p></td></tr></tbody>
    </table></div>""")
    assert not is_pipe_table(md), md
    assert "First paragraph." in md and "Second paragraph." in md


def test_headerless_two_column_table_is_a_definition_block():
    """label | description reads and greps better keyed than as a 2-wide grid."""
    md = convert_fragment("""
    <div class="informaltable"><table><tbody>
      <tr><td><p>Input string</p></td><td><p>String to search in</p></td></tr>
      <tr><td><p>Regular Expression</p></td><td><p>The search pattern</p></td></tr>
    </tbody></table></div>""")
    assert not is_pipe_table(md), md
    assert "**Input string**" in md
    assert "String to search in" in md


def test_nested_table_inside_a_cell_survives():
    md = convert_fragment("""
    <div class="informaltable"><table><thead><tr><th>A</th><th>B</th></tr></thead>
    <tbody><tr><td><p>outer</p></td><td>
      <table><thead><tr><th>x</th><th>y</th></tr></thead>
      <tbody><tr><td>1</td><td>2</td></tr></tbody></table>
    </td></tr></tbody></table></div>""")
    assert "**outer**" in md
    assert "| 1 | 2 |" in md, md


# --------------------------------------------------------------------------- #
# colspan intro rows
# --------------------------------------------------------------------------- #

def test_colspan_intro_row_becomes_prose_not_a_table_row():
    md = convert_fragment("""
    <div class="informaltable"><table>
      <thead><tr><th>Message</th><th>Description</th></tr></thead>
      <tbody>
        <tr><td colspan="2"><p>The following messages come from the type checker.</p></td></tr>
        <tr><td><code>C0030</code></td><td>Incompatible types</td></tr>
        <tr><td><code>C0032</code></td><td>Possible loss of information</td></tr>
      </tbody>
    </table></div>""")
    intro = "The following messages come from the type checker."
    assert intro in md
    for line in md.split("\n"):
        if intro in line:
            assert not line.lstrip().startswith("|"), f"intro row stayed a cell: {line}"
    assert "| `C0030` | Incompatible types |" in md


def test_colspan_intro_row_in_a_block_table_survives(corpus):
    body = corpus.text("syn_colspan_intro")
    assert "The following messages are emitted by the type checker." in body
    assert "`<type>`" in body and "`<name>`" in body


# --------------------------------------------------------------------------- #
# --table-mode override
# --------------------------------------------------------------------------- #

def test_table_mode_pipe_forces_pipes():
    md = convert_fragment(NESTED_LIST_TABLE, table_mode="pipe")
    assert is_pipe_table(md), md


def test_table_mode_blocks_forces_blocks():
    md = convert_fragment(SIMPLE_TABLE, table_mode="blocks")
    assert not is_pipe_table(md), md


def test_pipe_cells_escape_pipe_characters():
    md = convert_fragment("""
    <div class="informaltable"><table>
      <thead><tr><th>Type</th><th>Values</th></tr></thead>
      <tbody><tr><td>BYTE</td><td>BOOL | BYTE | WORD</td></tr></tbody>
    </table></div>""")
    assert "| BYTE | BOOL \\| BYTE \\| WORD |" in md


# --------------------------------------------------------------------------- #
# the real pages
# --------------------------------------------------------------------------- #

def test_softmotion_error_table_is_block_rendered(corpus):
    """Its cells hold bullet lists; pipes would destroy them."""
    page = corpus.page(REAL_PAGES[0])
    assert page["html_tables"] >= 1
    assert page["block_tables"] >= 1
    assert page["pipe_tables"] == 0, "the error table must not be a pipe table"
    body = corpus.text(REAL_PAGES[0])
    assert not is_pipe_table(body)
    assert "**`SMC_DI_AXIS_ERROR`**" in body


def test_softmotion_error_entry_is_greppable_as_a_unit(corpus):
    """`rg -A6 SMC_AXIS_NOT_READY_FOR_MOTION` must return the whole entry."""
    body = corpus.text(REAL_PAGES[0])
    start = body.index("**`SMC_AXIS_NOT_READY_FOR_MOTION`**")
    entry = body[start:start + 1200]
    assert "*Description and Causes:*" in entry
    assert "*Actions:*" in entry
    assert "- " in entry, "the bullet list under the entry was lost"


def test_test_manager_fields_are_keyed_blocks(corpus):
    page = corpus.page(REAL_PAGES[1])
    assert page["html_tables"] >= 1
    assert page["block_tables"] >= 1
    body = corpus.text(REAL_PAGES[1])
    assert "**Output Parameters**" in body


@pytest.mark.parametrize("stem", REAL_PAGES)
def test_real_pages_did_not_lose_a_table(corpus, stem):
    page = corpus.page(stem)
    if page["html_tables"]:
        assert page["pipe_tables"] or page["block_tables"], \
            f"{stem}: {page['html_tables']} source table(s), none in the markdown"


def test_every_topic_with_a_source_table_kept_it(corpus):
    """The check the verifier runs over the real corpus, run over the fixtures."""
    for page in corpus.manifest["pages"]:
        assert page["pipe_tables"] + page["block_tables"] >= page["html_tables"], page


# --------------------------------------------------------------------------- #
# a table that a chrome-class wrapper swallows must be *reported*, since we
# cannot know in advance which wrapper classes carry content on a page template
# we have not seen
# --------------------------------------------------------------------------- #

def convert_and_count(html_body: str):
    from codesys_help_to_md import Ctx, convert_page

    ctx = Ctx()
    page = convert_page(
        '<html><head><title>T</title></head><body><article id="content-wrapper">'
        f'<div class="topic-content"><section>{html_body}</section></div>'
        "</article></body></html>", "t.html", ctx)
    return page, ctx


def test_a_table_dropped_by_a_wrapper_class_is_counted_as_lost():
    """table-responsive-break is treated as chrome; if it ever wraps a real
    table, the manifest has to show source-tables > rendered-tables."""
    page, ctx = convert_and_count(
        "<p>Intro text that keeps the topic non-empty.</p>"
        '<div class="table-responsive-break"><table><thead><tr><th>A</th><th>B</th>'
        "</tr></thead><tbody><tr><td>1</td><td>2</td></tr></tbody></table></div>")
    assert page["html_tables"] == 1
    assert page["pipe_tables"] + page["block_tables"] == 0, "expected the loss"
    constructs = {k for k in ctx.unhandled}
    assert any("table-responsive-break" in c for c in constructs), constructs
    assert ctx.unhandled[next(iter(constructs))]["kind"] == "dropped"


def test_an_image_layout_table_is_not_counted_as_a_source_table():
    """Paligo positions images with a one-cell table inside div.mediaobject.

    Those are rendered as figures on purpose, so counting them would report a
    lost table on every topic that contains a screenshot.
    """
    page, _ = convert_and_count(
        "<p>Intro text that keeps the topic non-empty.</p>"
        '<div class="mediaobject"><table><tbody><tr><td style="padding:0;">'
        '<img alt="_san_rule_0013_fb.png" src="image/uuid-485e.png"/>'
        "</td></tr></tbody></table></div>")
    assert page["html_tables"] == 0
    assert page["pipe_tables"] + page["block_tables"] == 0


def test_an_image_layout_table_still_yields_the_image(corpus=None):
    md = convert_fragment(
        '<div class="mediaobject"><table><tbody><tr><td>'
        '<img alt="_san_rule_0013_fb.png" src="image/uuid-485e.png"/>'
        "</td></tr></tbody></table></div>")
    assert "*[image: _san_rule_0013_fb.png]*" in md


def test_a_table_with_text_inside_a_mediaobject_is_still_counted():
    """Only the text-free layout case is exempt; real content is not."""
    page, _ = convert_and_count(
        "<p>Intro text that keeps the topic non-empty.</p>"
        '<div class="mediaobject"><table><tbody><tr><td>Real caption text</td>'
        "</tr></tbody></table></div>")
    assert page["html_tables"] == 1


def test_an_empty_table_is_not_counted_as_a_lost_table():
    page, _ = convert_and_count(
        "<p>Intro text that keeps the topic non-empty.</p>"
        '<div class="informaltable"><table></table></div>')
    assert page["html_tables"] == 0


def test_table_caption_element_survives():
    md = convert_fragment("<table><caption>Captioned</caption>"
                          "<thead><tr><th>K</th><th>V</th></tr></thead>"
                          "<tbody><tr><td>k</td><td>v</td></tr></tbody></table>")
    assert "**Captioned**" in md


def test_tfoot_rows_survive():
    md = convert_fragment("<table><thead><tr><th>X</th><th>Y</th></tr></thead>"
                          "<tbody><tr><td>1</td><td>2</td></tr></tbody>"
                          "<tfoot><tr><td>total</td><td>3</td></tr></tfoot></table>")
    assert "| total | 3 |" in md
