# agent-harness-template

A Copier template for a spec-driven agent development harness: the platform piece of a software factory. Every product repository is generated from it and pulls harness improvements with `copier update`, so the harness has one source of truth and every team runs the same, tested version.

What a generated repository gets:

- **Sources of truth** with machine-checked formats: `specs/`, `changes/` (two owner gates per change), `feature_list.json`, `INVARIANTS.md`, ADRs.
- **Roles with enforced limits** (`HARNESS_ROLE`: owner, planner, initializer, coding, reviewer): a permission matrix as data, Claude Code hooks that fail closed, an integrity lock over every protected file.
- **One path to "done"**: `harness/verify_feature.py` (diff size cap, secret and security scans, lint, types, architecture tests, feature, acceptance and eval tests, full regression).
- **Unattended loops** for planning and coding, with usage limit handling, a stop on a red regression with an open question, and resumable planner sessions.
- **Audit**: `harness/audit.py <change>` reports gates, sessions (role, model, turns, cost), commits, verification, review findings, questions, and the harness version a change was built with.
- **CI** that runs exactly what `harness/check_all.py` runs locally.

The operating manual of the harness is `template/docs/harness.md.jinja` (rendered into every project as `docs/harness.md`).

## Adopting the template (a new product repository)

```
uv tool install copier
copier copy --vcs-ref v1.4.0 gh:<org>/agent-harness-template my-product
cd my-product
git init -b main && git add -A && git commit -m "Initial import from agent-harness-template"
./init.sh
HARNESS_ROLE=owner .venv/bin/python harness/adopt.py
.venv/bin/python harness/check_all.py
```

Copier asks five questions:

| Variable | Used for | Default |
|---|---|---|
| `project_name` | `CLAUDE.md`, README, reviewer agent | required |
| `package_name` | `src/<package>/`, `[tool.harness]`, import-linter contracts, INV-007, the CLI command | derived from the project name |
| `description` | `[project].description`, README | one generic line |
| `python_version` | `.python-version`, `requires-python`, ruff and pyright targets, `init.sh` and `doctor.py` checks | 3.12 (3.13 possible) |
| `owner_name` | LICENSE | required |

`init.sh` creates `uv.lock` (`uv lock`), the virtual environment and the git hooks. `adopt.py` is the owner's step after every copy and update: it re-locks the protected files and commits with `Harness-Lock: owner` and `Harness-Template: vX.Y.Z`. Until then `doctor.py` warns that the template is not adopted and `check_all.py` fails its integrity step. The product team then opens its first change with `harness/plan.py`.

An existing repository adopts the template by generating into an empty directory and moving its product code and history over; Copier has no in-place adoption of foreign files.

## What the template owns and what the project owns

| Owner | Files | On `copier update` |
|---|---|---|
| Template | `harness/` (scripts, checks, schemas, prompts, git hooks), `.claude/`, `.github/workflows/ci.yml`, `init.sh`, `CLAUDE.md`, `INVARIANTS.md`, `docs/harness.md`, `docs/harness-changelog.md`, `docs/adr/0001` to `0008`, `changes/README.md` and `_templates/`, `specs/README.md` and `_conventions.md`, `evals/` framework, `tests/harness/`, `tests/architecture/`, `tests/conftest.py`, `pyproject.toml` | 3-way merge: template changes are applied, local changes are kept, overlapping changes become conflict markers |
| Project | `harness/approvals.json`, `harness/protected.lock`, `harness/questions.md`, `progress.md`, `feature_list.json`, `specs/` areas and `_retired.md`, `changes/NNNN-*`, `src/<package>/`, `tests/acceptance/`, `tests/features/`, `evals/scenarios/`, `evals/fixtures/`, `evals/baseline.json`, `README.md`, `LICENSE`, `uv.lock`, logs and state | created on copy (empty where it is state), never overwritten (`_skip_if_exists` in `copier.yml`, or not shipped at all) |

`pyproject.toml` is shared: the template owns the tool sections and the dev dependencies, the project owns `[project]` and its runtime dependencies. The 3-way merge keeps both as long as they touch different lines.

## How updates flow

1. A harness improvement is made **in this repository**, never in a product repository: change the files under `template/`, add tests in `template/tests/harness/`, bump `template/harness/VERSION`, add an entry to `template/docs/harness-changelog.md`.
2. Template CI (`.github/workflows/template-ci.yml`) renders a project, runs `init.sh`, `adopt.py`, `doctor.py` and the generated project's full `check_all.py`, and replays the update path from the previous release (`tests/test_update.py`).
3. A release is a tag `vX.Y.Z` on `main`.
4. Each product repository updates on its own schedule, on a branch, as the owner:

```
git switch -c harness/update-vX.Y.Z
copier update --defaults --vcs-ref vX.Y.Z
./init.sh
HARNESS_ROLE=owner .venv/bin/python harness/adopt.py
.venv/bin/python harness/check_all.py
```

then a normal pull request. `docs/update-demo.md` walks through this from v1.3.0 to v1.4.0 with exact commands; `scripts/update-demo.sh` runs them.

A project that wants a harness change it cannot wait for raises it as a change to this repository. A local edit of a harness file is possible (the owner may edit protected files) but it is a fork: it will conflict on the next update of the same lines.

## Versioning

Semantic versions on the template tags, equal to `harness/VERSION`:

- **Patch**: fixes that change no rule and no configuration key.
- **Minor**: new checks, scripts or configuration keys with safe defaults. A new check can turn a project red (for example the security scan or the diff size cap in 1.4.0); the changelog says how to configure or turn it off.
- **Major**: a removed or renamed configuration key, a changed file format of project state (`feature_list.json`, `approvals.json`, the lock), or a changed role or gate model. A major release ships a migration note in the changelog.

`audit.py` reads the `Harness-Template` trailer and the lock's `template` field, so every change records the harness version it was built with.

## Honest limits

- **Merge conflicts.** A harness file changed locally on the same lines as the template produces conflict markers. `adopt.py` refuses until they are resolved, but resolving them is manual work. Generated blocks and lists (for example the permission table in `docs/harness.md`, `tests/harness/test_checks.py`) conflict easily when both sides add entries.
- **`pyproject.toml` is shared.** Dev dependency or tool setting changes in the template can conflict with project edits near them. `uv.lock` is not merged at all: `init.sh` re-locks after an update, which keeps existing pins and adds new ones; a project that pinned a tool the template upgrades must resolve that itself.
- **Project state is not migrated.** The template never touches `feature_list.json`, `approvals.json`, specs or changes. A future release that changes their format needs a migration script and a major version; there is none yet.
- **Deleting a template file locally is fragile**: when the template later changes that file, the update can bring it back or conflict. Turn checks off through configuration instead.
- **Tests guard only what they cover.** Template CI proves that a fresh project and an updated v1.3.0 project are green. It does not prove that a project with heavy local harness edits updates cleanly.
- **Trust.** `copier update` runs no template code (no `_tasks`); `adopt.py` runs from the updated project, so the owner reviews the diff before adopting, exactly like any other harness change. The `Harness-Lock` trailer is a convention checked by hooks and CI, not a signature (see `docs/harness.md`, honest limits).
- **Scope.** The template covers Python products built with uv and Claude Code. Other languages, other agent runtimes, deployment and runtime operations of the product are not covered.
- **Negative tests about the future are a written rule only.** The coding prompt forbids feature tests that assert something from a later feature does not exist yet, and the reviewer reports them as major, but no automated check enforces it. A test like that can still pass verification and be frozen until a reviewer catches it.
- **The diff size cap is a blunt measure.** It counts changed lines, not complexity. Over the cap the loop asks to split the feature (a question to the owner); it never raises the cap on its own. A feature that is legitimately large needs the owner to split it or to change `max_diff_lines`.
- **Private denylist.** `~/.config/agent-harness/denylist.txt` exists only on the owner's machine; CI sees only the committed generic patterns.

## Repository layout

```
copier.yml                    questions, project state list, messages
template/                     what is rendered into a product repository
tests/                        template tests (copy, generated project, update path)
scripts/update-demo.sh        the update demo, end to end
docs/update-demo.md           the update demo, step by step
docs/backlog.md               candidates for the next template releases
.github/workflows/template-ci.yml
```

## Template tests

```
uv sync
uv run pytest -m "not slow"   # rendering, variables, project state, no product names (seconds)
uv run pytest                 # plus init.sh, adopt, doctor, check_all and the update path (minutes, network)
```

Before a release is tagged, `TEMPLATE_UPDATE_REF` (default `HEAD`) is the update target of `tests/test_update.py` and `TEMPLATE_BASE_REF` (default `v1.3.0`) its starting version.
