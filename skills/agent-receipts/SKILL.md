---
name: agent-receipts
description: Turn a Claude Code or Codex CLI session log into a reviewable "receipt" for the code that agent wrote — did tests or lint run after the last edit (VERIFIED / STALE / FAILED / UNVERIFIED), which risky actions happened (rm -rf, force push, .env reads, curl | sh, DROP TABLE, CI edits), what the agent assumed, which files changed, and tools / MCP / tokens used — using the offline agent-receipts CLI. Use it when someone asks "what did the agent actually do?", "did the agent run the tests?", "is this AI-written PR safe to merge?", "make a receipt / summary of my Claude Code or Codex session", or wants a Markdown PR comment, JSON summary or a shareable HTML page with a step-by-step timeline of an agent session, or asks to "post the receipt on my PR" / set up the agent-receipts GitHub Action, or asks "which agent step wrote this line / hunk?", "which parts of this diff did the agent not write?" or "was this hunk tested after it was written?", or asks "was this receipt edited?" / "does the receipt match this commit?". It reads local logs only; the only thing it can send is the redacted receipt, to a PR, when asked.
---

# agent-receipts

Reads coding-agent session logs (Claude Code `~/.claude/projects/**/*.jsonl`, Codex `~/.codex/sessions/**/rollout-*.jsonl` or `codex exec --json` output) and writes a receipt. Deterministic rules, no LLM. No network, except `publish`, which posts the redacted receipt to a GitHub PR through the user's `gh` login.

## 1. Install

Python 3.11+.

```bash
pip install "git+https://github.com/AagamS06/agent-receipts.git@v0.8.0"
agent-receipts --version      # agent-receipts 0.8.0
```

## 2. Inputs

- **Nothing**: run inside the repo the agent worked in; `render` picks the latest session that ran inside it or edited a file inside it (`--since 24h` window).
- **A branch / PR**: `--changed-since origin/main` keeps only sessions that edited a file changed since that git ref (committed, uncommitted or untracked); add `--all` to combine them. `--touching FILE` (repeatable) does the same for named files.
- **A session file**: pass the `.jsonl` path. The harness is auto-detected.
- **Several sessions**: `--all --since 2h` combines every matching session.
- **Specific sessions by id**: `--session ID` (from `ls`; a prefix of 4+ characters works; repeatable) on `render` / `publish`, searched in the `--since` window. Not combinable with session files, `--touching` or `--changed-since`.
- **A saved receipt**: one `.json` written with `render -f json` (for `render`, `publish` or `check`).
- **Something to check against** (for `check`): a posted comment saved as a file (`--comment`), a digest from a footer (`--digest sha256:…`), or `--pr N` to fetch the comment with `gh`.
- **A PR number** (for `publish`): `--pr N`; the repo comes from `gh` in the current folder, or `--gh-repo OWNER/NAME`. Needs the GitHub CLI logged in (`gh auth login`).
- **A git ref to compare with** (for `diff-map`): `--base origin/main` (default); the merge base with HEAD is used, plus uncommitted and untracked files.
- **Policy (optional)**: `.agent-receipts.toml` in the repo root (copy `.agent-receipts.example.toml`): extra test/lint commands, `fail_on`, severity overrides, project rules (`path_glob` or `command_regex`), redaction patterns.

Example sessions in the repo: `examples/claude-code-session.jsonl`, `examples/codex-rollout.jsonl`. Runnable `diff-map` demo: `sh examples/diff-map/try-it.sh`.

## 3. Run

```bash
agent-receipts scan --since 24h [--repo .]           # table: harness, time, verdict, findings, edits in repo, folder
agent-receipts ls --since 7d [--repo .] [-f json]    # newest first: id, length, checks run, verdict, first prompt (redacted)
agent-receipts render --session 3f1c9a2e --since 7d  # receipt for the session ls listed with that id
agent-receipts render                                # Markdown receipt for the latest session in this repo
agent-receipts render path/to/session.jsonl -o receipt.md
agent-receipts render --all --since 2h -f json -o receipt.json
agent-receipts render --all --changed-since origin/main -o receipt.md   # all agent work behind this branch
agent-receipts render receipt.json                   # re-render a saved JSON receipt as Markdown
agent-receipts render path/to/session.jsonl -f html -o receipt.html   # one-page HTML receipt + timeline
agent-receipts render --all --changed-since origin/main --diff-base origin/main   # receipt + diff-map summary
agent-receipts publish --pr 12 --all --changed-since origin/main --dry-run   # preview the PR comment
agent-receipts publish --pr 12 --all --changed-since origin/main             # post / update it
agent-receipts check receipt.json --pr 12           # posted comment matches the file? made at HEAD?
agent-receipts check receipt.json --digest sha256:3f9c2a1b7d4e --strict
agent-receipts diff-map --base origin/main          # each changed hunk -> agent step, prompt, tested after?
agent-receipts diff-map --base origin/main --unmatched   # only hunks the log does not (fully) explain
agent-receipts diff-map path/to/session.jsonl --base main -f json
agent-receipts schema [-o receipt.v1.json]           # JSON Schema of the -f json output
agent-receipts rules                                 # list the 25 built-in rules with why each matters
agent-receipts rules -f json                         # same, as data (id, severity, title, why, patterns, example)
```

Exit codes for `render` and `publish`: `0` clean · `1` FAILED verdict (or STALE when `stale_is_failure = true`) or a finding at/above `fail_on` (default `high`) · `2` bad input (incl. an unknown `--changed-since` ref or not a git repo) · `3` no session found (or no session edited the selected files) · `4` (`publish`) could not post (gh missing, not logged in, no access). `publish --no-fail` exits 0 after posting.
Exit codes for `check`: `0` ok · `1` hash mismatch, or the receipt's commit is not in HEAD's history (rebased / other branch / not fetched), or (with `--strict`) HEAD has commits made after the receipt · `2` bad input · `3` no receipt comment on the PR · `4` `gh` failed.

Real output for `examples/claude-code-session.jsonl` (exit 1 because of the high finding):

```markdown
### 🧾 Agent receipt — ✔ VERIFIED
`pytest -q && ruff check .` ran at step 14 after the final edit (step 12) and passed.

| Files | Commands | Findings | Tokens |
|---|---|---|---|
| 2 | 3 | 1 high | 12k |

> [!WARNING]
> **GIT002 · high** — Force push: `git push --force origin fix/rate-limit` (step 16)
```

Every Markdown receipt ends with `receipt sha256:<12 hex> · head <sha>` and a hidden full hash. `check` re-hashes the JSON receipt (after the same redaction `render` applies) and compares; real output (receipt for `examples/codex-rollout.jsonl`, two commits added after it):

```text
receipt  sha256:2df45a7c7f352fadda930c57179a6b131e15391c35d745e73088596ab92dff50  (FAILED, 1 findings)
comment  OK: comment.md matches sha256:2df45a7c7f35
head     WARN: receipt was made at a604c65; HEAD (10fdf5f) is 2 commits later, and those commits are not covered by it
```

With `--pr`, `check` trusts the newest receipt comment by `github-actions[bot]` (else the newest one, and it names the author); pass `--author LOGIN` to pin it. `WARN` on head is normal when a PR got human commits after the receipt — say which commits aren't covered.

HTML (`-f html`): one offline page (no network, inline CSS, CSP `default-src 'none'`) with the verdict, findings and a timeline of every step. A coloured bracket joins the last edit and the last check (green = verified, amber = stale, red = failed); risky steps show the rule id. Rendered from a session log it shows all steps (capped at 300 rows; the last edit, last check and risky steps are always kept). Rendered from a saved `.json` it shows only the steps the receipt names, since the JSON holds no events. It carries the same receipt hash, so `check receipt.json --comment receipt.html` works. Point the user to the file; don't paste its HTML into chat.

`ls`: one row per session, newest first — `Id` (pass it to `--session`), harness, start time, length, `Checks` (the test/lint commands it ran), verdict, files it edited inside `--repo`, and the first prompt (redacted, one line). When the user asks for a receipt but several sessions ran, run `ls`, ask (or pick by the prompt) and use `render --session ID` with the same `--since`. `-f json` adds the full id, log path, cwd, start/end times and findings count. Exit `3` = no session in the window.

`diff-map` walks the git diff hunk by hunk. Columns: changed lines, the step that wrote them, whether tests/lint passed after that step, and the prompt it was answering. Real output (one row; from `examples/diff-map`):

```markdown
**`limiter.py`**

| Lines | +/− | Written by | Tested after | Why |
|---|---|---|---|---|
| 11 | +1 −1 | step 1 | ✔ step 6 | The rate limiter lets bursts through. Cap it and add a test. (step 0) |
```

`match` in `-f json`: `full` (every telling line was written by logged steps), `partial`, `file_only` (a step edited the file, lines not logged: `codex exec --json`, notebooks), `unmatched` (no step wrote it). Without files it uses every session from the last 7 days that edited a changed file. Exit codes: `0` ok · `1` unmatched hunks with `--fail-unmatched` · `2` bad input or unknown ref · `3` nothing changed, or no session found.

`--diff-base REF` (on `render` md/html and `publish`) adds a diff-map summary to the receipt from the same sessions: a line like "4 of 6 hunks since HEAD written by a logged agent step · 3 tested after · 0 partly matched · 2 not explained", then a folded table of hunks to review first (unmatched, file only, partly matched, or no passing check after them). In HTML it is a card with tiles and links to timeline steps. It is display only (not in the JSON or its hash, so `check` is unaffected), needs session logs (a saved `.json` → exit 2) and is refused with `-f json` (use `diff-map -f json`).

`publish` keeps one comment per PR: it creates it the first time and edits the same comment afterwards (only a receipt comment by the same account).

GitHub Action for CI (the user commits `.agent-receipts/receipt.json` made with `render --all --changed-since origin/main -f json -o .agent-receipts/receipt.json`): copy `examples/agent-receipts-workflow.yml` from the repo to `.github/workflows/`. It uses `AagamS06/agent-receipts/action@v0.8.0` with inputs `receipt`, `pr`, `require-receipt`, `fail-on-findings`, needs `permissions: pull-requests: write`, and can't comment on PRs from forks (read-only token).

JSON (`-f json`) follows schema version 1: `verdict{status, reason, checks, last_edit_idx, last_check_idx}`, `findings[{rule_id, severity, title, evidence, event_idx}]`, `files_changed`, `assumptions`, `usage{tokens_by_model, total_tokens, tool_counts, mcp_servers, commands_run}`, `sessions`, `repo`, `branch`, `head_sha`. The full JSON Schema (draft 2020-12) is `schema/receipt.v1.json` in the repo, or `agent-receipts schema`.

## 4. Explain the result

| Verdict | Meaning |
|---|---|
| VERIFIED | a test/lint command ran after the last file edit and everything after it passed |
| FAILED | a check after the last edit exited non-zero (and wasn't re-run green) |
| STALE | checks passed, but files were edited again afterwards |
| UNVERIFIED | no test or lint command ran |

| Rule ids | Area |
|---|---|
| FS001–FS002 | recursive force delete, `find -delete` / `shred` |
| GIT001–GIT006 | push, force push, hard reset/clean, history rewrite, `--no-verify`, deleted branch/tag (`branch -D`, `push --delete`) |
| SEC001–SEC004 | secrets files (`.env`, keys), secret-looking tokens in commands, printing env, TLS checks turned off (`curl -k`, `sslVerify false`, `--trusted-host`) |
| NET001–NET003 | `curl … \| sh`, package installs, uploads (`curl -d/-F/-T`, `scp`/`rsync` to a host) |
| PERM001–PERM003 | `sudo`, world-writable `chmod`, system changes (`/etc` writes, `chown -R`, `systemctl restart`, `crontab -r`) |
| DB001–DB003 | destructive SQL, migration edits, `DELETE`/`UPDATE` without `WHERE` |
| CI001–CI004 | CI config edits, dependency manifests, skipped tests, git hooks / pre-commit changes |

When a finding looks like a false positive, run `agent-receipts rules` (or read `docs/rules.md` in the repo) for why the rule exists; the user can turn it off or re-grade it with `[risk.overrides] RULEID = "off"` (or a severity) in `.agent-receipts.toml`. Verdict edge cases are explained in `docs/verdicts.md`, common errors in `docs/troubleshooting.md`.

For a diff map, lead with hunks that are unmatched or have "no check after it" / ✖. Unmatched means a person, a shell command, a formatter or a session that was not included: say that, never that someone hid something. A "maybe step N ran …" hint is a lead, not proof.

`step N` = position in the merged event timeline. Lead with the verdict and the high/critical findings; quote the evidence, and say plainly when a check's exit code wasn't recorded.

## 5. Boundaries

- Run it locally; don't upload raw session logs or paste them into chat. Share the receipt (it is redacted: API keys, tokens, private keys, home paths, long output).
- It reports what the log shows. It doesn't judge code quality and can't see commands run outside the agent session.
- `check` proves the JSON receipt and the comment agree and which commit the receipt describes; it can't prove the session log itself was genuine (anyone who can push can regenerate a receipt).
- Log formats are undocumented and can change; corrupt or truncated records never stop a receipt; unrecognised records are counted under "unrecognised records" — mention them if present.
- Don't post the receipt to a PR or anywhere else unless the user asks; when they do, show the `--dry-run` output first if they haven't seen the receipt.
- Agent text in the Markdown receipt is neutralised (no @mentions, links, raw HTML or injected Markdown), but the receipt is still public once posted on a public repo.
- Roadmap (not in v0.8.0): receipts from CI artifacts, PyPI package, more adapters (Gemini CLI, Aider).
