#!/usr/bin/env bash
# Runs the commands of docs/update-demo.md end to end (used to rehearse the live demo).
#
# Usage: scripts/update-demo.sh [FROM_REF] [TO_REF] [DEMO_DIR]
#   FROM_REF  template version to generate from (default v1.3.0)
#   TO_REF    template version to update to (default v1.4.0)
#   DEMO_DIR  where to create the demo project (default: a new temporary directory)
#
# Needs: copier (uv tool install copier), uv, git. Never pushes anything.
set -euo pipefail

TEMPLATE="$(cd "$(dirname "$0")/.." && pwd)"
FROM="${1:-v1.3.0}"
TO="${2:-v1.4.0}"
DEMO="${3:-$(mktemp -d)/acme-factory}"
unset HARNESS_ROLE VIRTUAL_ENV CLAUDECODE CLAUDE_CODE_CHILD_SESSION
step() { printf '\n### %s\n' "$1"; }

step "1. Generate a project from the template $FROM"
copier copy --defaults --vcs-ref "$FROM" \
    -d project_name="Acme Factory" -d owner_name="Demo Owner" \
    "$TEMPLATE" "$DEMO"
cd "$DEMO"
git init -q -b main
git add -A
git commit -q -m "Initial import from agent-harness-template"
./init.sh
HARNESS_ROLE=owner .venv/bin/python harness/adopt.py --yes
cat harness/VERSION

step "2. Project work: a change, a question, a progress block, a project note"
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

step "3. Fingerprint the project state"
shasum -a 256 harness/approvals.json harness/questions.md progress.md feature_list.json \
    specs/_retired.md README.md LICENSE $(git ls-files changes/0001-first-report src) \
    > ../state-before.sha256
wc -l < ../state-before.sha256

step "4. Update the harness to $TO"
git switch -q -c "harness/update-$TO"
copier update --defaults --vcs-ref "$TO"
git status --short
./init.sh
HARNESS_ROLE=owner .venv/bin/python harness/adopt.py --yes
cat harness/VERSION
git log -1 --format='%s%n%n%b'

step "5. Project state is untouched, the local note survived, checks pass"
shasum -a 256 -c ../state-before.sha256
grep -n "Reports are read by the risk team." CLAUDE.md
.venv/bin/python harness/doctor.py
.venv/bin/python harness/check_all.py

step "6. Audit of the change names the harness version"
.venv/bin/python harness/audit.py 0001 | sed -n '1,30p'

printf '\nDemo project: %s\n' "$DEMO"
