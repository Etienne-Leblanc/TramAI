"""Prompt files: prompts/<name>.system.md and prompts/<name>.user.md.

Variables use string.Template syntax ($name or ${name}), so braces in book
text or JSON examples need no escaping. A literal dollar sign is written $$.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from string import Template

from trame.config import ConfigError


@dataclass(frozen=True)
class Prompt:
    name: str
    system: str
    user_template: str

    def render(self, **variables: object) -> tuple[str, str]:
        """Return (system, user). Every variable of the template must be given."""
        try:
            system = Template(self.system).substitute(variables)
            user = Template(self.user_template).substitute(variables)
        except KeyError as e:
            raise ConfigError(f"Prompt '{self.name}' needs variable {e.args[0]!r}") from None
        return system, user


def load_prompt(prompts_dir: Path, name: str) -> Prompt:
    paths = [prompts_dir / f"{name}.system.md", prompts_dir / f"{name}.user.md"]
    missing = [str(p) for p in paths if not p.is_file()]
    if missing:
        raise ConfigError(f"Missing prompt file(s): {', '.join(missing)}")
    system, user = (p.read_text(encoding="utf-8").strip() for p in paths)
    return Prompt(name, system, user)


def load_text(prompts_dir: Path, name: str) -> str:
    """A single-file template: prompts/<name>.txt (e.g. the music prompt template)."""
    path = prompts_dir / f"{name}.txt"
    if not path.is_file():
        raise ConfigError(f"Missing prompt file: {path}")
    return path.read_text(encoding="utf-8").strip()
