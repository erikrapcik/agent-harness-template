# agent-harness-template

A Copier template for a spec-driven agent development harness: the platform piece of a software factory. Every product repository is generated from it and pulls harness improvements with `copier update`, so the harness has one source of truth and every team runs the same, tested version.

What a generated repository gets:

- **Sources of truth** with machine-checked formats: `specs/`, `changes/` (two owner gates per change), `feature_list.json`, `INVARIANTS.md`, ADRs.
- **Roles with enforced limits** (`HARNESS_ROLE`: owner, planner, initializer, coding, reviewer): a permission matrix as data, Claude Code hooks that fail closed, an integrity lock over every protected file.
- **One path to "done"**: `harness/verify_feature.py` (diff size cap, secret and security scans, lint, types, architecture tests, feature, acceptance and eval tests, full regression).
- **Unattended loops** for planning and coding, with usage limit handling, a stop on a red regression with an open question, and resumable planner sessions.
- **Audit**: `harness/audit.py <change>` reports gates, sessions (role, model, turns, cost), commits, verification, review findings, questions, and the harness version a change was built with.
- **A product shape the project decides**: `config/architecture.toml` declares the layers, the adapter package and whether the product calls an LLM. Import contracts, architecture tests and the LLM checks derive from it; the template ships it empty, and the product's first change declares it at gate 2.
- **A developer interface in Claude Code only**: `/h:status` always ends with `Next: <command>`, one `/h:` command per step, and an approval starts the next agent in a new Terminal window (`docs/developer-guide.md` in a generated project).
- **CI** that runs exactly what `harness/check_all.py` runs locally.

The operating manual of the harness is `template/docs/harness.md.jinja` (rendered into every project as `docs/harness.md`).

## Adopting the template (a new product repository)

```
uv tool install copier          # 9.6 or newer
copier copy --trust --vcs-ref v2.2.0 gh:<org>/agent-harness-template my-product
```

That is the whole setup. `--trust` lets Copier run the template's one task, on copy only: `./init.sh --bootstrap` runs `git init -b main`, makes the first commit, runs `init.sh` (`uv lock`, `.venv`, git hooks) and the owner's first adoption (`adopt.py --bootstrap`), then the doctor. `doctor.py` and `check_all.py` are green right after the copy. Then, in the project folder: `HARNESS_ROLE=owner claude` and `/h:status`.

Without `--trust`, Copier refuses to copy a template with tasks. To read the template before running any of it, copy with `--skip-tasks`; the message after the copy names the one command that does the same as the task:

```
copier copy --skip-tasks --vcs-ref v2.2.0 gh:<org>/agent-harness-template my-product
cd my-product && ./init.sh --bootstrap
```

Copier asks five questions:

| Variable | Used for | Default |
|---|---|---|
| `project_name` | `CLAUDE.md`, README, reviewer agent | required |
| `package_name` | `src/<package>/`, `[tool.harness]`, INV-007 | derived from the project name |
| `description` | `[project].description`, README | one generic line |
| `python_version` | `.python-version`, `requires-python`, ruff and pyright targets, `init.sh` and `doctor.py` checks | 3.12 (3.13 possible) |
| `owner_name` | LICENSE | required |

`init.sh` creates `uv.lock` (`uv lock`), the virtual environment and the git hooks. `adopt.py` re-locks the protected files and commits with `Harness-Lock: owner` and `Harness-Template: vX.Y.Z`: after a copy `--bootstrap` runs it, after an update the owner runs it after reviewing the diff. Until then `doctor.py` warns that the template is not adopted and `check_all.py` fails its integrity step. Before the setup, the `/h:` commands still work (on any Python 3.12 or newer) and `/h:status` ends with `Next: ./init.sh --bootstrap` or `Next: ./init.sh`. The product team then opens its first change from Claude Code (next section).

There is no question about the product's shape. The generated package contains only `testing`, `config/architecture.toml` is empty, and there is no `[project.scripts]`. The first change decides the architecture: the planner proposes it in draft mode (an ADR and the declaration in `design.md`), writes `config/architecture.toml` in detail mode, and the owner approves it at gate 2. Until then every check passes on the empty package, and the first package added fails until it is declared. For example, a library with a command line and no LLM declares:

```toml
[layers]
order = ["app", "usecases", "domain"]
adapters = "infra"
pure = ["domain"]

[llm]
enabled = false
```

A product with a scheduler and an LLM layer declares `order = ["app", "scheduler", "agent", "usecases", "domain"]` and `[llm] enabled = true`; that gives exactly the contracts the template fixed up to v1.4.0. `[llm] enabled` is the only switch for the LLM parts (INV-009, INV-010, INV-013, prompt versions, evals); the evals files ship with every project, so a later change can turn LLM use on without a template update.

An existing repository adopts the template by generating into an empty directory and moving its product code and history over; Copier has no in-place adoption of foreign files.

## A change, end to end

The developer works only in Claude Code, started as the owner in the project folder (`HARNESS_ROLE=owner claude`), and needs one command: `/h:status`. Its last line is always `Next: <command>`, derived from the change's recorded state. Every command that records a decision or starts an agent asks for confirmation first; agents never run inside this session, they run in a new Terminal window that the approval opens.

| You type | What happens |
|---|---|
| `/h:new greeting Add a greeting command` (or a path to a brief file) | Claude proposes a class, you confirm. The change `0001-greeting` and its branch are created, the brief is saved, and the planner starts in a new window (draft mode for `major`, detail mode for `fix` and `minor`). |
| `/h:status` | `Next: /h:proposal` once the planner has written the proposal (`major` and `harness`). |
| `/h:proposal` | The files to read (`brief.md`, `proposal.md`, `design.md`, new ADRs), the planner's open questions, the gate 1 checklist. |
| `/h:approve` | Gate 1 is recorded and committed; the planner starts in detail mode in a new window. |
| `/h:spec` | New and changed requirements, acceptance tests with their markers, features, `config/` changes, reviewer findings, `validate`, the gate 2 checklist. |
| `/h:approve` | Gate 2 is recorded, the protected files are re-locked; the coding loop starts in one new window (under `caffeinate -i`) and `status.py --watch` in another. |
| `/h:questions`, `/h:answer Q-001 <text>`, `/h:build` | Only when an agent asked something: answer it (recorded and committed), then start the loop again. |
| `/h:close` | The change is closed (all features verified, `trace` and `check_all` green). You get the PR text and the exact `git push` and `gh pr create` commands, which you run yourself. |
| `/h:merged` | After the PR is merged: the final status is committed on the change branch. `Next: git switch main`. |

Outside macOS, or with `auto_start = false` under `[tool.harness]`, nothing starts by itself: the approval prints the exact command to run in a plain terminal. `/h:help` shows the developer guide with what to read and check at each step.

## What the template owns and what the project owns

| Owner | Files | On `copier update` |
|---|---|---|
| Template | `harness/` (scripts, checks, schemas, prompts, git hooks), `.claude/`, `.github/workflows/ci.yml`, `init.sh`, `CLAUDE.md`, `INVARIANTS.md`, `docs/harness.md`, `docs/harness-changelog.md`, `docs/adr/0001` to `0008` (project ADRs continue the numbering; the template never adds numbered ADRs), `changes/README.md` and `_templates/`, `specs/README.md` and `_conventions.md`, `evals/` framework, `tests/harness/`, `tests/architecture/`, `tests/conftest.py`, `pyproject.toml` | 3-way merge: template changes are applied, local changes are kept, overlapping changes become conflict markers |
| Project | `config/architecture.toml`, `harness/approvals.json`, `harness/protected.lock`, `harness/questions.md`, `progress.md`, `feature_list.json`, `specs/` areas and `_retired.md`, `changes/NNNN-*`, `src/<package>/`, `tests/acceptance/`, `tests/features/`, `evals/scenarios/`, `evals/fixtures/`, `evals/baseline.json`, `README.md`, `LICENSE`, `uv.lock`, logs and state | created on copy (empty where it is state), never overwritten (`_skip_if_exists` in `copier.yml`, or not shipped at all) |

`pyproject.toml` is shared: the template owns the tool sections and the dev dependencies, the project owns `[project]` (including `[project.scripts]`), its runtime dependencies and any import-linter contracts it adds itself. The 3-way merge keeps both as long as they touch different lines.

A file that an older template version rendered and the new one does not is deleted by `copier update`, even inside `_skip_if_exists` and even when the project changed it. `copier.yml` therefore lists every product path the template stopped rendering in `_exclude` (the skeleton up to v1.4.0), and `tests/test_copy.py` fails when a path is dropped from `template/src/` without that entry.

## How updates flow

1. A harness improvement is made **in this repository**, never in a product repository: change the files under `template/`, add tests in `template/tests/harness/`, bump `template/harness/VERSION`, add an entry to `template/docs/harness-changelog.md`.
2. Template CI (`.github/workflows/template-ci.yml`) renders a project with `copier copy --trust` (the setup task runs `init.sh --bootstrap`), runs `doctor.py` and the generated project's full `check_all.py` with no other step, checks that `--skip-tasks` plus `./init.sh --bootstrap` gives the same project, and replays the update path from the previous release without running any task (`tests/test_setup.py`, `tests/test_update.py`).
3. A release is a tag `vX.Y.Z` on `main`.
4. Each product repository updates on its own schedule, on a branch, as the owner:

```
git switch -c harness/update-vX.Y.Z
copier update --trust --skip-tasks --defaults --vcs-ref vX.Y.Z
git diff
./init.sh
HARNESS_ROLE=owner .venv/bin/python harness/adopt.py
.venv/bin/python harness/check_all.py
```

then a normal pull request. An update runs no task and commits nothing: the task's condition is `copier copy` only, and `--skip-tasks` keeps tasks off whatever a later template says. `--trust` is needed only because Copier refuses to update a project whose template has tasks without it, even with `--skip-tasks`. `adopt.py` stays the owner's step after reading the diff. From v2.1.x to v2.2.0 the only change is `--trust` in this command. From v2.0.x to v2.1.0 there is no manual step; a project that does not want approvals to open Terminal windows sets `auto_start = false` under `[tool.harness]`. `docs/update-demo.md` walks through this from v1.3.0 to v1.4.0 with exact commands; `scripts/update-demo.sh` runs them.

**From v1.4.x to v2.0.0 (major).** The update needs two manual owner steps before `adopt.py`:

1. Restore the product's `[project.scripts]` entry in `pyproject.toml`: v1.4.0 rendered it, v2.0.0 does not, so the 3-way merge removes an unchanged entry. `adopt.py` refuses until it is back.
2. Declare the product's existing architecture in `config/architecture.toml`, which the update creates empty. For the old fixed structure with an LLM: `order = ["app", "scheduler", "agent", "usecases", "domain"]`, `adapters = "infra"`, `pure = ["domain"]`, `[llm] enabled = true`; unused old skeleton packages can be deleted instead. The architecture tests fail until every package is declared.

`adopt.py` lists every package in `src/<package>/` that the declaration does not name and a hint when prompt files or an eval target show LLM use. The product's files in `src/` are not touched. Details: `docs/harness.md`, section 13, in a generated project.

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
- **Tests guard only what they cover.** Template CI proves that a fresh project, a project with a declared architecture without LLM, a layered project with an LLM, and an updated v1.4.0 project are green, and that planted layer violations fail. It does not prove that a project with heavy local harness edits updates cleanly.
- **Trust.** Since v2.2.0 the template has one Copier task, so Copier needs `--trust` for copy and update. On copy it runs `./init.sh --bootstrap` (which also runs `uv` and the template's own `adopt.py`). On update `--skip-tasks` turns tasks off and the task's condition excludes updates too. `--trust` would still allow `_migrations` a later version might add; there are none, and the changelog would name them. Trusting a template version means trusting its authors. `--skip-tasks` on copy runs nothing until the owner runs `./init.sh --bootstrap`. `adopt.py` runs from the updated project, so the owner reviews the diff before adopting, exactly like any other harness change. The `Harness-Lock` trailer is a convention checked by hooks and CI, not a signature (see `docs/harness.md`, honest limits).
- **Scope.** The template covers Python products built with uv and Claude Code. Other languages, other agent runtimes, deployment and runtime operations of the product are not covered.
- **Negative tests about the future are a written rule only.** The coding prompt forbids feature tests that assert something from a later feature does not exist yet, and the reviewer reports them as major, but no automated check enforces it. A test like that can still pass verification and be frozen until a reviewer catches it.
- **The diff size cap is a blunt measure.** It counts changed lines, not complexity. Over the cap the loop asks to split the feature (a question to the owner); it never raises the cap on its own. A feature that is legitimately large needs the owner to split it or to change `max_diff_lines`.
- **The architecture declaration is deliberately small**: one composition root, one adapter package, a list of pure layers. Anything finer (several entry points, ports in their own package) is expressed as the project's own `[[tool.importlinter.contracts]]`, which run with the derived ones.
- **The v1.4 to v2.0 migration is manual.** The template cannot know which old skeleton packages a product really uses, so the owner declares them (or deletes the unused ones); `adopt.py` and `doctor.py` say what is missing, and the architecture tests stay red until it is done.
- **Private denylist.** `~/.config/agent-harness/denylist.txt` exists only on the owner's machine; CI sees only the committed generic patterns.

## Repository layout

```
copier.yml                    questions, project state list, the setup task, messages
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
uv run pytest                 # plus copy --trust, init.sh --bootstrap, doctor, check_all and the update path (minutes, network)
```

Before a release is tagged, `TEMPLATE_UPDATE_REF` (default `HEAD`) is the update target of `tests/test_update.py` and `TEMPLATE_BASE_REF` (default `v1.4.0`) its starting version.
