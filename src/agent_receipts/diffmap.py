"""Map every hunk of a git diff back to the agent step that wrote it.

Deterministic and local: the changed lines of each hunk are compared with the lines the
session log says each edit step added or removed *in that same file*. The newest step that
wrote a line gets it. Nothing is guessed: a hunk whose lines match no step is reported as
``unmatched`` (a person, a shell command, a formatter, or a session that wasn't included).

The map is display data. It is not part of the JSON receipt (schema v1) or its hash, and
it never contains file content, only paths, line numbers, step numbers and redacted text.
"""

from __future__ import annotations

import os
import re
import subprocess
from collections import Counter
from collections.abc import Iterable
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from agent_receipts.classify import segments
from agent_receipts.models import EditPart, Event, Session
from agent_receipts.redact import Redactor
from agent_receipts.verify import verdict

Match = Literal["full", "partial", "file_only", "unmatched"]
Tested = Literal["passed", "failed", "unknown", "none"]

MAP_VERSION = "1"
MAX_UNTRACKED_BYTES = 1_000_000
MIN_FRAGMENT = 4  # shortest piece of a line that may match inside a longer line

_HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
_WORD = re.compile(r"\w")
_WRITES = re.compile(
    r"^(?:sed\b.*\s-i|perl\b.*\s-\w*i|rm\b|mv\b|cp\b|patch\b|truncate\b|"
    r"git (?:apply|checkout|restore|rm|mv|merge|rebase|cherry-pick|revert|stash)\b)"
)
_SCRIPT = re.compile(r"\b(?:python[\d.]*|node|ruby|perl)\b[^\n]*(?:<<|\s-[ce]\b)")
_FORMATS = re.compile(
    r"\b(?:ruff format|ruff check\b.*--fix|black|isort|prettier\b.*(?:--write|-w)|"
    r"eslint\b.*--fix|gofmt\b.*-w|go fmt|cargo fmt|rustfmt|clang-format\b.*-i)\b"
)
_CHECK_ONLY = re.compile(r"--check\b|--diff\b")


@dataclass
class Hunk:
    """One ``git diff -U0`` hunk."""

    path: str
    start: int  # first changed line in the new file (for a pure deletion: the line before it)
    added: list[str] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)


@dataclass
class MappedHunk:
    path: str
    start: int
    end: int
    added: int
    removed: int
    match: Match
    matched_lines: int  # of `lines`
    lines: int  # changed lines that can be compared (blank and bracket-only lines don't count)
    step: int | None = None  # the step that wrote most of the hunk (newest on a tie)
    other_steps: list[int] = field(default_factory=list)
    prompt_step: int | None = None  # the user message that step was answering
    prompt: str = ""
    tested: Tested = "none"
    tested_step: int | None = None
    hint: str = ""  # unmatched/partial hunks: a command that may explain it


@dataclass
class DiffMap:
    base: str
    hunks: list[MappedHunk]
    skipped: list[str] = field(default_factory=list)  # binary or very large files
    sessions: int = 0

    @property
    def counts(self) -> dict[str, int]:
        c = Counter(h.match for h in self.hunks)
        return {k: c.get(k, 0) for k in ("full", "partial", "file_only", "unmatched")}

    def to_dict(self) -> dict[str, Any]:
        return {
            "diff_map_version": MAP_VERSION,
            "base": self.base,
            "sessions": self.sessions,
            "counts": self.counts,
            "skipped": self.skipped,
            "hunks": [asdict(h) for h in self.hunks],
        }


# ---- git ---------------------------------------------------------------------


def _git(root: Path, *args: str) -> str:
    """Run git and decode its output without translating line endings."""
    try:
        out = subprocess.run(["git", *args], cwd=root, capture_output=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ValueError(f"git failed: {exc}") from exc
    if out.returncode != 0:
        err = out.stderr.decode("utf-8", "replace").strip().splitlines()
        raise ValueError(f"git {args[0]}: {err[-1] if err else 'error'}")
    return out.stdout.decode("utf-8", "replace")


def _diff_path(header: str) -> str | None:
    """The path in a ``+++ b/x`` / ``--- a/x`` line, or None for /dev/null."""
    name = header[4:].rstrip("\t\r")
    if name.startswith('"') and name.endswith('"'):  # quotes, tabs or newlines in the name
        raw = name[1:-1].encode("latin-1", "backslashreplace").decode("unicode_escape")
        name = raw.encode("latin-1", "replace").decode("utf-8", "replace")
    return None if name == "/dev/null" else name[2:]


def parse_diff(text: str) -> tuple[list[Hunk], list[str]]:
    """Hunks and binary files of ``git diff -U0`` output.

    Hunk bodies are read by the line counts in their header, so a changed line that looks
    like a header (``--- a/x`` inside a patch file) can't confuse the parser.
    """
    hunks: list[Hunk] = []
    binary: list[str] = []
    lines = text.split("\n")
    old: str | None = None
    path: str | None = None
    i = 0
    while i < len(lines):
        line = lines[i]
        i += 1
        if line.startswith("--- "):
            old = _diff_path(line)
        elif line.startswith("+++ "):
            path = _diff_path(line) or old
        elif line.startswith("Binary files ") and line.endswith(" differ"):
            names = line.removeprefix("Binary files ").removesuffix(" differ").split(" and ")
            kept = [n for n in names if n != "/dev/null"]
            binary.append((kept or names)[-1][2:])
        elif path is not None and (m := _HUNK.match(line)):
            left = int(m.group(2) or 1)
            right = int(m.group(4) or 1)
            hunk = Hunk(path=path, start=int(m.group(3)))
            while i < len(lines) and (left > 0 or right > 0):
                body = lines[i]
                if body.startswith("-") and left > 0:
                    hunk.removed.append(body[1:])
                    left -= 1
                elif body.startswith("+") and right > 0:
                    hunk.added.append(body[1:])
                    right -= 1
                elif not body.startswith("\\"):  # "\ No newline at end of file"
                    break
                i += 1
            hunks.append(hunk)
    return hunks, binary


def read_diff(root: Path, ref: str) -> tuple[str, list[Hunk], list[str]]:
    """(base commit, hunks, skipped files) between ``ref`` and the working tree.

    The base is the merge base of ``ref`` and HEAD, like a pull request, so commits that
    landed on ``ref`` after the branch started don't show up. Untracked files count as added.
    """
    if ref.startswith("-"):
        raise ValueError(f"bad ref {ref!r}")
    top = Path(_git(root, "rev-parse", "--show-toplevel").strip())
    commit = _git(top, "rev-parse", "--verify", f"{ref}^{{commit}}").strip()
    try:
        base = _git(top, "merge-base", commit, "HEAD").strip()
    except ValueError:  # unrelated histories, or a shallow clone
        base = commit
    flags = ["-U0", "-M", "--no-color", "--no-ext-diff", "--no-textconv"]
    flags += ["--src-prefix=a/", "--dst-prefix=b/", "--ignore-submodules"]
    hunks, skipped = parse_diff(_git(top, "-c", "core.quotepath=off", "diff", *flags, base, "--"))
    for name in _git(top, "ls-files", "-z", "--others", "--exclude-standard").split("\0"):
        if not name:
            continue
        file = top / name
        try:
            if file.is_symlink() or file.stat().st_size > MAX_UNTRACKED_BYTES:
                skipped.append(name)
                continue
            data = file.read_bytes()
        except OSError:
            skipped.append(name)
            continue
        if b"\0" in data:
            skipped.append(name)
            continue
        body = data.decode("utf-8", "replace").split("\n")
        if body[-1] == "":
            body.pop()
        if body:
            hunks.append(Hunk(path=name, start=1, added=body))
    return base, sorted(hunks, key=lambda h: (h.path, h.start)), skipped


# ---- matching ----------------------------------------------------------------


def _key(line: str) -> str:
    """A line as compared: surrounding whitespace (indentation, CR) doesn't matter."""
    return line.strip()


def _significant(line: str) -> bool:
    """Blank and bracket-only lines are everywhere, so they prove nothing."""
    return bool(_WORD.search(line))


class _FileEdits:
    """Which step last added / removed each line of one file."""

    def __init__(self) -> None:
        self.added: dict[str, int] = {}
        self.removed: dict[str, int] = {}
        self.fragments: list[tuple[int, str, str]] = []  # (step, "+" or "-", text)
        self.opaque: list[int] = []  # steps that edited the file without logging what changed
        self.deleted: int | None = None

    def add(self, idx: int, part: EditPart) -> None:
        for line in part.added:
            key = _key(line)
            # A whole-file write repeats lines earlier steps wrote: those keep their step.
            if not (part.whole_file and key in self.added):
                self.added[key] = idx
        for line in part.removed:
            self.removed[_key(line)] = idx
        if part.partial:
            for sign, lines in (("+", part.added), ("-", part.removed)):
                # Only the first and last line of a replaced snippet can be incomplete.
                for text in {_key(x) for x in (lines[:1] + lines[-1:])}:
                    if len(text) >= MIN_FRAGMENT and _significant(text):
                        self.fragments.append((idx, sign, text))
        if part.deleted:
            self.deleted = idx

    def step_for(self, sign: str, line: str) -> int | None:
        key = _key(line)
        exact = (self.added if sign == "+" else self.removed).get(key)
        if exact is not None:
            return exact
        hits = [idx for idx, s, text in self.fragments if s == sign and text in key]
        if hits:
            return max(hits)
        return self.deleted if sign == "-" else None


def _relative(path: str, cwd: str | None, root: Path, trust_cwd: bool) -> str | None:
    """``path`` as the repo-relative name git uses, or None when it is outside the repo.

    With ``trust_cwd`` (session files named by the user) a path inside the session's own
    folder counts too: the log may come from another checkout, worktree or machine.
    """
    p = Path(os.path.normpath(Path(cwd or ".") / path))
    bases = [root, Path(os.path.realpath(root))]
    if trust_cwd and cwd:
        bases.append(Path(os.path.normpath(cwd)))
    for base in bases:
        try:
            return p.relative_to(base).as_posix()
        except ValueError:
            continue
    return None


def _step_folders(sessions: Iterable[Session]) -> list[str | None]:
    """The working folder behind each step of :func:`~agent_receipts.receipt.merged_events`."""
    first = datetime.min.replace(tzinfo=UTC)
    ordered = sorted(sessions, key=lambda s: s.started_at or first)
    return [s.cwd for s in ordered for _ in s.events]


def _index(
    events: list[Event], folders: list[str | None], root: Path, trust_cwd: bool
) -> dict[str, _FileEdits]:
    files: dict[str, _FileEdits] = {}
    for ev, cwd in zip(events, folders, strict=True):
        if ev.kind != "file_edit" or ev.failed:
            continue
        logged = set()
        for part in ev.edits:
            logged.add(part.path)
            if rel := _relative(part.path, cwd, root, trust_cwd):
                files.setdefault(rel, _FileEdits()).add(ev.idx, part)
        for raw in ev.paths:
            if raw not in logged and not ev.edits:
                if rel := _relative(raw, cwd, root, trust_cwd):
                    files.setdefault(rel, _FileEdits()).opaque.append(ev.idx)
    return files


def _tested_after(events: list[Event], step: int) -> tuple[Tested, int | None]:
    """Did checks pass after ``step``? Same rules as the receipt's verdict."""
    checks = [e for e in events if e.idx > step and "check" in e.labels]
    if not checks:
        return "none", None
    v = verdict([events[step], *checks])
    if v.status == "FAILED":
        return "failed", v.last_check_idx
    if all(e.exit_code is None for e in checks):
        return "unknown", v.last_check_idx
    return "passed", v.last_check_idx


def _hint(events: list[Event], path: str, redactor: Redactor) -> str:
    """The newest command that could have changed ``path`` outside the edit tools.

    Commands that name the file come first (``sed -i``, ``> file``, an inline script); a
    formatter, which may touch any file, is only suggested when there is none.
    """
    name = rf"(?<![\w.-]){re.escape(Path(path).name)}(?![\w-])"
    named = re.compile(name)
    redirect = re.compile(rf"(?:>|\btee\b(?:\s+-a)?)\s*['\"]?(?:[^\s'\"<>|;&]*/)?{name}")

    def say(ev: Event, command: str) -> str:
        text = " ".join((redactor.text(command, limit=False) or "").split()).replace("`", "'")
        return f"step {ev.idx} ran `{text if len(text) <= 80 else text[:79] + '…'}`"

    fallback = ""
    for ev in reversed(events):
        if ev.kind != "command" or not ev.command:
            continue
        if _SCRIPT.search(ev.command) and named.search(ev.command):
            return f"step {ev.idx} ran an inline script that names this file"
        for seg in segments(ev.command):
            if redirect.search(seg) or (_WRITES.search(seg) and named.search(seg)):
                return say(ev, seg)
            if not fallback and _FORMATS.search(seg) and not _CHECK_ONLY.search(seg):
                fallback = say(ev, seg)
    return fallback


def build_map(
    base: str,
    hunks: list[Hunk],
    sessions: list[Session],
    events: list[Event],
    root: Path,
    redactor: Redactor,
    skipped: list[str] | None = None,
    trust_cwd: bool = False,
) -> DiffMap:
    """Attribute ``hunks`` to ``events`` (the merged, classified events of ``sessions``)."""
    files = _index(events, _step_folders(sessions), root, trust_cwd)
    out: list[MappedHunk] = []
    for h in hunks:
        lines = [("+", x) for x in h.added] + [("-", x) for x in h.removed]
        telling = [x for x in lines if _significant(x[1])] or lines
        edits = files.get(h.path)
        steps: Counter[int] = Counter()
        if edits:
            for sign, line in telling:
                step = edits.step_for(sign, line)
                if step is not None:
                    steps[step] += 1
        hits = sum(steps.values())
        match: Match = "unmatched"
        if hits:
            match = "full" if hits == len(telling) else "partial"
        elif edits and edits.opaque:
            match = "file_only"
            steps[edits.opaque[-1]] = 0
        row = MappedHunk(
            path=redactor.text(h.path, limit=False) or "",
            start=h.start,
            end=h.start + max(len(h.added) - 1, 0),
            added=len(h.added),
            removed=len(h.removed),
            match=match,
            matched_lines=hits,
            lines=len(telling),
        )
        if steps:
            row.step = max(steps, key=lambda s: (steps[s], s))
            row.other_steps = sorted(s for s in steps if s != row.step)
            row.tested, row.tested_step = _tested_after(events, max(steps))
            for ev in reversed(events[: row.step]):
                if ev.kind == "user_msg" and ev.text and not ev.text.lstrip().startswith("<"):
                    text = " ".join((redactor.text(ev.text, limit=False) or "").split())
                    row.prompt_step = ev.idx
                    row.prompt = text if len(text) <= 120 else text[:119] + "…"
                    break
        if match in {"unmatched", "partial"}:
            row.hint = _hint(events, h.path, redactor)
        out.append(row)
    return DiffMap(
        base=base,
        hunks=out,
        skipped=[redactor.text(s, limit=False) or "" for s in skipped or []],
        sessions=len(sessions),
    )
