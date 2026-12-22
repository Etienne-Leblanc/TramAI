"""Music prompt assembly and wording checks (steps 4a and 4b).

Claude fills short musical fields; the code assembles them in the order
recommended for Stable Audio 3 (genre, instruments, mood, arrangement,
production) with a template from prompts/. See docs/recherche-prompts-musicaux.md.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from string import Template

from trame.schemas import BookAnalysis, ChapterPlanOutput, MusicBible

# Negation tends to summon what it names in text-to-music models.
_NEGATION = re.compile(r"\b(no|not|without|never|nor|none)\b|n't\b", re.IGNORECASE)
_ARTICLE = re.compile(r"^(the|a|an|old|little|mr\.?|mrs\.?|miss)\s+", re.IGNORECASE)


def banned_terms(book: BookAnalysis) -> list[str]:
    """Character names and aliases: story words that must stay out of music prompts."""
    terms: list[str] = []
    for character in book.characters:
        for name in [character.name, *character.aliases]:
            name = name.strip()
            terms.append(name)
            short = _ARTICLE.sub("", name)
            if short and short != name:
                terms.append(short)
    return _unique(terms)


def find_problems(field: str, text: str, banned: Iterable[str]) -> list[str]:
    """Wording problems of one prompt fragment: story words and negations."""
    problems = []
    for term in banned:
        if term and re.search(rf"(?<!\w){re.escape(term)}(?!\w)", text, re.IGNORECASE):
            problems.append(f"{field}: '{term}' is a story word or an excluded sound; describe only the music")
    if match := _NEGATION.search(text):
        problems.append(f"{field}: negation '{match.group(0)}'; describe what is heard instead")
    return problems


def plan_problems(plan: ChapterPlanOutput, banned: Iterable[str]) -> list[str]:
    banned = list(banned)
    fragments = [(f"voices[{i}].phrase", v.phrase) for i, v in enumerate(plan.voices)]
    fragments += [("mood_words", ", ".join(plan.mood_words)), ("energy", plan.energy), ("texture", plan.texture)]
    return [p for field, text in fragments for p in find_problems(field, text, banned)]


def sentence(text: str) -> str:
    text = text.strip().rstrip(".").strip()
    return text[:1].upper() + text[1:] + "."


def join_words(words: list[str]) -> str:
    words = [w.strip() for w in words]
    return words[0] if len(words) == 1 else ", ".join(words[:-1]) + " and " + words[-1]


def assemble(template: str, bible: MusicBible, plan: ChapterPlanOutput) -> str:
    """The text-to-audio prompt of one chapter."""
    voices = sorted(plan.voices, key=lambda v: v.role != "lead")  # lead first, order otherwise kept
    style = bible.style.strip().rstrip(".")
    text = Template(template.strip()).substitute(
        style=style[:1].upper() + style[1:],
        key=plan.key,
        tempo=plan.tempo_bpm,
        voices=" ".join(sentence(v.phrase) for v in voices),
        mood=sentence(f"{join_words(plan.mood_words)}, {plan.energy.strip()}"),
        texture=sentence(plan.texture),
        production=sentence(bible.production),
    )
    return " ".join(text.split())


def negative_prompt(base: str, *extras: Iterable[str]) -> str:
    terms = [t.strip() for t in base.split(",")]
    for group in extras:
        terms.extend(t.strip() for t in group)
    return ", ".join(_unique(t for t in terms if t))


def word_count(text: str) -> int:
    return len(text.split())


def _unique(items: Iterable[str]) -> list[str]:
    seen: set[str] = set()
    result = []
    for item in items:
        if item.lower() not in seen:
            seen.add(item.lower())
            result.append(item)
    return result
