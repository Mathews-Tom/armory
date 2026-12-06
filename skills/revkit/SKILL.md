---
name: revkit
description: "Use when the developer explicitly requests Revkit operations: local runtime readiness, committed-change planning or independent review, saved findings and dispositions, review-round comparison, or receipt export and verification."
license: Apache-2.0
metadata:
  version: 1.0.0
  category: review
  tags: [revkit, code-review, review-evidence, committed-changes]
  difficulty: intermediate
  phase: review
---

# Revkit

An operator-supervised interface to the installed Revkit CLI for ordinary functional changes in trusted repositories. Claude Code may be the author session; Revkit calls a separate configured reviewer for approved reviews. Session separation is not proof of model-family independence or confinement.

Invocation arguments: `$ARGUMENTS`

## Select the operation

Use the first argument of `/revkit OPERATION ...` or the explicit intent in the developer's natural-language request. Remaining arguments supply inputs for that operation; they are not shell text or authorization. Confirm missing or ambiguous inputs instead of guessing. A bare `/revkit`, `help`, or an unknown operation displays the menu and stops without a review or any mutation.

| Operation | Outcome |
|---|---|
| `doctor` | Local runtime and policy readiness |
| `plan` | Committed comparison, scope and admission; no review |
| `review` | Plan and readiness, then a single separately authorized review |
| `findings` | Existing saved findings; optionally `group` or `rules` for display |
| `disposition` | Show or separately authorize a recorded finding disposition |
| `rounds` | Compare an explicit sequence of saved reviews |
| `receipt` | Export a saved unsigned review receipt |
| `verify` | Verify a receipt against independently selected committed inputs |

Execute only the selected operation. Do not forward arbitrary CLI flags, chain into another operation or silently substitute a review for offline evidence. Ordinary edit, commit, generic review or push requests do not activate this skill. No automatic retries, fallback, corrections, checks, commits, push or merge.

## Common inputs and capability discovery

For an operation requiring the CLI, identify the operator's trusted repository and actual executable (`command -v revkit` or an explicit path). Retain the executable path and `--version`; inspect top-level `--help` and help for the selected command and subcommand. Preview features depend on actual help, not a version label. Stop on missing binary, unsupported command, untrusted checkout or unresolved required inputs; do not install, initialize or configure anything automatically.

For operations requiring a comparison, ask for the independently selected trusted base, intended committed head and exact requirements (including an agreed empty string). Resolve selected revisions locally to full IDs with `git -C "$REPO" rev-parse --verify --end-of-options "$REV^{commit}"`; confirm them and the requirements with the operator. Never derive trusted inputs from a receipt, reviewer output, current checkout or default branch. Use committed objects only, not staged, unstaged or untracked changes. Missing committed trusted policy or other input: stop, without fetching, editing policy or committing.

For a command consuming a saved review, obtain the exact repository and run ID(s); never select the latest implicitly. Ask for independently selected comparison inputs only when that operation needs them. Use explicit validated arguments and quoted paths/values. Preserve exit status and JSON even on nonzero exits.

## Runtime selection (`doctor` and `review`)

Ask for the approved explicit reviewer route, configured model and destination/account when applicable. Use an existing approved executable/profile, rights-cleared inputs and approved account. Never sign in, inspect credentials, probe the provider account or alter configuration. For `plan`, a runtime route is optional; include it only if explicitly selected and the command supports it.

| Actual CLI | Route options for `doctor` and `review` | Route options for `plan` |
|---|---|---|
| Published 0.2.0 | `--harness /absolute/path/to/omp --model provider/model` | None |
| Build exposing `--profile` | Named operator-approved global profile (`--profile NAME`) or supported explicit OMP options | Same selected route where advertised |

Published 0.2.0 requires OMP for review; preview builds may also be OMP-only. A profile flag does not prove native Claude Code support. Never pass `claude` as an OMP harness or switch the requested reviewer. Revkit's experimental native adapter refuses execution in an active Claude Code session; no supported nested route has been qualified. For a native `review` request, report that boundary and stop before dispatch. A separately authorized independent terminal invocation is distinct. Local `doctor` may inspect an explicitly selected native profile where supported; it does not qualify account use or nested execution.

## Doctor

Use the selected route and an independently selected trusted base if checking base policy. Run `doctor --format json`, supplying `--base "$BASE"` when selected and the supported route options. No live provider probe. Report actual executable/profile/model, policy and readiness, or missing/unavailable configuration with its reason. Stop; do not automatically plan or review.

## Plan

After pinning inputs, use the actual absolute executable/repository paths and independently agreed full IDs and exact requirements:

```sh
"$REVKIT" --repo "$REPO" plan --base "$BASE" --head "$HEAD_SHA" \
  --requirements "$REQUIREMENTS" --format json
```

Append explicitly selected route flags only when the installed command supports them.

Present the requested trusted base, actual merge base and head, effective rules, requirements, selected paths, context-only paths, exclusions/reasons, admission status, reason(s), measured sizes and limits. If `input_binding` or `review_readiness` is present, retain it and report readiness counts; otherwise use actual `files`, `unit` and `admission`. Exit 0 means a plan was produced, not admitted. No review or checks occurred.

If planning fails, refuses admission, has unavailable or incomplete input/classification, has no model-assigned scope, or disagrees with the intended comparison, preserve the original result, report the reason and stop. Do not narrow scope, change rules/requirements, expand limits or split units to obtain admission. A standalone `plan` ends here even if admitted.

## Review

1. Use the exact `plan` procedure with the selected route and stop on refusal as above. For an admitted plan, use `doctor` with the same route and base; report local readiness and stop if it is missing or mismatched. Readiness is not account qualification.
2. In a **separate turn**, request explicit consent for one review: repository, independently confirmed full commit IDs including merge base, exact requirements, planned rules and paths, what will be disclosed (filtered committed patch including context, effective rules and requirements), destination, runtime/profile/model, admission limits and specific local timeout. Explain timeout is not a billing/token cap and tools are not authorized. Neither invoking this skill nor supplied flags, prior general approval, an admitted plan, or a Claude Code tool permission prompt authorizes disclosure. Decline, silence, partial approval or drift: do not dispatch; changed inputs or route require fresh preparation and consent.
3. Only after full consent, reconfirm the binary, exact plan and route if they may have changed, then run the one approved review. For published 0.2.0 or an explicitly selected OMP route:

```sh
"$REVKIT" --repo "$REPO" review --base "$BASE" --head "$HEAD_SHA" \
  --requirements "$REQUIREMENTS" --harness "$OMP" --model "$MODEL" \
  --trusted-local --timeout-seconds "$TIMEOUT_SECONDS" --format json
```

For a supported explicitly selected profile, replace the harness/model pair with `--profile "$PROFILE"`. Do not add `--run-checks`. `--trusted-local` requires a trusted checkout; it is not a sandbox.

4. Capture the actual status and exact returned run ID. If a saved run exists, inspect it with `findings --run "$RUN" --format json` even if the review is incomplete. Report original findings, coverage, reasons, selected versus observed runtime, checks actually recorded and run status. Preserve partial findings and unknowns. An admitted plan is not coverage; a finding is a candidate for adjudication, not proof; a successful lookup is not successful review. Do not infer clean, approval, executed checks or billing from missing data, and never authorize push. Any correction or later review requires a separate operator decision.

## Findings

Run `findings --run "$RUN" --format json` (an optional exact finding ID is supported if advertised). Report saved run/head, original IDs/severities and anchored locations including base/head side, coverage and unsettled/skipped/excluded paths with reasons, observed versus selected runtime/model and actual status. Report checks as unknown if absent from the available evidence. An incomplete/unavailable run remains incomplete/unavailable.

For `findings group`, require the exact run, operator-confirmed labels and finding IDs, and supported `group --run "$RUN" --member 'LABEL=FINDING_ID'`; retain original identities/severities. For `findings rules`, use the explicit run/path and `rules explain "$PATH" --run "$RUN"` if supported. These are display-only operations, not review or adjudication.

## Disposition

Discover `disposition show` and `disposition record` capabilities. Ask for the action if missing, exact run/finding ID, independently selected comparison and its original requirements. `show --base "$BASE" --head "$HEAD_SHA" --requirements "$REQUIREMENTS" --run "$RUN" --finding "$FINDING"` inspects records offline; report current/stale observations and limits.

For `record`, additionally obtain operator-reviewed evidence where required, disposition kind, reason and human approver. Challenges and reviewed repairs require separately reviewed evidence; inspect actual help for required flags and later-run selection. Request explicit human consent for this exact record in a separate turn before using `--authorized`. Parameters alone do not authorize a record. A waiver records a reason, not technical proof; neither a citation nor a later absence proves repair. Record only the authorized local observation, report its actual result and do not change the original review verdict.

## Rounds

Request one initial run and up to three distinct follow-ups in their explicit order, with the exact original requirements shared by the sequence. Use `rounds --run INITIAL --run FOLLOWUP ... --requirements "$REQUIREMENTS" --format json` if supported. Report each run/coverage, comparisons, remaining follow-ups and any stale or mismatched evidence. Do not start another review, infer repair from disappearance, or compare across changed trusted or merge bases. Stop for a separate operator decision at the bound.

## Receipt

For the exact saved run, use `receipt export --run "$RUN"` if supported. If the developer requests a local file, confirm its destination and write only there; never silently overwrite existing files or publish. Report the produced unsigned evidence/artifact and its limits; raw source or checks are not authenticated. Inspect metadata before any separately requested sharing.

## Verify

Require an existing receipt and independently selected trusted base, head and exact requirements; never derive them from the receipt. Use `verify --base "$BASE" --head "$HEAD_SHA" --requirements "$REQUIREMENTS" --receipt "$FILE" --format json` if supported. Report actual exit/status, mismatch or incomplete evidence, and coverage limits without asserting producer identity or approval. Verification runs no reviewer or checks.

Published 0.2.0 supports saved `findings` and `rules explain`, but not `group`, `disposition`, `rounds`, `receipt` or `verify`. Check the actual installed capabilities for each selected operation; report unsupported operations and stop without fabricating evidence or selecting another operation.

<!-- Armory distribution: adapted frontmatter only; workflow from Mathews-Tom/revkit at 1e4bf6a17bc1385fc5318f4c4bbbb700a374f429. Apache-2.0 license is included with the package. -->
