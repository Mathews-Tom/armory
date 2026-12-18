# Shot-list contract

Use a UTF-8 JSON object. The browser records a desktop viewport of 1280 × 800. Author and check the plan at that size. Keep the target's tabs and server data disposable. The operator must reset and reserve the server-side fixture for the duration of each run. Separate browser sessions and output directories do not prevent another run from producing the same visible result in a shared fixture.

```json
{
  "url": "http://127.0.0.1:4173/preview",
  "fixture": "sample-report-empty",
  "revision": "local-build-42",
  "initial": {"selector": "#preview-status", "text": "No preview yet"},
  "beats": [
    {
      "actions": [
        {"type": "fill", "selector": "#report-name", "text": "Sample report"},
        {"type": "click", "selector": "#preview"}
      ],
      "expect": {"selector": "#preview-status", "text": "Preview ready: Sample report"},
      "caption": "The preview uses the supplied report name.",
      "hold_ms": 3000
    }
  ]
}
```

Use your app's actual URL, controls and observed text. The example illustrates a form; it does not define controls the app must implement.

## Fields

| Field | Contract |
|---|---|
| `url` | `http://127.0.0.1[:port]/path` with no credentials. The runner checks the current page URL around actions. Other loopback ports are still reachable, including during redirects. Do not use a flow that contacts them. |
| `fixture`, `revision` | Human-readable test dataset identity and source revision or build ID. These are recorded as supplied. |
| `initial` | Unique CSS selector and exact visible text that must appear after the reset. |
| `beats` | 1–10 beats. Each must have 1–8 actions, a distinct witness, and a one-line plain-text caption of at most 100 characters. |
| `hold_ms` | Optional, 1500–10000 ms; default 2500 ms. Starts when the witness is observed, not when the click is issued. |

Supported actions are `click` with `selector`, `fill` with `selector` and literal `text`, and `scroll` with signed nonzero `pixels` in −2000 to 2000. Positive scroll moves down. Include a click or fill per beat. There are no arbitrary scripts, shell commands, live navigation steps, file transfers or login steps in the plan.

A witness is a unique HTML element inside the viewport, with visible CSS and rendered text equal to `text` after trimming outside whitespace. Use a narrow result such as a status label. It must be absent as a visible result before the beat, then visible after its actions. An action or result wait has a five-second limit. The runner samples the result during the separate reading hold. Inspect the footage for occlusion and legibility: the DOM check cannot establish what each pixel shows.

## Retakes and evidence

Rehearse each changed plan. An unchanged plan can use its prior receipt, but reset before every run and take a new output directory. Keep the action receipt with both MP4s and the subtitle sidecar; the final result frame is sampled from the delivered video. A receipt attests to the runner's bounded observations, not unrelated server behavior or the absence of private pixels.
