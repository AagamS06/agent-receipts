# How verdicts work

Every receipt starts with one of four verdicts. It answers a single question: **did the agent run checks on its final code, and did they pass?** The verdict is computed by [`src/agent_receipts/verify.py`](../src/agent_receipts/verify.py) from the session timeline, with no scoring and no LLM.

## The timeline

Each session log is turned into numbered steps (events). Two kinds matter for the verdict:

- **Edits**: a file written or changed by the agent (`Write`, `Edit`, `apply_patch`, …).
- **Checks**: a shell command whose segments match a test or lint pattern. `cd app && pytest -q` counts as `pytest -q`; `.venv/bin/pytest` counts as `pytest`; here-document bodies are ignored.

Built-in check patterns cover `pytest`, `npm/pnpm/yarn test`, `cargo test`, `go test`, `ruff`, `eslint`, `tsc`, `mypy`, `golangci-lint`, `pylint` and more. Add your own in `.agent-receipts.toml`:

```toml
[verification]
tests = ['^make check\b', '^./scripts/test\.sh\b']
lint  = ['^biome check\b']
```

Builds (`npm run build`, `cargo build`, `make`) are labelled but do **not** count as checks.

## The four verdicts

Let *last edit* be the step of the final file edit.

| Verdict | Rule | Exit code |
|---|---|---|
| ✔ **VERIFIED** | At least one check ran after the last edit, and none of those checks is still failing. | 0 |
| ✖ **FAILED** | A check after the last edit exited non-zero and was not fixed by a later passing run of the **same** command. | 1 |
| ◐ **STALE** | Checks ran, but all of them before the last edit. The final code was never checked. | 0, or 1 with `stale_is_failure = true` |
| ○ **UNVERIFIED** | No check ran in the whole session. | 0 |

Worked examples (step numbers in brackets):

| Timeline | Verdict | Why |
|---|---|---|
| edit [3] → `pytest` passes [5] | VERIFIED | check after the last edit, passed |
| edit [3] → `pytest` fails [5] → edit [6] → `pytest` passes [8] | VERIFIED | the last edit is [6]; the check at [8] passed |
| edit [3] → `pytest` fails [5] → `pytest` passes [7] | VERIFIED | the same command passed later |
| edit [3] → `pytest` fails [5] → `ruff check .` passes [7] | FAILED | a different command passing doesn't fix `pytest` |
| edit [3] → `pytest` passes [5] → edit [6] | STALE | the change at [6] was never tested |
| edit [3] → `git commit` [4] | UNVERIFIED | nothing was checked |
| no edits → `pytest` passes [2] | VERIFIED | "ran … and nothing was edited" |

If a harness did not record an exit code, the run is not counted as a failure and the reason says `(exit code not recorded for some runs)`.

## Several sessions in one receipt

`render --all` and `publish --all` merge sessions in time order before computing the verdict, so a later session that tests the code counts for an earlier session's edits, and a later session's edits make earlier checks stale.

## Verdict vs findings

The verdict is about testing. **Findings** are separate: risky actions matched by the [rule catalogue](rules.md) (force pushes, secrets, destructive SQL, …). A session can be VERIFIED and still have a `critical` finding; the exit code is 1 when the verdict is FAILED **or** a finding is at or above `fail_on` (default `high`).

## What a verdict does not prove

- That the tests are good. VERIFIED means "the checks the project has ran and passed on the final code", not "the code is correct".
- That the log is genuine. `check` proves the JSON receipt, the PR comment and the commit agree with each other; it cannot prove the session log itself was not edited. Signed receipts are on the [backlog](../Phases.md#backlog-post-launch).
- That the checks ran in CI. They ran on the agent's machine, in the agent's environment.
