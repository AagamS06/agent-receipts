# Built It. Bragging About It. · Ep. 7 — agent-receipts v0.3.0

- **Episode:** 7 · **Headline:** agent-receipts v0.3.0, tamper-evident receipts (released 2 Dec 2026)
- **Why it's the headline:** new version tag this week (v0.3.0, plus v0.2.0 on 27 Nov). chase-list headlined Ep. 6 and also shipped v0.4.0 this week, so it gets a mention in the post instead.
- **Format:** 1920x1080, 30 fps, 36.0 s total = clip 1 (13.0 s) + clip 2 (23.0 s, of which the follow outro is the last 5.0 s)
- **Tones:** clip 1 `deadpan` (the problem) → clip 2 `default` (the solution). Previous pairs: Ep. 3 cinematic + default, Ep. 4 deadpan + app-store, Ep. 5 chaotic + polished, Ep. 6 cinematic + app-store.
- **Angle, clip 1:** a receipt only helps if you can trust it. The PR comment says FAILED; someone edits the committed JSON to VERIFIED afterwards; now the two disagree and nothing tells you. (PRD.md: "trusting and reviewing it is" the bottleneck; planned "Receipt signing … so it can't be silently edited".)
- **Angle, clip 2:** v0.3.0 makes receipts tamper-evident: `agent-receipts check` compares the JSON with the posted comment and exits 1 on a mismatch; plus the other v0.3.0 changes and how to install it.
- **Honesty:** the PR comment card shows the real v0.3.0 `render` output for the repo's example `examples/codex-rollout.jsonl` (FAILED, `npm test` exited 1 at step 3, 2 files, 2 commands, 1 medium, 10k tokens, DB002, `receipt sha256:20cae51e62f2`). The JSON lines are from the real `receipt.json`; the edit is the one-word change FAILED → VERIFIED. The terminal shows the real output of `agent-receipts check receipt.json --comment comment.md` on that edited file (receipt hash shortened with "…"; the third line, "head skipped", is left out because the demo receipt was made outside a git repo). "PR #12 · github-actions[bot] commented" is illustrative framing. Feature cards come from the v0.3.0 release notes and Memory.md (full sha256 + head in the footer, head check, seeded fuzz tests, 109 tests, CI green). No metrics, users or endorsements are claimed.

## Design tokens (from Design.md, dark theme)
Background `#111214`, surface `#1A1C1F`, border `#2C2F33`, text `#E8E8E6`, muted `#9A9DA3`, accent `#7C93F5` (the only colour that changes week to week), verified `#51CF66`, failed `#FF6B6B`, medium `#F2C94C`. Fonts: Inter (500–800) and JetBrains Mono. Series ident, end card and outro use the fixed series layout (Inter 800, Ep pill, accent underline).

## Storyboard

### Clip 1 — the problem (deadpan, 0.0–13.0 s)
| Time | Scene | On screen |
|---|---|---|
| 0.0–2.3 | Series ident | "Ep. 7" pill, "Built It. Bragging About It.", accent underline draws, `agent-receipts`; slow fade out |
| 2.5–5.6 | The receipt | "Your agent's PR comes with a receipt." The PR comment card fades in: 🧾 Agent receipt — ✖ FAILED, the table, DB002, footer `receipt sha256:20cae51e62f2` |
| 5.7–9.3 | The edit | "Then someone edits the JSON." `.agent-receipts/receipt.json` fades in beside it; a caret deletes "FAILED" and types "VERIFIED"; "● modified" appears |
| 9.4–12.0 | The conflict | "The file says VERIFIED. The comment says FAILED." VERIFIED gets a green outline, FAILED a red glow, a "≠" sits between the cards |
| 12.0–13.0 | The question | "Which one did you review?" Lots of empty space; the camera has pushed in 3.5% over the whole clip |

### Clip 2 — the solution (default, 13.0–31.0 s) + outro (31.0–36.0 s)
| Time | Scene | On screen |
|---|---|---|
| 13.0–14.2 | Reveal | The question and "≠" fade, both cards shrink and stack on the left, `agent-receipts` + "new · v0.3.0" + "Tamper-evident receipts for agent-written PRs." slide in, the terminal pops in from the right |
| 14.2–21.1 | check (poster at 20.0 s) | "One command catches it." `$ agent-receipts check receipt.json --comment comment.md` types; `receipt sha256:c052dfff17f4… (VERIFIED, 1 findings)`; `comment MISMATCH: comment.md says sha256:20cae51e62f2, the file hashes to sha256:c052dfff17f4; the receipt or the comment was changed`; "exit 1" badge pops |
| 21.4–26.5 | Also new in v0.3.0 | Three cards spring up: Full sha256 + head commit in every comment · Warns about commits the receipt doesn't cover · Corrupt logs can't crash a receipt (seeded fuzz tests · 109 tests · CI green) |
| 26.5–29.3 | Get it | `pip install "git+https://github.com/AagamS06/agent-receipts.git@v0.3.0"` and `agent-receipts check .agent-receipts/receipt.json --pr 12` type out; chips: Claude skill zip on the release · GitHub Action @v0.3.0 · MIT · Python 3.11+ |
| 29.3–31.0 | Series end card | "Ep. 7" · "Built It. Bragging About It." · github.com/AagamS06/agent-receipts |
| 31.0–36.0 | Follow outro | The end card glides up and shrinks (the URL fades); "Enjoyed this? Support the series." / "More builds on my YouTube and Facebook" / ▶ YouTube @gearhead32 · f Facebook Aagam / "Links in the post or my bio". Generic CSS glyphs in the accent colour, no platform logos or brand colours |

## The seam (13.0 s, frame 390)
Both cards (the PR comment and the edited JSON) are the shared element: they hold still from 12.0 s and are in exactly the same place on both sides of the cut, with "Which one did you review?" still on screen. Clip 2 starts by fading the question out and easing the cards into a stack on the left while the product name and terminal arrive, so frames 389 and 390 are identical (mean frame difference 0.00, then a smooth ramp, no spike). The camera's slow push-in from clip 1 eases back out over the first 1.2 s of clip 2. The whole video is one page with a global `setT(t)`; every frame is a pure function of time.

## Soundtrack
Original synth score in D minor, one continuous track at ~110.8 BPM (24 beats = 13.0 s, so the seam lands on the bar-7 downbeat; bar = 2.167 s, progression Dm–Bb–F–C). Clip 1: a held pad, soft low pulses on beats 1 and 3, sparse bell notes, quiet typing ticks under the JSON edit and a filtered-noise swell into the seam. Clip 2 (same key and tempo): a soft downbeat impact, kick on every beat, offbeat hats, plucked 8th-note bass and a 16th-note arpeggio, with small chimes on the terminal output and card reveals. The outro thins to half-time; the final Dm(add9) chord is struck at 34.67 s and fades to silence exactly at 36.0 s. Clip files get a 0.25 s fade-out (clip 1) and 0.15 s fade-in (clip 2) at their own cut; the merged episode keeps the continuous track.
