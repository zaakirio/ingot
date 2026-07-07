import subprocess
from pathlib import Path

import pytest

from ingot import config

FIXTURES = Path(__file__).parent / "fixtures"


def git(repo: Path, *args: str, env: dict | None = None) -> None:
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, env=env)


def commit(repo: Path, message: str, when: str, files: dict[str, str]) -> None:
    import os

    for rel, content in files.items():
        path = repo / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    git(repo, "add", "-A")
    env = os.environ | {"GIT_AUTHOR_DATE": when, "GIT_COMMITTER_DATE": when}
    git(repo, "commit", "-m", message, env=env)


@pytest.fixture
def demo_repo(tmp_path: Path) -> Path:
    """A git repo with source, test, docs commits and one revert."""
    import os

    repo = tmp_path / "demo"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    git(repo, "config", "user.name", "Alice")
    git(repo, "config", "user.email", "alice@example.com")
    commit(
        repo,
        "Add parser",
        "2026-07-01T10:00:00+00:00",
        {"src/parser.py": "def parse():\n    return 1\n" * 5},
    )
    commit(
        repo,
        "Add parser tests",
        "2026-07-01T12:00:00+00:00",
        {"tests/test_parser.py": "def test_parse():\n    assert True\n"},
    )
    commit(
        repo,
        "Document the parser",
        "2026-07-02T09:00:00+00:00",
        {"docs/parser.md": "# Parser\n", "README.md": "readme\n"},
    )
    bad = repo / "src" / "bad.py"
    commit(repo, "Add bad idea", "2026-07-03T09:00:00+00:00", {"src/bad.py": "broken = True\n"})
    sha = subprocess.run(
        ["git", "-C", str(repo), "rev-parse", "HEAD"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    env = os.environ | {
        "GIT_AUTHOR_DATE": "2026-07-03T11:00:00+00:00",
        "GIT_COMMITTER_DATE": "2026-07-03T11:00:00+00:00",
    }
    git(repo, "revert", "--no-edit", sha, env=env)
    assert not bad.exists()
    repo.joinpath(".revert_target").write_text(sha)
    return repo


def make_config(repos: list[config.Repo] | None = None, window: str = "day") -> config.Config:
    return config.Config(
        sources=[],
        repos=repos or [config.Repo(path="/Users/alice/Development/demo", name="demo")],
        window=window,
        pricing={
            "claude-sonnet-4-6": config.ModelPrice(
                input=3.0, output=15.0, cache_read=0.30, cache_write=3.75
            ),
            "claude-opus-4-8": config.ModelPrice(
                input=5.0, output=25.0, cache_read=0.50, cache_write=6.25
            ),
        },
    )
