# Abletonius after Phase 5

The [original roadmap](ROADMAP.md) covers the console through personalization. Phase 5 is still in user testing. The milestones below are proposals. Keep the default workflow local on Windows with Live 12 Intro, and measure latency and GPU memory on the Legion 7i before increasing model sizes.

## Now — Voice and text in the browser

Bring the first part of Phase 11 forward. Share the console session logic, make microphone activity visible and keep results readable while Live is in the foreground. Test a typed command, a spoken command, a correction and an interrupted recording. A denied microphone must leave typing usable. Verify continuous mode with real speech, music playing and a command error before making it the default.

## Phase 6 — Audio intelligence

Start with the benchmark. A change that scores better on one loop can still make the bass or instrument choice worse elsewhere.

| Step | Deliverable | How to decide whether to keep it |
| --- | --- | --- |
| 6.1 | Compare the current separator with a local model for individual instruments. Preserve a low-memory fallback. | On authorized isolated tracks, measure bleed, missing attacks, peak VRAM and processing time. Listen to the weakest cases. |
| 6.2 | Compare neural audio embeddings with the acoustic preset index. Cache features per preset and model version. | Blind-rank level-matched candidates against held-out recordings. Measure top-three matches and audition time. |
| 6.3 | Recognize overlapping notes, chord changes and inversions. Expose uncertainty. | Compare note boundaries, pitch and chord labels with known MIDI. Count extra short notes and missed reattacks separately. |
| 6.4 | Preserve swing, dynamics, articulation and expressive timing. Improve humming pitch tracking and note boundaries. | Compare timing and velocity against source performances. Check slides, vibrato, rests and half-time interpretations. |
| 6.5 | Refine one instrument at a time with matched playback levels and reversible changes. | Keep a change only if the part improves without making the full mix worse. Verify rollback after a failed capture. |
| 6.6 | Expand regression coverage across drum & bass, reggae and hip-hop. | Publish per-genre results, failure examples and listening preferences. Include unseen material and recheck earlier wins. |

**First sprint** — Freeze the current reference scores and preset rankings. Align the WAVs in `tests/reference/` by musical content, compare equal overlapping windows and record any excluded bars. Include Tests 3 and 5 as a listening check for unstable bass timbre and fragmented notes. Collect a small held-out set for each genre before tuning 6.1. Keep private audio outside Git.

## Phases 7–12

| Phase | First useful release | Exit check |
| --- | --- | --- |
| 7 · Song arrangement | Label intros, verses, choruses, breakdowns and transitions. Preview a section plan and check Arrangement View capabilities in Intro. | Apply a plan to a test set, verify bar positions and undo it. Show manual steps for unavailable operations. |
| 8 · Mixing and mastering | Identify masking, peaks, stereo placement and loudness issues. Preview EQ, compression and gain changes. | Compare at matched loudness, report headroom and restore the original settings. |
| 9 · Sound design | Index synth parameters, explore bounded changes and save patch variants. | Recall a chosen patch reliably without changing the source preset. |
| 10 · Conversational production | Add interruptible local spoken feedback, project-scoped memory and optional suggestions. Evaluate Piper for confirmations. | Resume a project after restart, resolve a follow-up correctly and verify that another project cannot inherit its context. |
| 11 · Desktop application | Package the web controls with a Windows launcher, waveform comparisons, editable preferences and connection diagnostics. | Start on a clean machine, reconnect after restarting Live and complete a comparison without a terminal. |
| 12 · Multi-step assistance | Preview a sequence of edits, execute in checkpoints, evaluate each pass and stop at a user-set limit. | Interrupt a workflow, inspect its changes and restore the prior state without touching unrelated tracks. |

## Work that spans phases

- Extend retrieval with installed plug-in manuals, advanced production techniques and theory. Show sources, versions and compatibility with the current set. Test retrieval before changing models.
- Keep feedback optional and inspectable. Separate project memory from lasting personal preferences and provide export and deletion controls.
- Consider LoRA or QLoRA only after opt-in corrections cover enough distinct requests to hold out whole projects. Compare with the same planner using retrieval and preferences alone. Require measurable improvement in action accuracy with no regression in safety, latency or memory use.
