# Built It. Bragging About It. · Ep. 9 — agent-receipts v0.5.0

- **Episode:** 9 · **Headline:** agent-receipts v0.5.0, the HTML receipt with a step timeline (released 12 Dec 2026)
- **Why it's the headline:** new version tag this week. chase-list headlined Ep. 8 and also shipped v0.6.0 and v0.7.0, so it gets a mention in the post.
- **Format:** 1920x1080, 30 fps, 35.0 s = clip 1 (12.0 s) + clip 2 (23.0 s, the last 5.0 s is the follow outro)
- **Tones:** clip 1 `chaotic` (the problem), clip 2 `app-store` (the solution). A new pair for the series.
- **Angle, clip 1:** "Tests passed" means little if the code changed afterwards, and the proof is buried in a raw JSONL log. (PRD.md: reviewers can't see whether tests ran on the final version of the code.)
- **Angle, clip 2:** `render -f html` turns that log into one page whose timeline shows tests passing at step 2 and the code changing at step 4: STALE.
- **Honesty:** the log is the repo's synthetic test session `tests/fixtures/claude_code_stale.jsonl`, shown as `session.jsonl`, with the last event cut short. The receipt is the real page v0.5.0 renders from it (own markup and CSS, dark theme); only the bracket's draw-in and step highlights are animated. The terminal line is real output. Feature cards come from the README. No metrics, users or endorsements are claimed.

## Design tokens (Design.md, dark theme)
Background `#111214`, surface `#1A1C1F`, border `#2C2F33`, text `#E8E8E6`, muted `#9A9DA3`, accent `#7C93F5`, verified `#51CF66`, stale `#FFB84D`, high `#FF8A4C`. Inter (400-900) and JetBrains Mono. Ident, end card and outro use the fixed series layout.

## Storyboard

| Time | Scene | On screen |
|---|---|---|
| **Clip 1** 0.0-2.0 | Series ident | "Ep. 9", "Built It. Bragging About It.", `agent-receipts` |
| 2.0-4.0 | The claim | "TESTS PASSED." over the real result, 10 passed |
| 4.0-5.0 | The doubt | "COOL. WHEN?" |
| 5.0-8.0 | The log | "THE ANSWER IS IN HERE." while raw JSON events slam in |
| 8.0-10.0 | The question | "BEFORE THE LAST EDIT?" / "OR AFTER IT?" |
| 10.0-12.0 | The wall | "WHO'S GOING TO READ THIS?" |
| **Clip 2** 12.0-16.0 | Reveal | The log card glides left; name, "new · v0.5.0", the render command, and the receipt page slides in |
| 16.0-22.0 | The timeline (poster at 21.5 s) | "Tests pass at step 2." / "The code changes at step 4." / the amber bracket draws, "STALE" / "Risky steps get flagged too." |
| 22.0-25.3 | One file | Works offline · Tamper-evident · Reads anywhere |
| 25.3-28.0 | Get it | Pinned install, render command, Claude skill zip |
| 28.0-30.0 | Series end card | "Ep. 9", series name, repo URL |
| 30.0-35.0 | Follow outro | "Enjoyed this? Support the series." / YouTube @gearhead32 · Facebook Aagam / "Links in the post or my bio" |

## The seam (12.0 s, frame 360)
The raw log card is the shared element. It holds still from 10.4 s to 12.1 s, so both sides of the cut are identical (mean frame difference 0.00, then a smooth ramp), then it glides aside as the product arrives. One page with a global `setT(t)`; every frame is a pure function of time.

## Soundtrack
Original synth score in F sharp minor, 120 BPM, one continuous track (F#m-D-A-E, one bar each). Clip 1 is exactly 6 bars: 16th-note bass, full drums, a hit on every cut and a riser into the seam. Clip 2 lands on the next downbeat and keeps key, tempo and chords with a soft kick, plucks and pad. The outro thins to half-time; the final chord is struck at 33.0 s and fades to silence at 35.0 s.
