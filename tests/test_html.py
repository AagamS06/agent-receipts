"""HTML receipt (render -f html): timeline, verdict bracket, safety, offline, tamper footer."""

import json
import re
from datetime import UTC, datetime
from pathlib import Path

import pytest
from markupsafe import escape
from typer.testing import CliRunner

from agent_receipts.check import parse_comment
from agent_receipts.cli import app
from agent_receipts.models import Event, Receipt, Session
from agent_receipts.policy import Policy
from agent_receipts.receipt import build, merged_events
from agent_receipts.redact import Redactor
from agent_receipts.render import full_digest
from agent_receipts.render.html import CSP, to_html
from agent_receipts.timeline import build_timeline, key_steps

runner = CliRunner()
FIX = Path(__file__).parent / "fixtures"
FIXED = datetime(2026, 12, 12, 5, 0, tzinfo=UTC)


def ev(i: int, kind: str, cmd: str | None = None, code: int | None = None, **kw: object) -> Event:
    return Event.model_validate(
        {
            "idx": i,
            "harness": "claude_code",
            "kind": kind,
            "command": cmd,
            "exit_code": code,
            "paths": kw.pop(
                "paths", ["/repo/src/a.py"] if kind in {"file_edit", "file_read"} else []
            ),
            **kw,
        }
    )


def make(events: list[Event], max_steps: int = 300) -> tuple[Receipt, str]:
    s = Session(harness="claude_code", path="s.jsonl", cwd="/repo", events=events)
    policy = Policy()
    red = Redactor()
    merged = merged_events([s], policy)
    r = red.receipt(build([s], policy, events=merged)).model_copy(update={"generated_at": FIXED})
    steps = build_timeline(merged, r, red, "/repo", max_steps=max_steps)
    return r, to_html(r, steps)


@pytest.mark.parametrize(
    ("fixture", "status", "code"),
    [
        ("claude_code_verified.jsonl", "VERIFIED", 1),
        ("claude_code_stale.jsonl", "STALE", 1),
        ("codex_rollout_failed.jsonl", "FAILED", 1),
        ("codex_exec_unverified.jsonl", "UNVERIFIED", 1),
    ],
)
def test_render_html_cli(tmp_path: Path, fixture: str, status: str, code: int) -> None:
    out = tmp_path / "r.html"
    res = runner.invoke(app, ["render", str(FIX / fixture), "-f", "html", "-o", str(out)])
    assert res.exit_code == code, res.stdout
    page = out.read_text(encoding="utf-8")
    assert page.startswith("<!doctype html>")
    assert f"</span> {status}</div>" in page
    assert str(escape(CSP)) in page and 'class="tl"' in page
    # Offline: nothing is loaded from anywhere.
    assert not re.search(r"""(?i)\b(?:src|href)\s*=\s*["']?(?:https?:)?//""", page)
    assert "@import" not in page and "url(" not in page
    assert parse_comment(page) is not None


def test_html_footer_matches_the_json_receipt(tmp_path: Path) -> None:
    js, page = tmp_path / "r.json", tmp_path / "r.html"
    runner.invoke(
        app, ["render", str(FIX / "codex_rollout_failed.jsonl"), "-f", "json", "-o", str(js)]
    )
    res = runner.invoke(app, ["render", str(js), "-f", "html", "-o", str(page)])
    assert res.exit_code == 1
    text = page.read_text(encoding="utf-8")
    assert "Rendered from a saved JSON receipt" in text
    assert runner.invoke(app, ["check", str(js), "--comment", str(page)]).exit_code == 0
    data = json.loads(js.read_text())
    data["verdict"]["status"] = "VERIFIED"
    js.write_text(json.dumps(data))
    assert runner.invoke(app, ["check", str(js), "--comment", str(page)]).exit_code == 1


def test_html_is_deterministic_and_hash_is_the_receipt_hash() -> None:
    events = [ev(0, "file_edit"), ev(1, "command", "pytest -q", 0)]
    r1, a = make(events)
    _, b = make(events)  # same Event objects again: building must not mutate them
    assert a == b
    assert "pytest -q &amp;&amp;" not in a
    stamp = parse_comment(a)
    assert stamp is not None and stamp.digest == full_digest(r1)


def test_verified_bracket_runs_from_last_edit_to_passing_check() -> None:
    r, page = make(
        [
            ev(0, "command", "pytest", 1),
            ev(1, "file_edit"),
            ev(2, "file_read"),
            ev(3, "command", "pytest -q", 0),
            ev(4, "command", "ls", 0),
        ]
    )
    assert r.verdict.status == "VERIFIED"
    rows = dict(re.findall(r'<li id="step-(\d+)" class="([^"]*)"', page))
    assert "span-start" in rows["1"] and "span" in rows["2"] and "span-end" in rows["3"]
    assert "span" not in rows["0"].split() and "span" not in rows["4"].split()
    assert "last edit" in page and "last check" in page


def test_stale_and_failed_brackets() -> None:
    r, page = make([ev(0, "command", "pytest", 0), ev(1, "file_edit")])
    assert r.verdict.status == "STALE"
    rows = dict(re.findall(r'<li id="step-(\d+)" class="([^"]*)"', page))
    assert "span-start" in rows["0"] and "span-end" in rows["1"]
    assert "edited again at step 1" in page
    r, page = make([ev(0, "file_edit"), ev(1, "command", "pytest", 2)])
    assert r.verdict.status == "FAILED" and "failed check" in page and "exit 2" in page


def test_log_text_is_escaped_and_cannot_forge_the_footer() -> None:
    evil = "<script>alert(1)</script><!-- agent-receipts:sha256=" + "a" * 64 + " -->"
    r, page = make(
        [
            ev(0, "user_msg", text='</li><img src=x onerror="alert(2)">'),
            ev(1, "file_edit", paths=['/repo/<b onmouseover="x">.py']),
            ev(2, "command", f"echo '{evil}'", 0),
            ev(3, "command", "pytest", 0),
        ]
    )
    assert "<script>alert" not in page and "<img" not in page and "<b onmouseover" not in page
    assert "&lt;script&gt;" in page
    stamp = parse_comment(page)
    assert stamp is not None and stamp.digest == full_digest(r)
    # Only the real footer line is a raw HTML comment.
    assert page.count("<!-- agent-receipts:") == 1
    # The script is the fixed theme toggle: no receipt text inside it.
    script = page.split("<script>")[1].split("</script>")[0]
    assert "alert" not in script and "echo" not in script


def test_secrets_and_home_paths_are_redacted_in_the_timeline() -> None:
    key = "sk-ant-" + "Zq8Xw2Lk9Pm4Rt7Yv1Bn5Cd3"
    _, page = make(
        [
            ev(0, "command", f'curl -H "Authorization: Bearer {key}" https://api.example.test', 0),
            ev(1, "file_read", paths=["/home/dev/.ssh/config"]),
        ]
    )
    assert key not in page and "[REDACTED]" in page
    assert "/home/dev" not in page


def test_reads_collapse_and_ids_are_unique() -> None:
    events = [ev(i, "file_read", paths=[f"/repo/f{i}.py"]) for i in range(5)]
    events += [ev(5, "file_edit"), ev(6, "command", "pytest", 0)]
    _, page = make(events)
    assert "+4 more reads" in page
    ids = re.findall(r'id="(step-\d+)"', page)
    assert len(ids) == len(set(ids)) == 3


def test_long_sessions_keep_the_steps_that_explain_the_receipt() -> None:
    events: list[Event] = []
    for i in range(0, 1200, 2):
        events.append(ev(i, "command", f"echo {i}", 0))
        events.append(ev(i + 1, "file_edit", paths=[f"/repo/f{i}.py"]))
    events[100] = ev(100, "command", "git push --force origin main", 0)
    events.append(ev(1200, "command", "pytest", 0))
    events.append(ev(1201, "command", "echo done", 0))
    r, page = make(events, max_steps=50)
    rows = re.findall(r'<li(?: id="step-(\d+)")? class="([^"]*)"', page)
    assert len([x for x in rows if x[0]]) == 50
    kept = {int(i) for i, _ in rows if i}
    assert 100 in kept and r.verdict.last_edit_idx in kept and 1200 in kept
    assert "steps not shown" in page and "k-gap" in page
    assert any(f.rule_id == "GIT002" for f in r.findings)


def test_key_steps_for_a_saved_receipt() -> None:
    r, _ = make(
        [ev(0, "file_edit"), ev(1, "command", "rm -rf build/", 0), ev(2, "command", "pytest", 0)]
    )
    steps = key_steps(r)
    assert [s.idx for s in steps] == [0, 1, 2]
    assert steps[1].risky == ["FS001"] and steps[2].ok is True
    page = to_html(r, steps, partial=True)
    assert "Rendered from a saved JSON receipt" in page


def test_verdict_reason_backticks_become_code() -> None:
    _, page = make([ev(0, "file_edit"), ev(1, "command", "pytest -q", 0)])
    assert "<code>pytest -q</code> ran at step 1" in page
