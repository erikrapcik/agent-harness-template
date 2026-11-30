---
description: Harness status: features, changes, questions, integrity
allowed-tools: Bash(.venv/bin/python harness/*)
---

Current harness status:

- Features: !`.venv/bin/python harness/verify_feature.py --status --short`
- Next feature: !`.venv/bin/python harness/verify_feature.py --next || true`
- Changes: !`.venv/bin/python harness/change.py list`
- Integrity: !`.venv/bin/python harness/integrity.py status`
- Doctor: !`.venv/bin/python harness/doctor.py || true`

Summarize this for the owner in a few lines: what is in progress, what is blocked and why, and the single most useful next action. Do not run anything else.
