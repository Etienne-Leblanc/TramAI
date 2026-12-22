import tomllib
from pathlib import Path

from typer.testing import CliRunner

from trame.cli import app

REPO_CONFIG = Path(__file__).resolve().parents[1] / "config.toml"
runner = CliRunner()


def write_config(tmp_path) -> str:
    """Point the CLI at a copy of the repo config whose runs_dir is in tmp_path."""
    text = REPO_CONFIG.read_text(encoding="utf-8")
    text = text.replace('runs_dir = "runs"', f'runs_dir = "{(tmp_path / "runs").as_posix()}"')
    assert tomllib.loads(text)["paths"]["runs_dir"].endswith("runs")
    path = tmp_path / "config.toml"
    path.write_text(text, encoding="utf-8")
    return str(path)


def test_run_missing_book(tmp_path):
    result = runner.invoke(app, ["run", "--book", "nope", "--config", write_config(tmp_path)])
    assert result.exit_code == 1
    assert "Book not found" in result.output


def test_run_rejects_bad_chapters(tmp_path):
    cfg = write_config(tmp_path)
    result = runner.invoke(app, ["run", "--book", "carol", "--chapters", "5-1", "--config", cfg])
    assert result.exit_code == 1
    assert "Invalid chapter range" in result.output


def test_run_rejects_unknown_step(tmp_path):
    cfg = write_config(tmp_path)
    result = runner.invoke(app, ["run", "--book", "carol", "--steps", "nope", "--config", cfg])
    assert result.exit_code == 1
    assert "Unknown step" in result.output


def test_run_turns_the_themes_on_and_off(tmp_path, monkeypatch):
    seen = []
    monkeypatch.setattr("trame.cli.run_pipeline", lambda ctx, steps, available: seen.append(ctx.config.themes.enabled) or {})
    cfg = write_config(tmp_path)
    for option in ([], ["--themes"], ["--no-themes"]):
        assert runner.invoke(app, ["run", "--book", "carol", "--config", cfg, *option]).exit_code == 0
    assert seen == [True, True, False]


def test_run_missing_config(tmp_path):
    result = runner.invoke(app, ["run", "--book", "carol", "--config", str(tmp_path / "x.toml")])
    assert result.exit_code == 1
    assert "Config file not found" in result.output



def test_llm_check_with_fake_client(tmp_path, monkeypatch):
    from trame import cli
    from trame.costs import CostEntry

    cfg = tmp_path / "config.toml"
    cfg.write_text(
        REPO_CONFIG.read_text(encoding="utf-8")
        .replace('runs_dir = "runs"', f'runs_dir = "{(tmp_path / "runs").as_posix()}"')
        .replace('prompts_dir = "prompts"', f'prompts_dir = "{(REPO_CONFIG.parent / "prompts").as_posix()}"'),
        encoding="utf-8",
    )

    class FakeClient:
        def __init__(self, costs):
            self.costs = costs
            self.users = []

        def complete(self, *, step, system, user, output_type):
            self.users.append(user)
            self.costs.record(CostEntry(step=step, kind="llm", model="fake", input_tokens=10, output_tokens=5, cost_usd=0.0001))
            return output_type(mood="dark", reason="Death.")

    made = []
    monkeypatch.setattr(cli, "make_llm_client", lambda config, costs: made.append(FakeClient(costs)) or made[-1])

    result = runner.invoke(app, ["llm-check", "--config", str(cfg)], input="n\n")
    assert result.exit_code == 1 and made == []

    result = runner.invoke(app, ["llm-check", "--yes", "--config", str(cfg)])
    assert result.exit_code == 0, result.output
    assert "Marley was dead" in made[0].users[0]
    assert "mood: dark" in result.output
    assert "cost: $0.000100" in result.output
