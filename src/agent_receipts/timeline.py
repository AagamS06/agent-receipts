"""Turn a session's events into the short, redacted step list the HTML receipt shows.

The timeline is display data only: it is *not* part of the JSON receipt (schema v1 is the
contract) and it is not covered by the receipt hash. Every string in it has been through
the same :class:`~agent_receipts.redact.Redactor` as the receipt, and the HTML renderer
escapes it again, so log text can never become markup.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

from agent_receipts.models import Event, Receipt
from agent_receipts.redact import Redactor

StepKind = Literal["user", "edit", "check", "command", "read", "mcp", "web", "plan", "gap"]

MAX_STEPS = 300
MAX_TEXT = 240
MAX_PATHS = 3


@dataclass
class Step:
    """One row of the HTML timeline."""

    idx: int  # step number, the same numbering as findings and the verdict
    kind: StepKind
    text: str
    detail: str = ""  # muted second part: exit code, "+3 more", tool name …
    ok: bool | None = None  # for checks/commands: passed (True), failed (False), unknown
    risky: list[str] = field(default_factory=list)  # rule ids of findings on this step
    time: str = ""  # HH:MM:SS (UTC) when the log recorded it
    hidden: int = 0  # for kind == "gap": how many steps were left out
    count: int = 1  # for kind == "read": consecutive reads folded into this row


def _short(text: str | None, red: Redactor, limit: int = MAX_TEXT) -> str:
    s = " ".join((red.text(text or "", limit=False) or "").split())
    return s if len(s) <= limit else s[: limit - 1] + "…"


def _rel(path: str, root: str | None) -> str:
    r = (root or "").rstrip("/")
    return path[len(r) + 1 :] if r and path.startswith(r + "/") else path


def _paths(paths: list[str], root: str | None, red: Redactor) -> tuple[str, str]:
    shown = [_short(_rel(p, root), red, 120) for p in paths[:MAX_PATHS]]
    more = f"+{len(paths) - MAX_PATHS} more" if len(paths) > MAX_PATHS else ""
    return ", ".join(shown) or "(no path)", more


def _step(ev: Event, root: str | None, red: Redactor) -> Step | None:
    time = ev.ts.strftime("%H:%M:%S") if ev.ts else ""
    if ev.kind == "user_msg":
        return Step(ev.idx, "user", _short(ev.text, red), time=time)
    if ev.kind == "file_edit":
        text, more = _paths(ev.paths, root, red)
        return Step(ev.idx, "edit", text, more, time=time)
    if ev.kind == "file_read":
        text, more = _paths(ev.paths, root, red)
        return Step(ev.idx, "read", text, more, time=time)
    if ev.kind == "command":
        ok = None if ev.exit_code is None else ev.exit_code == 0
        detail = "" if ev.exit_code is None else f"exit {ev.exit_code}"
        kind: StepKind = "check" if "check" in ev.labels else "command"
        return Step(ev.idx, kind, _short(ev.command, red), detail, ok=ok, time=time)
    if ev.kind == "mcp_call":
        return Step(ev.idx, "mcp", _short(ev.tool, red, 120), _short(ev.text, red, 120), time=time)
    if ev.kind == "web":
        return Step(ev.idx, "web", _short(ev.text or ev.tool, red), time=time)
    if ev.kind == "plan":
        return Step(ev.idx, "plan", "Plan updated", time=time)
    return None  # agent messages, usage records and unknown records stay out


def build_timeline(
    events: list[Event],
    receipt: Receipt,
    redactor: Redactor,
    root: str | None = None,
    max_steps: int = MAX_STEPS,
) -> list[Step]:
    """Steps worth showing, oldest first.

    Runs of file reads collapse into one row. When there are more than ``max_steps``
    rows, the rows that explain the receipt (the last edit, the last check, every step
    with a finding) are always kept, the rest are filled in from the end (the work
    closest to the verdict), and each hole becomes a ``gap`` row saying how many steps
    were left out.
    """
    risky: dict[int, list[str]] = {}
    for f in receipt.findings:
        risky.setdefault(f.event_idx, []).append(f.rule_id)

    rows: list[Step] = []
    for ev in events:
        step = _step(ev, root, redactor)
        if step is None:
            continue
        step.risky = sorted(set(risky.get(ev.idx, [])))
        prev = rows[-1] if rows else None
        if (
            step.kind == "read"
            and not step.risky
            and prev is not None
            and prev.kind == "read"
            and not prev.risky
        ):
            prev.count += 1
            prev.detail = f"+{prev.count - 1} more reads"
            continue
        rows.append(step)

    if len(rows) <= max_steps:
        return rows
    v = receipt.verdict
    must = {i for i in (v.last_edit_idx, v.last_check_idx) if i is not None} | set(risky)
    keep = {i for i, r in enumerate(rows) if r.idx in must}
    for i in range(len(rows) - 1, -1, -1):
        if len(keep) >= max_steps:
            break
        keep.add(i)
    out: list[Step] = []
    hidden = 0
    for i, r in enumerate(rows):
        if i in keep:
            if hidden:
                out.append(Step(r.idx, "gap", f"{hidden} steps not shown", hidden=hidden))
                hidden = 0
            out.append(r)
        else:
            hidden += 1
    if hidden:
        out.append(Step(rows[-1].idx, "gap", f"{hidden} steps not shown", hidden=hidden))
    return out


def key_steps(receipt: Receipt) -> list[Step]:
    """A timeline for a receipt loaded from JSON (no session log): just the steps the
    receipt itself names, i.e. the last edit, the last check and each finding."""
    v = receipt.verdict
    by_idx: dict[int, Step] = {}
    if v.last_edit_idx is not None:
        by_idx[v.last_edit_idx] = Step(v.last_edit_idx, "edit", "Last file edit")
    if v.last_check_idx is not None:
        ok = {"VERIFIED": True, "FAILED": False}.get(v.status)
        by_idx[v.last_check_idx] = Step(v.last_check_idx, "check", "Last check", ok=ok)
    for f in receipt.findings:
        step = by_idx.setdefault(f.event_idx, Step(f.event_idx, "command", f.evidence))
        if f.rule_id not in step.risky:
            step.risky.append(f.rule_id)
    for step in by_idx.values():
        step.risky.sort()
    return [by_idx[i] for i in sorted(by_idx)]
