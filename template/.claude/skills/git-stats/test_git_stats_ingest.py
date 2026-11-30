import importlib.util
import sqlite3
import subprocess
from pathlib import Path

# Load under a unique name: journal-ingest also has a module called `ingest`.
_spec = importlib.util.spec_from_file_location(
    "git_stats_ingest", Path(__file__).resolve().parent / "ingest.py"
)
ingest = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ingest)
import vault_config  # noqa: E402  (on sys.path once ingest is loaded)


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


def test_agent_email_matches_ignoring_case(tmp_path):
    repo = _repo(tmp_path)
    found = ingest.run_git_log(
        repo, ["1+MY-BOT[bot]@users.noreply.github.com"], None, None,
        fixed_strings=True, ignore_case=True,
    )
    assert [c["subject"] for c in found] == ["by bot"]


def test_bracketed_name_as_regex_misses_the_bot(tmp_path):
    # Why agents need --fixed-strings: "[bot]" is a bracket expression.
    repo = _repo(tmp_path)
    assert ingest.run_git_log(repo, ["my-bot[bot]"], None, None) == []


def test_authors_still_match_as_before(tmp_path):
    repo = _repo(tmp_path)
    found = ingest.run_git_log(repo, ["me@example.com"], None, None)
    assert [c["subject"] for c in found] == ["by hand"]


def test_scope_agents_keep_only_exact_matches(tmp_path, monkeypatch):
    repo = _repo(tmp_path)
    _commit(repo, "not-my-bot[bot]", "2+x@users.noreply.github.com", "by lookalike")
    db = tmp_path / "git-commits.db"
    toml = tmp_path / "vault.toml"
    toml.write_text(
        '[vault]\nname = "A"\n\n[sources.git]\nenabled = true\n\n'
        f'[[sources.git.scopes]]\npath = "{tmp_path}"\nauthors = []\n'
        'agents = ["my-bot[bot]", ""]\n'
    )
    monkeypatch.setenv(vault_config.ENV_VAR, str(toml))
    vault_config.clear_cache()
    monkeypatch.setattr(ingest, "git_commits_db_path", lambda: db)
    monkeypatch.setattr(ingest, "assert_writable", lambda p: p)
    monkeypatch.setattr(ingest, "log_sync", lambda *a, **k: None)
    monkeypatch.setattr("sys.argv", ["ingest.py", "--all"])
    try:
        assert ingest.main() == 0
    finally:
        vault_config.clear_cache()
    subjects = [r[0] for r in sqlite3.connect(db).execute("SELECT subject FROM commits")]
    assert subjects == ["by bot"]
