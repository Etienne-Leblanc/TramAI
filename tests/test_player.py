import gradio as gr
import pytest

from trame.pipeline import PipelineError, run_step
from trame.player.app import build_app, chapter_view, list_chapters, player_value, waveform_peaks
from trame.steps import s5_generate, s6_loop
from tests.test_analysis_steps import analysed, ctx_factory  # noqa: F401 (fixtures)
from tests.test_audio_steps import FakeGenerator, planned, tone  # noqa: F401 (fixtures)
from tests.test_music_steps import with_analyses, with_bible  # noqa: F401 (fixtures)


@pytest.fixture
def looped_chapter_1(planned, ctx_factory, monkeypatch):  # noqa: F811
    """Plans for every chapter; audio and loop for chapter 1 only."""
    monkeypatch.setattr(s5_generate, "make_music_generator", lambda cfg, costs: FakeGenerator(tone()))
    ctx = ctx_factory(chapters=[1])
    run_step(s5_generate.STEP, ctx)
    run_step(s6_loop.STEP, ctx)
    return planned


def test_list_chapters_marks_what_is_ready(looped_chapter_1):
    entries = list_chapters(looped_chapter_1)
    assert [(e.number, e.available, e.missing_step) for e in entries] == [
        (1, True, None), (2, False, "generate"), (3, False, "generate")]
    assert entries[0].label == "CHAPTER 1"
    assert entries[1].label == "CHAPTER 2  (not ready: run 'generate')"


def test_chapter_view_ready(looped_chapter_1):
    view = chapter_view(looped_chapter_1, 1)
    assert view.loop == s6_loop.paths(looped_chapter_1, 1)[0]
    assert view.status == ""
    assert "**D minor, 66 BPM**" in view.plan and "**solo cello** (lead, motif: ebenezer_scrooge)" in view.plan
    assert "> Instrumental chamber ambient underscore in D minor" in view.plan

    value = player_value(view)
    assert value["src"].startswith("/gradio_api/file=") and value["src"].endswith("chapter_01.wav")
    assert value["message"] == ""
    peaks = [float(p) for p in value["peaks"].split(",")]
    assert len(peaks) == 400 and max(peaks) == 1.0 and min(peaks) >= 0


def test_chapter_view_not_ready(looped_chapter_1):
    view = chapter_view(looped_chapter_1, 2)
    assert view.loop is None
    assert view.status == "Chapter 2 is not ready: run the 'generate' step."
    assert "**D minor, 66 BPM**" in view.plan  # the plan exists already
    assert player_value(view) == {"src": "", "peaks": "", "message": view.status}


def test_waveform_peaks_of_silence(tmp_path):
    import numpy as np
    import soundfile as sf

    path = tmp_path / "silence.wav"
    sf.write(path, np.zeros((1000, 2)), 8000)
    assert waveform_peaks(path, count=10) == [0.0] * 10


def test_build_app(looped_chapter_1):
    # Chapter 1 only is looped: the book is not finished, so it cannot be opened yet.
    with pytest.raises(PipelineError, match="no finished soundtrack"):
        build_app(looped_chapter_1.config, "book")
    assert isinstance(build_app(looped_chapter_1.config), gr.Blocks)


def test_build_app_with_an_empty_library(config):
    assert isinstance(build_app(config), gr.Blocks)


def test_book_page_messages(config):
    from trame.library import BookInfo
    from trame.player.app import book_summary, check_button

    page = book_summary(BookInfo("b", "Moor", "Ann", 12, 0, ["Short chapter 3"]))
    assert "**12 chapters** found." in page and "- Short chapter 3" in page
    assert "ready" in book_summary(BookInfo("b", "Moor", "", 2, 2))
    assert check_button(True)["variant"] == "primary" and not check_button(False)["interactive"]


def test_book_plan_shows_the_music_bible(with_bible, ctx_factory):  # noqa: F811
    from trame.player.app import book_plan

    text = book_plan(with_bible)
    assert "**Concept.**" in text and "**Leitmotifs**" in text
    assert "| # | Chapter | Key |" in text and text.count("\n| ") >= 3  # one row per chapter


def test_book_plan_is_empty_without_a_bible(ctx_factory):  # noqa: F811
    from trame.player.app import book_plan

    assert book_plan(ctx_factory()) == ""


def test_model_menu_offers_every_model_and_locks_after_the_first_track(looped_chapter_1):
    from trame.jobs import Jobs
    from trame.player.app import estimate_message, model_choices, model_menu

    config = looped_chapter_1.config
    assert model_choices(config) == [
        ("Stable Audio 3 Medium", "stable-audio-3-medium"),
        ("ElevenLabs Music 2.5", "elevenlabs-music-2-5"),
    ]
    book = looped_chapter_1.book_id
    menu = model_menu(config, Jobs(config), book)  # chapter 1 is already generated
    assert (menu["value"], menu["interactive"]) == ("stable-audio-3-medium", False)

    stable = estimate_message(config, book)
    eleven = estimate_message(config, book, "elevenlabs-music-2-5")
    assert "3 audio tracks of 170 s with Stable Audio 3 Medium ($0.11)" in stable
    assert "3 audio tracks of 120 s with ElevenLabs Music 2.5 ($3.60)" in eleven


def test_model_menu_is_open_for_a_new_book(config):
    from trame.jobs import Jobs
    from trame.player.app import model_menu

    menu = model_menu(config, Jobs(config), "new-book")
    assert (menu["value"], menu["interactive"]) == ("stable-audio-3-medium", True)


def test_reopening_a_book_during_its_generation_keeps_the_progress_moving(config, monkeypatch):
    import threading

    import trame.player.app as app
    from trame.jobs import Jobs
    from trame.library import BookInfo

    # The texts themselves are tested elsewhere: here, what the page shows and whether the timer runs.
    monkeypatch.setattr(app, "estimate_message", lambda cfg, book_id, model=None, themes=None: "Estimated cost")
    monkeypatch.setattr(app, "progress_message", lambda cfg, jobs, book_id: "Generating...")
    release = threading.Event()
    jobs = Jobs(config, runner=lambda ctx: release.wait(5))
    new = BookInfo("moor", "Moor", "Ann", 3, 0)

    assert app.generation_view(config, jobs, new, None) == (True, "Estimated cost", "", False)
    jobs.start("moor")
    try:
        assert app.generation_view(config, jobs, new, None) == (False, "", "Generating...", True)
    finally:
        release.set()
        jobs.get("moor").thread.join(5)
    done = BookInfo("moor", "Moor", "Ann", 3, 3)
    assert app.generation_view(config, jobs, done, None) == (False, "", "", False)


def test_themes_box_follows_the_model_and_the_first_tracks(looped_chapter_1, ctx_factory):  # noqa: F811
    from trame.jobs import Jobs
    from trame.player.app import themes_menu

    config = looped_chapter_1.config.with_themes(True)
    jobs = Jobs(config, runner=lambda ctx: None)
    box = lambda *a: (lambda u: (u["value"], u["interactive"]))(themes_menu(config, jobs, *a))  # noqa: E731
    assert box("new-book") == (True, True)
    assert box("new-book", "elevenlabs-music-2-5") == (False, False)  # it cannot follow a guide
    assert box(looped_chapter_1.book_id) == (False, False)  # chapter 1 was made without themes


def test_themes_change_the_estimate_and_the_steps_of_the_job(with_bible, monkeypatch):  # noqa: F811
    import threading

    from trame.jobs import Jobs
    from trame.player.app import estimate_message, progress_message, themes_menu

    config, book = with_bible.config, with_bible.book_id
    off, on = estimate_message(config, book, None, False), estimate_message(config, book, None, True)
    assert "3 audio tracks of 170 s" in off
    assert "about 6 solo tracks for the melodies and 3 chapter tracks with Stable Audio 3 Medium ($0.38)" in on
    assert "3 audio tracks of 120 s" in estimate_message(config, book, "elevenlabs-music-2-5", True)

    release = threading.Event()
    seen = []
    jobs = Jobs(config, runner=lambda ctx: (seen.append(ctx.config.uses_themes), release.wait(5)))
    jobs.start(book, "stable-audio-3-medium", True)
    try:
        assert "theme_solos 0/3" in progress_message(config, jobs, book)
        menu = themes_menu(config, jobs, book)
        assert (menu["value"], menu["interactive"]) == (True, False)
    finally:
        release.set()
        jobs.get(book).thread.join(5)
    assert seen == [True]
    assert "theme" not in progress_message(config, Jobs(config), book)


def test_opening_a_book_always_shows_its_chapter(config):
    # From chapter 1 of a book to chapter 1 of another, the chapter menu sends no "change" event.
    events = build_app(config).config["dependencies"]
    names = {e["id"]: e["api_name"] for e in events}
    opening = next(e for e in events if e["api_name"].startswith("open_book"))
    after = [e["api_name"] for e in events if e["trigger_after"] == opening["id"]]
    assert [n for n in after if n.startswith("show")], names


def test_loading_the_page_keeps_the_book_that_was_just_clicked(config):
    # The list is refreshed when the page loads: a book clicked at once lost its selection, then its player.
    refresh = next(f for f in build_app(config).fns.values() if f.api_name == "refresh_books")
    assert [t[1] for t in refresh.targets] == ["load"]
    update, _ = refresh.fn("")
    assert "choices" in update and "value" not in update
