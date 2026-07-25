#!/usr/bin/env python3
r"""One command: convert the CODESYS offline help to markdown and verify the result.

    python run_conversion.py "C:\Program Files\CODESYS 3.5\CODESYS\Help\en"

That checks the dependencies, checks that the directory really is CODESYS Paligo
help, converts every topic, writes the corpus + index + manifest, then runs
verify_corpus.py and writes CONVERSION_REPORT.md next to the corpus.

Start with a sample - it takes well under a minute and its report is just as
meaningful as the full one:

    python run_conversion.py "<HELP_DIR>" --sample 200

Options
-------
    --sample N        ~N topics spread across top-level sections (not the first N)
    --only GLOB       convert matching source paths only, e.g. --only "softmotion/*"
    -o, --out DIR     output directory (default: .\output\corpus, .\output\sample)
    --table-mode      auto (default) | pipe | blocks   - leave it on auto
    --keep-images     emit ![alt](path) instead of a caption placeholder
    --force           overwrite a non-empty output directory
    --no-verify       skip the verifier
    --quiet
"""
from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path

MIN_PYTHON = (3, 8)
PROBE_FILES = 60          # how many pages preflight sniffs
DEEP_PROBE_FILES = 400    # ... and how many before it gives up
PROGRESS_EVERY = 250      # files
PROGRESS_SECONDS = 5.0

CONTENT_MARKERS = ('id="content-wrapper"', "id='content-wrapper'", 'class="topic-content"')


# --------------------------------------------------------------------------- #
# console
# --------------------------------------------------------------------------- #

def enable_utf8_console() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
        except Exception:  # pragma: no cover
            pass


def emit(msg: str = "", stream=None) -> None:
    """print() that survives a console that cannot encode the text."""
    stream = stream or sys.stdout
    try:
        stream.write(msg + "\n")
        stream.flush()
    except UnicodeEncodeError:
        enc = getattr(stream, "encoding", None) or "ascii"
        try:
            stream.write(msg.encode(enc, "replace").decode(enc, "replace") + "\n")
            stream.flush()
        except Exception:  # pragma: no cover
            pass
    except Exception:  # pragma: no cover
        pass


def fail(msg: str, code: int = 2) -> int:
    emit("")
    emit("ERROR: " + msg, sys.stderr)
    return code


# --------------------------------------------------------------------------- #
# preflight
# --------------------------------------------------------------------------- #

def check_python() -> str | None:
    if sys.version_info < MIN_PYTHON:
        return (f"Python {MIN_PYTHON[0]}.{MIN_PYTHON[1]}+ is required, "
                f"this is {sys.version.split()[0]}.")
    return None


def check_dependencies() -> str | None:
    """Return an error message naming the exact install command, or None."""
    missing = []
    for mod, pkg in (("bs4", "beautifulsoup4"), ("lxml", "lxml")):
        try:
            __import__(mod)
        except ImportError:
            missing.append(pkg)
    if not missing:
        return None
    exe = sys.executable or "python"
    return ("missing Python package(s): " + ", ".join(missing) + "\n\n"
            "install them with:\n\n"
            f'    "{exe}" -m pip install ' + " ".join(missing) + "\n")


def probe_pages(files: list, budget: int):
    """Read a spread of `files` and count how many carry a help topic marker."""
    from codesys_help_to_md import read_html  # deps already checked

    step = max(1, len(files) // budget)
    hits, examples, looked = 0, [], 0
    for f in files[::step][:budget]:
        try:
            page = read_html(f)
        except OSError:
            continue
        looked += 1
        if any(marker in page for marker in CONTENT_MARKERS):
            hits += 1
            if len(examples) < 3:
                examples.append(f)
    return hits, looked, examples


def sniff_help_dir(src: Path):
    """(files, hits, looked, examples) for `src`.

    Two passes: a cheap strided sample, and - only if that found nothing - a much
    wider one. A help tree with a few thousand non-topic files (the search index,
    the library documentation dumps) can hide the topics from a 60-file sample,
    and a false "this is not CODESYS help" would be worse than a slow preflight.
    """
    from codesys_help_to_md import iter_html_files

    files = iter_html_files(src)
    if not files:
        return files, 0, 0, []
    hits, looked, examples = probe_pages(files, PROBE_FILES)
    if hits == 0 and len(files) > PROBE_FILES:
        hits, looked, examples = probe_pages(files, DEEP_PROBE_FILES)
    return files, hits, looked, examples


def describe_dir(src: Path) -> str:
    """A few facts about what is actually in there, for the failure message."""
    try:
        entries = sorted(src.iterdir())
    except OSError as exc:
        return f"    (cannot list {src}: {exc})"
    subdirs = [e.name for e in entries if e.is_dir()][:8]
    files = [e.name for e in entries if e.is_file()][:5]
    out = []
    if subdirs:
        out.append("    subfolders: " + ", ".join(subdirs))
    if files:
        out.append("    files: " + ", ".join(files))
    return "\n".join(out) or "    (empty)"


def preflight(src: Path) -> tuple[list, str | None]:
    """Return (html files, error message). Fails early and says what to do."""
    if not src.exists():
        hint = ""
        if src.suffix.lower() in (".zip", ".7z", ".chm"):
            hint = "\nExtract the archive first and point at the extracted folder."
        return [], f"{src} does not exist.{hint}"
    if not src.is_dir():
        return [], (f"{src} is a file, not a directory. Point at the folder that "
                    f"holds the extracted help.")

    emit(f"preflight: scanning {src} …")
    files, hits, looked, examples = sniff_help_dir(src)

    if not files:
        return [], (f"no .htm/.html files found under {src}.\n"
                    f"Point at the folder that holds the extracted CODESYS offline "
                    f"help - the one whose subfolders contain the topic pages.\n"
                    f"What is in there now:\n{describe_dir(src)}")
    if hits == 0:
        return [], (f"found {len(files)} .htm* files under {src}, but none of the "
                    f"{looked} pages sampled contains the CODESYS help topic marker "
                    f'(id="content-wrapper").\n'
                    f"So this is either not the Paligo-generated CODESYS help, or a "
                    f"help release whose page template this converter has not seen. "
                    f"Converting would produce empty topics, so stopping here.\n"
                    f"What is in there now:\n{describe_dir(src)}\n"
                    f"If this really is the CODESYS help, send me one of those pages "
                    f"and I will add the template.")

    emit(f"preflight: {len(files)} html files, {hits}/{looked} sampled pages carry "
         f"topic content")
    for e in examples[:2]:
        emit(f"           e.g. {e.name}")
    return files, None


def check_output_dir(out: Path, force: bool) -> str | None:
    """Refuse to scribble into a directory that is not ours, unless --force."""
    if not out.exists():
        return None
    if not out.is_dir():
        return f"{out} exists and is not a directory."
    try:
        entries = list(out.iterdir())
    except OSError as exc:
        return f"cannot read {out}: {exc}"
    if not entries:
        return None
    from codesys_help_to_md import MANIFEST_NAME
    if (out / MANIFEST_NAME).is_file() or force:
        return None
    return (f"{out} already exists and is not empty, and was not produced by this "
            f"tool.\nPass --force to write into it anyway, or -o to pick another "
            f"directory.")


# --------------------------------------------------------------------------- #
# run
# --------------------------------------------------------------------------- #

def make_progress(total: int, quiet: bool):
    state = {"last": 0.0, "start": time.time()}

    def progress(i, _total, rel):
        if quiet:
            return
        now = time.time()
        if i != total and i % PROGRESS_EVERY and now - state["last"] < PROGRESS_SECONDS:
            return
        state["last"] = now
        elapsed = now - state["start"]
        rate = i / elapsed if elapsed > 0.5 else 0
        eta = f", eta {int((total - i) / rate)}s" if rate > 1 and i < total else ""
        emit(f"  {i:>6}/{total}  ({i * 100 // max(total, 1):>3}%)  "
             f"{int(elapsed)}s{eta}")

    return progress


def main(argv=None) -> int:
    enable_utf8_console()
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("help_dir", type=Path, nargs="?",
                    help="the extracted CODESYS offline HTML help directory")
    ap.add_argument("-o", "--out", type=Path, default=None, help="output directory")
    ap.add_argument("--sample", type=int, metavar="N",
                    help="convert ~N topics spread across top-level sections")
    ap.add_argument("--only", metavar="GLOB",
                    help='convert matching source paths only, e.g. --only "softmotion/*"')
    ap.add_argument("--table-mode", choices=("auto", "pipe", "blocks"), default="auto")
    ap.add_argument("--keep-images", action="store_true")
    ap.add_argument("--force", action="store_true",
                    help="write into a non-empty output directory")
    ap.add_argument("--no-verify", action="store_true")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)

    if args.help_dir is None:
        ap.print_help()
        emit("")
        return fail("no help directory given.\n"
                    r'    python run_conversion.py "C:\path\to\CODESYS Help"')

    # 1. environment ------------------------------------------------------- #
    for problem in (check_python(), check_dependencies()):
        if problem:
            return fail(problem, 3)

    # 2. input -------------------------------------------------------------- #
    src = args.help_dir.expanduser()
    files, problem = preflight(src)
    if problem:
        return fail(problem)

    # 3. output ------------------------------------------------------------- #
    default_name = "sample" if args.sample else "corpus"
    out = (args.out or (Path.cwd() / "output" / default_name)).expanduser()
    problem = check_output_dir(out, args.force)
    if problem:
        return fail(problem)

    # 4. select ------------------------------------------------------------- #
    from codesys_help_to_md import (LONG_PATH_ADVICE, MANIFEST_NAME, convert_tree,
                                    matches_only, rel_posix, select_sample, top_section)

    found = len(files)
    if args.only:
        files = [f for f in files if matches_only(rel_posix(f, src), args.only)]
        if not files:
            return fail(f"--only {args.only!r} matched none of the source files.\n"
                        f"The pattern is matched against the help-relative path, "
                        f"e.g. \"softmotion/*\", \"*error*\", \"*_st_*\".")
        emit(f"--only {args.only!r}: {len(files)} files match")
    if args.sample:
        files = select_sample(files, src, args.sample)
        # by product area, which for the flat help is the filename prefix - not by
        # directory, or a flat help reports one "section" per file
        sections = sorted({top_section(rel_posix(f, src)) for f in files})
        emit(f"--sample {args.sample}: {len(files)} topics across "
             f"{len(sections)} areas ({', '.join(sections[:8])}"
             f"{', …' if len(sections) > 8 else ''})")

    # 5. convert ------------------------------------------------------------ #
    emit("")
    emit(f"converting {len(files)} pages → {out}")
    started = time.time()
    try:
        manifest = convert_tree(
            src, out, files=files, table_mode=args.table_mode,
            keep_images=args.keep_images, progress=make_progress(len(files), args.quiet),
            extra_meta={"sample": args.sample, "only": args.only,
                        "runner": "run_conversion.py"},
            total_found=found)
    except KeyboardInterrupt:
        return fail("interrupted. Partial output is in " + str(out), 130)
    except OSError as exc:
        from codesys_help_to_md import is_long_path_error
        if is_long_path_error(exc):
            return fail(f"{exc}\n\n{LONG_PATH_ADVICE}")
        raise

    counts = manifest["counts"]
    emit("")
    emit(f"converted {counts['converted']} topics in {int(time.time() - started)}s "
         f"({counts['skipped']} skipped, {counts['failed']} failed)")
    emit(f"corpus:   {out}")
    emit(f"index:    {out / '_INDEX.md'}")
    emit(f"manifest: {out / MANIFEST_NAME}")

    if manifest["long_path_failures"]:
        emit("")
        emit(f"{len(manifest['long_path_failures'])} file(s) hit the Windows path "
             f"length limit.", sys.stderr)
        emit(LONG_PATH_ADVICE, sys.stderr)

    # 6. verify ------------------------------------------------------------- #
    if args.no_verify:
        emit("")
        emit("skipping verification (--no-verify). Run it later with:")
        emit(f'    "{sys.executable}" verify_corpus.py "{out}"')
        return 0

    import verify_corpus

    emit("")
    emit("verifying …")
    report_path = out / verify_corpus.REPORT_NAME
    code, rep, _ = verify_corpus.verify(out, report_path)
    verify_corpus.summarize(rep, out, report_path)

    emit("")
    if code:
        emit("Read the report top-down: section 2 lists what failed, section 4 the "
             "coverage gap. Send me the report and the sample topics it names.")
    else:
        emit("Send me CONVERSION_REPORT.md plus the sample topics named in its "
             "section 6 and I will tune the edge cases.")
    return code


if __name__ == "__main__":
    # allow running from any directory: the sibling modules live next to this file
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    raise SystemExit(main())
