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
- HTML receipt (0.5.0, 2026-12-12): `render -f html`. The timeline is display-only: built from the merged events (`timeline.py`), redacted with the same Redactor, never added to the JSON receipt or its hash (schema v1 stays the contract). One offline file: inline CSS + a fixed theme-toggle script that reads no receipt data, CSP `default-src 'none'`, no web fonts. Jinja autoescape for everything; only the verdict reason's backtick spans become `<code>` after escaping. Same hidden footer line as Markdown, so `check --comment receipt.html` works. Bracket = last edit → last check (STALE: last check → last edit; UNVERIFIED: no bracket span beyond the edit). Over 300 rows: always keep last edit, last check and risky steps, fill from the end, mark holes with a gap row. From a saved JSON: `key_steps` only (the JSON has no events), labelled as partial.
- `merged_events` deep-copies events (2026-12-12): `classify` appends to `check_commands`, and with a shallow copy building twice from the same session doubled the check names.
- Diff map (0.6.0, 2026-12-18): line-level matching per file, newest step wins; the log's real patch (`toolUseResult.structuredPatch`) beats the requested snippet, and only a snippet's first/last line may match inside a longer line (≥ 4 chars). Blank/bracket-only lines don't count. A whole-file `Write` never takes credit for lines an earlier step wrote. "Tested after" reuses `verdict()`, so it can't disagree with the receipt. Unmatched is reported, never guessed; the "maybe step N" hint prefers a command naming the file over a formatter (found by dogfooding on the session that built it: hunks written through an inline Python script showed up as unmatched and the hint blamed `ruff format`). `Event.edits` / `Event.failed` are internal: the receipt schema and hash did not change.
- Diff map in the receipt (0.7.0, 2026-12-26): opt-in `--diff-base REF` on `render` (md/html) and `publish`, built from the same sessions/events as the receipt (`Made` in cli.py). Display only, like the HTML timeline: never in the JSON or its hash (test proves the footer digest is identical with and without it). Refused with `-f json` and with a saved JSON receipt (no events). Hunks "to review first" = unmatched, file only, failed/no/unknown check after, partial (`needs_attention`); Markdown lists up to 20, HTML up to 100 with flagged rows first. Paths go through `md_code` (HTML inert in code spans), hints through `md_text`.
- JSON Schema is generated from the pydantic models (`mode="serialization"`) and committed; a test fails on drift. A pydantic upgrade can change the output wording: regenerate with `agent-receipts schema -o schema/receipt.v1.json` and review the diff.

## Status
- **Done (v0.1.0, 2026-11-14):** Phase 0 + Phase 1 (Claude Code + Codex adapters incl. `codex exec --json`, classify, verify, `scan`), most of Phase 2 (19 risk rules, policy file, redaction, Markdown/JSON receipts, assumptions, usage), `render` + `rules` commands, CI (ruff + pytest 3.11–3.13), Claude skill `skills/agent-receipts/SKILL.md`, release v0.1.0 with `agent-receipts-skill.zip`. 57 tests.
- **Learned from dogfooding a real Claude Code log:** heredoc bodies must not be scanned as commands; venv/absolute binary paths must be normalised (`/x/.venv/bin/pytest` → `pytest`); Claude Code writes many bookkeeping record types (attachment, queue-operation, …) that are skipped, not "unknown".
- **Done (v0.1.1, 2026-11-23):** `schema` command + `schema/receipt.v1.json` (draft 2020-12, fixtures validated against it); touched-files matching (`--touching`, `--changed-since`, "Edits here" in `scan`); `mypy --strict` clean and enforced in CI; 72 tests.
- **Done (v0.2.0, 2026-11-27):** `publish --pr N` (sticky comment through `gh api`, `--dry-run`, `--no-fail`, exit 4 on post failure); composite Action `action/action.yml` posting a committed receipt JSON (inputs receipt / pr / require-receipt / fail-on-findings; outputs verdict / posted); `render` and `publish` accept a saved `.json` receipt; Markdown injection hardening (`md_text` / `md_code` filters) + caps (100 files, 50 extra findings); CI smoke-tests `publish --dry-run`; 92 tests. The Action was tested with a simulated `gh`, not yet on a real PR.
- **Done (v0.3.0, 2026-12-02):** tamper-evident footer: visible `receipt sha256:<12> · head <7>` plus hidden `<!-- agent-receipts:sha256=<64> head=<sha> -->` (untrusted text is HTML-escaped, so only the footer can produce it); `check` command compares a JSON receipt with `--comment FILE`, `--digest` or `--pr N` (fetched via `gh`; trusts `github-actions[bot]` first, `--author` to pin) and checks the receipt head vs HEAD (current / behind = WARN, `--strict` fails / diverged or unknown = fail); Action output `sha256`; CI smoke-tests check catching an edited receipt. Seeded fuzz tests found crashes in the Codex adapter on wrong-typed fields — both adapters now coerce via `adapters/_safe.py` and count a malformed record as unrecognised instead of failing the session. 109 tests.
- **Done (v0.4.0, 2026-12-07):** 25 rules (new GIT006 branch/tag deletion, SEC004 TLS checks off, NET003 uploads, PERM003 system changes, DB003 DELETE/UPDATE without WHERE, CI004 git hooks / pre-commit); each rule carries `why` + `example`/`example_path`, and a test runs every example through `scan`; `rules -f table|markdown|json`, `-o`, `--check`; generated `docs/rules.md` (test + CI drift check); hand-written `docs/verdicts.md` and `docs/troubleshooting.md`; `.github/dependabot.yml` (pip, workflows, composite action) + `codeql.yml` (python + actions, security-extended). No new finding on any example/fixture (checked before/after). 189 tests.
- **Done (v0.5.0, 2026-12-12):** HTML receipt with step timeline (`render -f html`, `timeline.py`, `render/html.py`): verdict banner, stat tiles, findings linked to steps, bracket from last edit to last check, risky steps flagged, light/dark + toggle, phone width, print styles; `check --comment receipt.html`; key-steps view from a saved JSON; `examples/receipt.html` + `docs/media/receipt-html.png` in README; CI smoke renders + checks it; deep-copy fix in `merged_events`. 203 tests.
- **Done (v0.6.0, 2026-12-18):** `diff-map` (`diffmap.py`, `render/diffmap.py`), adapters record changed lines per edit and failed edits, demo `sh examples/diff-map/try-it.sh`, docs + skill; 240 tests. `verdict()` still counts a failed edit as an edit (unchanged behaviour).
- **Done (v0.7.0, 2026-12-26):** `--diff-base` on `render`/`publish`: diff-map summary in the Markdown receipt (line + folded "hunks to review first" table) and a diff-map card in the HTML receipt (tiles, flagged rows first, step links); README section + `docs/media/receipt-diffmap.png`; skill updated; 256 tests.
- **Next:** `agent-receipts ls`; demo GIF; optionally an Action input to show the diff map (needs Aagam's OK, edits action.yml). Waiting for Aagam's OK (Rules.md §5): CI-artifact input for the Action, Gemini CLI adapter. Then PyPI (Aagam).
- **Backlog:** see [Phases.md](Phases.md#backlog-post-launch).

## Needs Aagam
- Approve (or not) two changes that Rules.md §5 reserves for a human: (1) editing `action/action.yml` to accept a receipt from a CI artifact, (2) adding `gemini_cli` to the `harness` values in the receipt schema, for a Gemini CLI adapter. Write "approved" here to unblock them.
- Try the Action on a real PR in one of your repos (copy `examples/agent-receipts-workflow.yml`), and run `agent-receipts publish --pr N` once with your own `gh` login.
- Publishing to PyPI (Phase 4) needs your account.
- Optional: in repo Settings > Code security, turn on Dependabot alerts / security updates (the committed `dependabot.yml` already gives weekly version-update PRs). If GitHub's CodeQL "default setup" is ever switched on, delete `.github/workflows/codeql.yml` (the two can't run together).

## Open questions
1. ~~Best way to get receipts into CI~~ → both: `publish` locally, or a committed receipt + Action (2026-11-27). Later: CI-artifact input.
2. How to attribute edits when two agents worked on the same branch?
3. Should STALE be a warning or failure by default?

## Docs
[README](README.md) · [PRD](PRD.md) · [Architecture](Architecture.md) · [Rules](Rules.md) · [Phases](Phases.md) · [Design](Design.md) · [Skill](skills/agent-receipts/SKILL.md)
