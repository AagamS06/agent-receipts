# Memory — agent-receipts (handoff)

**One-liner:** CLI + GitHub Action that turns Claude Code / Codex session logs into a reviewable receipt per PR: verification verdict, risky actions, tools/MCP used, tokens.
Build status: active

**Owner:** Aagam Shah (@AagamS06) · **Started:** 2026-10-22 · **Lang:** Python 3.11+

## Why it exists
Gaps observed in YC F26/S26 listings: verification bottleneck (Workers IO, Simulithic, GitCafe), silent risky actions (Agent FM, Decawork, machine0, OneCLI), no cross-harness tool/spend view (Codag, Executor), agent babysitting (Herdr, Agent FM, Hoplite), debugging AI-written code (HyperProbe). Details: [PRD.md](PRD.md).

## Decisions (and why)
- Local-first, no backend → privacy; logs never leave the machine.
- Deterministic rules, no LLM in MVP → explainable, testable, free.
- Redact before render, always → receipts are safe for public PRs.
- Pydantic `Receipt` schema v1 is the contract → changes need human approval.
- Codex adapter accepts both `type` and legacy `item_type` → format drift.
- `subprocess` git calls, not GitPython → fewer deps.
- A session belongs to a repo if its cwd is inside it **or** it edited a file inside it (2026-11-23); relative edit paths resolve against the session cwd. `--touching`/`--changed-since` match exact resolved paths, never basenames, to avoid false matches.
- Receipts reach PRs two ways (open question 1 answered 2026-11-27): `publish` from the dev machine (logs stay local), or commit `.agent-receipts/receipt.json` and let the Action post it. The Action never sees raw logs.
- Sticky comment = newest comment starting with `<!-- agent-receipts -->` **written by the same login** (`gh api user`, or `github-actions[bot]` when that call fails under GITHUB_TOKEN), so a crafted comment by someone else can't be hijacked.
- A receipt JSON from a PR is untrusted: it is schema-validated, re-redacted and re-rendered; every log-derived string goes through `md_text` (one line, HTML escaped, mentions defused, URLs as code, punctuation escaped) or `md_code` (one-line code span, backticks → ').
- `--changed-since REF` = `git diff --name-only REF` + untracked files, so uncommitted agent work counts.
- Receipt hash = sha256 of `json.dumps(model_dump(mode="json"), sort_keys=True)` of the redacted receipt (same canonical form as v0.2, so the old 12-char footer is a prefix of the new hash). Redaction must stay idempotent (already-truncated text is left alone) or `check` on a saved JSON would not match the posted comment (2026-12-02).
- `check` proves JSON ↔ comment ↔ commit consistency, not that the session log is genuine; signing is backlog.
- Rules are data with a one-line `why` and a tested example (2026-12-07); `docs/rules.md` is generated from them, never edited by hand (`agent-receipts rules -f markdown -o docs/rules.md`). New rules must come with an example that fires and near misses that don't. Command rules that start with `^` should allow an optional `sudo ` prefix when the risk is the same with root (PERM003 does).
- JSON Schema is generated from the pydantic models (`mode="serialization"`) and committed; a test fails on drift. A pydantic upgrade can change the output wording: regenerate with `agent-receipts schema -o schema/receipt.v1.json` and review the diff.

## Status
- **Done (v0.1.0, 2026-11-14):** Phase 0 + Phase 1 (Claude Code + Codex adapters incl. `codex exec --json`, classify, verify, `scan`), most of Phase 2 (19 risk rules, policy file, redaction, Markdown/JSON receipts, assumptions, usage), `render` + `rules` commands, CI (ruff + pytest 3.11–3.13), Claude skill `skills/agent-receipts/SKILL.md`, release v0.1.0 with `agent-receipts-skill.zip`. 57 tests.
- **Learned from dogfooding a real Claude Code log:** heredoc bodies must not be scanned as commands; venv/absolute binary paths must be normalised (`/x/.venv/bin/pytest` → `pytest`); Claude Code writes many bookkeeping record types (attachment, queue-operation, …) that are skipped, not "unknown".
- **Done (v0.1.1, 2026-11-23):** `schema` command + `schema/receipt.v1.json` (draft 2020-12, fixtures validated against it); touched-files matching (`--touching`, `--changed-since`, "Edits here" in `scan`); `mypy --strict` clean and enforced in CI; 72 tests.
- **Done (v0.2.0, 2026-11-27):** `publish --pr N` (sticky comment through `gh api`, `--dry-run`, `--no-fail`, exit 4 on post failure); composite Action `action/action.yml` posting a committed receipt JSON (inputs receipt / pr / require-receipt / fail-on-findings; outputs verdict / posted); `render` and `publish` accept a saved `.json` receipt; Markdown injection hardening (`md_text` / `md_code` filters) + caps (100 files, 50 extra findings); CI smoke-tests `publish --dry-run`; 92 tests. The Action was tested with a simulated `gh`, not yet on a real PR.
- **Done (v0.3.0, 2026-12-02):** tamper-evident footer: visible `receipt sha256:<12> · head <7>` plus hidden `<!-- agent-receipts:sha256=<64> head=<sha> -->` (untrusted text is HTML-escaped, so only the footer can produce it); `check` command compares a JSON receipt with `--comment FILE`, `--digest` or `--pr N` (fetched via `gh`; trusts `github-actions[bot]` first, `--author` to pin) and checks the receipt head vs HEAD (current / behind = WARN, `--strict` fails / diverged or unknown = fail); Action output `sha256`; CI smoke-tests check catching an edited receipt. Seeded fuzz tests found crashes in the Codex adapter on wrong-typed fields — both adapters now coerce via `adapters/_safe.py` and count a malformed record as unrecognised instead of failing the session. 109 tests.
- **Done (v0.4.0, 2026-12-07):** 25 rules (new GIT006 branch/tag deletion, SEC004 TLS checks off, NET003 uploads, PERM003 system changes, DB003 DELETE/UPDATE without WHERE, CI004 git hooks / pre-commit); each rule carries `why` + `example`/`example_path`, and a test runs every example through `scan`; `rules -f table|markdown|json`, `-o`, `--check`; generated `docs/rules.md` (test + CI drift check); hand-written `docs/verdicts.md` and `docs/troubleshooting.md`; `.github/dependabot.yml` (pip, workflows, composite action) + `codeql.yml` (python + actions, security-extended). No new finding on any example/fixture (checked before/after). 189 tests.
- **Next:** Phase 4: HTML receipt with timeline (Design.md), demo GIF + example receipt in README; then the CI-artifact input for the Action.
- **Backlog:** see [Phases.md](Phases.md#backlog-post-launch).

## Needs Aagam
- Try the Action on a real PR in one of your repos (copy `examples/agent-receipts-workflow.yml`), and run `agent-receipts publish --pr N` once with your own `gh` login.
- Publishing to PyPI (Phase 4) needs your account.
- Optional: in repo Settings > Code security, turn on Dependabot alerts / security updates (the committed `dependabot.yml` already gives weekly version-update PRs). If GitHub's CodeQL "default setup" is ever switched on, delete `.github/workflows/codeql.yml` (the two can't run together).

## Open questions
1. ~~Best way to get receipts into CI~~ → both: `publish` locally, or a committed receipt + Action (2026-11-27). Later: CI-artifact input.
2. How to attribute edits when two agents worked on the same branch?
3. Should STALE be a warning or failure by default?

## Docs
[README](README.md) · [PRD](PRD.md) · [Architecture](Architecture.md) · [Rules](Rules.md) · [Phases](Phases.md) · [Design](Design.md) · [Skill](skills/agent-receipts/SKILL.md)
