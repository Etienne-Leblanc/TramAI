"""One archive to hand over: the application, its git history and the finished soundtracks.

Someone without any API key can then open the player and listen. The archive starts from a
fresh clone, so that nothing git ignores (.env first) can slip in; every file and the whole
history are searched for keys before the archive is written.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
import zipfile
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import soundfile as sf

from trame.config import Config
from trame.library import generated_books
from trame.pipeline import RunContext
from trame.segmentation_report import ARBITER_RUN_ID, DEFAULT_EXPECTED_PATH, load_expected
from trame.steps import s1_segment

FOLDER = "TramAI"
EXTRAS_DIR = "annexes"
REFERENCE_RUN_ID = "_reference"
SKIPPED_DIRS = {"comparison", "theme_test"}  # trials
OGG_COMPRESSION = 0.2  # from 0 (best) to 1: about 200 kbit/s
SECRETS = re.compile(
    rb"sk-ant-[\w-]{8,}"
    rb"|[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}:[0-9a-f]{16,}"
    rb"|(?:TRAME_ANTHROPIC_API_KEY|FAL_KEY)[ \t]*=[ \t]*[\"']?[\w:-]{12,}"
)
# Project Gutenberg marks the few texts that are still under copyright.
PROTECTED = re.compile(r"This is a COPYRIGHTED Project Gutenberg eBook", re.IGNORECASE)


class PackageError(Exception):
    """The archive cannot be made."""


@dataclass(frozen=True)
class Package:
    path: Path
    books: int
    tracks: int
    texts_left_out: list[str]  # books under copyright: their music is included, not their text


def _git(repo: Path, *args: str) -> bytes:
    done = subprocess.run(["git", "-C", str(repo), *args], capture_output=True)
    if done.returncode:
        raise PackageError(f"git {args[0]}: {done.stderr.decode(errors='replace').strip()}")
    return done.stdout


def _clone(repo: Path, target: Path) -> None:
    """The last commit and its history, without anything about this computer."""
    if _git(repo, "status", "--porcelain", "--untracked-files=no").strip():
        raise PackageError("Commit your changes first: the archive holds the last commit.")
    source = str(repo.resolve())
    _git(repo, "clone", "--quiet", "--no-local", "--template=", "-c", "core.autocrlf=false", source, str(target))
    _git(target, "remote", "remove", "origin")
    shutil.rmtree(target / ".git" / "logs", ignore_errors=True)


def is_working_file(path: Path) -> bool:
    """Large files that only the pipeline needs: uncut tracks and mixed guides."""
    if path.suffix != ".wav":
        return False
    return path.parent.name == "audio" or (path.parent.name == "theme_guides" and re.fullmatch(r"chapter_\d+", path.stem) is not None)


def compress(wav: Path, target: Path) -> None:
    """The same samples in FLAC, or a smaller approximation in Ogg Vorbis; same length for both."""
    with sf.SoundFile(wav) as source:
        ogg = target.suffix == ".ogg"
        subtype = "VORBIS" if ogg else "PCM_16" if source.subtype == "PCM_16" else "PCM_24"
        with sf.SoundFile(target, "w", source.samplerate, source.channels, subtype, compression_level=OGG_COMPRESSION if ogg else None) as out:
            for block in source.blocks(source.samplerate, dtype="float32" if ogg else "int32"):
                out.write(block)


def _copy(files: Iterable[tuple[Path, Path]], audio: str) -> None:
    tracks = []
    for source, target in files:
        target.parent.mkdir(parents=True, exist_ok=True)
        if source.suffix == ".wav":
            tracks.append((source, target.with_suffix(audio)))
        else:
            shutil.copyfile(source, target)
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(lambda pair: compress(*pair), tracks))


def _check_no_secret(folder: Path) -> None:
    for path in folder.rglob("*"):
        if path.name == ".env":
            raise PackageError(f"{path.name} must not be in the archive.")
        if path.is_file() and path.suffix not in (".flac", ".ogg") and SECRETS.search(path.read_bytes()):
            raise PackageError(f"A key was found in {path.relative_to(folder).as_posix()}.")
    if SECRETS.search(_git(folder, "log", "--all", "-p")):
        raise PackageError("A key was found in the git history.")


def _zip(folder: Path, out: Path) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    partial = out.with_suffix(".tmp")
    with zipfile.ZipFile(partial, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(p for p in folder.rglob("*") if p.is_file()):
            packed = zipfile.ZIP_STORED if path.suffix in (".flac", ".ogg") else zipfile.ZIP_DEFLATED
            archive.write(path, f"{FOLDER}/{path.relative_to(folder).as_posix()}", packed)
    partial.replace(out)


def build_package(config: Config, out: Path, *, repo: Path = Path("."), extras: Iterable[Path] = (), light: bool = False) -> Package:
    """Write the archive. `light`: Ogg Vorbis tracks, about three times smaller than FLAC."""
    paths, audio = config.paths, ".ogg" if light else ".flac"
    books = generated_books(config)
    sources = {b.book_id: Path(s1_segment.load_index(RunContext(b.book_id, config)).source).stem for b in books}
    corpus = load_expected(repo / DEFAULT_EXPECTED_PATH) if (repo / DEFAULT_EXPECTED_PATH).is_file() else {}
    texts = {t: paths.books_dir / f"{t}.txt" for t in sorted({*sources.values(), *corpus})}
    texts = {t: p for t, p in texts.items() if p.is_file()}
    protected = [t for t, p in texts.items() if PROTECTED.search(p.read_text(encoding="utf-8", errors="replace")[:5000])]

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temporary:
        folder = Path(temporary) / FOLDER
        _clone(repo, folder)
        files = [(p, folder / "data/books" / p.name) for t, p in texts.items() if t not in protected]
        files = [(p, target) for p, target in files if not target.exists()]  # a committed book is already there
        files += [(p, folder / EXTRAS_DIR / p.name) for p in extras]
        for run_id in [*sources, REFERENCE_RUN_ID, ARBITER_RUN_ID]:
            skipped = SKIPPED_DIRS | ({"chapters"} if sources.get(run_id) in protected else set())
            for p in sorted((paths.runs_dir / run_id).rglob("*")):
                inside = p.relative_to(paths.runs_dir)
                if p.is_file() and inside.parts[1] not in skipped and not is_working_file(p):
                    files.append((p, folder / "runs" / inside))
        _copy(files, audio)
        _check_no_secret(folder)
        _zip(folder, out)
    return Package(out, len(books), sum(b.chapter_count for b in books), protected)
