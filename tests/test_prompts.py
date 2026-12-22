import pytest

from trame.config import ConfigError
from trame.prompts import load_prompt


def write(tmp_path, name, system, user):
    (tmp_path / f"{name}.system.md").write_text(system, encoding="utf-8")
    (tmp_path / f"{name}.user.md").write_text(user, encoding="utf-8")


def test_render_with_braces_and_dollars(tmp_path):
    write(tmp_path, "p", "You analyse $book_title.\n", 'Text:\n$text\nReturn {"a": 1}. Costs $$5.')
    system, user = load_prompt(tmp_path, "p").render(book_title="Dracula", text="{weird} $tuff")
    assert system == "You analyse Dracula."
    assert user == 'Text:\n{weird} $tuff\nReturn {"a": 1}. Costs $5.'


def test_missing_variable(tmp_path):
    write(tmp_path, "p", "x", "$text and $other")
    with pytest.raises(ConfigError, match="other"):
        load_prompt(tmp_path, "p").render(text="t")


def test_missing_file(tmp_path):
    (tmp_path / "p.system.md").write_text("x", encoding="utf-8")
    with pytest.raises(ConfigError, match="p.user.md"):
        load_prompt(tmp_path, "p")
