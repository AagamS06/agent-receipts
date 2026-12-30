"""`agent-receipts ls` and `--session` (pick sessions by id for render/publish)."""

from __future__ import annotations

import json
import shutil
from datetime import UTC, datetime
from pathlib import Path

import pytest
from typer.testing import CliRunner

from agent_receipts.cli import app
from agent_receipts.listing import (
    _short_ids,
    duration_text,
    first_prompt,
    pick,
    session_key,
)
from agent_receipts.models import Event, Session
from agent_receipts.redact import Redactor

runner = CliRunner()
ROOT = Path(__file__).resolve().parent.parent
CLAUDE_ID = "3f1c9a2e-0000-4000-8000-000000000001"
CODEX_ID = "0199a0c4-0000-7000-8000-000000000002"


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A fake home with the two example logs where Claude Code and Codex keep them."""
    h = tmp_path / "home"
    claude = h / ".claude" / "projects" / "acme"
    codex = h / ".codex" / "sessions" / "2026" / "11" / "14"
    claude.mkdir(parents=True)
    codex.mkdir(parents=True)
    shutil.copy(ROOT / "examples" / "claude-code-session.jsonl", claude)
    shutil.copy(ROOT / "examples" / "codex-rollout.jsonl", codex / "rollout-demo.jsonl")
    monkeypatch.setenv("HOME", str(h))
    monkeypatch.setenv("CODEX_HOME", str(h / ".codex"))
    monkeypatch.setenv("COLUMNS", "200")
    monkeypatch.chdir(tmp_path)
    return h


def _session(*events: Event, sid: str | None = "abcd1234-x", path: str = "/l/s.jsonl") -> Session:
    return Session(harness="claude_code", path=path, session_id=sid, events=list(events))


def _user(text: str, idx: int = 0) -> Event:
    return Event(idx=idx, harness="claude_code", kind="user_msg", text=text)


def test_ls_table_lists_both_harnesses(home: Path) -> None:
    res = runner.invoke(app, ["ls"])
    assert res.exit_code == 0, res.stdout
    out = res.stdout
    for text in ("3f1c9a2e", "0199a0c4", "VERIFIED", "FAILED", "pytest -q", "npm test"):
        assert text in out
    assert "The rate limiter lets bursts through." in out
    assert "render --session" in out


def test_ls_json_is_newest_first_with_paths(home: Path) -> None:
    res = runner.invoke(app, ["ls", "-f", "json"])
    assert res.exit_code == 0, res.stdout
    data = json.loads(res.stdout)
    by_id = {r["session_id"]: r for r in data}
    assert set(by_id) == {CLAUDE_ID, CODEX_ID}
    claude = by_id[CLAUDE_ID]
    assert claude["verdict"] == "VERIFIED" and claude["harness"] == "claude_code"
    assert claude["duration_s"] and claude["duration_s"] > 0
    assert Path(claude["path"]).is_file()
    assert by_id[CODEX_ID]["verdict"] == "FAILED"
    assert by_id[CODEX_ID]["worst"] is not None


def test_ls_limit_and_bad_input(home: Path) -> None:
    res = runner.invoke(app, ["ls", "-f", "json", "-n", "1"])
    assert res.exit_code == 0 and len(json.loads(res.stdout)) == 1
    res = runner.invoke(app, ["ls", "-n", "1"])
    assert "1 more with --limit" in res.stdout
    assert runner.invoke(app, ["ls", "-f", "xml"]).exit_code == 2
    assert runner.invoke(app, ["ls", "--since", "soon"]).exit_code == 2


def test_ls_nothing_found(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / ".codex"))
    res = runner.invoke(app, ["ls", "-f", "json"])
    assert res.exit_code == 3 and json.loads(res.stdout) == []


def test_ls_redacts_and_never_renders_markup(home: Path) -> None:
    log = home / ".claude" / "projects" / "acme" / "secret.jsonl"
    rec = {
        "type": "user",
        "timestamp": datetime.now(UTC).isoformat(),
        "sessionId": "feedbeef-1",
        "cwd": "/home/dev/x",
        "message": {
            "role": "user",
            "content": "[bold red]use key ghp_" + "A1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6Q7r8 now",
        },
    }
    log.write_text(json.dumps(rec) + "\n")
    rows = json.loads(runner.invoke(app, ["ls", "-f", "json"]).stdout)
    mine = next(r for r in rows if r["session_id"] == "feedbeef-1")
    assert "ghp_A1b2" not in (mine["first_prompt"] or "")
    assert "[REDACTED]" in mine["first_prompt"]
    table = runner.invoke(app, ["ls"]).stdout
    assert "ghp_A1b2" not in table
    assert "[bold red]" in table  # shown as text, not applied as Rich markup


def test_render_session_by_prefix(home: Path, tmp_path: Path) -> None:
    out = tmp_path / "r.json"
    res = runner.invoke(app, ["render", "--session", "0199a0c4", "-f", "json", "-o", str(out)])
    assert res.exit_code == 1, res.stdout  # the Codex example has failing tests
    receipt = json.loads(out.read_text())
    assert [s["session_id"] for s in receipt["sessions"]] == [CODEX_ID]

    res = runner.invoke(
        app,
        ["render", "--session", "3f1c", "--session", "0199", "-f", "json", "-o", str(out)],
    )
    ids = [s["session_id"] for s in json.loads(out.read_text())["sessions"]]
    assert sorted(ids) == sorted([CLAUDE_ID, CODEX_ID])


def test_render_session_errors(home: Path) -> None:
    res = runner.invoke(app, ["render", "--session", "3f"])
    assert res.exit_code == 2 and "at least 4 characters" in res.stdout
    res = runner.invoke(app, ["render", "--session", "zzzz"])
    assert res.exit_code == 2 and "widen --since" in res.stdout
    res = runner.invoke(app, ["render", "--session", "3f1c", "--touching", "a.py"])
    assert res.exit_code == 2 and "don't combine" in res.stdout
    log = home / ".claude" / "projects" / "acme" / "claude-code-session.jsonl"
    res = runner.invoke(app, ["render", str(log), "--session", "3f1c"])
    assert res.exit_code == 2


def test_publish_dry_run_with_session(home: Path) -> None:
    res = runner.invoke(
        app, ["publish", "--pr", "3", "--session", "3f1c9a2e", "--dry-run", "--no-fail"]
    )
    assert res.exit_code == 0, res.stdout
    assert "<!-- agent-receipts -->" in res.stdout and "VERIFIED" in res.stdout


def test_first_prompt_skips_harness_tags_and_flattens() -> None:
    r = Redactor()
    s = _session(_user("<command-name>/clear</command-name>"), _user("Fix\n\n  the   bug", 1))
    assert first_prompt(s, r) == "Fix the bug"
    only_tags = _session(_user("<local-command-stdout>ok</local-command-stdout>"))
    assert first_prompt(only_tags, r) == "<local-command-stdout>ok</local-command-stdout>"
    assert first_prompt(_session(), r) is None
    long = first_prompt(_session(_user("word " * 50)), r, limit=20)
    assert long is not None and len(long) <= 20 and long.endswith("…")


def test_short_ids_grow_only_on_collision() -> None:
    assert _short_ids(["abcdefgh1111", "zzzzzzzz2222"]) == ["abcdefgh", "zzzzzzzz"]
    assert _short_ids(["abcdefgh1111", "abcdefgh2222"]) == ["abcdefgh1111", "abcdefgh2222"]
    assert _short_ids(["abcdefgh1111x", "abcdefgh2222x"]) == ["abcdefgh1111", "abcdefgh2222"]
    assert _short_ids(["same-id-0001", "same-id-0001"]) == ["same-id-", "same-id-"]
    assert _short_ids(["short"]) == ["short"]


def test_pick_rules() -> None:
    a = _session(sid="aaaa1111-x", path="/l/a.jsonl")
    b = _session(sid="aaaa2222-x", path="/l/b.jsonl")
    c = _session(sid=None, path="/l/rollout-cccc.jsonl")
    assert session_key(c) == "rollout-cccc"
    assert pick([a, b, c], ["aaaa1", "roll"]) == [a, c]
    assert pick([a, b], ["aaaa1", "aaaa1111"]) == [a]  # no repeats
    with pytest.raises(ValueError, match="several"):
        pick([a, b], ["aaaa"])
    with pytest.raises(ValueError, match="no session"):
        pick([a, b], ["bbbb"])
    resumed = _session(sid="aaaa1111-x", path="/l/a2.jsonl")
    assert pick([a, resumed], ["aaaa1111"]) == [a, resumed]  # same id = same conversation


def test_duration_text() -> None:
    assert duration_text(None) == "?"
    assert duration_text(42) == "42s"
    assert duration_text(7 * 60 + 5) == "7m"
    assert duration_text(3600 + 5 * 60) == "1h05"
