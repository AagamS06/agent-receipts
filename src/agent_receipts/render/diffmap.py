"""Render a :class:`~agent_receipts.diffmap.DiffMap` as Markdown or JSON."""

from __future__ import annotations

import json
from itertools import groupby

from agent_receipts.diffmap import DiffMap, MappedHunk
from agent_receipts.render import md_code, md_text

MAX_ROWS = 200


def _cell(text: str) -> str:
    """A pipe inside a code span still ends a GitHub table cell."""
    return text.replace("\\|", "|").replace("|", "\\|")


def _lines(h: MappedHunk) -> str:
    if not h.added:
        return f"after {h.start}"
    return str(h.start) if h.start == h.end else f"{h.start}–{h.end}"


def _wrote(h: MappedHunk) -> str:
    if h.match == "unmatched":
        return "**no step matches**"
    if h.match == "file_only":
        return f"step {h.step}? (file edited, lines not logged)"
    text = f"step {h.step}"
    if h.other_steps:
        shown = ", ".join(map(str, h.other_steps[:4]))
        text += f" (+ {shown}{', …' if len(h.other_steps) > 4 else ''})"
    if h.match == "partial":
        text += f", {h.matched_lines} of {h.lines} lines"
    return text


def _tested(h: MappedHunk) -> str:
    if h.step is None:
        return "–"
    return {
        "passed": f"✔ step {h.tested_step}",
        "failed": f"✖ step {h.tested_step}",
        "unknown": f"? step {h.tested_step} (no exit code)",
        "none": "no check after it",
    }[h.tested]


def _why(h: MappedHunk) -> str:
    parts = []
    if h.prompt:
        parts.append(f"{md_text(h.prompt)} (step {h.prompt_step})")
    if h.hint:
        parts.append(f"maybe {md_text(h.hint)}")
    return _cell(" · ".join(parts)) or "–"


def map_markdown(m: DiffMap, only_unmatched: bool = False) -> str:
    """A table per file: changed lines, the step that wrote them, tested after, and why."""
    c = m.counts
    total = len(m.hunks)
    out = [f"### Diff map: {c['full']} of {total} hunks written by a logged agent step", ""]
    out.append(
        f"{c['full']} matched · {c['partial']} partly matched · {c['file_only']} file only · "
        f"{c['unmatched']} unmatched · {m.sessions} session{'' if m.sessions == 1 else 's'} · "
        f"base {m.base[:7]}"
    )
    rows = [h for h in m.hunks if not only_unmatched or h.match in {"unmatched", "partial"}]
    for path, group in groupby(rows[:MAX_ROWS], key=lambda h: h.path):
        out += ["", f"**{md_code(path)}**", "", "| Lines | +/− | Written by | Tested after | Why |"]
        out.append("|---|---|---|---|---|")
        out += [
            f"| {_lines(h)} | +{h.added} −{h.removed} | {_wrote(h)} | {_tested(h)} | {_why(h)} |"
            for h in group
        ]
    if not rows:
        out += ["", "Nothing unmatched." if total else "No changed lines."]
    if len(rows) > MAX_ROWS:
        out += ["", f"… and {len(rows) - MAX_ROWS} more hunks (use `-f json` for all of them)"]
    if m.skipped:
        shown = ", ".join(md_code(s) for s in m.skipped[:10])
        more = f" and {len(m.skipped) - 10} more" if len(m.skipped) > 10 else ""
        out += ["", f"Not compared (binary or too large): {shown}{more}"]
    return "\n".join(out) + "\n"


def map_json(m: DiffMap) -> str:
    return json.dumps(m.to_dict(), indent=2, ensure_ascii=False) + "\n"


# ---- summary inside a receipt (render / publish --diff-base) --------------------

MAX_ATTENTION = 20


def needs_attention(h: MappedHunk) -> str:
    """Why a reviewer should look at this hunk first, or "" if it is fully accounted for."""
    if h.match == "unmatched":
        return "no logged step wrote it"
    if h.match == "file_only":
        return "file edited, lines not logged"
    if h.tested == "failed":
        return "checks after it failed"
    if h.tested == "none":
        return "no check ran after it"
    if h.tested == "unknown":
        return "check after it has no exit code"
    if h.match == "partial":
        return f"only {h.matched_lines} of {h.lines} lines match a step"
    return ""


def tested_count(m: DiffMap) -> int:
    """Hunks a logged step wrote (fully) whose next check passed."""
    return sum(1 for h in m.hunks if h.match == "full" and h.tested == "passed")


def summary_line(m: DiffMap, base_ref: str) -> str:
    """One sentence for the receipt: how much of the diff a logged, tested step explains."""
    c = m.counts
    total = len(m.hunks)
    if not total:
        return f"no changed lines since {md_code(base_ref)}"
    return (
        f"{c['full']} of {total} hunks since {md_code(base_ref)} written by a logged agent step · "
        f"{tested_count(m)} tested after · {c['partial']} partly matched · "
        f"{c['unmatched'] + c['file_only']} not explained"
    )


def summary_markdown(m: DiffMap, base_ref: str) -> str:
    """The diff-map block of a Markdown receipt (display only: not in the JSON or its hash)."""
    out = [f"**Diff map:** {summary_line(m, base_ref)}"]
    flagged = [(h, needs_attention(h)) for h in m.hunks]
    flagged = [(h, why) for h, why in flagged if why]
    if flagged:
        out += ["", f"<details><summary>{len(flagged)} hunks to review first</summary>", ""]
        out.append("| File | Lines | Written by | Why |")
        out.append("|---|---|---|---|")
        for h, why in flagged[:MAX_ATTENTION]:
            hint = f" · maybe {md_text(h.hint)}" if h.hint else ""
            out.append(
                f"| {_cell(md_code(h.path))} | {_lines(h)} | {_wrote(h)} | {why}{_cell(hint)} |"
            )
        if len(flagged) > MAX_ATTENTION:
            out.append(f"| … | | | and {len(flagged) - MAX_ATTENTION} more |")
        out += ["", "Full table: `agent-receipts diff-map`", "", "</details>"]
    if m.skipped:
        out += ["", f"Not compared (binary or too large): {len(m.skipped)} files"]
    return "\n".join(out)
