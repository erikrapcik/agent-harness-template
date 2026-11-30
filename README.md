# agent-harness-template

Copier template for a spec-driven agent development harness: the platform piece of a software factory. Every product repository is generated from it and pulls harness improvements with `copier update`.

Full documentation (adoption, update flow, versioning, limits) follows in this README; the operating manual of the harness itself is `template/docs/harness.md.jinja`.

## Quick start

```
uv tool install copier
copier copy --vcs-ref v1.3.0 gh:<org>/agent-harness-template my-product
cd my-product
git init -b main && git add -A && git commit -m "Initial import from agent-harness-template"
./init.sh
HARNESS_ROLE=owner .venv/bin/python harness/adopt.py
.venv/bin/python harness/check_all.py
```

## Template tests

```
uv sync
uv run pytest            # all, including slow tests that run init.sh and check_all
uv run pytest -m "not slow"
```
