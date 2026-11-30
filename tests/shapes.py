"""Product shapes used by the template tests: declarations and minimal product code.

- `fresh`: what `copier copy` produces (empty declaration, package with only `testing`);
- `orderguard`: a library and command line without LLM and scheduler;
- `layered`: the shape of the product the harness was extracted from (scheduler, LLM layer),
  which must stay expressible so that product can adopt new template versions.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

from conftest import PACKAGE, TEMPLATE, git, run

ORDERGUARD = """\
[layers]
order = ["app", "usecases", "domain"]
adapters = "infra"
pure = ["domain"]
testing = "testing"

[llm]
enabled = false
"""

LAYERED = """\
[layers]
order = ["app", "scheduler", "agent", "usecases", "domain"]
adapters = "infra"
pure = ["domain"]
testing = "testing"

[llm]
enabled = true
"""

PROMPT = "---\nname: coach\nversion: 1.0.0\ninputs: [message]\noutput_schema: reply\n---\nHi.\n"


def code(package: str) -> dict[str, str]:
    """Minimal product code for the orderguard shape: each layer uses the one below it."""
    return {
        "domain/__init__.py": '"""Pure rules."""\n',
        "domain/rules.py": (
            '"""Risk rules."""\n\n\ndef within_limit(amount: int, limit: int) -> bool:\n'
            '    """True when the amount is within the limit."""\n    return amount <= limit\n'
        ),
        "usecases/__init__.py": '"""Use cases."""\n',
        "usecases/check.py": (
            f'"""Check one trade."""\n\nfrom {package}.domain.rules import within_limit\n\n\n'
            "def check(amount: int, limit: int) -> bool:\n"
            '    """Check one trade against its limit."""\n'
            "    return within_limit(amount, limit)\n"
        ),
        "infra/__init__.py": '"""Adapters."""\n',
        "infra/files.py": (
            '"""File adapter."""\n\nfrom pathlib import Path\n\n\n'
            "def read_text(path: Path) -> str:\n"
            '    """Read a text file."""\n    return path.read_text(encoding="utf-8")\n'
        ),
        "app/__init__.py": '"""Composition root."""\n',
        "app/main.py": (
            f'"""Wiring."""\n\nfrom {package}.infra.files import read_text\n'
            f"from {package}.usecases.check import check\n\n"
            '__all__ = ["check", "read_text"]\n'
        ),
    }


def layered_code(package: str) -> dict[str, str]:
    files = code(package)
    files.update(
        {
            "agent/__init__.py": '"""LLM layer."""\n',
            "agent/reply.py": (
                f'"""Replies."""\n\nfrom {package}.usecases.check import check\n\n'
                '__all__ = ["check"]\n'
            ),
            "agent/prompts/coach.md": PROMPT,
            "scheduler/__init__.py": '"""Time-driven jobs."""\n',
            "scheduler/jobs.py": (
                f'"""Jobs."""\n\nfrom {package}.agent.reply import check\n\n__all__ = ["check"]\n'
            ),
        }
    )
    return files


def write_shape(project: Path, declaration: str, files: dict[str, str]) -> None:
    (project / "config/architecture.toml").write_text(declaration, encoding="utf-8")
    for rel, text in files.items():
        path = project / "src" / PACKAGE / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


def commit_as_owner(project: Path, message: str) -> None:
    """Re-lock the protected files (config/ is protected) and commit with the owner trailer."""
    run([".venv/bin/python", "harness/integrity.py", "lock"], project, HARNESS_ROLE="owner")
    git(project, "add", "-A")
    git(project, "commit", "-q", "-m", message, "-m", "Harness-Lock: owner")


def architecture_module() -> ModuleType:
    """template/harness/architecture.py, loaded by path."""
    name = "template_architecture"
    if name not in sys.modules:
        spec = importlib.util.spec_from_file_location(
            name, TEMPLATE / "template/harness/architecture.py"
        )
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        spec.loader.exec_module(module)
    return sys.modules[name]
