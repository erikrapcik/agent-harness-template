# Template backlog

Candidates for future template releases. An entry here is an idea, not a commitment; it is built as a template change with tests, a changelog entry and a version bump, and released as a tag.

## Candidate: whole-change review at close

Status: idea (owner decision 2026-11-30, at the v1.4.0 gate). Not implemented; not part of v2.0.0, which made the product's shape project configuration.

`harness/change.py close` runs the `reviewer` subagent over the diff of the whole change (merge base with `main` to the change branch tip), in addition to the per-gate reviews.

- Findings are appended to `changes/NNNN-<slug>/review.md` under a section "Close review", and the same findings go into the text of the pull request.
- Each finding ranked `blocker`, and each finding that asks for a refactor, becomes an idea feature in `feature_list.json` (status `idea`, a reference to the change and the finding), so it enters the backlog instead of being lost.
- Nothing is fixed automatically, and close is never blocked by the findings: the owner decides at the merge.

Open points for the design:

- How close starts a reviewer session (a short `claude -p` session with the reviewer role, like `plan.py`), its turn limit, and what happens when it fails or hits a usage limit (close still succeeds and says the review is missing).
- How the PR text is produced when the PR is opened outside the harness (a file the owner pastes, or `gh pr create --body-file`).
- How a "refactor" finding is recognized (a dedicated severity or tag in the reviewer's report format).
- Tests with the fake `claude`: findings land in review.md and in the PR text, idea features are created, close succeeds also when the review fails.
