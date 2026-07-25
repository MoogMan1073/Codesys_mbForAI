"""seed/inspect_help.py — profiling a help tree whose schema we do not know.

The fixtures are four different toolchains: Paligo (the CODESYS fixtures),
MadCap Flare, Sphinx, and a decompiled CHM from the HTML Help Workshop era. The
profiler has to find the content container in all four *without* knowing any of
them, because that is the one decision the whole conversion rests on.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
SEED = REPO / "seed"
if str(SEED) not in sys.path:
    sys.path.insert(0, str(SEED))

import inspect_help  # noqa: E402

FIXTURES = SEED / "fixtures"


@pytest.fixture(scope="session")
def profiles():
    out = {}
    for name, path in (("flare", FIXTURES / "flare"),
                       ("sphinx", FIXTURES / "sphinx"),
                       ("chm", FIXTURES / "chm"),
                       ("paligo", REPO / "fixtures")):
        facts, report = inspect_help.profile_help(path, 120)
        out[name] = (facts, report)
    return out


def top_selector(facts) -> str:
    return facts["containers"][0]["selector"]


# --------------------------------------------------------------------------- #
# the one decision everything rests on
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("toolchain,expected", [
    ("flare", "div.body"),
    ("sphinx", "div.body"),
    ("chm", "div.topicbody"),
    ("paligo", "#content-wrapper"),
])
def test_content_container_is_found_without_knowing_the_toolchain(
        profiles, toolchain, expected):
    facts, _ = profiles[toolchain]
    assert top_selector(facts) == expected, \
        [c["selector"] for c in facts["containers"][:4]]


def test_navigation_is_not_mistaken_for_content(profiles):
    """The topic title appears in the breadcrumb too; volume decides."""
    facts, _ = profiles["sphinx"]
    assert top_selector(facts) != "div.related"


def test_container_coverage_is_reported(profiles):
    facts, _ = profiles["flare"]
    top = facts["containers"][0]
    assert top["page_share"] == 1.0
    assert top["median_coverage"] >= 0.9


def test_a_page_without_the_container_lowers_the_share(profiles):
    """The CODESYS fixtures include a non-topic page; that must show up."""
    facts, _ = profiles["paligo"]
    assert facts["containers"][0]["page_share"] < 1.0


# --------------------------------------------------------------------------- #
# chrome detection
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("toolchain,needle", [
    ("flare", "ACME Automation GmbH"),
    ("sphinx", "ACME Robotics"),
    ("chm", "ACME PLC Programming Manual"),
    ("paligo", "We software Automation"),
])
def test_chrome_strings_are_found(profiles, toolchain, needle):
    facts, _ = profiles[toolchain]
    found = "\n".join(line for line, _ in facts["canaries_strong"])
    assert needle in found, found


def test_short_repeated_content_is_not_offered_as_a_canary(profiles):
    """`Operand`, `INT`, `Note` repeat on every reference page but are content."""
    facts, _ = profiles["chm"]
    strong = {line for line, _ in facts["canaries_strong"]}
    for content_word in ("Operand", "INT", "IN1", "Note", "Type"):
        assert content_word not in strong, content_word
    weak = {line for line, _ in facts["canaries_weak"]}
    assert "Operand" in weak


def test_canaries_reach_the_profile_skeleton(profiles):
    facts, _ = profiles["flare"]
    assert any("ACME" in c for c in facts["profile"]["canaries"])


# --------------------------------------------------------------------------- #
# the rest of the profile
# --------------------------------------------------------------------------- #

def test_generator_is_fingerprinted(profiles):
    labels = {
        "flare": "MadCap Flare",
        "sphinx": "Sphinx",
        "chm": "HTML Help Workshop",
        "paligo": "Paligo",
    }
    for toolchain, label in labels.items():
        facts, _ = profiles[toolchain]
        found = " ".join(name for name, _ in facts["fingerprint"])
        assert label.split()[0] in found, (toolchain, found)


def test_breadcrumbs_are_found_where_they_exist(profiles):
    facts, _ = profiles["flare"]
    assert facts["breadcrumbs"], "Flare breadcrumbs missed"
    assert "breadcrumb" in facts["breadcrumbs"][0][0].lower()
    facts, _ = profiles["paligo"]
    assert any("breadcrumb" in sel.lower() for sel, _, _ in facts["breadcrumbs"])


def test_missing_breadcrumbs_are_reported_as_missing(profiles):
    """CHM pages have no breadcrumb; the report must say where else to look."""
    facts, report = profiles["chm"]
    assert not facts["breadcrumbs"]
    assert ".hhc" in report


def test_version_metadata_is_found(profiles):
    facts, _ = profiles["flare"]
    names = [n for n, _, _ in facts["versions"]]
    assert "product-version" in names


def test_admonition_classes_are_collected(profiles):
    facts, _ = profiles["flare"]
    classes = {sel for sel, _ in facts["admonitions"]}
    assert "div.note" in classes and "div.warning" in classes
    facts, _ = profiles["sphinx"]
    classes = {sel for sel, _ in facts["admonitions"]}
    assert any("admonition" in c for c in classes)


def test_code_block_conventions_are_collected(profiles):
    facts, _ = profiles["flare"]
    assert facts["code"]["pre_total"] > 0
    assert any("codeSample" in c for c, _ in facts["code"]["classes"])


def test_table_shapes_are_counted(profiles):
    facts, _ = profiles["chm"]
    tables = facts["tables"]
    assert tables["total"] >= 12
    facts, _ = profiles["paligo"]
    assert facts["tables"]["block_cells"] >= 1, "nested-list cells not detected"
    assert facts["tables"]["colspan"] >= 1


def test_href_less_links_carrying_metadata_are_surfaced(profiles):
    """The CODESYS library-reference convention; other vendors have their own."""
    facts, _ = profiles["paligo"]
    assert facts["links"]["no_href"] >= 1
    assert facts["links"]["alt_carrying"] >= 1
    assert any("Library" in ex for ex in facts["links"]["alt_examples"])


# --------------------------------------------------------------------------- #
# encodings and archives
# --------------------------------------------------------------------------- #

def test_non_utf8_pages_are_reported(profiles):
    facts, _ = profiles["chm"]
    encodings = dict(facts["encodings"])
    assert any(enc != "utf-8" for enc in encodings), encodings


def test_decompiled_chm_is_recognised(profiles):
    _, report = profiles["chm"]
    assert "Decompiled CHM detected" in report


def test_a_chm_that_was_never_extracted_is_a_clear_error(tmp_path):
    (tmp_path / "vendor.chm").write_bytes(b"ITSF\x03\x00\x00\x00")
    with pytest.raises(SystemExit) as excinfo:
        inspect_help.profile_help(tmp_path, 10)
    assert "decompiled" in str(excinfo.value)
    assert "7z x" in str(excinfo.value)


def test_empty_directory_is_a_clear_error(tmp_path):
    (tmp_path / "readme.txt").write_text("nothing here", encoding="utf-8")
    with pytest.raises(SystemExit) as excinfo:
        inspect_help.profile_help(tmp_path, 10)
    assert "no .htm" in str(excinfo.value)


# --------------------------------------------------------------------------- #
# report shape
# --------------------------------------------------------------------------- #

def test_report_is_ordered_and_complete(profiles):
    _, report = profiles["flare"]
    for heading in ("# Help profile", "## 0. What this is", "## 1. Inventory",
                    "## 2. Chrome", "## 3. Content container",
                    "## 4. Wrappers", "## 5. Provenance", "## 6. Renderer rules",
                    "## 7. Profile skeleton", "## 8. Before writing the converter"):
        assert heading in report, heading
    positions = [report.index(h) for h in ("## 1. Inventory", "## 3. Content container",
                                           "## 7. Profile skeleton")]
    assert positions == sorted(positions)


def test_profile_skeleton_is_valid_python_literal(profiles):
    import ast

    for name in profiles:
        facts, report = profiles[name]
        block = report.split("```python\nPROFILE = ", 1)[1].split("\n```", 1)[0]
        parsed = ast.literal_eval(block)
        assert parsed["content_selectors"], name
        assert "canaries" in parsed


def test_cli_writes_the_report(tmp_path, capsys):
    out = tmp_path / "HELP_PROFILE.md"
    js = tmp_path / "profile.json"
    code = inspect_help.main([str(FIXTURES / "sphinx"), "-o", str(out),
                              "--json", str(js)])
    assert code == 0
    assert out.is_file() and js.is_file()
    assert "content selector" in capsys.readouterr().out
