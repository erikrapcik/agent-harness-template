---
description: Start a change interactively (change.py new) and draft its proposal with the owner
argument-hint: <request in plain words>
---

The owner wants this change: $ARGUMENTS

Follow `changes/README.md`.

1. Propose a slug (lowercase words with hyphens) and a class (`fix`, `minor`, `major`, `harness`) with a one-line reason per the class table. Wait for the owner to confirm both.
2. Run `.venv/bin/python harness/change.py new <slug> --class <class>`.
3. Draft `proposal.md` (and `design.md` for `major` and `harness`) together with the owner, section by section. Ask instead of inventing requirements; unresolved points go to "Open questions".
4. Do not write specs, features or tests yet: that is detail mode, after gate 1 for `major` and `harness`.
5. Run `.venv/bin/python harness/change.py validate` and report the result. Commit with `<NNNN>: draft proposal`.
