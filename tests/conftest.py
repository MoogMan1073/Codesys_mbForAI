"""Shared pytest fixtures: convert fixtures/ once, hand the result to the tests."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

FIXTURE_DIR = REPO / "fixtures"

# The two pages that are (or will be) real help pages. Tests that touch them
# assert invariants only, never exact rendering, so dropping the real files in
# place of the reconstructions cannot break them.
REAL_PAGES = (
    "_sm_basic_common_errors",
    "_tm_test_action_system_filterregularexpression",
)


class Corpus:
    """A converted fixture corpus plus its manifest."""

    def __init__(self, root: Path, manifest: dict):
        self.root = root
        self.manifest = manifest
        self.docs = {
            p.relative_to(root).as_posix(): p.read_text(encoding="utf-8")
            for p in sorted(root.rglob("*.md"))
            if p.name not in ("_INDEX.md", "CONVERSION_REPORT.md")
        }

    def text(self, stem: str) -> str:
        """Markdown of the topic whose filename stem is `stem`."""
        for rel, body in self.docs.items():
            if Path(rel).stem == stem:
                return body
        raise AssertionError(f"{stem}.md not in corpus: {sorted(self.docs)}")

    def page(self, stem: str) -> dict:
        """Manifest record of that topic."""
        for p in self.manifest["pages"]:
            if Path(p["md"]).stem == stem:
                return p
        raise AssertionError(f"{stem} not in manifest")

    def has(self, stem: str) -> bool:
        return any(Path(rel).stem == stem for rel in self.docs)

    @property
    def bodies(self):
        return self.docs.items()


@pytest.fixture(scope="session")
def corpus(tmp_path_factory) -> Corpus:
    from codesys_help_to_md import convert_tree

    out = tmp_path_factory.mktemp("corpus")
    manifest = convert_tree(FIXTURE_DIR, out)
    return Corpus(out, manifest)


@pytest.fixture(scope="session")
def fixture_dir() -> Path:
    return FIXTURE_DIR


def convert_fragment(body_html: str, table_mode: str = "auto") -> str:
    """Render an HTML fragment through the real page pipeline. For unit tests."""
    from codesys_help_to_md import Ctx, convert_page

    page = (
        '<html><head><meta charset="utf-8"><meta name="keywords" content="V3.5.20.0">'
        "<title>Fragment</title></head><body>"
        '<a href="#c">Skip to main content</a>'
        '<ul class="breadcrumb"><li>CODESYS Offline Help</li><li>Fragment</li></ul>'
        '<article id="content-wrapper"><div class="topic-content">'
        '<section class="section">'
        '<div class="titlepage"><h1 class="title">Fragment</h1></div>'
        f"{body_html}"
        "</section></div></article>"
        '<footer><div class="footer-content"><p>CODESYS GmbH, Memminger Stra&#223;e 151'
        "</p><p>We software Automation.</p></div></footer>"
        "</body></html>"
    )
    ctx = Ctx(table_mode=table_mode)
    return convert_page(page, "frag/fragment.html", ctx)["markdown"]
