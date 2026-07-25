#!/usr/bin/env python3
r"""Copy the help pages worth sending back into one folder, ready to zip.

    python collect_samples.py "C:\ProgramData\CODESYS\Offline Help\en"

Copies, from the help directory into .\samples:

  * every page named in CONVERSION_REPORT.md, if one is found or given - those
    are the ones the verifier is unsure about;
  * pages from the reference areas the interpreter work depends on (compile
    errors, ST reference, conversions, SFC, tasks, libraries, implicit checks,
    data types, pragmas), capped per area so this stays a sample and not a
    mirror of the help.

It writes `_COLLECTED.md` alongside, recording which area each file came from,
and prints the total size. Nothing is modified in the help directory.

Options
-------
    -o, --out DIR         destination (default: .\samples)
    --report FILE         CONVERSION_REPORT.md to mine for filenames
                          (default: found under .\output)
    --corpus DIR          also copy the converted .md for each page
    --max-per-area N      cap per area (default: 25)
    --pattern GLOB        add an extra glob, repeatable
    --zip                 also write <out>.zip
"""
from __future__ import annotations

import argparse
import os
import re
import shutil
import sys
import zipfile
from pathlib import Path

# Reference areas worth sampling, most specific pattern first: the cap keeps the
# earliest matches, so a precise pattern beats a broad one for the same area.
AREAS: dict[str, list[str]] = {
    "compile-errors": ["*compile*error*", "*compiler*error*", "*_c[0-9][0-9][0-9][0-9]*",
                       "*error*message*", "*_errors_*", "*warning*"],
    "st-reference": ["*_st_*", "*operator*", "*operand*", "*literal*", "*precedence*",
                     "*_exst_*"],
    "conversions": ["*operator*_to*", "*_to_conversion*", "*type_conv*", "*_to_*"],
    "sfc": ["*sfc*"],
    "tasks": ["*task_config*", "*_task*"],
    "libraries": ["*standard*lib*", "*_lib_util*", "*util*lib*", "*library*reference*",
                  "*_libs_*"],
    "implicit-checks": ["*implicit_check*", "*pou*check*", "*check*bound*",
                        "*check*div*", "*check*range*", "*check*pointer*"],
    "data-types": ["*reference_datatype*", "*datatype*", "*data_type*"],
    "pragmas": ["*pragma*", "*attribute*"],
}

REPORT_NAME = "CONVERSION_REPORT.md"
FILENAME_RE = re.compile(r"[\w][\w.\-]*\.(?:md|html?)")
WINDOWS = os.name == "nt"


def fs(path: Path) -> str:
    """Long-path-safe filesystem string (Windows MAX_PATH is 260 by default)."""
    if not WINDOWS:
        return str(path)
    raw = os.path.abspath(str(path))
    if raw.startswith("\\\\?\\"):
        return raw
    if raw.startswith("\\\\"):
        return "\\\\?\\UNC\\" + raw[2:]
    return "\\\\?\\" + raw


def emit(msg: str = "", stream=None) -> None:
    stream = stream or sys.stdout
    try:
        stream.write(msg + "\n")
        stream.flush()
    except UnicodeEncodeError:
        enc = getattr(stream, "encoding", None) or "ascii"
        stream.write(msg.encode(enc, "replace").decode(enc, "replace") + "\n")
    except Exception:  # pragma: no cover
        pass


def iter_html(src: Path) -> list[Path]:
    out: list[Path] = []
    root = fs(src)
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames.sort()
        rel = os.path.relpath(dirpath, root)
        base = src if rel == "." else src / rel
        for name in filenames:
            if name.lower().endswith((".htm", ".html")):
                out.append(base / name)
    return sorted(out)


def find_report(explicit: str | None) -> Path | None:
    """The report to mine, newest first.

    Only the places run_conversion.py writes one are searched - a full rglob of
    the working directory is both slow and liable to pick up somebody else's
    report - and when there are several (a sample run and a full run) the most
    recent wins.
    """
    if explicit:
        p = Path(explicit)
        return p if p.is_file() else None
    cwd = Path.cwd()
    candidates = []
    for pattern in (REPORT_NAME, f"output/{REPORT_NAME}", f"output/*/{REPORT_NAME}",
                    f"*/{REPORT_NAME}"):
        candidates.extend(p for p in cwd.glob(pattern) if p.is_file())
    if not candidates:
        return None
    return max(candidates, key=lambda p: p.stat().st_mtime)


def names_from_report(report: Path) -> set[str]:
    with open(fs(report), "r", encoding="utf-8", errors="replace") as fh:
        return names_from_report_text(fh.read())


def names_from_report_text(text: str) -> set[str]:
    """Every filename the report mentions, normalised to a page stem."""
    stems = set()
    for match in FILENAME_RE.findall(text):
        stem = Path(match).stem
        if stem and stem not in ("CONVERSION_REPORT", "_INDEX", "index", "toc"):
            stems.add(stem.lower())
    return stems


def select(files: list[Path], report_stems: set[str], extra: list[str],
           cap: int) -> dict[Path, str]:
    """Map file -> why it was picked. Report hits are never capped."""
    picked: dict[Path, str] = {}
    by_stem: dict[str, list[Path]] = {}
    for f in files:
        by_stem.setdefault(f.stem.lower(), []).append(f)

    for stem in sorted(report_stems):
        for f in by_stem.get(stem, []):
            picked.setdefault(f, "named in CONVERSION_REPORT.md")

    areas = dict(AREAS)
    if extra:
        areas["extra"] = list(extra)
    for area, patterns in areas.items():
        taken = 0
        for pattern in patterns:
            if taken >= cap:
                break
            for f in files:
                if taken >= cap:
                    break
                if f in picked:
                    continue
                from fnmatch import fnmatch
                if fnmatch(f.name.lower(), pattern.lower()):
                    picked[f] = area
                    taken += 1
    return picked


def copy_out(picked: dict[Path, str], src: Path, out: Path,
             corpus: Path | None) -> tuple[int, int, list[str]]:
    copied = 0
    total = 0
    problems: list[str] = []
    for f, _why in sorted(picked.items()):
        try:
            rel = f.relative_to(src)
        except ValueError:                       # pragma: no cover - defensive
            rel = Path(f.name)
        dst = out / rel
        try:
            os.makedirs(fs(dst.parent), exist_ok=True)
            shutil.copyfile(fs(f), fs(dst))
            total += os.path.getsize(fs(dst))
            copied += 1
        except OSError as exc:
            problems.append(f"{rel}: {exc}")
            continue
        if corpus is not None:
            md_src = (corpus / rel).with_suffix(".md")
            if md_src.is_file():
                md_dst = (out / rel).with_suffix(".converted.md")
                try:
                    shutil.copyfile(fs(md_src), fs(md_dst))
                    total += os.path.getsize(fs(md_dst))
                except OSError as exc:
                    problems.append(f"{rel} (.md): {exc}")
    return copied, total, problems


def write_listing(picked: dict[Path, str], src: Path, out: Path,
                  report: Path | None) -> None:
    by_area: dict[str, list[str]] = {}
    for f, why in picked.items():
        try:
            rel = f.relative_to(src).as_posix()
        except ValueError:                       # pragma: no cover - defensive
            rel = f.name
        by_area.setdefault(why, []).append(rel)
    lines = ["# Collected help pages", "",
             f"From: `{src}`",
             f"Report: `{report}`" if report else "Report: none found", "",
             f"{len(picked)} files.", ""]
    for area in sorted(by_area):
        lines.append(f"## {area} — {len(by_area[area])}")
        lines.append("")
        lines.extend(f"- `{r}`" for r in sorted(by_area[area]))
        lines.append("")
    with open(fs(out / "_COLLECTED.md"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(lines))


def make_zip(out: Path) -> Path:
    archive = out.with_suffix(".zip")
    with zipfile.ZipFile(fs(archive), "w", zipfile.ZIP_DEFLATED) as zf:
        for dirpath, _dirs, files in os.walk(fs(out)):
            for name in files:
                full = Path(dirpath) / name
                zf.write(fs(full), os.path.relpath(str(full), fs(out)))
    return archive


def main(argv=None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore
        except Exception:  # pragma: no cover
            pass

    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("help_dir", type=Path)
    ap.add_argument("-o", "--out", type=Path, default=Path("samples"))
    ap.add_argument("--report", default=None)
    ap.add_argument("--corpus", type=Path, default=None)
    ap.add_argument("--max-per-area", type=int, default=25)
    ap.add_argument("--pattern", action="append", default=[])
    ap.add_argument("--zip", action="store_true")
    args = ap.parse_args(argv)

    src = args.help_dir.expanduser()
    if not src.is_dir():
        emit(f"ERROR: {src} is not a directory", sys.stderr)
        return 2

    files = iter_html(src)
    if not files:
        emit(f"ERROR: no .htm/.html files under {src}", sys.stderr)
        return 2
    emit(f"{len(files)} help pages in {src}")

    report = find_report(args.report)
    stems = names_from_report(report) if report else set()
    if report:
        emit(f"report:  {report} ({len(stems)} filenames mentioned)")
    else:
        emit("report:  none found - collecting the reference areas only")

    picked = select(files, stems, args.pattern, args.max_per_area)
    if not picked:
        emit("ERROR: nothing matched", sys.stderr)
        return 1

    out = args.out.expanduser()
    copied, total, problems = copy_out(picked, src, out, args.corpus)
    write_listing(picked, src, out, report)

    emit("")
    emit(f"copied {copied} files ({total / 1e6:.1f} MB) to {out}")
    emit(f"listing: {out / '_COLLECTED.md'}")
    for p in problems[:10]:
        emit(f"  ! {p}", sys.stderr)
    if problems:
        emit(f"  ({len(problems)} file(s) could not be copied)", sys.stderr)

    if args.zip:
        archive = make_zip(out)
        emit(f"zip:     {archive} ({os.path.getsize(fs(archive)) / 1e6:.1f} MB)")
    else:
        emit("")
        emit("zip it with:")
        emit(f'    powershell Compress-Archive -Path "{out}\\*" '
             f'-DestinationPath "{out}.zip"')
    return 0


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    raise SystemExit(main())
