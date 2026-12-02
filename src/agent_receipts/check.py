"""Tamper checks for receipts: does a posted comment match the receipt file, and does the
receipt describe the commit you are about to merge?

Every Markdown receipt ends with a hidden line
``<!-- agent-receipts:sha256=<64 hex> head=<commit> -->``. Untrusted text in a receipt
is HTML-escaped by the renderer, so that line can only come from the footer. Receipts
posted by v0.2 only carry the short ``receipt sha256:<12 hex>`` in the visible footer;
those are still understood (the last occurrence wins).
"""

from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

_FOOTER = re.compile(r"<!-- agent-receipts:sha256=([0-9a-f]{64})(?: head=([0-9a-f]{7,40}))? -->")
_LEGACY = re.compile(r"receipt sha256:([0-9a-f]{12})\b")
_HEXISH = re.compile(r"[0-9a-fA-F]{12,64}")

HeadState = Literal["current", "behind", "diverged", "unknown-commit", "no-git", "no-head"]


@dataclass(frozen=True)
class CommentStamp:
    """What a posted receipt comment claims about itself."""

    digest: str
    head: str | None
    legacy: bool = False


def parse_comment(markdown: str) -> CommentStamp | None:
    """Read the receipt hash (and head commit) a Markdown receipt was rendered with."""
    stamps = _FOOTER.findall(markdown)
    if stamps:
        digest, head = stamps[-1]
        return CommentStamp(digest, head or None)
    legacy = _LEGACY.findall(markdown)
    if legacy:
        return CommentStamp(legacy[-1], None, legacy=True)
    return None


def normalise_digest(value: str) -> str:
    """Validate a user-supplied digest (12–64 hex, optional ``sha256:`` prefix)."""
    v = value.strip().removeprefix("sha256:")
    if not _HEXISH.fullmatch(v):
        raise ValueError("a digest is 12 to 64 hex characters, e.g. sha256:3f9c2a1b7d4e")
    return v.lower()


def digest_matches(actual: str, claimed: str) -> bool:
    """``claimed`` may be the full 64-character hash or a prefix of at least 12."""
    return len(claimed) >= 12 and actual.startswith(claimed.lower())


@dataclass(frozen=True)
class HeadCheck:
    state: HeadState
    detail: str
    behind: int = 0

    @property
    def ok(self) -> bool:
        return self.state == "current"


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess[str] | None:
    try:
        return subprocess.run(
            ["git", *args], cwd=repo, capture_output=True, text=True, timeout=10, check=False
        )
    except (OSError, subprocess.TimeoutExpired):
        return None


def head_check(receipt_head: str | None, repo: Path) -> HeadCheck:
    """Compare the commit a receipt was made at with ``repo``'s current HEAD."""
    if not receipt_head:
        return HeadCheck("no-head", "the receipt has no head commit (made outside a git repo)")
    if not re.fullmatch(r"[0-9a-fA-F]{7,40}", receipt_head):
        return HeadCheck("unknown-commit", "the receipt's head commit is not a commit id")
    if not repo.is_dir():
        return HeadCheck("no-git", f"{repo} is not a folder")
    now = _git(repo, "rev-parse", "HEAD")
    if now is None or now.returncode != 0:
        return HeadCheck("no-git", f"{repo} is not a git repository with commits")
    current = now.stdout.strip()
    full = _git(repo, "rev-parse", "--verify", "--quiet", f"{receipt_head}^{{commit}}")
    if full is None or full.returncode != 0:
        return HeadCheck(
            "unknown-commit",
            f"commit {receipt_head[:7]} is not in this clone (fetch the PR branch, or it was "
            "rewritten)",
        )
    made_at = full.stdout.strip()
    if made_at == current:
        return HeadCheck("current", f"receipt was made at HEAD ({current[:7]})")
    anc = _git(repo, "merge-base", "--is-ancestor", made_at, current)
    if anc is not None and anc.returncode == 0:
        count = _git(repo, "rev-list", "--count", f"{made_at}..{current}")
        n = int(count.stdout.strip()) if count and count.returncode == 0 else 0
        return HeadCheck(
            "behind",
            f"receipt was made at {made_at[:7]}; HEAD ({current[:7]}) is {n} commit"
            f"{'s' if n != 1 else ''} later, and those commits are not covered by it",
            behind=n,
        )
    return HeadCheck(
        "diverged",
        f"receipt was made at {made_at[:7]}, which is not in HEAD's history ({current[:7]}); "
        "the branch was rebased or the receipt belongs to another branch",
    )
