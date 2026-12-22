"""Pydantic models of the pipeline outputs."""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, Field, create_model, field_validator, model_validator


class Chapter(BaseModel):
    number: int = Field(ge=1)  # 1-based position in the book
    heading: str  # heading line as it appears in the text, e.g. "STAVE I:  MARLEY'S GHOST"
    title: str  # title part of the heading, may be empty
    part: str | None = None  # enclosing "BOOK I" / "PART II" heading, if any
    word_count: int = Field(ge=0)
    file: str  # path of the chapter text, relative to runs/<book_id>/


class ChapterIndex(BaseModel):
    book_id: str
    source: str  # input file the chapters were cut from
    title: str | None = None  # from the Gutenberg header, if any
    author: str | None = None
    chapters: list[Chapter] = Field(min_length=1)
    warnings: list[str] = Field(default_factory=list)  # numbering gaps, short chapters...
    segmentation: Literal["headings", "contents", "arbiter"] = "headings"  # what the chapters follow
    doubts: list[str] = Field(default_factory=list)  # why the code was unsure (then the arbiter was asked)
    arbiter: Literal["kept", "replaced", "failed"] | None = None  # the arbiter's verdict, if it was asked

    def get(self, number: int) -> Chapter:
        for chapter in self.chapters:
            if chapter.number == number:
                return chapter
        raise KeyError(f"No chapter {number}")


# --- Step 2a: chapter summaries -------------------------------------------


class SegmentArbiterOutput(BaseModel):
    """What the model returns when it checks the division of a book into units."""

    structure: str = Field(
        description="One to three sentences: how the book is organized, and which level of headings gives the units."
    )
    decision: Literal["keep", "replace"] = Field(description="Keep the proposed division, or replace it.")
    unit_starts: list[int] = Field(
        description="When replacing: the ids of the skeleton lines that start each unit, in increasing order. "
        "When keeping: an empty list."
    )


class ChapterSummaryOutput(BaseModel):
    """What the model returns for one chapter."""

    summary: str = Field(description="3 to 6 sentences: what happens in this chapter, in order.")
    key_events: list[str] = Field(description="3 to 8 key events of the chapter, in order, one short sentence each.")
    characters: list[str] = Field(
        description="Characters who appear or speak in the chapter (not those only mentioned), named as in the text."
    )
    settings: list[str] = Field(description="Places where the chapter takes place.")


class ChapterSummary(ChapterSummaryOutput):
    """Saved summary: the model output plus the chapter it belongs to."""

    chapter: int = Field(ge=1)


# --- Step 2b: book analysis --------------------------------------------------

_CHARACTER_ID = re.compile(r"^[a-z][a-z0-9_]*$")


class Character(BaseModel):
    id: str = Field(description="Stable identifier: the full name in lowercase snake_case, e.g. ebenezer_scrooge.")
    name: str = Field(description="Full name as used in the book.")
    aliases: list[str] = Field(description="Other names and forms used for this character in the text.")
    role: str = Field(description="Narrative role, e.g. protagonist, antagonist, mentor, supporting, minor.")
    description: str = Field(description="One sentence: who they are and what they bring to the story.")

    @field_validator("id")
    @classmethod
    def _id_format(cls, v: str) -> str:
        if not _CHARACTER_ID.match(v):
            raise ValueError(f"character id {v!r} must be lowercase snake_case")
        return v


class BookAnalysis(BaseModel):
    title: str
    author: str
    genre: str = Field(description="Short phrase, e.g. 'ghost story, moral fable'.")
    era: str = Field(description="Where and when the story takes place, e.g. 'London, 1840s'.")
    settings: list[str] = Field(description="Main places of the story.")
    tone: str = Field(description="A few adjectives describing the overall tone.")
    global_arc: str = Field(description="2 to 3 sentences: the narrative and emotional arc of the whole book.")
    characters: list[Character] = Field(description="Characters who matter to the story, most important first.")

    @model_validator(mode="after")
    def _unique_ids(self) -> BookAnalysis:
        ids = [c.id for c in self.characters]
        duplicates = sorted({i for i in ids if ids.count(i) > 1})
        if duplicates:
            raise ValueError(f"duplicate character ids: {', '.join(duplicates)}")
        return self


# --- Step 3: chapter analysis ------------------------------------------------


class CharacterPresence(BaseModel):
    id: str = Field(description="Character id from the book analysis.")
    importance: float = Field(ge=0, le=1, description="1 = drives the chapter, 0.2 = brief appearance.")


class ChapterAnalysisOutput(BaseModel):
    """What the model returns for one chapter."""

    arc_role: str = Field(
        description="Role of the chapter in the book's arc, e.g. 'exposition', 'rising action', "
        "'turning point', 'climax', 'resolution'."
    )
    link_to_previous: str = Field(
        description="One sentence on how this chapter follows from the previous one; 'none' for the first chapter."
    )
    surface_mood: list[str] = Field(
        min_length=1, max_length=3, description="1 to 3 words: the mood lived in this chapter itself."
    )
    narrative_undertone: str = Field(
        description="How the rest of the book colours this chapter, without revealing any future event."
    )
    tension: float = Field(ge=0, le=1, description="Dramatic tension of the chapter, 0 = serene, 1 = peak.")
    intra_chapter_arc: str = Field(description="How the mood evolves within the chapter, in one short sentence.")
    setting: str = Field(description="Main place and time of day.")
    narrative_pace: str = Field(description="E.g. 'slow, dialogue-driven' or 'fast, action-driven'.")
    characters_present: list[CharacterPresence] = Field(
        description="Characters from the book analysis who appear in the chapter, most important first."
    )

    @model_validator(mode="after")
    def _unique_characters(self) -> ChapterAnalysisOutput:
        ids = [c.id for c in self.characters_present]
        duplicates = sorted({i for i in ids if ids.count(i) > 1})
        if duplicates:
            raise ValueError(f"character listed twice: {', '.join(duplicates)}")
        return self


class ChapterAnalysis(ChapterAnalysisOutput):
    """Saved analysis: the model output plus the chapter position."""

    chapter: int = Field(ge=1)
    chapter_count: int = Field(ge=1)


def chapter_analysis_output_for(character_ids: list[str]) -> type[ChapterAnalysisOutput]:
    """ChapterAnalysisOutput whose character ids are restricted to this book's characters.

    The restriction becomes an enum in the JSON schema, so structured outputs
    cannot produce an unknown id.
    """
    if not character_ids:
        return ChapterAnalysisOutput
    known = Literal[tuple(character_ids)]  # type: ignore[valid-type]
    presence = create_model(
        "CharacterPresence",
        __base__=CharacterPresence,
        id=(known, Field(description="Character id from the book analysis.")),
    )
    return create_model(
        "ChapterAnalysisOutput",
        __base__=ChapterAnalysisOutput,
        characters_present=(
            list[presence],  # type: ignore[valid-type]
            Field(description="Characters from the book analysis who appear in the chapter, most important first."),
        ),
    )


# --- Step 4a: music bible ----------------------------------------------------

KEYS = (
    "C major", "G major", "D major", "A major", "E major", "B major", "F-sharp major",
    "D-flat major", "A-flat major", "E-flat major", "B-flat major", "F major",
    "A minor", "E minor", "B minor", "F-sharp minor", "C-sharp minor", "G-sharp minor",
    "E-flat minor", "B-flat minor", "F minor", "C minor", "G minor", "D minor",
)
Key = Literal[KEYS]  # type: ignore[valid-type]


class Motif(BaseModel):
    """A timbral leitmotif: one instrument stands for one character all through the book."""

    subject: str = Field(description="Character id from the book analysis.")
    instrument: str = Field(description="Instrument from the palette that stands for this character.")
    sound: str = Field(description="Register and way of playing, in a few musical words.")
    transformation: str = Field(
        description="How this instrument's register, articulation and surroundings evolve across the book, "
        "following the character's arc."
    )


class ScoreArcEntry(BaseModel):
    chapter: int = Field(ge=1)
    dramatic_function: str = Field(
        description="One sentence: what the music must do for the reader during this chapter, and from whose "
        "point of view."
    )
    valence: float = Field(ge=-1, le=1, description="Emotional valence of the cue, -1 = darkest, 1 = brightest.")
    arousal: float = Field(ge=0, le=1, description="Energy of the cue, normalised over the whole book.")
    key: Key = Field(description="Key of the cue, following the tonal plan.")


class MusicBibleOutput(BaseModel):
    """What the model returns for the whole book."""

    concept: str = Field(description="2 to 3 sentences: the sound world of the score and what it represents.")
    point_of_view: str = Field(description="Whose inner world the music voices, in a few words.")
    style: str = Field(description="Genre phrase that opens every prompt, 3 to 6 words, e.g. 'Instrumental chamber ambient underscore'.")
    production: str = Field(
        description="One phrase on the recording space and sound, ending every prompt, e.g. 'Intimate, close-mic'd "
        "chamber recording in a small wooden room, soft natural reverb, warm analog tape tone'."
    )
    palette: list[str] = Field(
        min_length=4, max_length=8, description="The ensemble of the whole score: 4 to 8 instruments, as written in prompts."
    )
    harmonic_language: str = Field(description="One sentence: modes, consonance, where dissonance is allowed.")
    home_key: Key
    tempo_min_bpm: int = Field(description="Slowest tempo of the score.")
    tempo_max_bpm: int = Field(description="Fastest tempo of the score.")
    motifs: list[Motif] = Field(
        min_length=1, max_length=6, description="One timbral leitmotif per main character, most important first."
    )
    exclusions: list[str] = Field(
        description="Sounds and words that would pull the music toward a cliché of the book's setting, genre or "
        "season, e.g. 'sleigh bells'. They are kept out of every prompt and added to the negative prompt."
    )
    score_arc: list[ScoreArcEntry] = Field(description="One entry per chapter, in order.")

    @model_validator(mode="after")
    def _consistent(self) -> MusicBibleOutput:
        if self.tempo_min_bpm >= self.tempo_max_bpm:
            raise ValueError("tempo_min_bpm must be lower than tempo_max_bpm")
        outside = sorted({m.instrument for m in self.motifs} - set(self.palette))
        if outside:
            raise ValueError(f"motif instruments not in the palette: {', '.join(outside)}")
        subjects = [m.subject for m in self.motifs]
        if len(set(subjects)) != len(subjects):
            raise ValueError("a character has two motifs")
        chapters = [e.chapter for e in self.score_arc]
        if chapters != sorted(set(chapters)):
            raise ValueError("score_arc must list each chapter once, in order")
        return self

    def arc_for(self, chapter: int) -> ScoreArcEntry:
        for entry in self.score_arc:
            if entry.chapter == chapter:
                return entry
        raise KeyError(f"No score_arc entry for chapter {chapter}")


class MusicBible(MusicBibleOutput):
    """Saved bible (same fields as the model output)."""


def music_bible_output_for(
    character_ids: list[str], *, tempo_min: int, tempo_max: int, arousal_ceiling: float
) -> type[MusicBibleOutput]:
    """MusicBibleOutput restricted to this book's characters and to the configured bounds."""
    motif_fields: dict = {}
    if character_ids:
        motif_fields["subject"] = (Literal[tuple(character_ids)], Field(description="Character id from the book analysis."))  # type: ignore[valid-type]
    motif = create_model("Motif", __base__=Motif, **motif_fields)
    arc = create_model(
        "ScoreArcEntry",
        __base__=ScoreArcEntry,
        arousal=(float, Field(ge=0, le=arousal_ceiling, description=f"Energy of the cue, normalised over the whole book, 0 to {arousal_ceiling}.")),
    )
    return create_model(
        "MusicBibleOutput",
        __base__=MusicBibleOutput,
        tempo_min_bpm=(int, Field(ge=tempo_min, le=tempo_max, description="Slowest tempo of the score.")),
        tempo_max_bpm=(int, Field(ge=tempo_min, le=tempo_max, description="Fastest tempo of the score.")),
        motifs=(list[motif], Field(min_length=1, max_length=6, description="One timbral leitmotif per main character, most important first.")),  # type: ignore[valid-type]
        score_arc=(list[arc], Field(description="One entry per chapter, in order.")),  # type: ignore[valid-type]
    )


# --- Step 4b: chapter plans --------------------------------------------------

Role = Literal["lead", "counterline", "pad", "drone", "pulse", "color"]


class Voice(BaseModel):
    instrument: str = Field(description="Instrument from the bible palette.")
    role: Role
    motif_of: str | None = Field(description="Character id whose motif this voice carries, or null.")
    phrase: str = Field(
        description="One sentence in plain musical English: what this instrument plays, in which register and how, "
        "e.g. 'A solo cello plays short, dry, hesitant phrases in its low register.'"
    )


class Continuity(BaseModel):
    kept: str = Field(description="What stays from the previous chapter's cue.")
    changed: str = Field(description="The one or two things that change, and why.")


class ChapterPlanOutput(BaseModel):
    """What the model returns for one chapter. Fields are in the order the composer decides them."""

    dramatic_function: str = Field(description="What the music must do for the reader in this chapter.")
    point_of_view: str = Field(description="Whose perspective the music voices in this chapter.")
    center_of_gravity: str = Field(
        description="The one emotional state the loop holds, since a loop cannot follow the chapter's arc."
    )
    surface_layer: str = Field(description="Foreground: how the surface mood is rendered.")
    undertone_layer: str = Field(description="Background: the discreet colour that carries the undertone.")
    key: Key
    tempo_bpm: int
    valence: float = Field(ge=-1, le=1)
    arousal: float = Field(ge=0, le=1)
    voices: list[Voice] = Field(min_length=2, max_length=4, description="2 to 4 voices, exactly one lead, lead first.")
    mood_words: list[str] = Field(min_length=2, max_length=3, description="2 or 3 mood adjectives, e.g. 'bleak', 'eerie'.")
    energy: str = Field(description="A few words of restrained energy, e.g. 'quietly uneasy' or 'lively but unhurried'.")
    texture: str = Field(description="Density and motion in a few words, e.g. 'sparse, floating texture'.")
    continuity: Continuity
    chapter_exclusions: list[str] = Field(description="Extra sounds to keep out of this chapter's cue; may be empty.")
    justification: str = Field(description="Why this plan departs from the bible's arc entry, or 'none'.")

    @model_validator(mode="after")
    def _one_lead(self) -> ChapterPlanOutput:
        leads = [v for v in self.voices if v.role == "lead"]
        if len(leads) != 1:
            raise ValueError(f"exactly one lead voice expected, got {len(leads)}")
        return self


class ChapterPlan(ChapterPlanOutput):
    """Saved plan: the model output, the chapter, and the prompts assembled by code."""

    chapter: int = Field(ge=1)
    prompt: str
    negative_prompt: str


def chapter_plan_output_for(
    bible: MusicBible, *, character_ids: list[str], arousal_ceiling: float
) -> type[ChapterPlanOutput]:
    """ChapterPlanOutput restricted to the bible's palette, motifs and tempo range."""
    instrument = Literal[tuple(bible.palette)]  # type: ignore[valid-type]
    subjects = [m.subject for m in bible.motifs if m.subject in character_ids] or character_ids
    motif_of = (Literal[tuple(subjects)] | None) if subjects else (str | None)  # type: ignore[valid-type]
    voice = create_model(
        "Voice",
        __base__=Voice,
        instrument=(instrument, Field(description="Instrument from the bible palette.")),
        motif_of=(motif_of, Field(description="Character id whose motif this voice carries, or null.")),
    )
    return create_model(
        "ChapterPlanOutput",
        __base__=ChapterPlanOutput,
        tempo_bpm=(int, Field(ge=bible.tempo_min_bpm, le=bible.tempo_max_bpm)),
        arousal=(float, Field(ge=0, le=arousal_ceiling)),
        voices=(list[voice], Field(min_length=2, max_length=4, description="2 to 4 voices, exactly one lead, lead first.")),  # type: ignore[valid-type]
    )


# --- Step 4c: melodic themes --------------------------------------------------

MAIN_THEME = "main_theme"  # id of the main theme, next to the motif ids
MotifKind = Literal["character", "group", "place", "object", "idea"]


class MelodyNote(BaseModel):
    """A note written as a scale degree: the code sets it in the key and mode of each chapter."""

    degree: int = Field(ge=0, le=7, description="Scale degree, 1 = tonic to 7; 0 = rest.")
    octave: int = Field(
        ge=-1, le=1, description="0 = the octave that starts on the tonic, -1 = the one below, 1 = the one above."
    )
    alter: int = Field(ge=-1, le=1, description="Chromatic alteration in semitones: -1, 0 (in the scale) or 1.")
    beats: float = Field(description="Length in beats (quarter notes).")


ChordQuality = Literal[
    "diatonic", "major", "minor", "diminished", "augmented", "sus2", "sus4", "open_fifth", "added_ninth",
    "major_seventh", "minor_seventh", "dominant_seventh", "half_diminished", "minor_major_seventh",
]  # fmt: skip


class Chord(BaseModel):
    degree: int = Field(ge=1, le=7, description="Scale degree of the root.")
    alter: int = Field(ge=-1, le=1, description="Chromatic alteration of the root in semitones, usually 0.")
    quality: ChordQuality = Field(description="'diatonic' = the plain triad of the scale on this degree.")
    bass: int = Field(ge=0, le=7, description="Scale degree in the bass; 0 = the root of the chord.")
    beats: float = Field(description="Length in whole beats.")


class Melody(BaseModel):
    character: str = Field(description="One sentence: its contour, its rhythmic cell and what makes it recognisable.")
    chords: list[Chord] = Field(min_length=1, description="The harmony; its lengths fill exactly the bars.")
    notes: list[MelodyNote] = Field(min_length=1, description="The melody; its lengths fill exactly the bars.")


class MainTheme(BaseModel):
    meaning: str = Field(description="One sentence: what the theme stands for in the whole book.")
    instrument: str = Field(description="Instrument from the palette that carries it.")
    melody: Melody
    evolution: str = Field(description="How the theme is transformed across the book, following what it stands for.")


class StoryMotif(BaseModel):
    """A short melody that stands for something significant and recurring in the story."""

    id: str = Field(description="Lowercase snake_case. For a character: its id from the book analysis.")
    name: str = Field(description="What the motif stands for, as a reader would name it.")
    kind: MotifKind
    meaning: str = Field(description="One sentence: why it matters in the story, and where it comes back.")
    instrument: str = Field(description="Instrument from the palette that carries it.")
    melody: Melody
    evolution: str = Field(description="How the motif is transformed across the book, following what it stands for.")

    @field_validator("id")
    @classmethod
    def _id_format(cls, v: str) -> str:
        if not _CHARACTER_ID.match(v):
            raise ValueError(f"motif id {v!r} must be lowercase snake_case")
        return v


class MelodyUse(BaseModel):
    melody: str = Field(description=f"'{MAIN_THEME}' or a motif id.")
    reason: str = Field(description="One short sentence: what is present in this chapter that calls for this melody.")
    direction: str = Field(
        description="One sentence for the arranger: the state this element is in, and how the melody should show it."
    )


class ChapterThemes(BaseModel):
    chapter: int = Field(ge=1)
    uses: list[MelodyUse] = Field(min_length=1, max_length=3, description="1 to 3 melodies, most important first.")


class ThemesOutput(BaseModel):
    """What the model returns: the melodies of the whole score, and where each one is heard."""

    selection: str = Field(description="2 to 3 sentences: what in this story deserves a motif, and why.")
    main_theme: MainTheme
    motifs: list[StoryMotif] = Field(description="One motif per significant element, most important first.")
    chapters: list[ChapterThemes] = Field(description="One entry per chapter, in order.")

    @model_validator(mode="after")
    def _unique_motifs(self) -> ThemesOutput:
        ids = [MAIN_THEME, *(m.id for m in self.motifs)]
        duplicates = sorted({i for i in ids if ids.count(i) > 1})
        if duplicates:
            raise ValueError(f"duplicate motif ids: {', '.join(duplicates)}")
        return self


class Themes(ThemesOutput):
    """Saved themes (same fields as the model output)."""

    def melody(self, melody_id: str) -> tuple[Melody, str]:
        """A melody and its instrument."""
        if melody_id == MAIN_THEME:
            return self.main_theme.melody, self.main_theme.instrument
        for motif in self.motifs:
            if motif.id == melody_id:
                return motif.melody, motif.instrument
        raise KeyError(f"No melody '{melody_id}'")


def themes_output_for(palette: list[str]) -> type[ThemesOutput]:
    """ThemesOutput whose instruments are restricted to the bible's palette."""
    instrument = (Literal[tuple(palette)], Field(description="Instrument from the palette that carries it."))  # type: ignore[valid-type]
    main_theme = create_model("MainTheme", __base__=MainTheme, instrument=instrument)
    motif = create_model("StoryMotif", __base__=StoryMotif, instrument=instrument)
    return create_model(
        "ThemesOutput",
        __base__=ThemesOutput,
        main_theme=(main_theme, ...),
        motifs=(list[motif], Field(description="One motif per significant element, most important first.")),  # type: ignore[valid-type]
    )


# --- Step 4d: variations of the themes, chapter by chapter ---------------------

# See docs/recherche-transformation-thematique.md.
Technique = Literal[
    "plain_statement",
    # harmony
    "change_of_mode", "reharmonization", "harmonic_corruption", "pedal_point",
    # melody
    "altered_notes", "ornamentation", "simplification", "truncation", "fragmentation", "sequence", "extension",
    "inversion",
    # rhythm
    "augmentation", "diminution", "rhythmic_change", "broken_with_rests", "change_of_metre",
    # texture and style
    "change_of_register", "change_of_instrument", "change_of_accompaniment", "change_of_articulation",
]  # fmt: skip
Articulation = Literal["legato", "tenuto", "detached", "staccato"]
AccompanimentPattern = Literal[
    "none", "sustained", "hymn", "arpeggio", "pulse", "staccato", "ostinato", "tremolo", "drone"
]


class Accompaniment(BaseModel):
    pattern: AccompanimentPattern
    instrument: str = Field(description="Instrument from the palette that plays it.")


class ThemeVariation(BaseModel):
    """One melody rewritten for one chapter."""

    melody: str = Field(description="Id of the melody being varied.")
    state: str = Field(description="One sentence: the state of what it stands for in this chapter.")
    style: str = Field(description="The new style in 3 to 8 words, e.g. 'light, skipping dance in a high register'.")
    kept: str = Field(description="What stays from the original so that the ear recognises it: contour, rhythm, opening...")
    techniques: list[Technique] = Field(min_length=1, max_length=6, description="The techniques really used.")
    instrument: str = Field(description="Instrument from the palette that carries the melody.")
    articulation: Articulation
    accompaniment: Accompaniment
    chords: list[Chord] = Field(min_length=1, description="The harmony; its lengths fill exactly the bars.")
    notes: list[MelodyNote] = Field(min_length=1, description="The rewritten melody; its lengths fill exactly the bars.")


class ChapterVariationsOutput(BaseModel):
    """What the model returns for one chapter."""

    reading: str = Field(description="1 to 2 sentences: the one emotional state of the loop, and how the melodies serve it.")
    beats_per_bar: Literal[3, 4] = Field(description="Metre of the whole chapter.")
    variations: list[ThemeVariation] = Field(min_length=1, max_length=3)


class ChapterVariations(ChapterVariationsOutput):
    """Saved variations: the model output plus the chapter, its key and its tempo."""

    chapter: int = Field(ge=1)
    key: Key
    tempo_bpm: float


def chapter_variations_output_for(palette: list[str], melody_ids: list[str]) -> type[ChapterVariationsOutput]:
    """ChapterVariationsOutput restricted to the palette and to the melodies of the chapter."""
    instrument = Literal[tuple(palette)]  # type: ignore[valid-type]
    accompaniment = create_model(
        "Accompaniment",
        __base__=Accompaniment,
        instrument=(instrument, Field(description="Instrument from the palette that plays it.")),
    )
    variation = create_model(
        "ThemeVariation",
        __base__=ThemeVariation,
        melody=(Literal[tuple(melody_ids)], Field(description="Id of the melody being varied.")),  # type: ignore[valid-type]
        instrument=(instrument, Field(description="Instrument from the palette that carries the melody.")),
        accompaniment=(accompaniment, ...),
    )
    return create_model(
        "ChapterVariationsOutput",
        __base__=ChapterVariationsOutput,
        variations=(list[variation], Field(min_length=1, max_length=3)),  # type: ignore[valid-type]
    )


# --- Steps 5 and 6: audio --------------------------------------------------


class SoloTake(BaseModel):
    """One passage played once in a solo track (step 4e)."""

    passage: str  # Passage.key
    chapter: int
    melody: str
    part: Literal["lead", "backing"]
    take: int
    start_s: float
    length_s: float
    heard: float | None  # share of the written notes; None for an accompaniment
    harmony: float  # chroma similarity with what was asked


class SoloTrack(BaseModel):
    """Saved next to theme_solos/<instrument>_N.wav."""

    instrument: str
    prompt: str
    noise: float
    seed: int | None
    duration_s: float
    cost_usd: float
    takes: list[SoloTake]


class GuideLine(BaseModel):
    """Which audio plays one line of a chapter's guide."""

    melody: str
    part: Literal["lead", "backing"]
    instrument: str
    solo: str | None  # file name of the solo track; None = our synth (pads)
    take: int | None = None
    heard: float | None = None
    harmony: float | None = None


class ThemeGuide(BaseModel):
    """Saved next to theme_guides/chapter_NN.wav: the audio the final track starts from."""

    chapter: int = Field(ge=1)
    beats_per_bar: int
    bars: int  # in the loop
    cycles: int  # times the melodies are heard in the loop
    start_s: float  # where the loop starts in the track
    loop_s: float
    duration_s: float
    lines: list[GuideLine]


class GeneratedTrack(BaseModel):
    """Saved next to audio/chapter_NN.wav: what was asked and what was paid."""

    chapter: int = Field(ge=1)
    prompt: str
    negative_prompt: str
    requested_bpm: int
    requested_duration_s: float
    requested_seed: int | None
    seed: int | None
    model: str
    generation_time_s: float
    cost_usd: float
    guide: ThemeGuide | None = None  # None: made without melodic themes
    guide_noise: float | None = None


class LoopInfo(BaseModel):
    """Saved next to loops/chapter_NN.wav: how the loop was cut."""

    chapter: int = Field(ge=1)
    source: str
    bpm: float  # requested tempo, used for the cut
    detected_bpm: float  # librosa, folded to the octave of the requested tempo; for information
    beats_per_bar: int
    bars: int
    start_s: float
    duration_s: float
    crossfade_s: float
    trim_end_s: float | None = None  # skipped at the end of the track (None in older loops)
    snapped_to_beat: bool
    sample_rate: int
    channels: int
    melody_heard: float | None = None  # share of the notes of the themes found in the loop
    melody_chance: float | None = None  # the same count at wrong moments
