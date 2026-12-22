import pytest

from trame.catalog import CatalogError, download_text, ebook_id_from_url, search
from trame.estimate import estimate_cost
from trame.jobs import Jobs, percent_done, step_progress
from trame.library import add_book, book_info, generated_books, read_upload, slugify
from trame.pipeline import PipelineError, RunContext, run_step
from trame.steps import s1_segment, s5_generate, s6_loop
from tests.test_analysis_steps import analysed, ctx_factory  # noqa: F401 (fixtures)
from tests.test_audio_steps import FakeGenerator, planned, tone  # noqa: F401 (fixtures)
from tests.test_music_steps import with_analyses, with_bible  # noqa: F401 (fixtures)


def gutenberg_text(title, author="Jane Doe", chapters=3):
    body = "".join(f"CHAPTER {n}\n\n" + "\n".join([f"word{n} " * 10] * 25) + "\n\n" for n in range(1, chapters + 1))
    return (f"Title: {title}\nAuthor: {author}\n*** START OF THE PROJECT GUTENBERG EBOOK X ***\n"
            + body + "*** END OF THE PROJECT GUTENBERG EBOOK X ***\n")


# --- Library -------------------------------------------------------------------


def test_add_book_segments_it(config):
    info, added = add_book(config, gutenberg_text("The Silent Moor"), "fallback")
    assert added and info.book_id == "the-silent-moor"
    assert (info.title, info.author, info.chapter_count, info.complete) == ("The Silent Moor", "Jane Doe", 3, False)
    assert generated_books(config) == []

    # Same text again: nothing new. Another text with the same title: a new id.
    assert add_book(config, gutenberg_text("The Silent Moor"), "x") == (info, False)
    other, added = add_book(config, gutenberg_text("The Silent Moor", author="Someone Else"), "x")
    assert added and other.book_id == "the-silent-moor-2"


def test_add_book_recognises_a_downloaded_text_again(config):
    text = gutenberg_text("The Silent Moor").replace("\n", "\r\n")  # as Gutenberg serves it
    info, added = add_book(config, text, "x")
    assert added
    assert add_book(config, text, "x") == (info, False)
    assert not config.book_path("the-silent-moor-2").exists()


def test_add_book_without_chapters_is_rolled_back(config):
    with pytest.raises(PipelineError):
        add_book(config, "Just a few words, no chapter at all.", "notes")
    assert not config.book_path("notes").exists()


def test_add_uploaded_file_without_header_uses_its_name(config, tmp_path):
    path = tmp_path / "my_novel.txt"
    path.write_bytes(gutenberg_text("x").split("***\n", 1)[1].encode("latin-1"))
    info, _ = add_book(config, read_upload(path), "my novel")
    assert (info.book_id, info.title, info.chapter_count) == ("my-novel", "my novel", 3)


def test_generated_books_are_sorted_and_searchable(planned, ctx_factory, monkeypatch):  # noqa: F811
    config = planned.config
    monkeypatch.setattr(s5_generate, "make_music_generator", lambda cfg, costs: FakeGenerator(tone()))
    run_step(s5_generate.STEP, planned)
    run_step(s6_loop.STEP, planned)
    add_book(config, gutenberg_text("A Brief Storm", author="Ann Other"), "x")

    books = generated_books(config)
    assert [b.book_id for b in books] == ["book"]  # the added book is not generated
    assert books[0].label == "Test Book — Jane Doe"
    assert generated_books(config, "jane test") == books
    assert generated_books(config, "storm") == []
    assert book_info(config, "a-brief-storm").chapter_count == 3


def test_slugify():
    assert slugify("Pride and Prejudice") == "pride-and-prejudice"
    assert slugify("Les Misérables!") == "les-miserables"
    assert slugify("???") == "book"


# --- Gutenberg catalog -------------------------------------------------------------

OPDS = b"""<?xml version="1.0" encoding="utf-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
<entry><id>https://www.gutenberg.org/ebooks/authors/search.opds/?query=x</id><title>Authors</title></entry>
<entry><id>https://www.gutenberg.org/ebooks/1342.opds</id><title>Pride and
 Prejudice</title><content type="text">Jane Austen</content></entry>
<entry><id>https://www.gutenberg.org/ebooks/42671.opds</id><title>Pride and Prejudice</title><content type="text">1,772 downloads</content></entry>
</feed>"""


def test_search_keeps_books_in_english():
    urls = []
    results = search("pride", fetch=lambda url: urls.append(url) or OPDS)
    assert urls == ["https://www.gutenberg.org/ebooks/search.opds/?query=pride+l.en&start_index=1"]
    assert [(r.ebook_id, r.title, r.author) for r in results] == [
        (1342, "Pride and Prejudice", "Jane Austen"), (42671, "Pride and Prejudice", "")]
    assert results[0].label == "Pride and Prejudice — Jane Austen"
    assert results[1].label == "Pride and Prejudice"
    search("pride", page=2, fetch=lambda url: urls.append(url) or OPDS)
    assert urls[-1].endswith("&start_index=51")
    assert search("  ", fetch=lambda url: pytest.fail("no call")) == []


@pytest.mark.parametrize("url, number", [
    ("https://www.gutenberg.org/ebooks/46", 46),
    ("gutenberg.org/ebooks/1342.txt.utf-8", 1342),
    ("https://www.gutenberg.org/cache/epub/84/pg84.txt", 84),
    ("https://www.gutenberg.org/files/2701/2701-0.txt", 2701),
])
def test_ebook_id_from_url(url, number):
    assert ebook_id_from_url(url) == number


@pytest.mark.parametrize("url", ["https://example.com/ebooks/46", "https://www.gutenberg.org/about/", "https://gutenberg.org.evil.com/ebooks/1"])
def test_ebook_id_from_bad_url(url):
    with pytest.raises(CatalogError):
        ebook_id_from_url(url)


def test_download_text():
    urls = []
    assert download_text(46, fetch=lambda u: urls.append(u) or b"The Project Gutenberg eBook") == "The Project Gutenberg eBook"
    assert urls == ["https://www.gutenberg.org/cache/epub/46/pg46.txt"]
    with pytest.raises(CatalogError, match="no plain text"):
        download_text(1, fetch=lambda u: b"<html>not found</html>")


# --- Estimate and background generation -------------------------------------------------


def test_estimate_grows_with_the_book(config):
    small, _ = add_book(config, gutenberg_text("Small", chapters=2), "x")
    large, _ = add_book(config, gutenberg_text("Large", chapters=6), "x")
    index = lambda b: s1_segment.load_index(RunContext(book_id=b.book_id, config=config))  # noqa: E731
    e_small, e_large = estimate_cost(config, index(small)), estimate_cost(config, index(large))
    assert (e_small.chapters, e_small.generations) == (2, 2)
    assert e_small.audio_usd == pytest.approx(2 * 0.0376)
    assert 0 < e_small.llm_usd < e_large.llm_usd
    assert e_large.total_usd == pytest.approx(e_large.llm_usd + e_large.audio_usd)
    e_eleven = estimate_cost(config.with_music_model("elevenlabs-music-2-5"), index(small))
    assert e_eleven.audio_usd == pytest.approx(2 * 1.20)
    assert e_eleven.llm_usd == pytest.approx(e_small.llm_usd)  # only the audio depends on the model


def test_jobs_run_once_per_book_and_report_errors(config):
    import threading

    release = threading.Event()
    calls = []

    def runner(ctx):
        calls.append(ctx.book_id)
        release.wait(5)
        if ctx.book_id == "bad":
            raise PipelineError("boom")

    jobs = Jobs(config, runner=runner)
    assert jobs.start("good") and not jobs.start("good")
    assert jobs.start("bad") and jobs.running("bad")
    release.set()
    for name in ("good", "bad"):
        jobs.get(name).thread.join(5)
    assert sorted(calls) == ["bad", "good"]
    assert jobs.get("good").error is None and jobs.get("bad").error == "PipelineError: boom"
    assert not jobs.running("good") and jobs.start("good")  # can be restarted
    jobs.get("good").thread.join(5)


def test_jobs_run_with_the_chosen_model(config):
    models = []
    jobs = Jobs(config, runner=lambda ctx: models.append(ctx.config.music.model))
    jobs.start("a", "elevenlabs-music-2-5")
    jobs.get("a").thread.join(5)
    jobs.start("b")
    jobs.get("b").thread.join(5)
    assert models == ["elevenlabs-music-2-5", "stable-audio-3-medium"]
    assert jobs.get("a").music_model == "elevenlabs-music-2-5"


def test_step_progress_reads_disk(config):
    info, _ = add_book(config, gutenberg_text("Progress"), "x")
    progress = dict((name, (done, total)) for name, done, total in step_progress(config, info.book_id))
    assert progress["segment"] == (1, 1)
    assert progress["summaries"] == (0, 3)
    assert progress["loop"] == (0, 3)  # one track per chapter (wav + json)
    assert percent_done(step_progress(config, info.book_id)) == round(100 * 1 / (1 + 3 + 1 + 3 + 1 + 3 + 3 + 3))
    assert percent_done([("a", 2, 2), ("b", 1, 2)]) == 75 and percent_done([]) == 0


def test_a_track_counts_once_both_files_exist(planned, monkeypatch):  # noqa: F811
    monkeypatch.setattr(s5_generate, "make_music_generator", lambda cfg, costs: FakeGenerator(tone()))
    run_step(s5_generate.STEP, planned)
    progress = {n: (d, t) for n, d, t in step_progress(planned.config, planned.book_id)}
    assert progress["generate"][0] == progress["generate"][1]
    s5_generate.paths(planned, 1)[1].unlink()  # the .json of chapter 1
    progress = {n: (d, t) for n, d, t in step_progress(planned.config, planned.book_id)}
    assert progress["generate"][0] == progress["generate"][1] - 1


def test_added_book_keeps_single_line_breaks(config):
    text = gutenberg_text("The Silent Moor").replace("\n", "\r\n")  # as Gutenberg serves it
    info, _ = add_book(config, text, "x")
    data = config.book_path(info.book_id).read_bytes()
    assert b"\r" not in data
    assert data.decode("utf-8").splitlines() == text.splitlines()
