"""Corrupt and large session logs: never crash, stay fast, always produce a valid receipt."""

import json
import random
import time
from pathlib import Path
from typing import Any

import jsonschema
import pytest

from agent_receipts.adapters import load
from agent_receipts.policy import Policy
from agent_receipts.receipt import build
from agent_receipts.redact import Redactor
from agent_receipts.render import to_json, to_markdown

FIX = Path(__file__).parent / "fixtures"
ROOT = Path(__file__).parent.parent
SCHEMA = json.loads((ROOT / "schema" / "receipt.v1.json").read_text())
SEED_LINES = [line for f in sorted(FIX.glob("*.jsonl")) for line in f.read_text().splitlines()]
JUNK: list[Any] = [None, 1, -5, "s", "9" * 30, [], {}, [1, "a"], True, 1e308]


def _mutate(obj: Any, rng: random.Random) -> None:
    if isinstance(obj, dict):
        for k in list(obj):
            if rng.random() < 0.3:
                obj[k] = rng.choice(JUNK)
            else:
                _mutate(obj[k], rng)
    elif isinstance(obj, list):
        for item in obj:
            _mutate(item, rng)


def _corrupt_log(rng: random.Random) -> str:
    lines = []
    for _ in range(rng.randint(1, 30)):
        line = rng.choice(SEED_LINES)
        op = rng.randint(0, 5)
        if op == 0:
            line = line[: rng.randint(0, len(line))]  # truncated write
        elif op == 1:
            line = bytes(rng.randrange(256) for _ in range(50)).decode("latin-1")
        elif op == 2:
            rec = json.loads(line)
            _mutate(rec, rng)  # right shape, wrong types
            line = json.dumps(rec)
        elif op == 3:
            line = rng.choice(["[]", "null", "1", '"x"', "{}", "[{}]"])
        lines.append(line)
    return "\n".join(lines)


def _receipt(path: Path, harness: str) -> None:
    session = load(path, harness)
    r = Redactor().receipt(build([session], Policy()))
    to_markdown(r)
    jsonschema.validate(json.loads(to_json(r)), SCHEMA)


@pytest.mark.parametrize("harness", ["claude_code", "codex"])
def test_corrupt_logs_never_crash(tmp_path: Path, harness: str) -> None:
    rng = random.Random(20261202)  # noqa: S311 - reproducible fuzzing, not crypto
    for i in range(150):
        p = tmp_path / f"s{i}.jsonl"
        p.write_text(_corrupt_log(rng), encoding="latin-1")
        _receipt(p, harness)


def test_wrong_types_keep_the_rest_of_the_session(tmp_path: Path) -> None:
    good = (FIX / "codex_rollout_failed.jsonl").read_text()
    bad = '{"type":"response_item","payload":{"type":"message","content":5}}\n'  # crashed in 0.2
    p = tmp_path / "rollout-x.jsonl"
    p.write_text(bad + good)
    assert any(e.kind == "command" for e in load(p).events)


def test_unexpected_record_errors_are_counted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from agent_receipts.adapters import codex

    def boom(self: object, rec: object, ts: object) -> None:
        raise TypeError("unexpected shape")

    monkeypatch.setattr(codex._Builder, "stream", boom)
    p = tmp_path / "exec.jsonl"
    p.write_text('{"type":"item.completed","item":{}}\n{"type":"turn.completed"}\n')
    assert load(p, "codex").unknown_records == 2


def test_large_session_is_fast(tmp_path: Path) -> None:
    edit = {
        "type": "assistant",
        "message": {
            "role": "assistant",
            "content": [{"type": "tool_use", "id": "", "name": "Bash", "input": {}}],
            "usage": {"input_tokens": 10, "output_tokens": 5},
        },
    }
    lines = []
    for i in range(10_000):
        edit["message"]["content"][0]["id"] = f"t{i}"  # type: ignore[index]
        edit["message"]["content"][0]["input"] = {"command": f"echo {i}"}  # type: ignore[index]
        lines.append(json.dumps(edit))
        lines.append(
            json.dumps(
                {
                    "type": "user",
                    "message": {
                        "role": "user",
                        "content": [{"type": "tool_result", "tool_use_id": f"t{i}", "content": ""}],
                    },
                }
            )
        )
    lines.append(json.dumps({"type": "assistant", "message": {"content": "x" * 5_000_000}}))
    p = tmp_path / "big.jsonl"
    p.write_text("\n".join(lines))
    start = time.perf_counter()
    _receipt(p, "claude_code")
    assert time.perf_counter() - start < 15
