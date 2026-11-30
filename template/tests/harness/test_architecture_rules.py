"""H21: each architecture rule fails on a planted violation and passes on a clean package."""

from __future__ import annotations

import sys
from collections.abc import Callable
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "architecture"))
import rules

PYPROJECT = """\
[tool.harness]
package = "pkg"
src_dir = "src/pkg"

[tool.harness.architecture]
clock_modules = ["pkg.infra.clock"]
random_modules = ["pkg.infra.random_source"]
adapter_package = "pkg.infra"
prompts_dir = "src/pkg/agent/prompts"
llm_packages = ["anthropic", "openai"]
copy_modules = ["pkg.infra.copy_loader"]
copy_letters = "\u00e1\u00e4\u010d\u010f\u00e9\u00ed\u013a\u013e\u0148\u00f3\u00f4\u0155\u0161\u0165\u00fa\u00fd\u017e"
max_module_lines = 20
module_size_exceptions = { "pkg.infra.big" = "ADR 0099" }
schemas_dir = "src/pkg/schemas"
"""

SPEC = """\
---
area: CORE
title: Core
status: active
last_change: 0001-x
---

## Test-facing interface
- `pkg.testing` (all public names)
- `pkg.app.cli.main`

### REQ-CORE-001: X
The system SHALL x.

#### Scenario: x
- GIVEN a
- WHEN b
- THEN c
"""


def make_package(root: Path) -> Path:
    (root / "pyproject.toml").write_text(PYPROJECT, encoding="utf-8")
    for package in ("", "app", "agent", "agent/prompts", "usecases", "domain", "infra", "testing"):
        folder = root / "src/pkg" / package
        folder.mkdir(parents=True, exist_ok=True)
        if package != "agent/prompts":
            (folder / "__init__.py").write_text("", encoding="utf-8")
    (root / "src/pkg/app/cli.py").write_text("def main() -> int:\n    return 0\n", encoding="utf-8")
    (root / "specs").mkdir()
    (root / "specs/core.md").write_text(SPEC, encoding="utf-8")
    (root / "tests/acceptance/core").mkdir(parents=True)
    (root / "tests/acceptance/core/test_ok.py").write_text(
        "import json\nimport pytest\nfrom pkg.testing import helper\nfrom pkg.app.cli import main\n",
        encoding="utf-8",
    )
    return root


Rule = Callable[[Path], list[str]]

PLANTED: list[tuple[str, Rule, str, str, str]] = [
    (
        "clock call",
        rules.clock_and_randomness,
        "src/pkg/domain/model.py",
        "import datetime\nX = datetime.datetime.now()\n",
        "INV-008",
    ),
    (
        "clock import",
        rules.clock_and_randomness,
        "src/pkg/usecases/run.py",
        "from time import time\n",
        "INV-008",
    ),
    (
        "random import",
        rules.clock_and_randomness,
        "src/pkg/usecases/pick.py",
        "import random\n",
        "INV-008",
    ),
    (
        "uuid4",
        rules.clock_and_randomness,
        "src/pkg/agent/ids.py",
        "import uuid\nX = uuid.uuid4()\n",
        "INV-008",
    ),
    (
        "subprocess",
        rules.io_only_in_adapters,
        "src/pkg/usecases/shell.py",
        "import subprocess\n",
        "INV-007",
    ),
    (
        "urllib",
        rules.io_only_in_adapters,
        "src/pkg/agent/fetch.py",
        "from urllib.request import urlopen\n",
        "INV-007",
    ),
    ("httpx", rules.io_only_in_adapters, "src/pkg/app/web.py", "import httpx\n", "INV-007"),
    (
        "llm sdk",
        rules.llm_sdks_only_in_adapters,
        "src/pkg/agent/llm.py",
        "import anthropic\n",
        "INV-009",
    ),
    (
        "third party in domain",
        rules.domain_is_stdlib_only,
        "src/pkg/domain/x.py",
        "import pydantic\n",
        "INV-007",
    ),
    (
        "domain imports usecases",
        rules.domain_is_stdlib_only,
        "src/pkg/domain/y.py",
        "from pkg.usecases import run\n",
        "INV-007",
    ),
    (
        "prompt outside dir",
        rules.prompts_only_in_prompts_dir,
        "src/pkg/usecases/coach.md",
        "hello\n",
        "INV-013",
    ),
    (
        "prompt without version",
        rules.prompts_only_in_prompts_dir,
        "src/pkg/agent/prompts/coach.md",
        "---\nname: coach\ninputs: []\noutput_schema: x\n---\nhi\n",
        "INV-013",
    ),
    (
        "copy literal",
        rules.no_copy_literals_outside_copy,
        "src/pkg/usecases/morning.py",
        'TEXT = "Dobr\u00e9 r\u00e1no"\n',
        "copy catalogue",
    ),
    (
        "copy literal in f-string",
        rules.no_copy_literals_outside_copy,
        "src/pkg/agent/reply.py",
        'def f(n: int) -> str:\n    return f"{n} \u00falohy"\n',
        "copy catalogue",
    ),
    (
        "module too long",
        rules.module_size_limit,
        "src/pkg/usecases/long.py",
        "X = 1\n" * 21,
        "module size",
    ),
    (
        "json outside schemas dir",
        rules.prompts_only_in_prompts_dir,
        "src/pkg/domain/event.json",
        "{}\n",
        "INV-013",
    ),
    (
        "capital copy letter",
        rules.no_copy_literals_outside_copy,
        "src/pkg/usecases/title.py",
        'TEXT = "\u00daloha"\n',
        "copy catalogue",
    ),
    (
        "copy literal after a docstring",
        rules.no_copy_literals_outside_copy,
        "src/pkg/usecases/second.py",
        '"""Module."""\n\n\ndef f() -> str:\n    """Fn."""\n    return "\u010d"\n',
        "copy catalogue",
    ),
    (
        "non-json file in schemas dir",
        rules.prompts_only_in_prompts_dir,
        "src/pkg/schemas/notes.md",
        "notes\n",
        "INV-013",
    ),
    (
        "json in package root",
        rules.prompts_only_in_prompts_dir,
        "src/pkg/event.json",
        "{}\n",
        "INV-013",
    ),
    (
        "acceptance imports internals",
        rules.acceptance_tests_use_public_interface,
        "tests/acceptance/core/test_bad.py",
        "from pkg.domain import model\n",
        "test-facing interface",
    ),
]


def test_clean_package_has_no_violations(tmp_path: Path) -> None:
    root = make_package(tmp_path)
    (root / "src/pkg/infra/clock.py").write_text(
        "import datetime\nX = datetime.datetime.now()\n", encoding="utf-8"
    )
    (root / "src/pkg/infra/random_source.py").write_text("import random\n", encoding="utf-8")
    (root / "src/pkg/infra/net.py").write_text(
        "import subprocess\nimport anthropic\n", encoding="utf-8"
    )
    (root / "src/pkg/agent/prompts/coach.md").write_text(
        "---\nname: coach\nversion: 1.0.0\ninputs: [message]\noutput_schema: reply\n---\nhi\n",
        encoding="utf-8",
    )
    (root / "src/pkg/infra/copy_loader.py").write_text(
        'X = "Dobr\u00e9 r\u00e1no"\n', encoding="utf-8"
    )
    (root / "src/pkg/infra/big.py").write_text("X = 1\n" * 40, encoding="utf-8")
    (root / "src/pkg/domain/doc.py").write_text(
        '"""\u00dalohy a z\u00e1v\u00e4zky."""\n', encoding="utf-8"
    )
    (root / "src/pkg/domain/docs2.py").write_text(
        'class A:\n    """\u00dalohy."""\n\n    def f(self) -> None:\n        """Z\u00e1v\u00e4zky."""\n',
        encoding="utf-8",
    )
    (root / "src/pkg/usecases/exact.py").write_text("X = 1\n" * 20, encoding="utf-8")
    (root / "src/pkg/schemas").mkdir()
    (root / "src/pkg/schemas/event.schema.json").write_text("{}\n", encoding="utf-8")
    for rule in {r for _, r, _, _, _ in PLANTED}:
        assert rule(root) == [], rule.__name__


@pytest.mark.parametrize(
    ("label", "rule", "rel", "code", "marker"), PLANTED, ids=[p[0] for p in PLANTED]
)
def test_h21_rule_fails_on_planted_violation(
    tmp_path: Path, label: str, rule: Rule, rel: str, code: str, marker: str
) -> None:
    root = make_package(tmp_path)
    target = root / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(code, encoding="utf-8")
    violations = rule(root)
    assert violations, label
    assert any(rel in v and marker in v for v in violations), violations


def test_h21_import_linter_contracts_fail_on_planted_violation(tmp_path: Path) -> None:
    import shutil
    import subprocess
    import tomllib

    root = Path(__file__).resolve().parents[2]
    contracts = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))["tool"][
        "importlinter"
    ]
    assert len(contracts["contracts"]) >= 4
    package = str(
        tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))["tool"]["harness"][
            "package"
        ]
    )
    shutil.copytree(root / "src" / package, tmp_path / "src" / package)
    shutil.copy(root / "pyproject.toml", tmp_path / "pyproject.toml")
    from envtools import clean_env

    env = clean_env(PYTHONPATH=str(tmp_path / "src"))
    lint = [str(root / ".venv/bin/lint-imports")]
    clean = subprocess.run(lint, cwd=tmp_path, env=env, capture_output=True, text=True, check=False)
    assert clean.returncode == 0, clean.stdout
    for rel, code, contract in (
        ("domain/bad.py", f"import {package}.infra\n", "Only app imports infra"),
        ("domain/up.py", f"import {package}.app\n", "Layers"),
        ("app/fake.py", f"import {package}.testing\n", f"Nothing in src imports {package}.testing"),
    ):
        planted = tmp_path / "src" / package / rel
        planted.write_text(code, encoding="utf-8")
        broken = subprocess.run(
            lint, cwd=tmp_path, env=env, capture_output=True, text=True, check=False
        )
        assert broken.returncode == 1, (rel, broken.stdout)
        assert f"{contract}" in broken.stdout and "BROKEN" in broken.stdout
        planted.unlink()


def test_gitignored_os_files_are_not_prompts(tmp_path: Path) -> None:
    import subprocess

    root = make_package(tmp_path)
    (root / ".gitignore").write_text(".DS_Store\n", encoding="utf-8")
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    (root / "src/pkg/.DS_Store").write_bytes(b"\0\1")
    assert rules.prompts_only_in_prompts_dir(root) == []
    (root / "src/pkg/notes.txt").write_text("x\n", encoding="utf-8")
    assert any("notes.txt" in v for v in rules.prompts_only_in_prompts_dir(root))
