"""The turnkey runner: preflight, sampling, --only, and the Windows defences.

The Windows-specific behaviour (long paths, cp1252 consoles) cannot be exercised
on Linux, but the code paths that *decide* what to do can be, and are.
"""
from __future__ import annotations

import io
import json
import sys
from pathlib import Path

import pytest

import codesys_help_to_md as conv
import run_conversion
import verify_corpus
from conftest import FIXTURE_DIR

NON_HELP_PAGE = ("<html><head><title>Something else</title></head>"
                 "<body><h1>Not CODESYS help</h1><p>Nothing to see.</p></body></html>")


# --------------------------------------------------------------------------- #
# preflight
# --------------------------------------------------------------------------- #

def test_preflight_accepts_the_fixture_help(fixture_dir):
    files, problem = run_conversion.preflight(fixture_dir)
    assert problem is None, problem
    assert len(files) >= 7


def test_preflight_rejects_a_missing_directory(tmp_path):
    _, problem = run_conversion.preflight(tmp_path / "nope")
    assert problem and "does not exist" in problem


def test_preflight_rejects_a_file(tmp_path):
    f = tmp_path / "help.html"
    f.write_text(NON_HELP_PAGE, encoding="utf-8")
    _, problem = run_conversion.preflight(f)
    assert problem and "not a directory" in problem


def test_preflight_rejects_a_directory_without_html(tmp_path):
    (tmp_path / "readme.txt").write_text("hello", encoding="utf-8")
    _, problem = run_conversion.preflight(tmp_path)
    assert problem and "no .htm/.html files" in problem


def test_preflight_rejects_html_that_is_not_codesys_help(tmp_path):
    for i in range(5):
        (tmp_path / f"page{i}.html").write_text(NON_HELP_PAGE, encoding="utf-8")
    _, problem = run_conversion.preflight(tmp_path)
    assert problem
    assert "content-wrapper" in problem
    assert "not the Paligo-generated CODESYS help" in problem


def test_preflight_accepts_a_parent_of_the_help_folder(tmp_path):
    """Pointing one level too high is the likely mistake, and it still works."""
    parent = tmp_path / "CODESYS 3.5"
    (parent / "Help").mkdir(parents=True)
    for name in ("a.html", "b.html"):
        (parent / "Help" / name).write_text(
            (FIXTURE_DIR / "synthetic" / "syn_pipe_table.html").read_text(
                encoding="utf-8"), encoding="utf-8")
    (parent / "notes.html").write_text(NON_HELP_PAGE, encoding="utf-8")
    files, problem = run_conversion.preflight(parent)
    assert problem is None, problem
    assert len(files) == 3          # the stray page is skipped during conversion


def test_preflight_failure_says_what_is_in_the_directory(tmp_path):
    (tmp_path / "Bin").mkdir()
    (tmp_path / "Templates").mkdir()
    for i in range(5):
        (tmp_path / f"page{i}.html").write_text(NON_HELP_PAGE, encoding="utf-8")
    _, problem = run_conversion.preflight(tmp_path)
    assert problem
    assert "Bin" in problem and "Templates" in problem


def test_preflight_finds_topics_hidden_among_many_non_topic_pages(tmp_path):
    """A strided 60-file sample can miss them; the deep pass must not."""
    root = tmp_path / "help"
    (root / "junk").mkdir(parents=True)
    (root / "topics").mkdir()
    for i in range(300):
        (root / "junk" / f"lib{i:04d}.html").write_text(NON_HELP_PAGE, encoding="utf-8")
    (root / "topics" / "real.html").write_text(
        (FIXTURE_DIR / "synthetic" / "syn_pipe_table.html").read_text(encoding="utf-8"),
        encoding="utf-8")
    _, problem = run_conversion.preflight(root)
    assert problem is None, problem


def test_preflight_hints_at_extracting_an_archive(tmp_path):
    archive = tmp_path / "help.zip"
    _, problem = run_conversion.preflight(archive)
    assert problem and "Extract the archive first" in problem


# --------------------------------------------------------------------------- #
# dependencies
# --------------------------------------------------------------------------- #

def test_dependency_check_passes_here():
    assert run_conversion.check_dependencies() is None


def test_dependency_check_names_the_install_command(monkeypatch):
    real_import = __import__

    def fake_import(name, *a, **kw):
        if name == "lxml":
            raise ImportError("no lxml")
        return real_import(name, *a, **kw)

    monkeypatch.setattr("builtins.__import__", fake_import)
    problem = run_conversion.check_dependencies()
    assert problem
    assert "pip install lxml" in problem
    assert "lxml" in problem


# --------------------------------------------------------------------------- #
# output directory guard
# --------------------------------------------------------------------------- #

def test_output_dir_may_not_exist(tmp_path):
    assert run_conversion.check_output_dir(tmp_path / "new", force=False) is None


def test_empty_output_dir_is_fine(tmp_path):
    assert run_conversion.check_output_dir(tmp_path, force=False) is None


def test_foreign_non_empty_output_dir_is_refused(tmp_path):
    (tmp_path / "important.txt").write_text("do not clobber", encoding="utf-8")
    problem = run_conversion.check_output_dir(tmp_path, force=False)
    assert problem and "--force" in problem


def test_our_own_output_dir_is_reused(tmp_path):
    (tmp_path / "important.txt").write_text("x", encoding="utf-8")
    (tmp_path / conv.MANIFEST_NAME).write_text("{}", encoding="utf-8")
    assert run_conversion.check_output_dir(tmp_path, force=False) is None


def test_force_overrides(tmp_path):
    (tmp_path / "important.txt").write_text("x", encoding="utf-8")
    assert run_conversion.check_output_dir(tmp_path, force=True) is None


# --------------------------------------------------------------------------- #
# --only
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("pattern,rel,expected", [
    ("softmotion/*", "softmotion/_sm_basic.html", True),
    ("softmotion/*", "testmanager/_tm.html", False),
    ("*error*", "softmotion/_sm_basic_common_errors.html", True),
    ("*_st_*", "programming/_st_operators.html", True),
    ("_sm_basic_common_errors.html", "softmotion/_sm_basic_common_errors.html", True),
    ("SOFTMOTION/*", "softmotion/_sm_basic.html", True),          # case-insensitive
    ("softmotion", "softmotion/_sm_basic.html", True),            # bare substring
    ("softmotion\\*", "softmotion/_sm_basic.html", True),         # windows separator
])
def test_only_glob_matching(pattern, rel, expected):
    assert conv.matches_only(rel, pattern) is expected


def test_only_filters_the_run(tmp_path):
    out = tmp_path / "only"
    code = run_conversion.main([str(FIXTURE_DIR), "-o", str(out),
                                "--only", "*syn_pipe_table*", "--quiet"])
    assert code == 0
    assert [p.name for p in out.rglob("*.md")
            if p.name not in ("_INDEX.md", verify_corpus.REPORT_NAME)] \
        == ["syn_pipe_table.md"]


def test_only_matching_nothing_fails_loudly(tmp_path, capsys):
    code = run_conversion.main([str(FIXTURE_DIR), "-o", str(tmp_path / "x"),
                                "--only", "*nothing-matches-this*", "--quiet"])
    assert code != 0
    assert "matched none" in capsys.readouterr().err


# --------------------------------------------------------------------------- #
# --sample
# --------------------------------------------------------------------------- #

def fake_tree(tmp_path, sizes: dict) -> Path:
    root = tmp_path / "help"
    for section, n in sizes.items():
        (root / section).mkdir(parents=True)
        for i in range(n):
            (root / section / f"page{i:04d}.html").write_text("x", encoding="utf-8")
    return root


# --------------------------------------------------------------------------- #
# sections
#
# The offline help ships flat - 4084 files in one directory - so the section a
# topic belongs to has to come from its filename prefix, or every topic lands in
# one bucket and both the stratified sample and the per-section stats are useless.
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("rel,expected", [
    ("_cds_f_task_configuration.html", "cds"),
    ("_cds_operator_real_to.html", "cds"),
    ("_sm_basic_common_errors.html", "sm"),
    ("_visu_elem_control_panel.html", "visu"),
    ("sil3_other_commands.html", "sil3"),
    ("f_uml_ref_user_commands.html", "f_uml"),
    ("1064796-1994263-codesys-ethernetip.html", "(other)"),
    ("softmotion/_sm_basic.html", "softmotion"),      # nested tree still wins
])
def test_section_of_a_flat_help_comes_from_the_filename_prefix(rel, expected):
    assert conv.top_section(rel) == expected


def flat_tree(tmp_path, prefixes: dict) -> Path:
    root = tmp_path / "en"
    root.mkdir(parents=True)
    for prefix, n in prefixes.items():
        for i in range(n):
            (root / f"_{prefix}_topic{i:04d}.html").write_text("x", encoding="utf-8")
    return root


def test_sample_spreads_across_prefixes_of_a_flat_help(tmp_path):
    root = flat_tree(tmp_path, {"cds": 1800, "sm": 700, "visu": 600, "ex": 300,
                                "tm": 90, "sil3": 40, "san": 12})
    files = conv.iter_html_files(root)
    picked = conv.select_sample(files, root, 200)
    sections = {conv.top_section(conv.rel_posix(p, root)) for p in picked}
    assert sections == {"cds", "sm", "visu", "ex", "tm", "sil3", "san"}, sections
    # and the big area does not swallow the sample
    counts = {s: sum(1 for p in picked
                     if conv.top_section(conv.rel_posix(p, root)) == s)
              for s in sections}
    assert counts["cds"] < 150, counts
    assert counts["san"] >= 1, counts


def test_sample_spreads_across_sections(tmp_path):
    root = fake_tree(tmp_path, {"softmotion": 500, "engineering": 900,
                                "testmanager": 40, "runtime": 8, "misc": 2})
    files = conv.iter_html_files(root)
    picked = conv.select_sample(files, root, 200)

    assert 190 <= len(picked) <= 210, len(picked)
    sections = {conv.rel_posix(p, root).split("/")[0] for p in picked}
    assert sections == {"softmotion", "engineering", "testmanager", "runtime", "misc"}, \
        "every top-level section must be represented"


def test_sample_is_not_the_first_n_alphabetically(tmp_path):
    root = fake_tree(tmp_path, {"a": 300, "b": 300})
    files = conv.iter_html_files(root)
    picked = conv.select_sample(files, root, 20)
    assert picked != files[:20]
    # and it spreads *inside* a section too, not just across them
    a_indexes = [int(p.stem[4:]) for p in picked if p.parent.name == "a"]
    assert max(a_indexes) > 200, a_indexes


def test_sample_is_deterministic(tmp_path):
    root = fake_tree(tmp_path, {"a": 100, "b": 50, "c": 7})
    files = conv.iter_html_files(root)
    assert conv.select_sample(files, root, 30) == conv.select_sample(files, root, 30)


def test_sample_larger_than_the_corpus_returns_everything(tmp_path):
    root = fake_tree(tmp_path, {"a": 3, "b": 2})
    files = conv.iter_html_files(root)
    assert conv.select_sample(files, root, 200) == files


def test_sample_smaller_than_the_section_count(tmp_path):
    root = fake_tree(tmp_path, {"a": 10, "b": 9, "c": 8, "d": 7})
    files = conv.iter_html_files(root)
    picked = conv.select_sample(files, root, 2)
    assert len(picked) == 2
    assert len({p.parent.name for p in picked}) == 2


def test_sample_run_names_the_areas_it_covered(tmp_path, capsys):
    """A flat help must not be reported as one 'section' per file."""
    page = (FIXTURE_DIR / "synthetic" / "syn_pipe_table.html").read_text(encoding="utf-8")
    root = flat_tree(tmp_path, {"cds": 40, "sm": 30, "visu": 20})
    for f in root.glob("*.html"):
        f.write_text(page, encoding="utf-8")
    run_conversion.main([str(root), "-o", str(tmp_path / "s"), "--sample", "9"])
    out = capsys.readouterr().out
    assert "3 areas" in out, out
    assert "cds" in out and "sm" in out and "visu" in out


def test_sample_run_end_to_end(tmp_path):
    out = tmp_path / "sample"
    code = run_conversion.main([str(FIXTURE_DIR), "-o", str(out), "--sample", "3",
                                "--quiet"])
    assert code == 0
    manifest = json.loads((out / conv.MANIFEST_NAME).read_text(encoding="utf-8"))
    assert manifest["options"]["sample"] == 3
    assert (out / verify_corpus.REPORT_NAME).is_file()


def test_partial_run_does_not_overstate_its_coverage(tmp_path):
    """A --sample report must say it looked at 3 of N files, not at everything."""
    out = tmp_path / "sample"
    run_conversion.main([str(FIXTURE_DIR), "-o", str(out), "--sample", "3", "--quiet"])
    manifest = json.loads((out / conv.MANIFEST_NAME).read_text(encoding="utf-8"))
    assert manifest["counts"]["html_considered"] == 3
    assert manifest["counts"]["html_found"] > 3
    report = (out / verify_corpus.REPORT_NAME).read_text(encoding="utf-8")
    assert "This was a partial run" in report


def test_full_run_is_not_labelled_partial(tmp_path):
    out = tmp_path / "corpus"
    run_conversion.main([str(FIXTURE_DIR), "-o", str(out), "--quiet"])
    report = (out / verify_corpus.REPORT_NAME).read_text(encoding="utf-8")
    assert "This was a partial run" not in report


# --------------------------------------------------------------------------- #
# end to end
# --------------------------------------------------------------------------- #

def test_full_run_writes_corpus_index_manifest_and_report(tmp_path):
    out = tmp_path / "corpus"
    code = run_conversion.main([str(FIXTURE_DIR), "-o", str(out), "--quiet"])
    assert code == 0
    assert (out / "_INDEX.md").is_file()
    assert (out / conv.MANIFEST_NAME).is_file()
    report = (out / verify_corpus.REPORT_NAME).read_text(encoding="utf-8")
    assert "**Verdict: PASS**" in report


def test_run_reports_a_nonzero_exit_when_verification_fails(tmp_path):
    out = tmp_path / "corpus"
    assert run_conversion.main([str(FIXTURE_DIR), "-o", str(out), "--quiet"]) == 0
    (out / "leak.md").write_text(
        "# Leak\n\n> **Source:** `x.html`\n\nSkip to main content\n" + "pad " * 100,
        encoding="utf-8")
    assert verify_corpus.main([str(out), "--quiet"]) != 0


def test_no_verify_skips_the_report(tmp_path):
    out = tmp_path / "corpus"
    code = run_conversion.main([str(FIXTURE_DIR), "-o", str(out), "--no-verify",
                                "--quiet"])
    assert code == 0
    assert not (out / verify_corpus.REPORT_NAME).exists()


def test_missing_argument_prints_usage(capsys):
    assert run_conversion.main([]) != 0
    assert "run_conversion.py" in capsys.readouterr().out


# --------------------------------------------------------------------------- #
# platform defences
# --------------------------------------------------------------------------- #

def test_files_are_read_and_written_as_utf8(tmp_path):
    """Never the platform default: on Windows that is cp1252 and loses '²'."""
    path = tmp_path / "unicode.md"
    text = "I²t – ›  Straße\n"
    conv.write_text(path, text)
    assert path.read_bytes().decode("utf-8") == text


def test_html_is_read_as_utf8_regardless_of_locale(tmp_path):
    path = tmp_path / "page.html"
    path.write_bytes("<p>I²t – ›</p>".encode("utf-8"))
    assert "I²t – ›" in conv.read_html(path)


def test_html_with_a_bom_is_read(tmp_path):
    path = tmp_path / "bom.html"
    path.write_bytes(b"\xef\xbb\xbf<p>hello</p>")
    assert conv.read_html(path).startswith("<p>")


def test_non_utf8_html_falls_back_to_the_declared_charset(tmp_path):
    path = tmp_path / "legacy.html"
    path.write_bytes('<meta charset="cp1252"><p>caf\xe9</p>'.encode("cp1252"))
    assert "café" in conv.read_html(path)


def test_written_markdown_uses_lf_endings(tmp_path):
    path = tmp_path / "eol.md"
    conv.write_text(path, "a\nb\n")
    assert b"\r\n" not in path.read_bytes()


def test_emit_survives_a_console_that_cannot_encode():
    class Cp437Stream(io.StringIO):
        encoding = "cp437"

        def write(self, s):
            s.encode("cp437")           # raises UnicodeEncodeError on '›'
            return super().write(s)

    stream = Cp437Stream()
    conv.emit("converting softmotion › diagnosis › common errors", stream)
    assert "converting softmotion" in stream.getvalue()  # did not raise


def test_long_path_errors_are_recognised():
    err = OSError(36, "File name too long")
    assert conv.is_long_path_error(err)
    win = OSError(2, "The system cannot find the path specified")
    win.winerror = 206
    assert conv.is_long_path_error(win)
    assert not conv.is_long_path_error(OSError(13, "Permission denied"))
    assert not conv.is_long_path_error(ValueError("nope"))


def test_long_path_advice_names_the_fix():
    assert "LongPathsEnabled" in conv.LONG_PATH_ADVICE
    assert "-o " in conv.LONG_PATH_ADVICE


def test_fs_is_a_noop_off_windows():
    if conv.WINDOWS:  # pragma: no cover - not the CI platform
        assert conv.fs(Path("C:/x/y")).startswith("\\\\?\\")
    else:
        assert conv.fs(Path("/x/y")) == "/x/y"


def test_a_page_that_raises_does_not_stop_the_run(tmp_path, monkeypatch):
    src = tmp_path / "src"
    src.mkdir()
    for name in ("good.html", "bad.html"):
        (src / name).write_text(
            (FIXTURE_DIR / "synthetic" / "syn_pipe_table.html").read_text(
                encoding="utf-8"), encoding="utf-8")

    real = conv.convert_page

    def explode(html, rel, ctx):
        if "bad" in rel:
            raise RuntimeError("boom")
        return real(html, rel, ctx)

    monkeypatch.setattr(conv, "convert_page", explode)
    manifest = conv.convert_tree(src, tmp_path / "out")
    assert manifest["counts"]["converted"] == 1
    assert manifest["counts"]["failed"] == 1
    assert "RuntimeError: boom" in manifest["failed"][0]["error"]
    assert manifest["failed"][0]["src"] == "bad.html"


# --------------------------------------------------------------------------- #
# manifest contract (verify_corpus.py depends on it)
# --------------------------------------------------------------------------- #

def test_manifest_records_what_the_verifier_needs(corpus):
    m = corpus.manifest
    assert m["schema"] == conv.MANIFEST_SCHEMA
    for key in ("counts", "totals", "pages", "skipped", "failed", "unhandled",
                "long_path_failures", "source_dir", "options"):
        assert key in m, key
    for key in ("html_considered", "converted", "skipped", "failed"):
        assert key in m["counts"], key
    page = m["pages"][0]
    for key in ("md", "src", "section", "title", "version", "html_tables",
                "pipe_tables", "block_tables", "text_chars", "md_chars"):
        assert key in page, key


def test_manifest_counts_add_up(corpus):
    c = corpus.manifest["counts"]
    assert c["converted"] + c["skipped"] + c["failed"] == c["html_considered"]
    assert c["converted"] == len(corpus.docs)


def test_unknown_markup_is_recorded_not_dropped(corpus):
    """The loud-not-silent contract for markup we have never seen."""
    constructs = {u["construct"] for u in corpus.manifest["unhandled"]}
    assert any("paligo-snippet" in c for c in constructs), constructs
    assert any("object" in c for c in constructs), constructs
    body = corpus.text("syn_unknown_markup")
    assert "This fallback text must not vanish silently." in body
    assert "Its text still has to reach the corpus" in body


def test_manifest_is_valid_json_on_disk(corpus):
    raw = (corpus.root / conv.MANIFEST_NAME).read_text(encoding="utf-8")
    assert json.loads(raw)["counts"]["converted"] >= 7
