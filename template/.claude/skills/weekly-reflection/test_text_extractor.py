import sqlite3
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "_lib"))
import text_extractor
from llm_synthesizer import ReflectionSynthesizer
from text_extractor import DEFAULT_DRAFT_FOLDERS, TextExtractor, WeeklyText

DRAFTS = set(DEFAULT_DRAFT_FOLDERS)


def _msg(filenames, tags=("inbox",)):
    return {"filename": filenames, "tags": list(tags)}


def test_gmail_drafts_folder_is_a_draft():
    msg = _msg(["/m/[Gmail]/Drafts/cur/1.Mac,U=79:2,S"])
    assert TextExtractor._is_draft(msg, DRAFTS)


def test_maildirpp_drafts_folder_is_a_draft():
    assert TextExtractor._is_draft(_msg(["/m/.INBOX.Drafts/new/1"]), DRAFTS)


def test_draft_tag_is_a_draft():
    assert TextExtractor._is_draft(_msg(["/m/Sent/cur/1"], tags=["draft"]), DRAFTS)


def test_sent_mail_is_not_a_draft():
    assert not TextExtractor._is_draft(_msg(["/m/[Gmail]/Sent Mail/cur/1"]), DRAFTS)


def test_message_also_filed_outside_drafts_is_not_a_draft():
    files = ["/m/[Gmail]/Drafts/cur/1", "/m/[Gmail]/All Mail/cur/1"]
    assert not TextExtractor._is_draft(_msg(files), DRAFTS)


def test_single_filename_string_from_old_notmuch():
    assert TextExtractor._is_draft(_msg("/m/Drafts/cur/1"), DRAFTS)


def test_localized_drafts_folder_via_config():
    msg = _msg(["/m/[Gmail]/Koncepty/cur/1"])
    assert not TextExtractor._is_draft(msg, DRAFTS)
    assert TextExtractor._is_draft(msg, {"koncepty"})


def _git_db(path: Path) -> Path:
    conn = sqlite3.connect(path)
    conn.executescript("""
        CREATE TABLE commits (hash TEXT PRIMARY KEY, repo TEXT, repo_path TEXT,
            author_name TEXT, author_email TEXT, date TEXT, subject TEXT, branch TEXT,
            files_changed INTEGER, insertions INTEGER, deletions INTEGER, scope TEXT);
        CREATE TABLE co_authors (id INTEGER PRIMARY KEY, commit_hash TEXT, name TEXT, email TEXT);
    """)
    today = datetime.now().isoformat()
    conn.executemany(
        "INSERT INTO commits VALUES (?, 'repo', '/r', ?, ?, ?, ?, NULL, 1, 1, 0, '/s')",
        [
            ("a", "Me", "me@example.com", today, "Write by hand"),
            ("b", "my-bot[bot]", "1+my-bot[bot]@users.noreply.github.com", today, "Write by bot"),
        ],
    )
    conn.commit()
    conn.close()
    return path


def test_agent_commits_are_labelled(tmp_path, monkeypatch):
    db = _git_db(tmp_path / "git-commits.db")
    monkeypatch.setattr(text_extractor, "git_commits_db_path", lambda: db)
    monkeypatch.setattr(text_extractor, "git_agents", lambda: ["my-bot[bot]"])
    commits = {c.subject: c for c in TextExtractor().extract_git()}
    assert not commits["Write by hand"].by_agent
    assert commits["Write by bot"].by_agent


def test_agent_commits_are_marked_in_llm_context(tmp_path, monkeypatch):
    db = _git_db(tmp_path / "git-commits.db")
    monkeypatch.setattr(text_extractor, "git_commits_db_path", lambda: db)
    monkeypatch.setattr(text_extractor, "git_agents", lambda: ["my-bot[bot]"])
    text = WeeklyText(
        journal_entries=[], tasks={}, emails={}, notes=[], browser_titles={},
        git_commits=TextExtractor().extract_git(),
    )
    synth = ReflectionSynthesizer.__new__(ReflectionSynthesizer)
    synth.redact = False
    ctx = synth._prepare_context(text)
    assert "2 commits, 1 by agents" in ctx
    assert "- [agent] Write by bot" in ctx
    assert "- Write by hand" in ctx
