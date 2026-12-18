---
name: walkthrough-video
description: 'Use when asked to "record a local web app", "film the real workflow", "capture a browser walkthrough", "record an onboarding flow", "make a replayable demo", or "retake the demo" against a local web app with test data. NOT for hosted sites, desktop or terminal recording, an authored video composition, or a launch teaser without live capture.'
metadata:
  version: 1.0.0
  category: visualization
  tags: [video, browser, walkthrough, replay, local, captions]
  difficulty: intermediate
  complements: [launch-video, html-video, remotion-video]
---

# Walkthrough Video

Show the receipt: film the real action and hold on its visible result. A button press, spinner, or console success message is not proof of what a viewer sees. Keep the shot list and evidence so a retake does not depend on repeating exploratory clicks.

## When to use

| Request | Route |
|---|---|
| Film a real workflow in a local app with seeded test data | Use this skill |
| Re-record an earlier take | Reuse its shot list and matching rehearsal receipt after resetting the fixture |
| Make a short launch teaser from an idea or recreated screens | `launch-video` |
| Compose a video in an explicit engine | Use that engine's package for composition. Produce footage here only when live capture is also requested. |
| Record a hosted site, logged-in user session, desktop app or terminal | Outside this skill. State the boundary and stop. |

## Prerequisites

- An app already running at `http://127.0.0.1` with a repeatable, disposable fixture reserved for the whole run, from reset through rehearsal or recording. Give concurrent runs separate server-side state. Local HTML can be served at that address. The browser restricts page requests to the loopback host, not to a port. Use a build that contacts no outside service or other local service. Check what the app's server can reach and what the actions will write before interacting.
- Python 3.12+, an installed `agent-browser` with `--allowed-domains` and MP4 recording (verified with 0.45.0), and the path to an existing Chrome or Chromium executable. Recording also needs FFmpeg with H.264 encoding and FFprobe. Name missing prerequisites and stop; do not install or replace them as part of a take.
- A new output directory per run, under a user-approved local scratch or artifact path. Use no production data, personal browser profiles, cookies, credentials, or private fixtures. No uploads, paid services or publication.

## Workflow

1. **Choose the payoff.** Inspect the target using a fresh isolated browser and the app's documented fixture setup. Describe in one sentence what the viewer will learn and identify a result they can read. Pin the fixture identity and source revision in the shot list; for a build without a revision record the actual build identifier.
2. **Write the shot list.** Read [the shot-list contract](references/shot-list.md). Record the initial state and one new visible result per beat. Use stable selectors and synthetic values. Write captions that explain the result, not the selector. Keep one action or closely related cluster of actions per beat. Do not invent tools, controls, or a result to make a storyboard work.
3. **Rehearse off camera.** Reset through the app's supported fixture tooling, then run `rehearse`. It executes the real steps without recording. Open `rehearsal.png`; the final witness must be legible and the viewport must contain only material safe to film. Correct the shot list and rehearse again if a fixed footer covers a control, the state was already present, or the result does not fit the viewport. Stop on unauthorized or unreliable actions rather than bypassing them.
4. **Record from reset.** Restore the fixture again, then run `record` with the passing rehearsal receipt for the exact shot-list bytes. The runner opens a fresh browser, checks the initial state, and waits for each exact visible result. It rejects a result that drops out during the sampled reading hold. A browser reset does not reset server-backed data. Take a new output directory on every retry; changing the plan requires another rehearsal.
5. **Review the delivered footage.** Open the actual MP4 with its subtitle track on. Inspect the sampled contact sheet and the final frame; check the action, result, caption legibility and every frame region carrying user data. If a beat is misleading or sensitive material is visible, do not deliver that take; correct the fixture or shot list and record again.

```bash
python3 "$SKILL_DIR/scripts/walkthrough_video.py" rehearse shots.json --chrome "$CHROME" --out "$RUN/rehearsal"
python3 "$SKILL_DIR/scripts/walkthrough_video.py" record shots.json --rehearsal "$RUN/rehearsal/receipt.json" --chrome "$CHROME" --out "$RUN/take-01"
```

`SKILL_DIR` is this installed skill's directory; `CHROME` is the browser executable, and `RUN` is an existing local parent directory. Both run directories in the example must be absent.

## Output

- **Rehearsal only:** exact `shots.json`, `rehearsal.png`, and `receipt.json`; no video.
- **Verified and visually reviewed take:** `demo.mp4` with a subtitle track, `captions.srt`, original `take.mp4`, `take.contact-sheet.png`, `result.png` extracted from the final MP4, the exact shot list and `receipt.json`. Report the final witnessed result, file paths and what you inspected. The receipt binds shot-list and media hashes to observed text; source and fixture names are caller declarations and host timings are not frame indices.
- **Rejected run:** report the failure and its stage or beat. If the runner started a directory, it records `failure.json`; do not report a successful artifact. A runtime receipt is not a privacy or editorial review.

## Error Handling

| Failure | Response |
|---|---|
| Initial witness absent or a later result already visible before its action | Reset the fixture and use a new run directory. Do not weaken the witness. |
| Control not found or covered | Fix the locator or add a real scroll. Rehearse the changed shots; do not force the action. |
| Result text differs, is offscreen, hidden, or takes longer than five seconds | Inspect the actual screen and use a ready fixture or stage the flow differently. The runner's action and result waits are bounded; do not render around a missing or late result. |
| URL rejected or navigation leaves the origin | Restrict the app flow to the approved local origin; do not bypass browser restrictions. |
| Rehearsal receipt does not match | Rehearse the current shot list again. |
| Recording or media verification fails | Report the actual command failure and check the installed capture toolchain. Do not substitute a simulation. |

## References

- [Shot-list contract](references/shot-list.md) — data shape, supported operations and a worked example.
- [Design provenance](PROVENANCE.md) — prior art and what was independently implemented.
