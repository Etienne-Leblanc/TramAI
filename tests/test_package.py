import json
import subprocess
import zipfile

import numpy as np
import pytest
import soundfile as sf

from trame.library import book_info
from trame.package import PackageError, build_package
from trame.pipeline import PipelineError, RunContext, run_step
from trame.player.app import chapter_view, list_chapters, player_value
from trame.steps import s5_generate, s6_loop
from trame.tracks import check_not_packaged
from tests.test_analysis_steps import analysed, ctx_factory  # noqa: F401 (fixtures)
from tests.test_audio_steps import FakeGenerator, planned, tone  # noqa: F401 (fixtures)
from tests.test_music_steps import with_analyses, with_bible  # noqa: F401 (fixtures)

FAKE_KEY = "sk-" + "ant-" + "x" * 20  # in two parts: this file is packaged too


def git(repo, *args):
    who = ["-c", "user.name=t", "-c", "user.email=t@example.com"]
    subprocess.run(["git", "-C", str(repo), *who, *args], check=True, capture_output=True)


@pytest.fixture
def repo(tmp_path_factory):
    path = tmp_path_factory.mktemp("repo")
    (path / "README.md").write_text("Hello\n", encoding="utf-8")
    (path / ".gitignore").write_text(".env\n", encoding="utf-8")
    (path / ".env").write_text(f"FAL_KEY={FAKE_KEY}\n", encoding="utf-8")
    git(path, "init", "-q")
    git(path, "add", ".")
    git(path, "commit", "-q", "-m", "First")
    return path


@pytest.fixture
def finished(planned, ctx_factory, monkeypatch):  # noqa: F811
    monkeypatch.setattr(s5_generate, "make_music_generator", lambda cfg, costs: FakeGenerator(tone()))
    ctx = ctx_factory()
    run_step(s5_generate.STEP, ctx)
    run_step(s6_loop.STEP, ctx)
    return ctx


def unpack(archive, target, config):
    with zipfile.ZipFile(archive) as z:
        z.extractall(target)
    root = target / "TramAI"
    paths = config.paths.model_copy(update={"books_dir": root / "data/books", "runs_dir": root / "runs"})
    return root, config.model_copy(update={"paths": paths})


@pytest.mark.parametrize("light", [False, True])
def test_the_player_reads_an_unpacked_archive(finished, repo, tmp_path, light):
    slides = tmp_path / "slides.pptx"
    slides.write_bytes(b"slides")
    done = build_package(finished.config, tmp_path / "out/app.zip", repo=repo, extras=[slides], light=light)
    root, config = unpack(done.path, tmp_path / "teacher", finished.config)
    ctx = RunContext(finished.book_id, config)

    assert (done.books, done.tracks) == (1, 3)
    assert book_info(config, ctx.book_id).complete and all(e.available for e in list_chapters(ctx))
    loop = chapter_view(ctx, 1).loop
    assert loop.suffix == (".ogg" if light else ".flac") and player_value(chapter_view(ctx, 1))["peaks"]
    before, after = sf.read(s6_loop.paths(finished, 1)[0])[0], sf.read(loop)[0]
    assert len(before) == len(after) and (light or np.array_equal(before, after))
    assert (root / "annexes/slides.pptx").is_file() and (root / ".git").is_dir()
    assert not list(root.rglob("*.wav"))

    # Running a finished example again would pay for it a second time.
    with pytest.raises(PipelineError, match="finished example"):
        check_not_packaged(ctx)
    check_not_packaged(finished)


def test_no_key_and_nothing_about_this_computer_in_the_archive(finished, repo, tmp_path):
    done = build_package(finished.config, tmp_path / "app.zip", repo=repo)
    with zipfile.ZipFile(done.path) as z:
        assert not [n for n in z.namelist() if n.endswith("/.env")]
        for name in z.namelist():
            data = z.read(name)
            assert FAKE_KEY.encode() not in data and repo.name.encode() not in data, name


@pytest.mark.parametrize("where", ["commit", "history", "run"])
def test_a_key_stops_the_archive(finished, repo, tmp_path, where):
    leak = (finished.run_dir if where == "run" else repo) / "notes.txt"
    leak.write_text(f"key: {FAKE_KEY}", encoding="utf-8")
    if where != "run":
        git(repo, "add", "notes.txt")
        git(repo, "commit", "-q", "-m", "Oops")
    if where == "history":
        git(repo, "rm", "-q", "notes.txt")
        git(repo, "commit", "-q", "-m", "Remove it")
    with pytest.raises(PackageError, match="key was found in " + ("the git history" if where == "history" else "")):
        build_package(finished.config, tmp_path / "app.zip", repo=repo)
    assert not (tmp_path / "app.zip").exists()


def test_a_committed_book_is_not_copied_over(finished, repo, tmp_path):
    index = json.loads((finished.run_dir / "chapters.json").read_text(encoding="utf-8"))
    name = index["source"].rsplit("/", 1)[-1]
    (repo / "data/books").mkdir(parents=True)
    (repo / "data/books" / name).write_bytes(b"committed")
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-m", "Add a book")
    done = build_package(finished.config, tmp_path / "app.zip", repo=repo)
    assert zipfile.ZipFile(done.path).read(f"TramAI/data/books/{name}") == b"committed"


def test_uncommitted_changes_are_refused(finished, repo, tmp_path):
    (repo / "README.md").write_text("Changed\n", encoding="utf-8")
    with pytest.raises(PackageError, match="Commit your changes"):
        build_package(finished.config, tmp_path / "app.zip", repo=repo)


def test_the_text_of_a_protected_book_stays_out(finished, repo, tmp_path):
    index = json.loads((finished.run_dir / "chapters.json").read_text(encoding="utf-8"))
    book = finished.config.paths.books_dir / f"{index['source'].rsplit('/', 1)[-1].removesuffix('.txt')}.txt"
    names = lambda path: zipfile.ZipFile(path).namelist()  # noqa: E731
    text, chapters = f"TramAI/data/books/{book.name}", f"TramAI/runs/{finished.book_id}/chapters/"

    free = names(build_package(finished.config, tmp_path / "free.zip", repo=repo).path)
    assert text in free and any(n.startswith(chapters) for n in free)

    book.write_text("*** This is a COPYRIGHTED Project Gutenberg eBook. ***\n" + book.read_text(encoding="utf-8"), encoding="utf-8")
    done = build_package(finished.config, tmp_path / "protected.zip", repo=repo)
    assert done.texts_left_out == [book.stem]
    left = names(done.path)
    assert text not in left and not any(n.startswith(chapters) for n in left)
    assert any(n.endswith("loops/chapter_01.flac") for n in left)  # its music is there
