# Revkit skill distribution provenance

## Source

- Canonical repository: [Mathews-Tom/revkit](https://github.com/Mathews-Tom/revkit).
- Landed revision: `1e4bf6a17bc1385fc5318f4c4bbbb700a374f429` ([PR #38](https://github.com/Mathews-Tom/revkit/pull/38), followed by [PR #39](https://github.com/Mathews-Tom/revkit/pull/39)).
- Source skill: [skills/revkit/SKILL.md](https://github.com/Mathews-Tom/revkit/blob/1e4bf6a17bc1385fc5318f4c4bbbb700a374f429/skills/revkit/SKILL.md), SHA-256 `1df095b54bdd6e4ea68c8e1a0311edc3b8a04ef99c135510a90ba4ea580e8576`.
- License: Apache-2.0. The package-root [LICENSE](../../LICENSE) is a verbatim copy at that revision, SHA-256 `c71d239df91726fc519c6eb72d318ec65820627232b2f796219e87dcf35d0ab4`. The pinned source contains no separate NOTICE file.

## Distribution differences

- Armory supplies version/category/tags/difficulty/phase and license frontmatter and a modification/provenance comment. The upstream name, description and workflow body are unchanged. The package version is independent of the Revkit CLI version.
- The package adds Armory eval specifications and this provenance record. The Revkit binary, smoke harness, repository policies and private evidence are not distributed here.
- Revkit remains the authoritative workflow. Armory does not install Revkit, run a review on installation, or confer reviewer-account authorization. The in-session review path requires an approved OMP reviewer; nested native Claude Code is not qualified. Offline operations require only their own prerequisites.
- The initial unpublished `revkit-pre-push` package candidate was replaced by `revkit` before catalog publication; no independent workflow or alias is maintained.

## Re-sync policy

Make behavioral changes in Revkit first. After the change lands, compare the canonical skill at its exact new revision with the previous pin. Replace the synchronized workflow, preserve only the Armory packaging metadata and notice, carry forward the applicable license and attribution, update both source digests and pin, bump the Armory package version for the actual change, and update affected evals. Verify the resulting workflow body against the selected canonical source and run Armory validation and package building before distribution. Never fetch or update the workflow during skill execution.
