# Update demo: v1.3.0 to v1.4.0

A live demo of the update path. A product repository is generated from template v1.3.0, does some real project work, and then pulls harness v1.4.0 with `copier update`. The demo shows that the harness changes, the project state does not, a local edit of a harness file survives, every check passes, and the audit report names the harness version.

`scripts/update-demo.sh` runs exactly these commands end to end (`scripts/update-demo.sh v1.3.0 v1.4.0`); use it to rehearse. Before v1.4.0 is tagged, pass the release branch as the target: `scripts/update-demo.sh v1.3.0 release/v1.4.0`.

## Prerequisites

```
uv tool install copier          # copier 9.4 or newer
uv --version                    # uv on PATH
unset HARNESS_ROLE              # start as an undeclared session; owner steps set it per command
TEMPLATE=~/dev/agent-harness-template
DEMO=$(mktemp -d)/acme-factory
```

In a team the template source is a git URL (for example `gh:<org>/agent-harness-template`) instead of a local path. Nothing in the demo pushes.

## 1. Generate a project from v1.3.0

```
copier copy --defaults --vcs-ref v1.3.0 \
    -d project_name="Acme Factory" -d owner_name="Demo Owner" \
    "$TEMPLATE" "$DEMO"
cd "$DEMO"
git init -q -b main
git add -A
git commit -q -m "Initial import from agent-harness-template"
./init.sh
HARNESS_ROLE=owner .venv/bin/python harness/adopt.py --yes
cat harness/VERSION                              # 1.3.0
```

Say: `init.sh` created `uv.lock` (it belongs to the project). Before `adopt.py`, `doctor.py` warns "template v1.3.0 is not adopted yet". `adopt.py` locks every protected file and commits with `Harness-Lock: owner` and `Harness-Template: v1.3.0`.

## 2. Project work

A change opened through the workflow, an open question, a progress block, and a project note in `CLAUDE.md`, which is a file the template owns:

```
HARNESS_ROLE=owner .venv/bin/python harness/change.py new first-report --class minor
git switch -q main
git merge -q --ff-only change/0001-first-report
cat >> harness/questions.md <<'Q'

## Q-001: Which currency does the first report use?
- Status: open
- Asked: 2026-11-30 by owner, feature -, change 0001-first-report
- Question: the request does not say.
- Options considered:
  1. USD
  2. EUR
- Owner answer:
Q
cat >> progress.md <<'P'

## 2026-11-30 09:00 | owner | 0001-first-report | session demo
- Did: opened the first change.
- Verification: not applicable
- Decisions and surprises: none.
- Next session should know: plan it.
P
printf '\n## Project notes\n\nReports are read by the risk team.\n' >> CLAUDE.md
HARNESS_ROLE=owner .venv/bin/python harness/integrity.py lock
git add -A
git commit -q -m "Project work before the update" -m "Harness-Lock: owner"
```

## 3. Fingerprint the project state

```
shasum -a 256 harness/approvals.json harness/questions.md progress.md feature_list.json \
    specs/_retired.md README.md LICENSE $(git ls-files changes/0001-first-report src) \
    > ../state-before.sha256
wc -l < ../state-before.sha256
```

## 4. Update the harness to v1.4.0

```
git switch -q -c harness/update-v1.4.0
copier update --defaults --vcs-ref v1.4.0
git status --short                               # harness files only, plus .copier-answers.yml
./init.sh                                        # uv lock adds bandit, the new dev dependency
HARNESS_ROLE=owner .venv/bin/python harness/adopt.py --yes
cat harness/VERSION                              # 1.4.0
git log -1 --format='%s%n%n%b'                   # Harness-Template: v1.4.0
```

Say: `copier update` merged v1.3.0 to v1.4.0 into the files the template owns and skipped project state. `adopt.py` would refuse here if a conflict marker or a `*.rej` file were left, or if any project state file had changed.

## 5. Show that project state is untouched and checks pass

```
shasum -a 256 -c ../state-before.sha256          # every line OK
grep -n "Reports are read by the risk team." CLAUDE.md
.venv/bin/python harness/doctor.py               # doctor: ok
.venv/bin/python harness/check_all.py            # check_all: ok, now with the security step
```

## 6. Audit report

```
.venv/bin/python harness/audit.py 0001 | sed -n '1,30p'
```

The report names the harness the change was built with ("template adopted before the change: v1.3.0", "template adopted during the change: v1.4.0" once it is merged into the change branch), its gates and who recorded them, sessions, commits with trailers, verification results, reviewer findings and the open question Q-001.

## If something goes wrong live

- `copier update` refuses: the tree is not clean; `git status`, commit or stash.
- Conflict markers after the update: a harness file was changed locally on the same lines. Resolve, `git add`, then `adopt.py`.
- `check_all` fails at `pytest` with network errors: `init.sh` needs the network once for `uv lock` and `uv sync`.
