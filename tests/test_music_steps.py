import json

import pytest
from pydantic import BaseModel, ValidationError

from trame.llm.base import LLMError, complete_checked
from trame.music_prompt import assemble, banned_terms, find_problems, negative_prompt
from trame.pipeline import PipelineError, StepStatus, run_step
from trame.schemas import (
    ChapterPlanOutput,
    MusicBible,
    chapter_plan_output_for,
    music_bible_output_for,
)
from trame.steps import s3_chapter_analysis, s4a_music_bible, s4b_chapter_plans
from tests.fakes import FakeLLM
from tests.test_analysis_steps import ANALYSIS, analysed, ctx_factory  # noqa: F401 (fixtures)

TEMPLATE = (
    "$style in $key, $tempo BPM. $voices $mood $texture "
    "Steady energy and constant texture from the first second to the last. $production"
)

BIBLE = {
    "concept": "A small ensemble in a cold room.",
    "point_of_view": "the miser",
    "style": "instrumental chamber ambient underscore",
    "production": "Intimate, close-mic'd recording in a small wooden room.",
    "palette": ["solo cello", "muted strings", "harp", "celesta"],
    "harmonic_language": "Modal, mostly consonant.",
    "home_key": "D minor",
    "tempo_min_bpm": 60,
    "tempo_max_bpm": 80,
    "motifs": [{"subject": "ebenezer_scrooge", "instrument": "solo cello", "sound": "low, dry",
                "transformation": "dry then singing"}],
    "exclusions": ["sleigh bells"],
    "score_arc": [{"chapter": n, "dramatic_function": f"f{n}", "valence": 0.0, "arousal": 0.5, "key": "D minor"}
                  for n in (1, 2, 3)],
}


def plan_data(**changes):
    data = {
        "dramatic_function": "f", "point_of_view": "p", "center_of_gravity": "c",
        "surface_layer": "s", "undertone_layer": "u", "key": "D minor", "tempo_bpm": 66,
        "valence": -0.4, "arousal": 0.45,
        "voices": [
            {"instrument": "muted strings", "role": "pad", "motif_of": None,
             "phrase": "muted strings hold cold, thin chords"},
            {"instrument": "solo cello", "role": "lead", "motif_of": "ebenezer_scrooge",
             "phrase": "A solo cello plays short, dry phrases in its low register."},
        ],
        "mood_words": ["bleak", "eerie", "austere"], "energy": "quietly uneasy", "texture": "sparse texture",
        "continuity": {"kept": "k", "changed": "c"}, "chapter_exclusions": [], "justification": "none",
    }
    data.update(changes)
    return data


# --- Prompt assembly and wording checks -------------------------------------


def test_assemble_follows_the_template():
    plan = ChapterPlanOutput.model_validate(plan_data())
    assert assemble(TEMPLATE, MusicBible.model_validate(BIBLE), plan) == (
        "Instrumental chamber ambient underscore in D minor, 66 BPM. "
        "A solo cello plays short, dry phrases in its low register. Muted strings hold cold, thin chords. "
        "Bleak, eerie and austere, quietly uneasy. Sparse texture. "
        "Steady energy and constant texture from the first second to the last. "
        "Intimate, close-mic'd recording in a small wooden room."
    )


def test_banned_terms_and_problems():
    terms = banned_terms(ANALYSIS)
    assert {"Ebenezer Scrooge", "Scrooge"} <= set(terms)
    assert find_problems("x", "a soft cello for scrooge", terms)
    assert find_problems("x", "soft strings without drums", [])[0].startswith("x: negation 'without'")
    assert find_problems("x", "Nothing but notes and a nocturnal hum", []) == []


def test_negative_prompt_merges_without_duplicates():
    assert negative_prompt("vocals, drums", ["Drums", "sleigh bells"], []) == "vocals, drums, sleigh bells"


@pytest.mark.parametrize(
    "replies, kept",
    [
        (["fine"], "fine"),
        (["weak", "fine"], "fine"),
        (["weak", "weak too"], "weak too"),
        (["weak", "very weak"], "weak"),  # the second try is poorer
        (["weak", "wrong"], "weak"),  # the second try is unusable
        (["wrong", "weak"], "weak"),
    ],
)
def test_a_weak_answer_is_retried_but_never_lost(replies, kept):
    class Reply(BaseModel):
        text: str

    left = iter(replies)
    llm = FakeLLM(lambda step, user, output_type: Reply(text=next(left)))
    out = complete_checked(llm, step="s", system="sys", user="ask", output_type=Reply, fix_template="$problems",
                           check=lambda o: ["wrong"] if o.text == "wrong" else [],
                           weaknesses=lambda o: ["poor"] * (2 if "very" in o.text else "weak" in o.text))  # fmt: skip
    assert out.text == kept and len(llm.calls) == len(replies)


def test_complete_checked_retries_once():
    answers = iter(["bad", "good"])
    llm = FakeLLM(lambda step, user, t: t(concept=next(answers)))
    check = lambda out: [] if out.concept == "good" else ["concept is bad"]  # noqa: E731
    from pydantic import create_model

    out_type = create_model("Out", concept=(str, ...))
    out = complete_checked(llm, step="s", system="sys", user="ask", output_type=out_type, check=check,
                           fix_template="$previous_user\n$previous_answer\n$problems")
    assert out.concept == "good"
    assert len(llm.calls) == 2
    assert llm.calls[1][2].startswith("ask\n") and "- concept is bad" in llm.calls[1][2]

    llm = FakeLLM(lambda step, user, t: t(concept="bad"))
    with pytest.raises(LLMError, match="still rejected"):
        complete_checked(llm, step="s", system="sys", user="ask", output_type=out_type, check=check,
                         fix_template="$problems")


# --- Schemas -------------------------------------------------------------------


def test_bible_schema_bounds_and_enums():
    out_type = music_bible_output_for(["ebenezer_scrooge"], tempo_min=56, tempo_max=84, arousal_ceiling=0.7)
    out_type.model_validate(BIBLE)
    for bad in (
        {"tempo_max_bpm": 120},
        {"motifs": [{**BIBLE["motifs"][0], "subject": "nobody"}]},
        {"motifs": [{**BIBLE["motifs"][0], "instrument": "tuba"}]},
        {"score_arc": [{**BIBLE["score_arc"][0], "arousal": 0.9}]},
        {"home_key": "H minor"},
    ):
        with pytest.raises(ValidationError):
            out_type.model_validate({**BIBLE, **bad})


def test_plan_schema_bounds_and_enums():
    out_type = chapter_plan_output_for(MusicBible.model_validate(BIBLE), character_ids=["ebenezer_scrooge"],
                                       arousal_ceiling=0.7)
    out_type.model_validate(plan_data())
    lead = plan_data()["voices"][1]
    for bad in (
        {"tempo_bpm": 90},
        {"voices": [lead, {**lead, "instrument": "tuba", "role": "pad"}]},
        {"voices": [lead, {**lead, "role": "lead"}]},  # two leads
        {"voices": [lead]},  # one voice only
    ):
        with pytest.raises(ValidationError):
            out_type.model_validate(plan_data(**bad))


# --- Steps -----------------------------------------------------------------------


@pytest.fixture
def with_analyses(ctx_factory, analysed):  # noqa: F811
    ctx = ctx_factory()
    run_step(s3_chapter_analysis.STEP, ctx)
    return ctx


def test_bible_needs_every_chapter_analysis(ctx_factory, analysed, monkeypatch):  # noqa: F811
    ctx = ctx_factory()
    run_step(s3_chapter_analysis.STEP, ctx_factory(chapters=[1, 2]))
    llm = FakeLLM(lambda *a: None)
    monkeypatch.setattr(s4a_music_bible, "make_llm_client", lambda cfg, costs: llm)
    with pytest.raises(PipelineError, match="missing: 3"):
        run_step(s4a_music_bible.STEP, ctx)
    assert llm.calls == []


def test_bible_step_and_retry_on_missing_chapter(with_analyses, monkeypatch):
    ctx = with_analyses
    short_arc = {**BIBLE, "score_arc": BIBLE["score_arc"][:2]}
    answers = iter([short_arc, BIBLE])
    llm = FakeLLM(lambda step, user, t: t.model_validate(next(answers)))
    monkeypatch.setattr(s4a_music_bible, "make_llm_client", lambda cfg, costs: llm)

    assert run_step(s4a_music_bible.STEP, ctx) is StepStatus.RAN
    assert len(llm.calls) == 2
    step, system, user = llm.calls[0]
    assert step == "music_bible"
    assert "## Chapter 3: CHAPTER 3" in user and "between 56 and 84 BPM" in user
    assert "one entry per chapter [1, 2, 3]" in llm.calls[1][2]
    assert s4a_music_bible.load_music_bible(ctx).style == BIBLE["style"]
    assert run_step(s4a_music_bible.STEP, ctx) is StepStatus.SKIPPED


@pytest.fixture
def with_bible(with_analyses, monkeypatch):
    s4a_music_bible.output_path(with_analyses).write_text(json.dumps(BIBLE), encoding="utf-8")
    return with_analyses


def test_plans_in_order_with_assembled_prompts(with_bible, ctx_factory, monkeypatch):  # noqa: F811
    llm = FakeLLM(lambda step, user, t: t.model_validate(plan_data()))
    monkeypatch.setattr(s4b_chapter_plans, "make_llm_client", lambda cfg, costs: llm)

    assert run_step(s4b_chapter_plans.STEP, with_bible) is StepStatus.RAN
    assert len(llm.calls) == 3
    assert "(this is the first chapter)" in llm.calls[0][2]
    assert '"dramatic_function": "f1"' in llm.calls[0][2]
    assert '"chapter": 1' in llm.calls[1][2]  # previous plan given to chapter 2

    plan = s4b_chapter_plans.load_chapter_plan(with_bible, 2)
    assert plan.prompt.startswith("Instrumental chamber ambient underscore in D minor, 66 BPM. A solo cello")
    assert plan.prompt.endswith("in a small wooden room.")
    assert plan.negative_prompt.startswith("vocals, singing") and plan.negative_prompt.endswith("sleigh bells")
    assert run_step(s4b_chapter_plans.STEP, with_bible) is StepStatus.SKIPPED


def test_plan_wording_is_sent_back(with_bible, ctx_factory, monkeypatch):  # noqa: F811
    bad = plan_data(energy="restless, for Scrooge", texture="sparse texture without sleigh bells")
    answers = iter([bad, plan_data()])
    llm = FakeLLM(lambda step, user, t: t.model_validate(next(answers)))
    monkeypatch.setattr(s4b_chapter_plans, "make_llm_client", lambda cfg, costs: llm)
    run_step(s4b_chapter_plans.STEP, ctx_factory(chapters=[1]))
    retry = llm.calls[1][2]
    assert "energy: 'Scrooge'" in retry
    assert "texture: 'sleigh bells'" in retry and "texture: negation 'without'" in retry


def test_plan_needs_previous_plan(with_bible, ctx_factory, monkeypatch):  # noqa: F811
    llm = FakeLLM(lambda *a: None)
    monkeypatch.setattr(s4b_chapter_plans, "make_llm_client", lambda cfg, costs: llm)
    with pytest.raises(PipelineError, match="missing previous plans: 2"):
        run_step(s4b_chapter_plans.STEP, ctx_factory(chapters=[3]))
    assert llm.calls == []


def test_long_prompt_is_sent_back(with_bible, ctx_factory, monkeypatch):  # noqa: F811
    long_phrase = "A solo cello plays " + "very " * 100 + "slowly."
    voices = [plan_data()["voices"][0], {**plan_data()["voices"][1], "phrase": long_phrase}]
    answers = iter([plan_data(voices=voices), plan_data()])
    llm = FakeLLM(lambda step, user, t: t.model_validate(next(answers)))
    monkeypatch.setattr(s4b_chapter_plans, "make_llm_client", lambda cfg, costs: llm)
    run_step(s4b_chapter_plans.STEP, ctx_factory(chapters=[1]))
    assert "shorten the phrases to stay under 90" in llm.calls[1][2]
