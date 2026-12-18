"""diff-map: which agent step wrote each hunk, and was it tested afterwards?"""

import json
import shutil
import subprocess
from pathlib import Path

import pytest
from typer.testing import CliRunner

from agent_receipts.adapters import load
from agent_receipts.cli import app
from agent_receipts.diffmap import DiffMap, Hunk, MappedHunk, build_map, parse_diff, read_diff
from agent_receipts.models import EditPart, Event, Session
from agent_receipts.policy import Policy
from agent_receipts.receipt import merged_events
from agent_receipts.redact import Redactor
from agent_receipts.render.diffmap import MAX_ROWS, map_markdown

runner = CliRunner()
DEMO = Path(__file__).parent.parent / "examples" / "diff-map"
ROOT = Path("/repo")


def git(cwd: Path, *args: str) -> str:
    cfg = ["-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false"]
    return subprocess.run(
        ["git", *cfg, *args], cwd=cwd, check=True, capture_output=True, text=True
    ).stdout


def repo_with(tmp_path: Path, files: dict[str, str]) -> Path:
    root = tmp_path / "repo"
    root.mkdir()
    git(root, "init", "-q", "-b", "main")
    for name, text in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text, encoding="utf-8")
    git(root, "add", "-A")
    git(root, "commit", "-qm", "base")
    return root


def edit(path: str, added: list[str], removed: list[str] | None = None, **kw: object) -> Event:
    part = EditPart(path=path, added=added, removed=removed or [], **kw)  # type: ignore[arg-type]
    return Event(idx=0, harness="claude_code", kind="file_edit", paths=[path], edits=[part])


def cmd(command: str, code: int | None = 0) -> Event:
    return Event(idx=0, harness="claude_code", kind="command", command=command, exit_code=code)


def mapped(hunks: list[Hunk], events: list[Event], cwd: str = "/repo") -> DiffMap:
    s = Session(harness="claude_code", path="s.jsonl", cwd=cwd, events=events)
    return build_map("0" * 40, hunks, [s], merged_events([s], Policy()), ROOT, Redactor())


def one(hunk: Hunk, *events: Event) -> MappedHunk:
    return mapped([hunk], list(events)).hunks[0]


# ---- reading the diff ----------------------------------------------------------


def test_parse_diff_reads_bodies_by_count_not_by_prefix() -> None:
    text = (
        "diff --git a/x.patch b/x.patch\n--- a/x.patch\n+++ b/x.patch\n"
        "@@ -1,2 +1 @@\n--- a/old\n-+++ b/old\n+++ b/new\n\\ No newline at end of file\n"
        "@@ -9,0 +9,2 @@ def f():\n+a\n+b\n"
    )
    hunks, binary = parse_diff(text)
    assert [(h.path, h.start, h.added, h.removed) for h in hunks] == [
        ("x.patch", 1, ["++ b/new"], ["-- a/old", "+++ b/old"]),
        ("x.patch", 9, ["a", "b"], []),
    ]
    assert binary == []


def test_read_diff_covers_committed_uncommitted_untracked_binary_and_deleted(
    tmp_path: Path,
) -> None:
    root = repo_with(tmp_path, {"a.py": "one\ntwo\n", "gone.py": "bye\n", "pic.bin": "x"})
    git(root, "switch", "-qc", "feat")
    (root / "a.py").write_text("one\nTWO\n")
    git(root, "commit", "-qam", "change")
    (root / "sub dir").mkdir()
    (root / "sub dir" / "nëw.py").write_text("hello\n", encoding="utf-8")
    (root / "gone.py").unlink()
    (root / "pic.bin").write_bytes(b"\0\1")
    (root / "new.bin").write_bytes(b"\0")
    git(root, "switch", "-q", "main", "--merge")  # main moves on; not part of the branch
    git(root, "stash", "-qu")
    (root / "other.py").write_text("main only\n")
    git(root, "add", "-A")
    git(root, "commit", "-qm", "main moved")
    git(root, "switch", "-q", "feat")
    git(root, "stash", "pop", "-q")

    _, hunks, skipped = read_diff(root, "main")
    assert {h.path: (h.added, h.removed) for h in hunks} == {
        "a.py": (["TWO"], ["two"]),
        "gone.py": ([], ["bye"]),
        "sub dir/nëw.py": (["hello"], []),
    }
    assert sorted(skipped) == ["new.bin", "pic.bin"]


def test_crlf_and_lone_cr_do_not_break_line_counts(tmp_path: Path) -> None:
    root = repo_with(tmp_path, {"a.txt": "x\n"})
    (root / "a.txt").write_bytes(b"first\rstill first\r\nsecond\r\n")
    _, hunks, _ = read_diff(root, "HEAD")
    assert len(hunks[0].added) == 2


# ---- matching ------------------------------------------------------------------


def test_newest_step_that_wrote_the_line_wins() -> None:
    h = one(
        Hunk("a.py", 3, added=["x = 2"], removed=["x = 0"]),
        edit("/repo/a.py", ["x = 1"], ["x = 0"]),
        edit("a.py", ["x = 2"], ["x = 1"]),  # relative path: resolved against the session folder
    )
    assert (h.match, h.step, h.other_steps) == ("full", 1, [0])


def test_same_line_in_another_file_or_outside_the_repo_is_no_match() -> None:
    hunk = Hunk("a.py", 1, added=["x = 1"])
    assert one(hunk, edit("/repo/b.py", ["x = 1"])).match == "unmatched"
    assert one(hunk, edit("/elsewhere/a.py", ["x = 1"])).match == "unmatched"


def test_brackets_and_blank_lines_prove_nothing_next_to_real_lines() -> None:
    h = one(Hunk("a.js", 1, added=["human()", "}", ""]), edit("/repo/a.js", ["agent()", "}", ""]))
    assert (h.match, h.lines) == ("unmatched", 1)


def test_partial_match_counts_lines() -> None:
    h = one(Hunk("a.py", 1, added=["agent = 1", "human = 2"]), edit("/repo/a.py", ["agent = 1"]))
    assert (h.match, h.matched_lines, h.lines) == ("partial", 1, 2)


def test_snippet_edit_matches_inside_a_line_but_tiny_fragments_do_not() -> None:
    hunk = Hunk("a.py", 1, added=["limit = min(cap, tokens)"], removed=["limit = tokens"])
    ok = one(hunk, edit("/repo/a.py", ["min(cap, tokens)"], ["tokens"], partial=True))
    assert ok.match == "full"
    assert one(hunk, edit("/repo/a.py", ["m"], ["t"], partial=True)).match == "unmatched"


def test_whole_file_write_keeps_credit_with_earlier_steps() -> None:
    hunks = [Hunk("a.py", 1, added=["first = 1"]), Hunk("a.py", 5, added=["second = 2"])]
    m = mapped(
        hunks,
        [
            edit("/repo/a.py", ["first = 1"]),
            edit("/repo/a.py", ["first = 1", "second = 2"], whole_file=True),
        ],
    )
    assert [h.step for h in m.hunks] == [0, 1]


def test_edit_without_logged_lines_is_file_only() -> None:
    ev = Event(idx=0, harness="codex", kind="file_edit", paths=["/repo/a.py"])
    h = one(Hunk("a.py", 1, added=["x = 1"]), ev)
    assert (h.match, h.step) == ("file_only", 0)


@pytest.mark.parametrize(
    ("after", "expected"),
    [
        ([], ("none", None)),
        ([cmd("pytest -q")], ("passed", 1)),
        ([cmd("pytest -q", 1)], ("failed", 1)),
        ([cmd("pytest -q", 1), cmd("pytest -q")], ("passed", 2)),
        ([cmd("pytest -q", None)], ("unknown", 1)),
        ([cmd("ls")], ("none", None)),
    ],
)
def test_tested_after(after: list[Event], expected: tuple[str, int | None]) -> None:
    h = one(Hunk("a.py", 1, added=["x = 1"]), edit("/repo/a.py", ["x = 1"]), *after)
    assert (h.tested, h.tested_step) == expected


@pytest.mark.parametrize(
    ("command", "hinted"),
    [
        ("sed -i 's/a/b/' src/conf.py", True),
        ("echo 'x = 1' >> src/conf.py", True),
        ("python - <<'E'\nopen('src/conf.py', 'w').write('x')\nE", True),
        ("git checkout main -- src/conf.py", True),
        ("ruff format .", True),
        ("ruff format --check .", False),
        ("cat src/conf.py", False),
        ("pytest src/conf.py 2>&1 > /dev/null", False),
        ("sed -i 's/a/b/' src/myconf.py", False),
    ],
)
def test_hint_for_unmatched_hunks(command: str, hinted: bool) -> None:
    assert bool(one(Hunk("src/conf.py", 1, added=["x = 1"]), cmd(command)).hint) is hinted


def test_hint_prefers_a_command_that_names_the_file_over_a_later_formatter() -> None:
    h = one(Hunk("conf.py", 1, added=["x = 1"]), cmd("sed -i s/a/b/ conf.py"), cmd("black ."))
    assert h.hint.startswith("step 0 ran `sed")


# ---- adapters ------------------------------------------------------------------


def claude(
    tmp_path: Path, name: str, inp: object, result: object = None, err: bool = False
) -> Event:
    use = {"type": "tool_use", "id": "t", "name": name, "input": inp}
    done = {"type": "tool_result", "tool_use_id": "t", "content": "ok", "is_error": err}
    recs = [
        {"type": "assistant", "cwd": "/repo", "message": {"content": [use]}},
        {"type": "user", "message": {"content": [done]}, "toolUseResult": result},
    ]
    f = tmp_path / "s.jsonl"
    f.write_text("\n".join(json.dumps(r) for r in recs))
    s = load(f, "claude_code")
    assert s.unknown_records == 0
    return s.events[0]


def test_claude_edit_keeps_only_changed_lines_and_prefers_the_logged_patch(tmp_path: Path) -> None:
    inp = {"file_path": "/repo/a.py", "old_string": "keep\nold", "new_string": "keep\nnew"}
    part = claude(tmp_path, "Edit", inp).edits[0]
    assert (part.added, part.removed, part.partial) == (["new"], ["old"], True)
    patch = {"structuredPatch": [{"lines": [" keep", "-  old()", "+  new()"]}]}
    part = claude(tmp_path, "Edit", inp, patch).edits[0]
    assert (part.added, part.removed, part.partial) == (["  new()"], ["  old()"], False)


def test_claude_failed_edit_wrote_nothing(tmp_path: Path) -> None:
    inp = {"file_path": "/repo/a.py", "old_string": "a", "new_string": "x = 1"}
    ev = claude(tmp_path, "Edit", inp, err=True)
    assert ev.failed
    assert one(Hunk("a.py", 1, added=["x = 1"]), ev).match == "unmatched"


@pytest.mark.parametrize(
    ("name", "inp"),
    [
        ("Edit", {"file_path": "/repo/a", "old_string": 3, "new_string": None}),
        ("MultiEdit", {"file_path": "/repo/a", "edits": [1, {"old_string": []}]}),
        ("Write", {"file_path": "/repo/a", "content": {"x": 1}}),
    ],
)
def test_wrong_typed_edit_fields_do_not_lose_the_event(
    tmp_path: Path, name: str, inp: object
) -> None:
    ev = claude(tmp_path, name, inp, {"structuredPatch": [{"lines": [None, 4]}, "x"]})
    assert (ev.kind, ev.edits) == ("file_edit", [])


def codex(tmp_path: Path, output: str) -> Event:
    patch = (
        "*** Begin Patch\n*** Update File: a.ts\n*** Move to: b.ts\n@@\n-old()\n+new()\n"
        "*** Delete File: c.ts\n*** End Patch"
    )
    items = [
        {"type": "custom_tool_call", "name": "apply_patch", "call_id": "c", "input": patch},
        {"type": "custom_tool_call_output", "call_id": "c", "output": output},
    ]
    f = tmp_path / "rollout-1.jsonl"
    f.write_text("\n".join(json.dumps({"type": "response_item", "payload": p}) for p in items))
    return load(f).events[0]


def test_codex_patch_moves_deletes_and_failures(tmp_path: Path) -> None:
    ev = codex(tmp_path, "Success")
    assert ev.paths == ["a.ts", "c.ts"]  # unchanged: the receipt's file list
    m = mapped([Hunk("b.ts", 1, ["new()"], ["old()"]), Hunk("c.ts", 0, removed=["any"])], [ev])
    assert [h.match for h in m.hunks] == ["full", "full"]
    assert codex(tmp_path, "Exit code: 1\nOutput: patch failed").failed
    assert codex(tmp_path, json.dumps({"output": "", "metadata": {"exit_code": 1}})).failed


# ---- output --------------------------------------------------------------------


def test_markdown_is_inert_and_redacted() -> None:
    key = "sk-" + "a1B2c3D4" * 4
    evil = f"@octocat <img src=x> | # hi {key}"
    ask = Event(idx=0, harness="claude_code", kind="user_msg", text=evil)
    meta = Event(idx=0, harness="claude_code", kind="user_msg", text="<command-name>/x")
    text = map_markdown(
        mapped([Hunk("a|b`.py", 1, added=["x = 1"])], [ask, meta, edit("/repo/a|b`.py", ["x = 1"])])
    )
    assert key not in text and "<img" not in text and "@octocat" not in text
    row = next(line for line in text.splitlines() if line.startswith("| 1 |"))
    assert row.replace("\\|", "").count("|") == 6
    assert "step 0" in row  # the bookkeeping message is not shown as the prompt


def test_markdown_caps_rows() -> None:
    m = mapped([Hunk("a.py", i, added=[f"x{i} = 1"]) for i in range(1, MAX_ROWS + 6)], [])
    assert "… and 5 more hunks" in map_markdown(m)


# ---- command -------------------------------------------------------------------


@pytest.fixture
def demo(tmp_path: Path) -> Path:
    root = repo_with(tmp_path, {p.name: p.read_text() for p in (DEMO / "before").iterdir()})
    for p in (DEMO / "after").iterdir():
        shutil.copy(p, root / p.name)
    return root


def run(*args: str) -> tuple[int, str]:
    r = runner.invoke(app, ["diff-map", *args])
    return r.exit_code, r.output


def test_demo_example(demo: Path) -> None:
    args = [str(DEMO / "session.jsonl"), "--repo", str(demo), "--base", "HEAD"]
    code, out = run(*args, "-f", "json")
    data = json.loads(out)
    assert code == 0 and data["diff_map_version"] == "1"
    assert data["counts"] == {"full": 4, "partial": 0, "file_only": 0, "unmatched": 2}
    got = {
        (h["path"], h["start"]): (h["step"], h["tested"], h["prompt_step"]) for h in data["hunks"]
    }
    assert got == {
        ("README.md", 3): (8, "none", 7),
        ("deploy.py", 2): (None, "none", None),
        ("limiter.py", 11): (1, "passed", 0),
        ("limiter.py", 14): (4, "passed", 0),
        ("settings.py", 2): (None, "none", None),
        ("test_limiter.py", 1): (2, "passed", 0),
    }
    assert "min(self.capacity" not in out  # never file content

    code, out = run(*args, "--unmatched", "--fail-unmatched")
    assert code == 1
    assert "deploy.py" in out and "sed -i" in out and "limiter.py" not in out


def test_finds_sessions_by_changed_files(
    demo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path / "home"
    logs = home / ".claude" / "projects" / "p"
    logs.mkdir(parents=True)
    monkeypatch.setattr(Path, "home", lambda: home)
    monkeypatch.setenv("CODEX_HOME", str(home / ".codex"))
    assert run("--repo", str(demo), "--base", "HEAD")[0] == 3
    text = (DEMO / "session.jsonl").read_text().replace("/home/dev/acme-api", demo.as_posix())
    (logs / "s.jsonl").write_text(text)
    code, out = run("--repo", str(demo), "--base", "HEAD")
    assert code == 0 and "4 of 6 hunks" in out


def test_bad_input(demo: Path, tmp_path: Path) -> None:
    log = str(DEMO / "session.jsonl")
    assert run(log, "--repo", str(demo), "--base", "nope")[0] == 2
    assert run(log, "--repo", str(demo), "--base=--output=x")[0] == 2
    assert run(log, "--repo", str(demo), "-b", "HEAD", "-f", "xml")[0] == 2
    assert run(log, "--repo", str(demo), "-b", "HEAD", "-f", "json", "--unmatched")[0] == 2
    assert run("missing.jsonl", "--repo", str(demo), "-b", "HEAD")[0] == 2
    plain = tmp_path / "plain"
    plain.mkdir()
    assert run(log, "--repo", str(plain), "-b", "HEAD")[0] == 2
    git(demo, "stash", "-qu")
    assert run(log, "--repo", str(demo), "-b", "HEAD")[0] == 3
