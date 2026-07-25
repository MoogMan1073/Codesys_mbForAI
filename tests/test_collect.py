"""collect_samples.py - pull the pages worth sending back into one folder."""
from __future__ import annotations

import zipfile
from pathlib import Path

import collect_samples

REPORT = """# CODESYS help → markdown — conversion report

**Verdict: FAIL**

### Malformed emphasis (`****`) — 2

- _inst_view_installations.md:14: '**Button: **Update CODESYS****'
- _visu_cmd_tags_view.md:52: '**Search field**'

### Topics that lost a table — 1

- _ex_make_example_run.md: 5 table(s) in source, 0 in markdown

### Near-empty topics

- sil3_other_commands.md: 200 bytes
"""

HELP_PAGES = [
    # named in the report
    "_inst_view_installations.html",
    "_visu_cmd_tags_view.html",
    "_ex_make_example_run.html",
    "sil3_other_commands.html",
    # reference areas
    "_cds_f_compile_errors_warnings.html",
    "_cds_st_expressions.html",
    "_cds_operator_real_to.html",
    "_cds_sfc_implicit_variables.html",
    "_cds_f_task_configuration.html",
    "_cds_libs_standard.html",
    "_cds_f_obj_pous_implicit_check.html",
    "_cds_reference_datatypes.html",
    "_cds_f_pragmas_attribute.html",
    # unrelated
    "_visu_elem_button.html",
    "_git_view_branches.html",
]


def make_help(tmp_path: Path) -> Path:
    src = tmp_path / "en"
    src.mkdir()
    for name in HELP_PAGES:
        (src / name).write_text(f"<html><body>{name}</body></html>", encoding="utf-8")
    return src


def collected(out: Path) -> set[str]:
    return {p.name for p in out.rglob("*.html")}


def test_report_filenames_are_parsed():
    stems = collect_samples.names_from_report_text(REPORT)
    assert "_inst_view_installations" in stems
    assert "_ex_make_example_run" in stems
    assert "sil3_other_commands" in stems


def test_pages_named_in_the_report_are_collected(tmp_path):
    src = make_help(tmp_path)
    report = tmp_path / "CONVERSION_REPORT.md"
    report.write_text(REPORT, encoding="utf-8")
    out = tmp_path / "samples"
    assert collect_samples.main([str(src), "-o", str(out),
                                 "--report", str(report)]) == 0
    names = collected(out)
    for name in ("_inst_view_installations.html", "_visu_cmd_tags_view.html",
                 "_ex_make_example_run.html", "sil3_other_commands.html"):
        assert name in names, name


def test_report_named_pages_are_not_capped(tmp_path):
    """They are the whole point of sending anything back."""
    src = make_help(tmp_path)
    report = tmp_path / "CONVERSION_REPORT.md"
    report.write_text(REPORT, encoding="utf-8")
    out = tmp_path / "samples"
    collect_samples.main([str(src), "-o", str(out), "--report", str(report),
                          "--max-per-area", "1"])
    names = collected(out)
    assert "_inst_view_installations.html" in names
    assert "sil3_other_commands.html" in names


def test_each_reference_area_is_represented(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    src = make_help(tmp_path)
    out = tmp_path / "samples"
    assert collect_samples.main([str(src), "-o", str(out)]) == 0
    names = collected(out)
    for name in ("_cds_f_compile_errors_warnings.html", "_cds_st_expressions.html",
                 "_cds_operator_real_to.html", "_cds_sfc_implicit_variables.html",
                 "_cds_f_task_configuration.html", "_cds_libs_standard.html",
                 "_cds_f_obj_pous_implicit_check.html",
                 "_cds_reference_datatypes.html", "_cds_f_pragmas_attribute.html"):
        assert name in names, name


def test_unrelated_pages_are_not_collected(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    src = make_help(tmp_path)
    out = tmp_path / "samples"
    collect_samples.main([str(src), "-o", str(out)])
    assert "_git_view_branches.html" not in collected(out)


def test_cap_limits_an_area(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    src = make_help(tmp_path)
    for i in range(60):
        (src / f"_cds_sfc_topic{i:03d}.html").write_text("x", encoding="utf-8")
    out = tmp_path / "samples"
    collect_samples.main([str(src), "-o", str(out), "--max-per-area", "5"])
    sfc = [n for n in collected(out) if "sfc" in n]
    assert len(sfc) == 5, sfc


def test_extra_pattern_is_honoured(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    src = make_help(tmp_path)
    out = tmp_path / "samples"
    collect_samples.main([str(src), "-o", str(out), "--pattern", "*git*"])
    assert "_git_view_branches.html" in collected(out)


def test_listing_records_why_each_file_was_picked(tmp_path):
    src = make_help(tmp_path)
    report = tmp_path / "CONVERSION_REPORT.md"
    report.write_text(REPORT, encoding="utf-8")
    out = tmp_path / "samples"
    collect_samples.main([str(src), "-o", str(out), "--report", str(report)])
    listing = (out / "_COLLECTED.md").read_text(encoding="utf-8")
    assert "named in CONVERSION_REPORT.md" in listing
    assert "## sfc" in listing
    assert "_inst_view_installations.html" in listing


def test_corpus_option_copies_the_converted_markdown(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    src = make_help(tmp_path)
    corpus = tmp_path / "corpus"
    corpus.mkdir()
    (corpus / "_cds_st_expressions.md").write_text("# ST\n", encoding="utf-8")
    out = tmp_path / "samples"
    collect_samples.main([str(src), "-o", str(out), "--corpus", str(corpus)])
    assert (out / "_cds_st_expressions.converted.md").is_file()


def test_zip_option_writes_an_archive(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    src = make_help(tmp_path)
    out = tmp_path / "samples"
    collect_samples.main([str(src), "-o", str(out), "--zip"])
    archive = out.with_suffix(".zip")
    assert archive.is_file()
    with zipfile.ZipFile(archive) as zf:
        assert any(n.endswith("_cds_st_expressions.html") for n in zf.namelist())
        assert "_COLLECTED.md" in zf.namelist()


def test_missing_help_directory_is_an_error(tmp_path, capsys):
    assert collect_samples.main([str(tmp_path / "nope"), "-o", str(tmp_path / "o")]) == 2
    assert "not a directory" in capsys.readouterr().err


def test_help_directory_without_html_is_an_error(tmp_path, capsys):
    (tmp_path / "readme.txt").write_text("x", encoding="utf-8")
    assert collect_samples.main([str(tmp_path), "-o", str(tmp_path / "o")]) == 2
    assert "no .htm" in capsys.readouterr().err


def test_nested_help_keeps_its_layout(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    src = tmp_path / "en"
    (src / "sfc").mkdir(parents=True)
    (src / "sfc" / "_cds_sfc_implicit_variables.html").write_text("x", encoding="utf-8")
    out = tmp_path / "samples"
    collect_samples.main([str(src), "-o", str(out)])
    assert (out / "sfc" / "_cds_sfc_implicit_variables.html").is_file()
