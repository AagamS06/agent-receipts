# Phases — agent-receipts

Each phase ends with explicit exit criteria. Don't start the next phase until they're met (small overlap for docs is fine).

---

## Phase 0 — Setup (target: week 1)

**Goal:** a repo anyone can clone, install and run `agent-receipts --version` in under 2 minutes.

- [x] Create public repo with README, LICENSE (MIT) and topics
- [x] Write PRD, Architecture, Rules, Phases, Design and Memory docs
- [x] `pyproject.toml` with package metadata, deps, ruff and pytest config
- [x] `src/agent_receipts/` package skeleton matching Architecture.md
- [x] Hello-world CLI (`agent-receipts --version`, `agent-receipts scan` stub)
- [x] Smoke test (`tests/test_cli.py`)
- [x] `.gitignore` covering secrets and local receipts
- [x] Sample policy file `.agent-receipts.example.toml`
- [x] GitHub Actions CI: ruff + pytest on 3.11 / 3.12
- [ ] Collect 6+ anonymised real sessions (3 Claude Code, 3 Codex) into `tests/fixtures/` (v0.1.0 ships 4 synthetic fixtures + a dogfood run on a real Claude Code log)

**Exit criteria:** `pipx install .` works; `pytest` green in CI; fixtures committed and verified free of secrets.

## Phase 1 — Ingest + verification (MVP core, weeks 2–3)

**Goal:** turn any recent session into a normalized timeline and a correct verification verdict.

- [x] `models.py` — Event, Verdict, Finding, Receipt (pydantic)
- [x] `adapters/claude_code.py` — tool_use/tool_result pairing, usage, cwd
- [x] `adapters/codex.py` — `item.*` events, both `type`/`item_type` spellings
- [x] Adapter auto-detect + "unknown event" counting
- [x] `discovery.py` — find sessions by git root, `--since`, touched files (`--touching`, `--changed-since`; 0.1.1)
- [x] `classify.py` — default test/lint/build patterns (pytest, npm test, cargo test, go test, ruff, eslint, tsc, make test…)
- [x] `verify.py` — VERIFIED / STALE / FAILED / UNVERIFIED with reason string
- [x] `agent-receipts scan` terminal output (Rich)
- [x] Tests: adapters (4 cases each), verify (≥ 10 timeline cases)

**Exit criteria:** on all fixtures, ≥ 95% events typed; verdict matches hand labels on 100% of verify tests; `scan` < 2 s on 5k events.

## Phase 2 — Risk, redaction, rendering (MVP complete, weeks 4–5)

**Goal:** a receipt that is safe to paste into a public PR.

- [x] Rule engine + 25 built-in rules (FS, GIT, SEC, NET, DB, CI, PERM) (0.4.0; every rule carries a tested example)
- [x] `.agent-receipts.toml` policy: custom test commands, rule severity overrides, allowlist
- [x] `redact.py` — key patterns, entropy, truncation, home-path masking
- [x] Markdown renderer (Jinja2) following Design.md receipt layout
- [x] JSON renderer + exported JSON Schema (`schema/receipt.v1.json`, `agent-receipts schema`; 0.1.1)
- [x] `usage.py` — tokens per model, tool and MCP inventory
- [x] Assumption extraction from agent messages
- [x] `agent-receipts render` and `ls` (`ls` + `--session ID` on render/publish: 0.8.0)
- [x] `mypy --strict` passing (enforced in CI; 0.1.1)
- [x] Tests: each rule TP + near-miss; redactor leak suite

**Exit criteria:** zero leaks in redaction suite; rule precision ≥ 90% on labelled fixtures; dogfood on 10 of my own agent PRs.

## Phase 3 — Hardening + GitHub Action (weeks 6–7)

**Goal:** reviewers get receipts automatically on PRs.

- [x] `action/action.yml` composite Action: render from committed JSON receipt, sticky comment (0.2.0)
- [x] `agent-receipts publish --pr N` (uses local `gh`; `--dry-run`, `--no-fail`; 0.2.0)
- [x] Markdown injection hardening (mentions, HTML, links, newlines, marker spoofing, size caps; 0.2.0)
- [x] Receipt hash + head SHA footer (tamper-evident) + `agent-receipts check` (0.3.0)
- [x] Large-file + corrupt-file fuzz tests (seeded; found and fixed Codex adapter crashes; 0.3.0)
- [x] Dependabot + CodeQL (0.4.0)
- [x] Docs: troubleshooting, "how verdicts work", rule catalogue (generated from the rules, CI drift check; 0.4.0)

**Exit criteria:** Action used on this repo's own PRs for 2 weeks without a false-critical; CI time < 3 min.

## Phase 4 — Launch (week 8)

**Goal:** first external users.

- [ ] v0.1.0 release on PyPI (`pipx install agent-receipts`)
- [x] HTML receipt with timeline (Design.md): `render -f html` (0.5.0)
- [x] Example receipt in README (screenshot + `examples/receipt.html`, 0.5.0)
- [ ] Demo GIF in README
- [ ] Write-up post (what I learned parsing agent logs)
- [ ] Share in r/ClaudeAI, r/Python, Hacker News "Show HN", LinkedIn
- [ ] Collect feedback issues; triage into Backlog

**Exit criteria:** 10 repos using the Action or CLI; 3 external issues/PRs; post-launch notes in Memory.md.

### Shipped in v0.8.0 (2026-12-30)
`ls`: recent sessions newest first with a short id, length, checks run, verdict, edits in the repo and the first prompt (redacted, one line, never parsed as terminal markup); `-f json` with full id, log path and times; `--limit`; `--repo` / `--touching` / `--changed-since` like `scan`. `--session ID` (prefix of 4+ chars, repeatable) on `render` and `publish` picks exactly those sessions; ambiguous or unknown ids exit 2 with the candidates. 268 tests.

### Shipped in v0.7.0 (2026-12-26)
`--diff-base` on `render`/`publish`: diff-map summary in the Markdown receipt and a diff-map card in the HTML receipt; display only. 256 tests.

### Shipped in v0.6.0 (2026-12-18)
`diff-map`: every hunk of the diff (merge base → working tree) mapped to the agent step that wrote it, the prompt it answered and whether checks passed after that step; unmatched hunks get a lead when a logged command could explain them; `--unmatched`, `--fail-unmatched`, Markdown + JSON; adapters now record the lines each edit changed (Claude Code `Edit`/`MultiEdit`/`Write`/`structuredPatch`, Codex `apply_patch`) and whether the edit failed; runnable demo `examples/diff-map/`; 240 tests.

### Shipped in v0.5.0 (2026-12-12)
HTML receipt (`render -f html`): one offline page (CSP `default-src 'none'`, inline CSS, theme toggle) with verdict banner, stat tiles, findings table linked to steps, and a step timeline (reads folded, risky steps flagged, bracket from last edit to last check coloured by verdict, capped at 300 rows keeping the steps that explain the receipt); same tamper-evident footer so `check --comment receipt.html` works; key-steps view from a saved JSON receipt; fixed building twice doubling check names (events are now deep-copied); example page + screenshot in README; CI smoke renders and checks it; 203 tests.

### Shipped in v0.4.0 (2026-12-07)
25 built-in rules (new: GIT006 branch/tag deletion, SEC004 TLS checks off, NET003 uploads, PERM003 system changes, DB003 DELETE/UPDATE without WHERE, CI004 git hooks / pre-commit); rules carry `why` + tested examples; `rules -f markdown|json`, `--check`; generated `docs/rules.md` (CI drift check); `docs/verdicts.md`, `docs/troubleshooting.md`; Dependabot (pip, Actions, composite action) + CodeQL (Python, Actions); 189 tests.

### Shipped in v0.3.0 (2026-12-02)
Tamper-evident footer (full sha256 + head commit, hidden machine-readable line), `check` command (vs `--comment`, `--digest` or `--pr`; head current / behind / diverged; `--strict`), Action output `sha256`, idempotent redaction, adapters that count malformed records instead of crashing (fuzz-found), seeded fuzz + 10k-event/5 MB-line tests; 109 tests.

### Shipped in v0.2.0 (2026-11-27)
`publish --pr N` (sticky comment via `gh`, only edits its own comment), composite GitHub Action `action/action.yml` (+ `examples/agent-receipts-workflow.yml`), `render`/`publish` accept a saved JSON receipt, PR-comment injection hardening and size caps; 92 tests.

### Shipped in v0.1.1 (2026-11-23)
JSON Schema export + `schema` command; session matching by edited files (`--touching`, `--changed-since`, "Edits here" column in `scan`); `mypy --strict` clean and in CI; 72 tests.

### Shipped in v0.1.0 (2026-11-14)
Claude skill (`skills/agent-receipts/SKILL.md`) and release zip; `rules` command; heredoc-aware command parsing (found by dogfooding on a real Claude Code log).

## Backlog (post-launch)

- [ ] (needs Aagam's OK: adds a `harness` value to the receipt schema) Adapters: Gemini CLI, Aider, Cursor/Windsurf exports (plugin entry points)
- [x] `diff-map`: hunk → agent step attribution (0.6.0)
- [x] Diff map summary in the HTML receipt and the PR comment (`--diff-base`, 0.7.0)
- [ ] Opt-in LLM summary (bring-your-own key, off by default)
- [ ] VS Code extension showing receipt for current branch
- [ ] Org-level policy packs
