# Built It. Bragging About It. · Ep. 11 — agent-receipts v0.7.0 + v0.8.0

- **Episode:** 11 · **Headline:** agent-receipts v0.8.0 (`ls` + `--session`, released 30 Dec 2026) together with v0.7.0 (diff map inside the receipt, `--diff-base`, released 26 Dec 2026)
- **Why it's the headline:** two new version tags this week, and the two features tell one story: find the session, then see which of its steps wrote each hunk. chase-list headlined Ep. 10. sku-snap also shipped v0.4.0 this week and gets a mention in the post.
- **Format:** 1920x1080, 30 fps, 37.0 s = clip 1 (14.0 s) + clip 2 (23.0 s, the last 5.0 s is the follow outro)
- **Tones:** clip 1 `cinematic` (the problem) → clip 2 `default` (the solution). Previous pairs: Ep. 3 cinematic + default, Ep. 4 deadpan + app-store, Ep. 5 chaotic + polished, Ep. 6 cinematic + app-store, Ep. 7 deadpan + default, Ep. 9 chaotic + app-store, Ep. 10 deadpan + default.
- **Angle, clip 1:** several agent sessions touch one pull request, and the reviewer only gets the final diff: who wrote each hunk, and was it tested after? (PRD/README: "the reviewer sees the final diff — but not what the agent ran, whether tests ran on the final code".)
- **Angle, clip 2:** `agent-receipts ls` shows the sessions side by side and `render --session 7d20 --diff-base HEAD` maps every hunk to the step that wrote it: 4 of 6 written by a logged step, 3 tested after, 2 not explained.
- **Honesty:** everything on screen is real output from the released v0.8.0 (installed from the tag in a clean venv): the repo's example logs (`examples/claude-code-session.jsonl`, `examples/codex-rollout.jsonl`, `examples/diff-map/session.jsonl`) copied to where Claude Code and Codex keep logs, and the diff-map demo repo (`examples/diff-map/before` → `after`). The `ls` table shows 5 of its 8 columns (First prompt, Started and Length left out for width); the values are unchanged. The diff card is the demo's 6 hunks; the chips are the diff-map rows from the receipt, shortened (e.g. "no check ran after it" → "not tested after"). The verdict, tiles and summary line are copied from the HTML/Markdown receipt. All logs and repos are fictional. No metrics, users or endorsements are claimed.

## Design tokens (Design.md, dark theme)
Background `#111214`, surface `#1A1C1F`, border `#2C2F33`, text `#E8E8E6`, muted `#9A9DA3`, accent `#7C93F5`, verified `#51CF66`, stale `#FFB84D`, failed `#FF6B6B`. Inter (400–800) and JetBrains Mono. Ident, end card and outro use the fixed series layout (pill "EP. N", "Built It. Bragging About It." in Inter 800, project or repo URL in mono accent).

## Storyboard

| Time | Scene | On screen |
|---|---|---|
| **Clip 1 (cinematic)** 0.0–2.3 | Series ident | "EP. 11", "Built It. Bragging About It.", `agent-receipts`; letterbox bars close in at 1.9 s |
| 2.3–5.0 | The setup | "THREE AGENTS." / "ONE PULL REQUEST." over three log-file cards (two Claude Code, one Codex) drifting apart |
| 5.0–8.4 | The diff | The pull-request card lands: 6 changed hunks. "SIX CHANGES." → "WHO WROTE WHICH?" |
| 8.4–11.0 | The doubt | "TESTED AFTER? OR NOT?" A question mark lands on every hunk |
| 11.0–14.0 | The wall | "THE REVIEWER GETS A DIFF." → "AND A GUESS." The card holds still; slow push-in the whole clip (3.5%) |
| **Clip 2 (default)** 14.0–17.0 | Reveal | Bars open, question marks drop, the diff card glides left; `agent-receipts`, "NEW · v0.7.0 + v0.8.0", "Show your work, agent." |
| 17.0–22.7 | 1 · Which session? | `agent-receipts ls --since 7d` types; three sessions (FAILED / VERIFIED / STALE); the STALE 7d20c1aa row is picked; `render --session 7d20 --diff-base HEAD` types |
| 22.7–27.4 | 2 · Who wrote each hunk? (poster at 26.5 s) | Receipt card: ◷ STALE, tiles 4 / 3 / 0 / 2, summary line; each hunk on the diff card gets its chip: step 8 · not tested after, no step wrote it, step 1/4/2 · ✔ step 6, no step · maybe step 5 |
| 27.4–30.2 | Get it | "Get v0.8.0", the pinned pip install, Claude skill zip · runs locally, no LLM calls · MIT |
| 30.2–32.0 | Series end card | "EP. 11", series name, github.com/AagamS06/agent-receipts |
| 32.0–37.0 | Follow outro | The series name rises into a header; "Enjoyed this? Support the series." / "More builds on my YouTube and Facebook" / YouTube @gearhead32 · Facebook Aagam (CSS glyphs in the accent colour) / "Links in the post or my bio" |

## The seam (14.0 s, frame 420)
The pull-request card is the shared element: it is fully settled from 5.8 s and does not move across the cut, with "AND A GUESS." still on screen. Clip 2 starts by fading the line out, opening the letterbox bars and easing the camera back (all from zero velocity), then the card glides left as the product arrives next to it. One page with a global `setT(t)`; every frame is a pure function of time.

## Soundtrack
Original synth score in E minor, 120 BPM (bar = 2 s, Em–C–G–D), one continuous track. Clip 1 is exactly 7 bars: low E drone, dark pads, sparse piano notes, a low boom on every cut, a heartbeat pulse from 6 s and a noise riser into the seam. Clip 2 lands on the bar-8 downbeat (14.0 s) with a soft impact, then a kick on every beat, offbeat hats, 8th-note bass, plucked arpeggios, chimes on reveals and quiet typing ticks. The outro goes half-time at 32 s; the final Em(add9) chord is struck at 35.0 s and fades to silence at 37.0 s. Each clip file gets a short fade at its own cut; the merged episode keeps the continuous track.
