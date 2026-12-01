"""A project from `copier copy --trust` is set up and adopted by the copy itself (the setup
task, ./init.sh --bootstrap) and passes every check with no further step, in three product
shapes: as generated (empty declaration), a product without LLM (orderguard) and a layered
product with a scheduler and an LLM layer. Planted architecture violations fail in each (slow).

The shapes run one after another in one project: each test resets it to the adopted state.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from conftest import PACKAGE, copy, git, run
from shapes import LAYERED, ORDERGUARD, code, commit_as_owner, layered_code, write_shape

pytestmark = pytest.mark.slow
PY = ".venv/bin/python"


@pytest.fixture(scope="module")
def adopted(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, str]:
    project = tmp_path_factory.mktemp("gen") / "acme"
    copy(project, "--trust")  # the only command: no git init, init.sh or adopt.py afterwards
    return project, git(project, "rev-parse", "HEAD").strip()


@pytest.fixture
def project(adopted: tuple[Path, str]) -> Path:
    path, base = adopted
    git(path, "reset", "-q", "--hard", base)
    git(path, "clean", "-qfd", "-e", ".venv")
    return path


def check_all(project: Path, *steps: str) -> tuple[int, str]:
    args = [PY, "harness/check_all.py", *(["--steps", ",".join(steps)] if steps else [])]
    proc = run(args, project, check=False, timeout=1800)
    return proc.returncode, proc.stdout[-8000:]


def arch_tests(project: Path) -> tuple[int, str]:
    # -vv: pytest prints the full list of violations, not a shortened diff.
    proc = run(
        [PY, "-m", "pytest", "-vv", "-p", "no:cacheprovider", "tests/architecture"],
        project,
        check=False,
    )
    return proc.returncode, proc.stdout


def layers(project: Path) -> tuple[int, str]:
    proc = run([PY, "harness/checks/layers.py"], project, check=False)
    return proc.returncode, proc.stdout


def plant(project: Path, rel: str, text: str) -> Path:
    path = project / "src" / PACKAGE / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


# --- as generated ---------------------------------------------------------------------------


def test_copy_with_trust_leaves_a_committed_adopted_project(
    adopted: tuple[Path, str],
) -> None:
    project, _ = adopted
    subjects = git(project, "log", "--format=%s").splitlines()
    assert subjects[-1] == "Initial import from agent-harness-template"
    assert subjects[0].startswith("harness: initial adoption of template ")
    assert len(subjects) == 2
    assert git(project, "branch", "--show-current").strip() == "main"
    assert git(project, "status", "--porcelain").strip() == ""
    assert git(project, "config", "core.hooksPath").strip() == "harness/git-hooks"


def test_doctor_is_green(project: Path) -> None:
    out = run([PY, "harness/doctor.py"], project).stdout
    assert "doctor: ok" in out
    assert "FAIL" not in out
    assert "not adopted" not in out
    assert "no layers declared yet" in out


def test_check_all_is_green(project: Path) -> None:
    code_, out = check_all(project)
    assert code_ == 0, out
    assert "prompts" not in out and "evals" not in out  # LLM steps exist only when declared


def test_adoption_is_recorded(project: Path) -> None:
    lock = json.loads((project / "harness/protected.lock").read_text())
    assert lock["template"]
    assert lock["files"]
    assert "config/architecture.toml" in lock["files"]
    message = git(project, "log", "-1", "--format=%B")
    assert "Harness-Lock: owner" in message
    assert f"Harness-Template: {lock['template']}" in message
    assert git(project, "status", "--porcelain") == ""


def test_uv_lock_is_created_by_init_and_committed(project: Path) -> None:
    assert (project / "uv.lock").is_file()
    assert "uv.lock" in git(project, "ls-files", "uv.lock")


def test_adopt_refuses_without_owner_role(project: Path) -> None:
    proc = run([PY, "harness/adopt.py", "--yes"], project, check=False)
    assert proc.returncode == 2
    assert "owner only" in proc.stderr + proc.stdout


def test_fresh_project_first_package_needs_a_declaration(project: Path) -> None:
    plant(project, "app/__init__.py", "")
    code_, out = arch_tests(project)
    assert code_ == 1 and "'app' is not declared in config/architecture.toml" in out, out
    doctor = run([PY, "harness/doctor.py"], project, check=False).stdout
    assert "WARN architecture" in doctor and "does not declare app" in doctor


def test_fresh_project_rejects_llm_sdk_without_declaration(project: Path) -> None:
    plant(project, "model.py", "import anthropic\n")
    _, out = arch_tests(project)
    assert "declares no LLM use" in out, out


# --- orderguard: no LLM, no scheduler ---------------------------------------------------------


def test_orderguard_shape_passes_every_check(project: Path) -> None:
    write_shape(project, ORDERGUARD, code(PACKAGE))
    commit_as_owner(project, "Declare the orderguard architecture")
    code_, out = check_all(project)
    assert code_ == 0, out
    assert "prompts" not in out and "evals" not in out
    printed = run([PY, "harness/checks/layers.py", "--print"], project).stdout
    assert "Layers: app > usecases > domain" in printed and "scheduler" not in printed


@pytest.mark.parametrize(
    ("rel", "text", "marker"),
    [
        ("domain/up.py", f"import {PACKAGE}.app\n", "Layers: app > usecases > domain"),
        ("usecases/io.py", f"import {PACKAGE}.infra\n", "Only app imports infra"),
        ("infra/back.py", f"import {PACKAGE}.usecases\n", "Infra depends only on domain"),
        ("app/t.py", f"import {PACKAGE}.testing\n", f"Nothing in src imports {PACKAGE}.testing"),
    ],
)
def test_orderguard_layer_violations_fail(project: Path, rel: str, text: str, marker: str) -> None:
    write_shape(project, ORDERGUARD, code(PACKAGE))
    assert layers(project)[0] == 0
    plant(project, rel, text)
    code_, out = layers(project)
    assert code_ == 1 and marker in out and "BROKEN" in out, out


@pytest.mark.parametrize(
    ("rel", "text", "marker"),
    [
        ("scheduler/__init__.py", "", "'scheduler' is not declared"),
        ("domain/third.py", "import yaml\n", "pure layer domain imports yaml"),
        ("infra/model.py", "import anthropic\n", "declares no LLM use"),
        ("usecases/shell.py", "import subprocess\n", "outside acme_factory.infra"),
    ],
)
def test_orderguard_architecture_tests_fail(
    project: Path, rel: str, text: str, marker: str
) -> None:
    write_shape(project, ORDERGUARD, code(PACKAGE))
    assert arch_tests(project)[0] == 0
    plant(project, rel, text)
    code_, out = arch_tests(project)
    assert code_ == 1 and marker in out, out


# --- layered: scheduler and LLM layer -----------------------------------------------------------


def test_layered_shape_passes_every_check(project: Path) -> None:
    write_shape(project, LAYERED, layered_code(PACKAGE))
    commit_as_owner(project, "Declare the layered architecture")
    code_, out = check_all(project)
    assert code_ == 0, out
    assert "OK      prompts" in out and "evals" in out


@pytest.mark.parametrize(
    ("rel", "text", "marker"),
    [
        ("agent/up.py", f"import {PACKAGE}.scheduler\n", "Layers: app > scheduler > agent"),
        ("scheduler/io.py", f"import {PACKAGE}.infra\n", "Only app imports infra"),
        ("infra/back.py", f"import {PACKAGE}.agent\n", "Infra depends only on domain"),
    ],
)
def test_layered_layer_violations_fail(project: Path, rel: str, text: str, marker: str) -> None:
    write_shape(project, LAYERED, layered_code(PACKAGE))
    assert layers(project)[0] == 0
    plant(project, rel, text)
    code_, out = layers(project)
    assert code_ == 1 and marker in out and "BROKEN" in out, out


@pytest.mark.parametrize(
    ("rel", "text", "marker"),
    [
        ("reports/__init__.py", "", "'reports' is not declared"),
        ("agent/llm.py", "import anthropic\n", "use the ModelRunner port (INV-009)"),
        ("agent/prompts/bad.md", "no front matter\n", "lacks 'version' (INV-013)"),
    ],
)
def test_layered_architecture_tests_fail(project: Path, rel: str, text: str, marker: str) -> None:
    write_shape(project, LAYERED, layered_code(PACKAGE))
    assert arch_tests(project)[0] == 0
    plant(project, rel, text)
    code_, out = arch_tests(project)
    assert code_ == 1 and marker in out, out
