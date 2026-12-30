"""`agent-receipts ls`: one line per recent session, with an id you can pass to `--session`.

Everything shown comes from the same parse + verdict as a receipt. The first prompt goes
through the :class:`~agent_receipts.redact.Redactor` (it can hold pasted secrets) and is
cut to one short line. Nothing here is written to a receipt or its hash.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from pathlib import Path

from agent_receipts.discovery import edits_in
from agent_receipts.models import Session
from agent_receipts.policy import Policy
from agent_receipts.receipt import build
from agent_receipts.redact import Redactor

PROMPT_CHARS = 60
SHORT_ID = 8
#: Shortest prefix accepted by ``--session`` (shorter ones match too much).
MIN_PREFIX = 4


@dataclass(frozen=True)
class Row:
    """One session as `ls` shows it."""

    session_id: str
    short_id: str
    harness: str
    path: str
    cwd: str | None
    started_at: str | None
    ended_at: str | None
    duration_s: int | None
    events: int
    edits_here: int
    checks: list[str]
    verdict: str
    findings: int
    worst: str | None
    first_prompt: str | None

    def as_dict(self) -> dict[str, object]:
        return asdict(self)


def session_key(s: Session) -> str:
    """The id `ls` prints and `--session` matches: the log's session id, else the file name."""
    return s.session_id or Path(s.path).stem


def _one_line(text: str, limit: int) -> str:
    flat = re.sub(r"\s+", " ", text).strip()
    return flat if len(flat) <= limit else flat[: limit - 1].rstrip() + "…"


def first_prompt(s: Session, redactor: Redactor, limit: int = PROMPT_CHARS) -> str | None:
    """The first thing the human asked, redacted and on one line.

    Harness bookkeeping that arrives as a user message (``<command-name>``, ``<system-…>``
    and similar tags) is skipped when a real prompt follows it."""
    texts = [e.text for e in s.events if e.kind == "user_msg" and e.text and e.text.strip()]
    if not texts:
        return None
    real = [t for t in texts if not t.lstrip().startswith("<")]
    clean = redactor.text((real or texts)[0], limit=False) or ""
    return _one_line(clean, limit) or None


def _short_ids(keys: list[str]) -> list[str]:
    """8-character ids, made longer only where two sessions would print the same one."""
    width = SHORT_ID
    while width < max((len(k) for k in keys), default=0):
        cut = [k[:width] for k in keys]
        if len(set(cut)) == len(set(keys)):
            return cut
        width += 4
    return list(keys)


def rows(sessions: list[Session], root: Path, policy: Policy, redactor: Redactor) -> list[Row]:
    """Rows for ``sessions`` (keep their order), with edits counted inside ``root``."""
    keys = [session_key(s) for s in sessions]
    out: list[Row] = []
    for s, key, short in zip(sessions, keys, _short_ids(keys), strict=True):
        r = build([s], policy)
        duration = None
        if s.started_at and s.ended_at:
            duration = max(0, int((s.ended_at - s.started_at).total_seconds()))
        out.append(
            Row(
                session_id=key,
                short_id=short,
                harness=s.harness,
                path=s.path,
                cwd=s.cwd,
                started_at=s.started_at.isoformat() if s.started_at else None,
                ended_at=s.ended_at.isoformat() if s.ended_at else None,
                duration_s=duration,
                events=len(s.events),
                edits_here=len(edits_in(s, root)),
                checks=list(r.verdict.checks),
                verdict=r.verdict.status,
                findings=len(r.findings),
                worst=r.findings[0].severity if r.findings else None,
                first_prompt=first_prompt(s, redactor),
            )
        )
    return out


def duration_text(seconds: int | None) -> str:
    """``42s``, ``7m``, ``1h05`` — or ``?`` when the log has no timestamps."""
    if seconds is None:
        return "?"
    if seconds < 60:
        return f"{seconds}s"
    if seconds < 3600:
        return f"{seconds // 60}m"
    return f"{seconds // 3600}h{seconds % 3600 // 60:02d}"


def pick(sessions: list[Session], wanted: list[str]) -> list[Session]:
    """Sessions whose id starts with each of ``wanted`` (in the order asked, no repeats).

    Raises ``ValueError`` for a prefix that is too short, matches nothing, or matches
    more than one session; the message names the candidates so the user can pick."""
    out: list[Session] = []
    for w in wanted:
        w = w.strip()
        if len(w) < MIN_PREFIX:
            raise ValueError(f"--session {w!r}: give at least {MIN_PREFIX} characters of the id")
        hits = [s for s in sessions if session_key(s).startswith(w)]
        if not hits:
            raise ValueError(f"--session {w}: no session with that id in the window")
        if len({session_key(s) for s in hits}) > 1:
            names = ", ".join(sorted({session_key(s) for s in hits})[:5])
            raise ValueError(f"--session {w} matches several sessions ({names}); add characters")
        for s in hits:
            if all(s is not o for o in out):
                out.append(s)
    return out
