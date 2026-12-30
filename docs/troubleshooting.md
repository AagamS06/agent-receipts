# Troubleshooting

Exit codes: `0` clean · `1` checks failed, or a finding at/above `fail_on` · `2` bad input · `3` no session found · `4` could not post to GitHub (`publish`, `check --pr`).

## "No Claude Code or Codex sessions found" (exit 3)

agent-receipts reads logs from:

| Harness | Folder |
|---|---|
| Claude Code | `~/.claude/projects/<project>/<session>.jsonl` |
| Codex CLI | `$CODEX_HOME/sessions/` (default `~/.codex/sessions/`) |

Fixes, in order:

1. **Widen the window.** The default is the last `24h` of *file modification time*: `agent-receipts scan --since 7d`.
2. **Check the repo match.** A session belongs to a repo when it ran inside it or edited a file inside it. Run `agent-receipts scan --since 7d` without `--repo` to see everything, and look at the *Folder* and *Edits here* columns.
3. **Pass the file directly.** `agent-receipts render path/to/session.jsonl` skips discovery completely.
4. **Pick it by id.** `agent-receipts ls --since 7d` lists sessions with an id and the first prompt; `agent-receipts render --session <id> --since 7d` uses exactly that one (same window as the `ls`). "matches several sessions" means the prefix is too short: add characters.
5. **`codex exec --json`** prints events to stdout instead of saving them: redirect it, `codex exec --json "…" > run.jsonl`, then `render run.jsonl`.

## "No files changed since origin/main" (exit 3)

`--changed-since REF` uses `git diff --name-only REF` plus untracked files. Fetch first (`git fetch origin`) and check the ref exists (`git rev-parse origin/main`). In CI, `actions/checkout` needs `fetch-depth: 0` for the base ref to be there.

## The verdict looks wrong

See [How verdicts work](verdicts.md). The usual causes:

- **UNVERIFIED although tests ran**: the test command isn't recognised. Add its pattern under `[verification] tests = [...]` in `.agent-receipts.toml` (regex on a single command, matched from the start, e.g. `'^make check\b'`).
- **STALE**: the agent edited a file after its last test run (often a README or a "small fix"). Re-run the checks, or set `stale_is_failure = true` if you want CI to fail on it.
- **FAILED although the last run passed**: a *different* command passed. A failure is only cleared by a later passing run of the same command.

## `diff-map` shows "no step matches" for code the agent wrote

- **It was written by a command**, not an edit tool: `sed -i`, `cat > file`, an inline Python script. The log has the command but not the resulting lines; the *Why* column names a likely one ("maybe step N ran …").
- **A formatter rewrote it** after the edit (line breaks moved). Re-indented lines still match, re-wrapped ones don't.
- **Another session wrote it.** The default is sessions from the last 7 days that edited a changed file; widen with `--since 30d` or pass the `.jsonl` files.
- **The log comes from another checkout or machine.** Pass the file explicitly: paths inside the session's own folder are then matched to this repo.
- **The base is wrong.** `--base` defaults to `origin/main`; fetch it first, or pass your base branch.

## A finding is wrong (false positive)

Every finding names a rule; look it up in the [rule catalogue](rules.md). To silence or re-grade it for your project:

```toml
[risk.overrides]
NET002 = "off"      # turn off
GIT001 = "low"      # change severity
```

If the rule is plainly wrong for that command, please open an issue with the anonymised command: near misses are bugs.

## Exit 1 in CI although the verdict is VERIFIED

A finding is at or above `fail_on` (default `high`). Either fix the action, raise `fail_on` (`[risk] fail_on = "critical"`), or override that rule. `render` prints the findings above the exit.

## `publish` fails (exit 4)

- `gh` must be installed and logged in: `gh auth status`.
- The account needs write access to pull requests in that repo. Use `--gh-repo OWNER/NAME` when the git remote isn't the PR's repo (forks).
- Try `--dry-run` to print the comment without posting, and `--no-fail` so a posting problem doesn't fail a script.

## The GitHub Action posts nothing

- The Action posts a **committed** receipt (`.agent-receipts/receipt.json` by default); it never reads agent logs. Create it with `agent-receipts render --all --changed-since origin/main -f json -o .agent-receipts/receipt.json` and commit it.
- The workflow needs `permissions: pull-requests: write` and must run on `pull_request`. Copy [`examples/agent-receipts-workflow.yml`](../examples/agent-receipts-workflow.yml).
- Set `require-receipt: "true"` to make a missing receipt fail the job instead of passing silently.

## `check` says the receipt does not match

The JSON was changed after the comment was posted (or the comment was edited), or you are comparing against another PR's comment. `check` compares sha256 hashes of the redacted receipt: any change at all is a mismatch. Re-render and re-publish if the change was intended. "head behind" means new commits landed after the receipt; that is a warning unless you pass `--strict`.

## "is not a valid agent-receipts receipt" (exit 2)

`render`/`publish`/`check` were given a `.json` file that doesn't follow [`schema/receipt.v1.json`](../schema/receipt.v1.json). Only files written by `render -f json` are accepted. Session logs must be `.jsonl`.

## The receipt shows "unrecognised records"

The log contains record types the adapter doesn't understand (new harness versions add some). They are counted, not fatal. If the count is large, open an issue with the harness version and an anonymised line.

## Something else

Run the command again and open an issue with the command, the exit code and the error line. Please **never** attach a real session log: it can contain secrets and private code.
