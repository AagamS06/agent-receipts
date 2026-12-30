"""Command-line entry point for agent-receipts."""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from pathlib import Path

import typer
from pydantic import ValidationError
from rich.console import Console
from rich.markup import escape
from rich.table import Table
from rich.text import Text

from agent_receipts import __version__
from agent_receipts.adapters import load
from agent_receipts.check import (
    digest_matches,
    head_check,
    normalise_digest,
    parse_comment,
)
from agent_receipts.diffmap import DiffMap, build_map, read_diff
from agent_receipts.discovery import (
    belongs_to,
    changed_files,
    edits_in,
    find_session_files,
    parse_since,
    touches,
)
from agent_receipts.github import ACTIONS_BOT, CURRENT_REPO, Publisher, PublishError
from agent_receipts.listing import duration_text, pick, rows
from agent_receipts.models import Event, Receipt, Session
from agent_receipts.policy import Policy, load_policy
from agent_receipts.receipt import build, merged_events, repo_root
from agent_receipts.redact import Redactor
from agent_receipts.render import full_digest, to_json, to_markdown
from agent_receipts.render.diffmap import map_json, map_markdown, summary_markdown
from agent_receipts.render.html import to_html
from agent_receipts.risk import RULES, catalogue_json, catalogue_markdown, fails
from agent_receipts.schema import schema_text
from agent_receipts.timeline import Step, build_timeline, key_steps

app = typer.Typer(
    add_completion=False,
    help="Turn coding-agent session logs into reviewable receipts.",
    no_args_is_help=True,
)
console = Console()
_SLUG = re.compile(r"[A-Za-z0-9-]+/[A-Za-z0-9._-]+")


def _version_callback(value: bool) -> None:
    if value:
        typer.echo(f"agent-receipts {__version__}")
        raise typer.Exit()


@app.callback()
def main(
    version: bool = typer.Option(
        False, "--version", callback=_version_callback, is_eager=True, help="Show version."
    ),
) -> None:
    """agent-receipts — show your work, agent."""


def _touch_list(repo: Path, touching: list[str] | None, changed_since: str | None) -> list[str]:
    files = list(touching or [])
    if changed_since:
        try:
            files += changed_files(repo, changed_since)
        except ValueError as exc:
            console.print(f"[red]error:[/red] --changed-since: {exc}")
            raise typer.Exit(code=2) from exc
        if not files:
            console.print(f"No files changed since {changed_since} in {repo.resolve()}.")
            raise typer.Exit(code=3)
    return files


def _recent_sessions(
    since: str, repo: Path | None, touching: list[str] | None = None
) -> list[Session]:
    """Sessions in the window, newest first, that belong to ``repo`` (ran in it or edited
    a file in it) and, when ``touching`` is given, edited at least one of those files."""
    try:
        seconds = parse_since(since)
    except ValueError as exc:
        console.print(f"[red]error:[/red] {exc}")
        raise typer.Exit(code=2) from exc
    root = repo or Path(".")
    out = []
    for f in sorted(find_session_files(seconds), key=lambda f: f.modified, reverse=True):
        try:
            s = load(f.path, f.harness)
        except (OSError, ValueError):
            continue
        if repo is not None and not belongs_to(s, repo):
            continue
        if touching and not touches(s, root, touching):
            continue
        out.append(s)
    return out


@app.command()
def scan(
    since: str = typer.Option("24h", help="Look back window, e.g. 30m, 24h, 7d."),
    repo: Path = typer.Option(
        None, help="Only sessions that ran inside this folder or edited a file in it."
    ),
    touching: list[str] = typer.Option(
        None, "--touching", help="Only sessions that edited this file (repeatable)."
    ),
    changed_since: str = typer.Option(
        None, "--changed-since", help="Only sessions that edited a file changed since this git ref."
    ),
) -> None:
    """List recent Claude Code / Codex sessions with their verification verdict."""
    root = repo or Path(".")
    files = _touch_list(root, touching, changed_since)
    sessions = _recent_sessions(since, repo, files)
    if not sessions:
        console.print(f"No Claude Code or Codex sessions found in the last {since}.")
        raise typer.Exit(code=3)
    policy = load_policy(Path(".agent-receipts.toml"))
    table = Table(title=f"Agent sessions (last {since})")
    for col in ("Harness", "Ended", "Verdict", "Findings", "Edits here", "Folder"):
        table.add_column(col, overflow="fold")
    for s in sessions:
        r = build([s], policy)
        ended = s.ended_at.astimezone().strftime("%Y-%m-%d %H:%M") if s.ended_at else "?"
        worst = r.findings[0].severity if r.findings else "-"
        table.add_row(
            s.harness,
            ended,
            r.verdict.status,
            f"{len(r.findings)} (worst: {worst})",
            str(len(edits_in(s, root))),
            (s.cwd or "?").replace(str(Path.home()), "~"),
        )
    console.print(table)


def _load_receipt_json(path: Path) -> Receipt:
    try:
        return Receipt.model_validate_json(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValidationError) as exc:
        first = str(exc).splitlines()[0]
        console.print(f"[red]error:[/red] {path} is not a valid agent-receipts receipt: {first}")
        raise typer.Exit(code=2) from exc


@dataclass
class Made:
    receipt: Receipt
    steps: list[Step]
    partial: bool
    sessions: list[Session]
    events: list[Event]
    from_files: bool  # sessions were passed on the command line (trust their cwd)


def _diff_for(base: str | None, made: Made, repo: Path, policy: Policy) -> DiffMap | None:
    """The diff map behind ``--diff-base``, built from the same sessions as the receipt."""
    if base is None:
        return None
    if not made.sessions:
        console.print(
            "[red]error:[/red] --diff-base needs session logs; a saved JSON receipt has no edits"
        )
        raise typer.Exit(code=2)
    try:
        commit, hunks, skipped = read_diff(repo, base)
    except ValueError as exc:
        console.print(f"[red]error:[/red] --diff-base {base}: {exc}", markup=False)
        raise typer.Exit(code=2) from exc
    top = Path(repo_root([], str(repo.resolve())) or repo.resolve())
    return build_map(
        commit,
        hunks,
        made.sessions,
        made.events,
        top,
        Redactor(policy.extra_patterns, policy.max_output_chars),
        skipped=skipped,
        trust_cwd=made.from_files,
    )


def _make_receipt(
    files: list[Path] | None,
    repo: Path,
    since: str,
    all_sessions: bool,
    touching: list[str] | None,
    changed_since: str | None,
    policy: Policy,
    session_ids: list[str] | None = None,
) -> Made:
    """Build (and redact) a receipt from session logs, or load one saved with ``-f json``.

    Also returns the redacted timeline for the HTML receipt and whether it is partial
    (a saved JSON receipt carries no events, so only the steps it names can be shown),
    plus the sessions and merged events (empty for a saved receipt) for ``--diff-base``."""
    redactor = Redactor(policy.extra_patterns, policy.max_output_chars)
    given = list(files or [])
    for f in given:
        if not f.is_file():
            console.print(f"[red]error:[/red] no such file: {f}")
            raise typer.Exit(code=2)
    receipts = [f for f in given if f.suffix.lower() == ".json"]
    if receipts:
        if len(given) > 1:
            console.print("[red]error:[/red] pass one receipt .json, or session .jsonl files")
            raise typer.Exit(code=2)
        saved = redactor.receipt(_load_receipt_json(receipts[0]))
        return Made(saved, key_steps(saved), True, [], [], False)
    sessions: list[Session] = []
    for f in given:
        try:
            sessions.append(load(f))
        except ValueError as exc:
            console.print(f"[red]error:[/red] {exc}")
            raise typer.Exit(code=2) from exc
    if session_ids:
        if given or touching or changed_since:
            console.print(
                "[red]error:[/red] --session picks sessions by id; don't combine it with "
                "session files, --touching or --changed-since"
            )
            raise typer.Exit(code=2)
        try:
            sessions = pick(_recent_sessions(since, None), session_ids)
        except ValueError as exc:
            console.print(f"[red]error:[/red] {escape(str(exc))} (last {since}; widen --since?)")
            raise typer.Exit(code=2) from exc
    elif not given:
        wanted = _touch_list(repo, touching, changed_since)
        found = _recent_sessions(since, repo, wanted)
        sessions = found if all_sessions else found[:1]
    if not sessions:
        scope = " that edited the selected files" if (touching or changed_since) else ""
        console.print(
            f"No agent session{scope} for {repo.resolve()} in the last {since}. "
            "Pass a session file, or widen --since."
        )
        raise typer.Exit(code=3)
    repo_dir = str(repo.resolve()) if not given else None
    events = merged_events(sessions, policy)
    receipt = redactor.receipt(build(sessions, policy, repo_dir, events=events))
    steps = build_timeline(events, receipt, redactor, repo_root(sessions, repo_dir))
    return Made(receipt, steps, False, sessions, events, bool(given))


def _exit_code(receipt: Receipt, policy: Policy) -> int:
    bad = receipt.verdict.status == "FAILED" or (
        receipt.verdict.status == "STALE" and policy.stale_is_failure
    )
    return 1 if bad or fails(receipt.findings, policy.fail_on) else 0


FILES_ARG = typer.Argument(
    None,
    help="Session .jsonl files, or one receipt .json saved with -f json. "
    "Default: the latest session for --repo.",
)
REPO_OPT = typer.Option(Path("."), help="Repository the agent worked in.")
SINCE_OPT = typer.Option("24h", help="Look back window when no files are given.")
ALL_OPT = typer.Option(False, "--all", help="Combine every matching session in the window.")
TOUCHING_OPT = typer.Option(
    None, "--touching", help="Only sessions that edited this file (repeatable)."
)
CHANGED_OPT = typer.Option(
    None,
    "--changed-since",
    help="Only sessions that edited a file changed since this git ref (e.g. origin/main).",
)
DIFF_BASE_OPT = typer.Option(
    None,
    "--diff-base",
    help="Add a diff-map summary vs this git ref (e.g. origin/main): which changed hunks a "
    "logged, tested step wrote. Display only; the JSON receipt and its hash don't change.",
)
SESSION_OPT = typer.Option(
    None,
    "--session",
    help="Use the session with this id (or a prefix of 4+ chars, as `ls` prints it) from the "
    "--since window; repeatable to combine sessions.",
)
POLICY_OPT = typer.Option(
    None, "--policy", help="Policy file (default: <repo>/.agent-receipts.toml)."
)


@app.command("ls")
def ls_cmd(
    since: str = typer.Option("24h", help="Look back window, e.g. 30m, 24h, 7d."),
    repo: Path = typer.Option(
        None, help="Only sessions that ran inside this folder or edited a file in it."
    ),
    touching: list[str] = typer.Option(
        None, "--touching", help="Only sessions that edited this file (repeatable)."
    ),
    changed_since: str = typer.Option(
        None, "--changed-since", help="Only sessions that edited a file changed since this git ref."
    ),
    fmt: str = typer.Option("table", "--format", "-f", help="table or json."),
    limit: int = typer.Option(20, "--limit", "-n", min=1, help="Show at most this many."),
    policy_path: Path = POLICY_OPT,
) -> None:
    """List recent sessions, newest first, with the id to pass to `render --session`, how
    long each ran, the checks it ran, its verdict and its first prompt (redacted).
    Exit 0 = listed, 2 = bad input, 3 = no session found."""
    if fmt not in {"table", "json"}:
        console.print("[red]error:[/red] --format must be table or json")
        raise typer.Exit(code=2)
    root = repo or Path(".")
    files = _touch_list(root, touching, changed_since)
    sessions = _recent_sessions(since, repo, files)
    if not sessions:
        if fmt == "json":
            typer.echo("[]")
        else:
            console.print(f"No Claude Code or Codex sessions found in the last {since}.")
        raise typer.Exit(code=3)
    policy = load_policy(policy_path or root / ".agent-receipts.toml")
    redactor = Redactor(policy.extra_patterns, policy.max_output_chars)
    shown = rows(sessions[:limit], root, policy, redactor)
    if fmt == "json":
        typer.echo(json.dumps([r.as_dict() for r in shown], indent=2))
        return
    more = f", {len(sessions) - limit} more with --limit" if len(sessions) > limit else ""
    table = Table(title=f"Agent sessions (last {since}{more})")
    for col in ("Id", "Harness", "Started", "Length", "Verdict", "Checks", "Edits here"):
        table.add_column(col, no_wrap=col in {"Id", "Started"})
    table.add_column("First prompt", overflow="fold")
    for r, s in zip(shown, sessions, strict=False):
        started = s.started_at.astimezone().strftime("%m-%d %H:%M") if s.started_at else "?"
        checks = ", ".join(r.checks[:3]) + (f" +{len(r.checks) - 3}" if len(r.checks) > 3 else "")
        table.add_row(
            r.short_id,
            r.harness,
            started,
            duration_text(r.duration_s),
            r.verdict,
            Text(checks or "-"),
            str(r.edits_here),
            Text(r.first_prompt or "-"),  # log text: never parsed as Rich markup
        )
    console.print(table)
    window = "" if since == "24h" else f" --since {since}"
    typer.echo(f"Receipt for one: agent-receipts render --session {shown[0].short_id}{window}")


@app.command()
def render(
    files: list[Path] = FILES_ARG,
    repo: Path = REPO_OPT,
    since: str = SINCE_OPT,
    all_sessions: bool = ALL_OPT,
    touching: list[str] = TOUCHING_OPT,
    changed_since: str = CHANGED_OPT,
    fmt: str = typer.Option(
        "md", "--format", "-f", help="md (PR comment), json (CI artifact) or html (timeline page)."
    ),
    out: Path = typer.Option(None, "--out", "-o", help="Write to a file instead of stdout."),
    diff_base: str = DIFF_BASE_OPT,
    session_ids: list[str] = SESSION_OPT,
    policy_path: Path = POLICY_OPT,
) -> None:
    """Build a receipt. Exit 0 = clean, 1 = failed checks or a finding at/above fail_on,
    2 = bad input, 3 = no session found."""
    if fmt not in {"md", "json", "html"}:
        console.print("[red]error:[/red] --format must be md, json or html")
        raise typer.Exit(code=2)
    if diff_base is not None and fmt == "json":
        console.print("[red]error:[/red] --diff-base is for md and html; use `diff-map -f json`")
        raise typer.Exit(code=2)
    policy = load_policy(policy_path or repo / ".agent-receipts.toml")
    made = _make_receipt(
        files, repo, since, all_sessions, touching, changed_since, policy, session_ids
    )
    receipt = made.receipt
    dm = _diff_for(diff_base, made, repo, policy)
    if fmt == "json":
        text = to_json(receipt)
    elif fmt == "html":
        text = to_html(
            receipt, made.steps, partial=made.partial, diff=dm, diff_base=diff_base or ""
        )
    else:
        text = to_markdown(receipt, summary_markdown(dm, diff_base or "") if dm else None)
    if out:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text + ("\n" if not text.endswith("\n") else ""), encoding="utf-8")
        console.print(f"Wrote {out} · {receipt.verdict.status} · {len(receipt.findings)} findings")
    else:
        typer.echo(text)
    code = _exit_code(receipt, policy)
    if code:
        raise typer.Exit(code=code)


@app.command()
def publish(
    files: list[Path] = FILES_ARG,
    pr: int = typer.Option(..., "--pr", min=1, help="Pull request number to comment on."),
    gh_repo: str = typer.Option(
        None,
        "--gh-repo",
        help="GitHub repo as OWNER/NAME (default: the repo gh detects here, or $GH_REPO).",
    ),
    repo: Path = REPO_OPT,
    since: str = SINCE_OPT,
    all_sessions: bool = ALL_OPT,
    touching: list[str] = TOUCHING_OPT,
    changed_since: str = CHANGED_OPT,
    diff_base: str = DIFF_BASE_OPT,
    session_ids: list[str] = SESSION_OPT,
    policy_path: Path = POLICY_OPT,
    dry_run: bool = typer.Option(
        False, "--dry-run", help="Print the comment instead of posting it (no network)."
    ),
    no_fail: bool = typer.Option(
        False, "--no-fail", help="Exit 0 after posting even if the receipt has failures."
    ),
) -> None:
    """Post the receipt as one sticky PR comment (created once, then updated in place) using
    your `gh` login. Same exit codes as render, plus 4 = could not post to GitHub."""
    if gh_repo is not None and not _SLUG.fullmatch(gh_repo):
        console.print("[red]error:[/red] --gh-repo must look like OWNER/NAME")
        raise typer.Exit(code=2)
    policy = load_policy(policy_path or repo / ".agent-receipts.toml")
    made = _make_receipt(
        files, repo, since, all_sessions, touching, changed_since, policy, session_ids
    )
    receipt = made.receipt
    dm = _diff_for(diff_base, made, repo, policy)
    body = to_markdown(receipt, summary_markdown(dm, diff_base or "") if dm else None)
    target = gh_repo or os.environ.get("GH_REPO") or "the current repo"
    if dry_run:
        typer.echo(f"[dry run] would create or update the receipt comment on {target} #{pr}:")
        typer.echo(body)
    else:
        try:
            action, url = Publisher(gh_repo or CURRENT_REPO).upsert(pr, body)
        except PublishError as exc:
            console.print(f"[red]error:[/red] {exc}")
            raise typer.Exit(code=4) from exc
        typer.echo(
            f"{action.capitalize()} receipt comment on PR #{pr} · {receipt.verdict.status} · "
            f"{len(receipt.findings)} findings · {url}"
        )
    code = 0 if no_fail else _exit_code(receipt, policy)
    if code:
        raise typer.Exit(code=code)


@app.command("diff-map")
def diff_map(
    files: list[Path] = typer.Argument(
        None, help="Session .jsonl files. Default: every session that edited a changed file."
    ),
    base: str = typer.Option(
        "origin/main", "--base", "-b", help="Compare with this git ref, like a PR (merge base)."
    ),
    repo: Path = REPO_OPT,
    since: str = typer.Option("7d", help="Look back window when no files are given."),
    fmt: str = typer.Option("md", "--format", "-f", help="md or json."),
    out: Path = typer.Option(None, "--out", "-o", help="Write to a file instead of stdout."),
    unmatched: bool = typer.Option(
        False, "--unmatched", help="Show only hunks (partly) not written by a logged step."
    ),
    fail_unmatched: bool = typer.Option(
        False, "--fail-unmatched", help="Exit 1 if any hunk matches no step."
    ),
    policy_path: Path = POLICY_OPT,
) -> None:
    """Map each changed hunk to the agent step that wrote it, whether checks passed after it,
    and the prompt behind it. Exit 0 = ok, 1 = unmatched hunks (with --fail-unmatched),
    2 = bad input, 3 = nothing changed or no session found."""
    if fmt not in {"md", "json"}:
        console.print("[red]error:[/red] --format must be md or json")
        raise typer.Exit(code=2)
    if unmatched and fmt == "json":
        console.print("[red]error:[/red] --unmatched is for md; filter the JSON on `match`")
        raise typer.Exit(code=2)
    try:
        commit, hunks, skipped = read_diff(repo, base)
    except ValueError as exc:
        console.print(f"[red]error:[/red] --base {base}: {exc}", markup=True)
        raise typer.Exit(code=2) from exc
    if not hunks and not skipped:
        console.print(f"Nothing changed since {base} in {repo.resolve()}.")
        raise typer.Exit(code=3)
    top = Path(repo_root([], str(repo.resolve())) or repo.resolve())
    sessions: list[Session] = []
    for f in files or []:
        if not f.is_file():
            console.print(f"[red]error:[/red] no such file: {f}")
            raise typer.Exit(code=2)
        try:
            sessions.append(load(f))
        except ValueError as exc:
            console.print(f"[red]error:[/red] {exc}")
            raise typer.Exit(code=2) from exc
    if not files:
        changed = sorted({h.path for h in hunks} | set(skipped))
        sessions = _recent_sessions(since, top, changed)
        if not sessions:
            console.print(
                f"No agent session edited the changed files in the last {since}. "
                "Pass a session file, or widen --since."
            )
            raise typer.Exit(code=3)
    policy = load_policy(policy_path or repo / ".agent-receipts.toml")
    result = build_map(
        commit,
        hunks,
        sessions,
        merged_events(sessions, policy),
        top,
        Redactor(policy.extra_patterns, policy.max_output_chars),
        skipped=skipped,
        trust_cwd=bool(files),
    )
    text = map_json(result) if fmt == "json" else map_markdown(result, unmatched)
    missing = result.counts["unmatched"]
    if out:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding="utf-8")
        console.print(f"Wrote {out} · {len(result.hunks)} hunks · {missing} unmatched")
    else:
        typer.echo(text, nl=False)
    if fail_unmatched and missing:
        raise typer.Exit(code=1)


def _pick_comment(comments: list[tuple[str, str]], author: str | None) -> tuple[str, str] | None:
    """Newest receipt comment by ``author``; by default the Actions bot's, else the newest."""
    if author:
        mine = [c for c in comments if c[0] == author]
        return mine[-1] if mine else None
    pool = [c for c in comments if c[0] == ACTIONS_BOT] or comments
    return pool[-1] if pool else None


@app.command()
def check(
    receipt_file: Path = typer.Argument(..., help="Receipt saved with `render -f json`."),
    digest_opt: str = typer.Option(
        None, "--digest", help="Expected sha256 (12–64 hex) from a receipt footer."
    ),
    comment: Path = typer.Option(
        None, "--comment", help="A Markdown receipt (e.g. a saved PR comment) to compare with."
    ),
    pr: int = typer.Option(
        None, "--pr", min=1, help="Fetch the receipt comment on this PR with `gh` and compare."
    ),
    gh_repo: str = typer.Option(None, "--gh-repo", help="GitHub repo as OWNER/NAME for --pr."),
    author: str = typer.Option(
        None,
        "--author",
        help=f"Only trust a --pr comment by this login (default: {ACTIONS_BOT}, else newest).",
    ),
    repo: Path = REPO_OPT,
    policy_path: Path = POLICY_OPT,
    strict: bool = typer.Option(
        False, "--strict", help="Also fail when HEAD has commits made after the receipt."
    ),
) -> None:
    """Check that a receipt is untampered: its hash matches the posted comment (or a
    digest you pass) and it was made at the commit you are reviewing. Exit 0 = ok,
    1 = mismatch, 2 = bad input, 3 = no receipt comment on the PR, 4 = gh failed."""
    if sum(x is not None for x in (digest_opt, comment, pr)) > 1:
        console.print("[red]error:[/red] use one of --digest, --comment or --pr")
        raise typer.Exit(code=2)
    if gh_repo is not None and not _SLUG.fullmatch(gh_repo):
        console.print("[red]error:[/red] --gh-repo must look like OWNER/NAME")
        raise typer.Exit(code=2)
    if not receipt_file.is_file():
        console.print(f"[red]error:[/red] no such file: {receipt_file}")
        raise typer.Exit(code=2)
    policy = load_policy(policy_path or repo / ".agent-receipts.toml")
    redactor = Redactor(policy.extra_patterns, policy.max_output_chars)
    receipt = redactor.receipt(_load_receipt_json(receipt_file))
    actual = full_digest(receipt)
    typer.echo(
        f"receipt  sha256:{actual}  ({receipt.verdict.status}, {len(receipt.findings)} findings)"
    )
    failed = False

    claimed: str | None = None
    source = ""
    if digest_opt is not None:
        try:
            claimed, source = normalise_digest(digest_opt), "--digest"
        except ValueError as exc:
            console.print(f"[red]error:[/red] {exc}")
            raise typer.Exit(code=2) from exc
    elif comment is not None or pr is not None:
        if comment is not None:
            if not comment.is_file():
                console.print(f"[red]error:[/red] no such file: {comment}")
                raise typer.Exit(code=2)
            body, source = comment.read_text(encoding="utf-8", errors="replace"), str(comment)
        else:
            try:
                found = Publisher(gh_repo or CURRENT_REPO).receipt_comments(pr)
            except PublishError as exc:
                console.print(f"[red]error:[/red] {exc}")
                raise typer.Exit(code=4) from exc
            picked = _pick_comment(found, author)
            if picked is None:
                who = f" by {author}" if author else ""
                typer.echo(f"comment  no agent-receipts comment{who} on PR #{pr}")
                raise typer.Exit(code=3)
            body, source = picked[1], f"PR #{pr} comment by {picked[0]}"
        stamp = parse_comment(body)
        if stamp is None:
            console.print(f"[red]error:[/red] {source} has no receipt hash in its footer")
            raise typer.Exit(code=2)
        claimed = stamp.digest
        if stamp.legacy:
            source += " (short v0.2 hash)"
    if claimed is not None:
        if digest_matches(actual, claimed):
            typer.echo(f"comment  OK: {source} matches sha256:{claimed[:12]}")
        else:
            typer.echo(
                f"comment  MISMATCH: {source} says sha256:{claimed[:12]}, the file hashes to "
                f"sha256:{actual[:12]}; the receipt or the comment was changed"
            )
            failed = True

    hc = head_check(receipt.head_sha, repo)
    if hc.state == "current":
        typer.echo(f"head     OK: {hc.detail}")
    elif hc.state == "behind":
        typer.echo(f"head     {'STALE' if strict else 'WARN'}: {hc.detail}")
        failed = failed or strict
    elif hc.state in {"diverged", "unknown-commit"}:
        typer.echo(f"head     MISMATCH: {hc.detail}")
        failed = True
    else:
        typer.echo(f"head     skipped: {hc.detail}")
    if failed:
        raise typer.Exit(code=1)


@app.command()
def schema(
    out: Path = typer.Option(None, "--out", "-o", help="Write to a file instead of stdout."),
    check: Path = typer.Option(
        None, "--check", help="Exit 1 if this file differs from the current schema."
    ),
) -> None:
    """Print the JSON Schema (draft 2020-12) for `render -f json` receipts."""
    text = schema_text()
    if check:
        if not check.is_file():
            console.print(f"[red]error:[/red] no such file: {check}")
            raise typer.Exit(code=2)
        if check.read_text(encoding="utf-8") != text:
            console.print(f"{check} is out of date; run: agent-receipts schema -o {check}")
            raise typer.Exit(code=1)
        console.print(f"{check} is up to date.")
        return
    if out:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding="utf-8")
        console.print(f"Wrote {out}")
    else:
        typer.echo(text, nl=False)


@app.command()
def rules(
    fmt: str = typer.Option("table", "--format", "-f", help="table | markdown | json"),
    out: Path = typer.Option(None, "--out", "-o", help="Write to a file instead of stdout."),
    check: Path = typer.Option(
        None, "--check", help="Exit 1 if this Markdown catalogue differs from the current rules."
    ),
) -> None:
    """List built-in risk rules (or write the rule catalogue as Markdown / JSON)."""
    if check:
        if not check.is_file():
            console.print(f"[red]error:[/red] no such file: {check}")
            raise typer.Exit(code=2)
        if check.read_text(encoding="utf-8") != catalogue_markdown():
            console.print(
                f"{check} is out of date; run: agent-receipts rules -f markdown -o {check}"
            )
            raise typer.Exit(code=1)
        console.print(f"{check} is up to date.")
        return
    if fmt not in {"table", "markdown", "json"}:
        console.print(f"[red]error:[/red] unknown format {fmt!r}; use table, markdown or json")
        raise typer.Exit(code=2)
    if fmt == "table":
        if out:
            console.print("[red]error:[/red] --out needs --format markdown or json")
            raise typer.Exit(code=2)
        table = Table(title=f"Built-in rules ({len(RULES)})")
        for col in ("Id", "Severity", "Title", "Why"):
            table.add_column(col)
        for r in RULES:
            table.add_row(r.id, r.severity, r.title, r.why)
        console.print(table)
        return
    text = (
        catalogue_markdown() if fmt == "markdown" else json.dumps(catalogue_json(), indent=2) + "\n"
    )
    if out:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding="utf-8")
        console.print(f"Wrote {out}")
    else:
        typer.echo(text, nl=False)


if __name__ == "__main__":
    app()
