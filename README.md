# 🧾 agent-receipts

**Show your work, agent.** A local-first CLI + GitHub Action that turns Claude Code and Codex CLI session logs into a reviewable *receipt* for every agent-authored pull request.

[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
![Python](https://img.shields.io/badge/python-3.11%2B-3776AB)
![Version](https://img.shields.io/badge/version-0.8.0-2B8A3E)
[![CI](https://github.com/AagamS06/agent-receipts/actions/workflows/ci.yml/badge.svg)](https://github.com/AagamS06/agent-receipts/actions/workflows/ci.yml)
![Claude skill](https://img.shields.io/badge/Claude-skill-D97757)
![Local-first](https://img.shields.io/badge/data-stays%20local-2B8A3E)

---

## The problem

Coding agents now write code faster than humans can review it. When an agent opens a PR, the reviewer sees the final diff — but not **what the agent ran, whether tests ran on the final code, or whether it did something risky along the way**. That evidence already exists in local JSONL session logs; nobody turns it into something a reviewer can read in a minute.

agent-receipts reads those logs and answers four questions per PR:

1. **Was it verified?** `VERIFIED` · `STALE` (tests ran before the last edit) · `FAILED` · `UNVERIFIED`
2. **Did anything risky happen?** `rm -rf`, force-push, `.env` reads, `curl | sh`, DB drops, CI edits…
3. **What did it assume?** Agent-stated assumptions, pulled out of the transcript.
4. **What did it use and cost?** Tools, MCP servers and tokens across Claude Code and Codex.

### Who it helps

Solo devs and small teams who let agents open PRs, reviewers who want a consistent evidence bar, and OSS maintainers receiving agent-generated contributions.

### Where the idea came from

Built from a gap analysis of YC **Fall 2026** and **Summer 2026** companies. The same pain points showed up again and again in their public descriptions: the verification bottleneck (Workers IO, Simulithic, GitCafe), silent destructive actions (Agent FM, Decawork, machine0, OneCLI), no cross-harness view of tool usage (Codag, Executor), babysitting many agents (Herdr, Hoplite) and debugging AI-written code (HyperProbe). This is an independent student project and is not affiliated with or endorsed by any of them. Full analysis: [PRD.md](PRD.md).

## Features

| | v0.8.0 | Later |
|---|---|---|
| Claude Code + Codex CLI adapters (rollout files and `codex exec --json`) → one event schema | ✅ | Gemini CLI, Aider, Cursor |
| Verification verdict: `VERIFIED` / `STALE` / `FAILED` / `UNVERIFIED`, with the reason | ✅ | |
| **Diff map** (`diff-map`): which agent step wrote each changed hunk, the prompt behind it, whether checks passed after it, and which hunks no step wrote | ✅ (0.6.0) | |
| **Diff map in the receipt** (`render` / `publish --diff-base origin/main`): one summary line plus the hunks to review first in the PR comment, a diff-map card in the HTML receipt; display only, the hash doesn't change | ✅ (0.7.0) | |
| 25 deterministic risk rules (FS, GIT, SEC, NET, PERM, DB, CI) + `.agent-receipts.toml` overrides and project rules | ✅ (25 since 0.4.0) | org policy packs |
| [Rule catalogue](docs/rules.md) generated from the rules themselves (why each one matters, a tested example, the pattern); `rules -f markdown / json` | ✅ (0.4.0) | |
| Secret redaction (key patterns, entropy, home paths, truncation) before any output | ✅ | |
| Markdown (PR comment) and JSON receipts, `scan` table of recent sessions; `render` also re-renders a saved JSON receipt | ✅ | |
| **`ls` + `--session ID`**: recent sessions with a short id, length, checks run, verdict and the first prompt (redacted); pick exactly which sessions `render` / `publish` use; `ls -f json` for scripts | ✅ (0.8.0) | |
| **HTML receipt with a step timeline** (`render -f html`): one offline file, verdict bracket from last edit to last check, risky steps flagged, light/dark, phone width, same tamper-evident hash | ✅ (0.5.0) | |
| Published JSON Schema for receipts (`schema/receipt.v1.json`, `agent-receipts schema`) | ✅ (0.1.1) | |
| Session matching by repo **or by edited files**: `--touching FILE`, `--changed-since origin/main` | ✅ (0.1.1) | |
| Stated-assumption extraction, tool / MCP / token summary | ✅ | |
| Claude skill (`skills/agent-receipts/`) | ✅ | |
| `publish --pr N`: one sticky PR comment, created once and updated in place, via your `gh` login | ✅ (0.2.0) | |
| GitHub Action (`AagamS06/agent-receipts/action`) that posts a committed receipt on every PR | ✅ (0.2.0) | receipts from CI artifacts |
| PR-comment injection hardening: agent text can't @mention, link, or inject HTML/Markdown | ✅ (0.2.0) | |
| Tamper-evident receipts: full sha256 + head commit in every comment, `check` compares the JSON with the posted comment and with HEAD | ✅ (0.3.0) | signed receipts |
| Corrupt or truncated logs never crash a receipt (seeded fuzz tests, 10k-event + 5 MB-line test) | ✅ (0.3.0) | |

## Tech stack

Python 3.11+ · Typer · Pydantic v2 · Rich · Jinja2 · pytest · ruff · mypy (`--strict`, enforced in CI) · GitHub Actions. No backend, no database, no LLM calls. Reasons in [Architecture.md](Architecture.md#4-tech-stack-and-why).

## Getting started

```bash
pip install "git+https://github.com/AagamS06/agent-receipts.git@v0.8.0"   # or: pipx install ...

agent-receipts scan --since 24h                 # recent Claude Code / Codex sessions + verdicts
agent-receipts ls --since 7d                    # the same with ids, length, checks and first prompt
agent-receipts render --session 3f1c9a2e        # receipt for the session with that id (from ls)
agent-receipts render                           # receipt for the latest session in this repo
agent-receipts render ~/.claude/projects/<dir>/<session>.jsonl -o receipt.md
agent-receipts render --all --since 2h -f json  # combine every session in the window
agent-receipts render -f html -o receipt.html   # one-page HTML receipt with a step timeline
agent-receipts diff-map --base origin/main      # which agent step wrote each changed hunk, and was it tested after?
agent-receipts render --all --changed-since origin/main   # every session that edited a file in this PR
agent-receipts scan --repo . --touching src/app.py        # sessions that edited one file
agent-receipts publish --pr 12 --all --changed-since origin/main   # post/update the receipt on PR #12 (uses gh)
agent-receipts schema -o receipt.v1.json        # JSON Schema for `-f json` receipts
agent-receipts rules                            # list the built-in rules and why each matters
agent-receipts rules -f json                    # the same as data (or -f markdown: the catalogue)
```

Try it without any logs of your own, using the example sessions in the repo:

```bash
git clone https://github.com/AagamS06/agent-receipts.git && cd agent-receipts
pip install -e ".[dev]"
agent-receipts render examples/claude-code-session.jsonl
agent-receipts render examples/codex-rollout.jsonl
sh examples/diff-map/try-it.sh                  # diff map on a throwaway demo repo
pytest
```

Real output for `examples/claude-code-session.jsonl`:

```markdown
### 🧾 Agent receipt — ✔ VERIFIED
`pytest -q && ruff check .` ran at step 14 after the final edit (step 12) and passed.

| Files | Commands | Findings | Tokens |
|---|---|---|---|
| 2 | 3 | 1 high | 12k |

> [!WARNING]
> **GIT002 · high** — Force push: `git push --force origin fix/rate-limit` (step 16)
```

### Which session? `ls` and `--session`

`render` takes the latest session by default. When several agents worked in the same window, `ls` shows them side by side with a short id, and `--session` picks exactly the ones you want (repeat it to combine sessions, or give a prefix of 4+ characters):

```bash
agent-receipts ls --since 7d                     # newest first; --repo, --touching, --changed-since work like scan
agent-receipts ls -f json                        # the same as data, incl. the full id and the log path
agent-receipts render --session 3f1c9a2e --since 7d -f html -o receipt.html
agent-receipts publish --pr 12 --session 3f1c --session 0199 --since 7d   # one receipt for two sessions
```

Real output with the two example logs copied to where Claude Code and Codex keep them:

```text
┏━━━━━━━━━━┳━━━━━━━━━━━━━┳━━━━━━━━━━━━━┳━━━━━━━━┳━━━━━━━━━━┳━━━━━━━━━━━━━━━━━━━━━━━━━┳━━━━━━━━━━━━┳━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┓
┃ Id       ┃ Harness     ┃ Started     ┃ Length ┃ Verdict  ┃ Checks                  ┃ Edits here ┃ First prompt                                               ┃
┡━━━━━━━━━━╇━━━━━━━━━━━━━╇━━━━━━━━━━━━━╇━━━━━━━━╇━━━━━━━━━━╇━━━━━━━━━━━━━━━━━━━━━━━━━╇━━━━━━━━━━━━╇━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┩
│ 0199a0c4 │ codex       │ 11-14 03:00 │ 50s    │ FAILED   │ npm test                │ 0          │ Add proration to invoices.                                 │
│ 3f1c9a2e │ claude_code │ 11-14 01:00 │ 2m     │ VERIFIED │ pytest -q, ruff check . │ 0          │ The rate limiter lets bursts through. Fix it and make      │
│          │             │             │        │          │                         │            │ sure…                                                      │
└──────────┴─────────────┴─────────────┴────────┴──────────┴─────────────────────────┴────────────┴────────────────────────────────────────────────────────────┘
Receipt for one: agent-receipts render --session 0199a0c4
```

The first prompt goes through the same redactor as receipts and is cut to one line; log text is printed as plain text, never as terminal markup. Ids are 8 characters unless two sessions would look the same. Two log files with the same session id (a resumed conversation) are one session to `--session`. `--session` searches the `--since` window (default 24h), so pass the same window you listed with.

### HTML receipt with a timeline

`render -f html` writes one self-contained page: the verdict, the stat tiles, findings, and a **timeline of every step** (user prompts, reads, edits, commands, checks, MCP and web calls). A bracket joins the last edit and the last check so the verdict explains itself: green when a passing check covers the final edit, amber when files were edited after the last passing check (STALE), red when the check after the final edit failed. Steps with a finding get a warning glyph and the rule id, and the findings table links to them.

```bash
agent-receipts render examples/claude-code-session.jsonl -f html -o receipt.html
agent-receipts render receipt.json -f html -o receipt.html   # from a saved JSON receipt (key steps only)
agent-receipts check receipt.json --comment receipt.html     # the page carries the same receipt hash
```

[![HTML receipt for examples/claude-code-session.jsonl](docs/media/receipt-html.png)](examples/receipt.html)

The page is safe to email or keep as a CI artifact: inline CSS plus a tiny theme-toggle script, a `default-src 'none'` Content-Security-Policy, no web fonts or links out, every log string redacted and HTML-escaped. Long sessions are cut to 300 rows, always keeping the last edit, the last check and every risky step ("N steps not shown" marks the holes). The timeline is display only: it is not part of the JSON receipt or its hash. A page made from a saved JSON receipt shows only the steps the receipt names, because the JSON holds no events. Example: [`examples/receipt.html`](examples/receipt.html).

### Who wrote this hunk? `diff-map`

A receipt says whether the *session* was tested. `diff-map` goes hunk by hunk through the diff you are reviewing: which agent step wrote it, which prompt it was answering, whether tests or lint passed **after that step**, and which hunks no logged step wrote.

```bash
agent-receipts diff-map --base origin/main                  # every session that edited a changed file (last 7 days)
agent-receipts diff-map session.jsonl --base main -f json   # one session, as data
agent-receipts diff-map --base origin/main --unmatched      # only what the log does not explain
```

Real output of `sh examples/diff-map/try-it.sh` (fictional repo, two of its five files left out here):

```markdown
### Diff map: 4 of 6 hunks written by a logged agent step

4 matched · 0 partly matched · 0 file only · 2 unmatched · 1 session · base 8376be3

**`deploy.py`**

| Lines | +/− | Written by | Tested after | Why |
|---|---|---|---|---|
| 2 | +1 −1 | **no step matches** | – | – |

**`limiter.py`**

| Lines | +/− | Written by | Tested after | Why |
|---|---|---|---|---|
| 11 | +1 −1 | step 1 | ✔ step 6 | The rate limiter lets bursts through. Cap it and add a test. (step 0) |
| 14–15 | +2 −0 | step 4 | ✔ step 6 | The rate limiter lets bursts through. Cap it and add a test. (step 0) |

**`settings.py`**

| Lines | +/− | Written by | Tested after | Why |
|---|---|---|---|---|
| 2 | +1 −1 | **no step matches** | – | maybe step 5 ran `sed -i 's/BURST = 500/BURST = 100/' settings.py` |
```

How to read it: a person changed `deploy.py`, so no step matches. `settings.py` was changed with `sed`, which the log records only as a command, so it is unmatched with a lead to follow.

- **How it matches:** changed lines are compared with the lines the log says each edit step added or removed in the same file; the newest step that wrote a line gets it. Indentation is ignored, blank and bracket-only lines don't count. No LLM, no guessing.
- **Unmatched is not an accusation.** It means a person, a shell command, a formatter, or a session you didn't include. "maybe step N" names a command that could explain it.
- **File only:** the log says the step edited the file but not which lines (`codex exec --json`, notebooks).
- **The base** is the merge base of `--base` and HEAD, like a pull request; uncommitted and untracked files are included. Binary files and untracked files over 1 MB are listed, not compared.
- It prints paths, line numbers and redacted prompts and commands, never file content. It is separate from the receipt: not in the JSON receipt or its hash.

`--fail-unmatched` exits 1 when a hunk matches no step; `2` is bad input, `3` nothing changed or no session found.

#### The diff map inside the receipt: `--diff-base`

Add `--diff-base REF` to `render` or `publish` and the receipt gets a diff-map summary built from the same sessions: one line saying how much of the diff a logged, tested step explains, then (folded) the hunks a reviewer should look at first: unmatched, file only, partly matched, or with no passing check after them.

```bash
agent-receipts publish --pr 12 --all --changed-since origin/main --diff-base origin/main
agent-receipts render session.jsonl --diff-base main -f html -o receipt.html
```

Real output for the demo above (`render examples/diff-map/session.jsonl --repo <demo> --diff-base HEAD`, end of the comment):

```markdown
**Diff map:** 4 of 6 hunks since `HEAD` written by a logged agent step · 3 tested after · 0 partly matched · 2 not explained

<details><summary>3 hunks to review first</summary>

| File | Lines | Written by | Why |
|---|---|---|---|
| `README.md` | 3 | step 8 | no check ran after it |
| `deploy.py` | 2 | **no step matches** | no logged step wrote it |
| `settings.py` | 2 | **no step matches** | no logged step wrote it · maybe step 5 ran `sed -i 's/BURST = 500/BURST = 100/' settings.py` |

Full table: `agent-receipts diff-map`

</details>
```

In the HTML receipt it is a card with four tiles and a table (hunks to review first on top, step numbers link to the timeline):

![Diff-map card in the HTML receipt](docs/media/receipt-diffmap.png)

The summary is for reading only: it is not in the JSON receipt, so the receipt hash and `check` work exactly as before. It needs session logs (a saved `.json` receipt has no edits, so that is exit 2), and it is not available with `-f json` (use `diff-map -f json`).

Exit codes (for scripts and CI): `0` clean · `1` checks failed, or a finding at/above `fail_on` (default `high`) · `2` bad input · `3` no session found · `4` (`publish` only) could not post to GitHub.

### Which sessions belong to my PR?

A session counts for a repo when it **ran inside the repo, or edited a file inside it** (agents started one folder up, or in another worktree, are no longer missed). `--changed-since <ref>` then keeps only sessions that edited at least one file changed since that git ref (committed, uncommitted and untracked), so `render --all --changed-since origin/main` gives one receipt for exactly the agent work behind a branch. `--touching <file>` (repeatable) does the same for files you name. `scan` shows an **Edits here** column with how many files each session edited inside the repo.

### Receipt JSON Schema

`-f json` output follows [`schema/receipt.v1.json`](schema/receipt.v1.json) (JSON Schema draft 2020-12, generated from the pydantic models, checked in CI). Validate a receipt in CI or another tool:

```bash
agent-receipts render -f json -o receipt.json || true
python -c "import json, jsonschema; jsonschema.validate(json.load(open('receipt.json')), json.load(open('schema/receipt.v1.json')))"   # pip install jsonschema
```

## Put the receipt on the pull request

### From your machine: `publish`

Session logs live on your machine, so the simplest path is to post from there. `publish` takes the same inputs as `render` (session files, `--all`, `--changed-since`, or a saved `.json` receipt) and uses your [GitHub CLI](https://cli.github.com) login (`gh auth login`):

```bash
agent-receipts publish --pr 12 --all --changed-since origin/main      # repo detected by gh
agent-receipts publish receipt.json --pr 12 --gh-repo you/your-repo    # from a saved receipt
agent-receipts publish --pr 12 --all --changed-since origin/main --dry-run   # print, don't post
```

It keeps **one** comment per PR: the first run creates it, later runs update it in place (it only ever edits a receipt comment written by the same account, never someone else's). Only the redacted Markdown receipt is sent; raw logs never leave your machine. `publish` exits like `render` after posting (add `--no-fail` to always exit 0), or `4` when posting failed.

Real `--dry-run` output for `examples/claude-code-session.jsonl`:

```text
[dry run] would create or update the receipt comment on you/your-repo #12:
<!-- agent-receipts -->
### 🧾 Agent receipt — ✔ VERIFIED
`pytest -q && ruff check .` ran at step 14 after the final edit (step 12) and passed.
```

### In CI: the GitHub Action

Commit the receipt with the agent's work, and let the Action post it on every PR:

```bash
agent-receipts render --all --changed-since origin/main -f json -o .agent-receipts/receipt.json
git add .agent-receipts/receipt.json
```

```yaml
# .github/workflows/agent-receipt.yml  (full example: examples/agent-receipts-workflow.yml)
on: pull_request
permissions:
  contents: read
  pull-requests: write
jobs:
  receipt:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: AagamS06/agent-receipts/action@v0.8.0
        with:
          receipt: .agent-receipts/receipt.json   # default
          require-receipt: "false"                # "true": every PR must carry a receipt
          fail-on-findings: "false"               # "true": fail the job on FAILED / high findings
```

Outputs: `verdict`, `posted` and `sha256` (the receipt hash, also printed in the job log with `check`'s head result). The Action installs the agent-receipts version it was pinned to, re-redacts the receipt and re-renders it with the hardened renderer, so a hand-edited JSON can't inject anything into the comment. Pull requests **from forks** get a read-only token, so the comment can't be posted there (the step fails with a clear message); use `publish` from your machine instead.

### Was the receipt changed? `check`

Every receipt comment ends with a short hash and the commit it was made at (`receipt sha256:2df45a7c7f35 · head a604c65`) plus a hidden line with the full sha256. Before merging, a reviewer can confirm that the committed JSON receipt is the one that was posted, and see whether later commits are not covered by it:

```bash
agent-receipts check .agent-receipts/receipt.json --pr 12          # fetch the comment with gh
agent-receipts check receipt.json --comment saved-comment.md       # or compare with a saved comment
agent-receipts check receipt.json --digest sha256:2df45a7c7f35 --strict
```

```text
receipt  sha256:2df45a7c7f352fadda930c57179a6b131e15391c35d745e73088596ab92dff50  (FAILED, 1 findings)
comment  OK: comment.md matches sha256:2df45a7c7f35
head     WARN: receipt was made at a604c65; HEAD (10fdf5f) is 2 commits later, and those commits are not covered by it
```

If someone edits the JSON after it was posted (say, `FAILED` → `VERIFIED`), the hash no longer matches: `comment  MISMATCH: … the receipt or the comment was changed` and exit 1. Exit 1 also when the receipt's commit isn't in HEAD's history (rebased, other branch); `--strict` also fails when HEAD has newer commits. With `--pr` it trusts the newest receipt comment by `github-actions[bot]` (else the newest, and names the author); `--author LOGIN` pins it. It proves the receipt and the comment agree and which commit it describes, not that the session log was genuine.

### Safe to post

Everything taken from a session log is treated as untrusted. In the Markdown receipt, agent text is collapsed to one line, raw HTML is escaped, `@mentions` are defused (nobody gets pinged), links and URLs become inert code, and Markdown punctuation is escaped, so a log can't fake a heading, a table row, an "approved" note or the receipt marker. Long receipts are capped (100 files, 50 extra findings) to stay under GitHub's comment limit.

Optional: copy `.agent-receipts.example.toml` to `.agent-receipts.toml` in your project to add your own test commands, change rule severities (`"off"` turns a rule off) or add project rules. Every rule is explained in the [rule catalogue](docs/rules.md); verdict edge cases in [How verdicts work](docs/verdicts.md); common errors in [Troubleshooting](docs/troubleshooting.md).

## Use it with Claude (skill)

1. Download **`agent-receipts-skill.zip`** from the [latest release](https://github.com/AagamS06/agent-receipts/releases/latest) (or copy `skills/agent-receipts/`).
2. Unzip it and add the `agent-receipts` folder as a skill in Claude.
3. Ask: *"Make a receipt for the agent session that wrote this branch."* or *"Post the receipt on PR 12."*

## Launch video

**Built It. Bragging About It. · Ep. 11 — agent-receipts v0.7.0 + v0.8.0: which session, and who wrote each hunk** (37 s: the problem, then the solution)

[![Ep. 11 cover](docs/media/agent-receipts-ep11-cover.jpg)](docs/media/agent-receipts-ep11.mp4)

[Full episode](docs/media/agent-receipts-ep11.mp4) · [Clip 1: the problem](docs/media/agent-receipts-ep11-clip1.mp4) · [Clip 2: the solution](docs/media/agent-receipts-ep11-clip2.mp4) · [Plan](docs/media/agent-receipts-ep11-plan.md)

**Built It. Bragging About It. · Ep. 9 — agent-receipts v0.5.0: the HTML receipt with a timeline** (35 s: the problem, then the solution)

[![Ep. 9 cover](docs/media/agent-receipts-ep9-cover.jpg)](https://github.com/AagamS06/agent-receipts/releases/download/v0.5.0/agent-receipts-ep9.mp4)

[Full episode](https://github.com/AagamS06/agent-receipts/releases/download/v0.5.0/agent-receipts-ep9.mp4) (on the v0.5.0 release) · [Clip 1: the problem](docs/media/agent-receipts-ep9-clip1.mp4) · [Clip 2: the solution](docs/media/agent-receipts-ep9-clip2.mp4) · [Plan](docs/media/agent-receipts-ep9-plan.md)

**Built It. Bragging About It. · Ep. 7 — agent-receipts v0.3.0: tamper-evident receipts** (36 s: the problem, then the solution)

[![Ep. 7 cover](docs/media/agent-receipts-ep7-cover.jpg)](docs/media/agent-receipts-ep7.mp4)

[Full episode](docs/media/agent-receipts-ep7.mp4) · [Clip 1: the problem](docs/media/agent-receipts-ep7-clip1.mp4) · [Clip 2: the solution](docs/media/agent-receipts-ep7-clip2.mp4) · [Plan](docs/media/agent-receipts-ep7-plan.md)

**Built It. Bragging About It. · Ep. 5 — agent-receipts v0.1.0** (38 s: the problem, then the solution)

[![Ep. 5 cover](docs/media/agent-receipts-ep5-cover.jpg)](https://github.com/AagamS06/agent-receipts/releases/download/v0.1.0/agent-receipts-ep5.mp4)

[Full episode](https://github.com/AagamS06/agent-receipts/releases/download/v0.1.0/agent-receipts-ep5.mp4) (on the v0.1.0 release) · [Clip 1: the problem](docs/media/agent-receipts-ep5-clip1.mp4) · [Clip 2: the solution](docs/media/agent-receipts-ep5-clip2.mp4) · [Plan](docs/media/agent-receipts-ep5-plan.md)

## Project structure

```
src/agent_receipts/   cli · models · schema · discovery · classify · verify · receipt · redact · policy · github · check · diffmap
  adapters/           claude_code · codex
  risk/               rule engine + built-in rules
  render/             Markdown + JSON · html (timeline page) · diffmap
  timeline.py         redacted step list for the HTML receipt
tests/                fixtures (synthetic sessions) + unit tests
docs/                 rules.md (generated catalogue) · verdicts.md · troubleshooting.md
examples/             sample sessions to try the CLI on · diff-map/ (runnable demo)
schema/               receipt.v1.json (generated JSON Schema)
action/action.yml     composite GitHub Action (sticky PR comment)
skills/agent-receipts/SKILL.md
```
Full tree in [Architecture.md](Architecture.md#3-folder-and-file-structure).

## Roadmap

Done: Phase 0 Setup, Phase 1 Ingest + verification (incl. touched-files matching, 0.1.1), most of Phase 2 (risk, redaction, Markdown/JSON, JSON Schema, `mypy --strict`), most of Phase 3 (`publish --pr`, GitHub Action, injection hardening, 0.2.0; tamper-evident footer + `check`, corrupt/large-log fuzz tests, 0.3.0), in 0.4.0 the last Phase 2/3 items: 25 rules, rule catalogue, verdict + troubleshooting docs, Dependabot + CodeQL, in 0.5.0 the HTML receipt with a timeline, in 0.6.0 `diff-map`, in 0.7.0 the diff map inside the receipt (`--diff-base`), and in 0.8.0 `ls` + `--session` (the last Phase 2 item). Next: a demo GIF, the CI-artifact input for the Action, then PyPI. Checklists and exit criteria in [Phases.md](Phases.md).

## Docs

| Doc | What's inside |
|---|---|
| [PRD.md](PRD.md) | Problem, gaps (with source companies), users, stories, features, metrics |
| [Architecture.md](Architecture.md) | Flow diagram, modules, file tree, stack, data model, log formats |
| [Rules.md](Rules.md) | Conventions, approved libs, AI-contributor boundaries, testing, security |
| [Phases.md](Phases.md) | Phase-by-phase tasks and exit criteria |
| [Design.md](Design.md) | Palette, themes, typography, components, accessibility |
| [Memory.md](Memory.md) | Short handoff: decisions, status, next steps |
| [docs/rules.md](docs/rules.md) | Rule catalogue (generated; CI fails if it drifts) |
| [docs/verdicts.md](docs/verdicts.md) | How VERIFIED / FAILED / STALE / UNVERIFIED are decided, with worked examples |
| [docs/troubleshooting.md](docs/troubleshooting.md) | No session found, wrong verdict, false positives, `publish` / Action / `check` problems |
| [skills/agent-receipts/SKILL.md](skills/agent-receipts/SKILL.md) | Claude skill |

## Contributing

Issues and PRs welcome — including ones written by agents, as long as they follow [Rules.md](Rules.md) (and ideally come with their own receipt). Please don't include real session logs or secrets in issues; use anonymised snippets.

## Licence

[MIT](LICENSE) © 2026 Aagam Shah
