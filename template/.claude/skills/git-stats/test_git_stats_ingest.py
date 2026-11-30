import importlib.util
import subprocess
from pathlib import Path

# Load under a unique name: journal-ingest also has a module called `ingest`.
_spec = importlib.util.spec_from_file_location(
    "git_stats_ingest", Path(__file__).resolve().parent / "ingest.py"
)
ingest = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ingest)


def _commit(repo: Path, name: str, email: str, message: str) -> None:
    (repo / "f").write_text(message)
    subprocess.run(["git", "add", "f"], cwd=repo, check=True)
    subprocess.run(
        ["git", "-c", f"user.name={name}", "-c", f"user.email={email}",
         "commit", "-q", "-m", message],
        cwd=repo, check=True,
    )


def _repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    _commit(repo, "Me", "me@example.com", "by hand")
    _commit(repo, "my-bot[bot]", "1+my-bot[bot]@users.noreply.github.com", "by bot")
    return repo


def test_agent_names_match_literally(tmp_path):
    repo = _repo(tmp_path)
    found = ingest.run_git_log(repo, ["my-bot[bot]"], None, None, fixed_strings=True)
    assert [c["subject"] for c in found] == ["by bot"]


def test_bracketed_name_as_regex_misses_the_bot(tmp_path):
    # Why agents need --fixed-strings: "[bot]" is a bracket expression.
    repo = _repo(tmp_path)
    assert ingest.run_git_log(repo, ["my-bot[bot]"], None, None) == []


def test_authors_still_match_as_before(tmp_path):
    repo = _repo(tmp_path)
    found = ingest.run_git_log(repo, ["me@example.com"], None, None)
    assert [c["subject"] for c in found] == ["by hand"]
