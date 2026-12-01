"""The update path: a project generated from v1.4.0, with product code in the old fixed layers
(scheduler, LLM layer with a prompt), is updated with `copier update`; project state and every
file in src/ stay untouched, the owner declares the existing architecture, and every check
passes (slow).

The target is TEMPLATE_UPDATE_REF (default HEAD, so the test also runs before a release is
tagged). The base is TEMPLATE_BASE_REF (default v1.4.0).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
from pathlib import Path

import pytest
from conftest import PACKAGE, copier, generate, git, manual_setup, run
from shapes import LAYERED, PROMPT

pytestmark = pytest.mark.slow

BASE = os.environ.get("TEMPLATE_BASE_REF", "v1.4.0")
TARGET = os.environ.get("TEMPLATE_UPDATE_REF", "HEAD")
QUESTION = (
    "\n## Q-001: Which currency does the first report use?\n- Status: open\n"
    "- Asked: 2026-11-30 by owner, feature -, change 0001-first-report\n"
    "- Question: the request does not say.\n- Options considered:\n  1. USD\n  2. EUR\n"
    "- Owner answer:\n"
)
PROGRESS = (
    "\n## 2026-11-30 09:00 | owner | 0001-first-report | session demo\n"
    "- Did: opened the first change.\n- Verification: not applicable\n"
    "- Decisions and surprises: none.\n- Next session should know: plan it.\n"
)
STATE = (
    "harness/approvals.json",
    "harness/questions.md",
    "progress.md",
    "feature_list.json",
    "specs/_retired.md",
    "README.md",
    "LICENSE",
)
SCRIPT = f'{PACKAGE} = "{PACKAGE}.app.cli:main"'



def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def snapshot(project: Path) -> dict[str, str]:
    files = list(STATE)
    files += [p.relative_to(project).as_posix() for p in (project / "changes").glob("0*/**/*") if p.is_file()]
    files += [p.relative_to(project).as_posix() for p in (project / "tests/features").glob("*.py")]
    files += [
        p.relative_to(project).as_posix()
        for p in (project / "src").rglob("*")
        if p.is_file() and "__pycache__" not in p.parts
    ]
    return {rel: digest(project / rel) for rel in sorted(files)}


@pytest.fixture(scope="module")
def updated(tmp_path_factory: pytest.TempPathFactory) -> dict[str, object]:
    project = generate(tmp_path_factory.mktemp("upd") / "acme", ref=BASE)
    manual_setup(project)
    owner = {"HARNESS_ROLE": "owner"}
    py = ".venv/bin/python"
    # Project state the update must not touch: a change opened through the workflow, a question,
    # a progress block, a product edit, and a project note in a template-owned file.
    run([py, "harness/change.py", "new", "first-report", "--class", "minor"], project, **owner)
    # The opened change reaches main (fast-forward), so the update branch starts from it.
    git(project, "switch", "-q", "main")
    git(project, "merge", "-q", "--ff-only", "change/0001-first-report")
    (project / "harness/questions.md").write_text(
        (project / "harness/questions.md").read_text() + QUESTION
    )
    (project / "progress.md").write_text((project / "progress.md").read_text() + PROGRESS)
    cli = project / "src" / PACKAGE / "app/cli.py"
    cli.write_text(cli.read_text().replace("Run the CLI", "Run the product CLI"))
    # Product code in the old fixed layers: a scheduler job and a prompt of the LLM layer.
    (project / "src" / PACKAGE / "scheduler/jobs.py").write_text('"""Jobs."""\n\nINTERVAL = 60\n')
    (project / "src" / PACKAGE / "agent/prompts/coach.md").write_text(PROMPT)
    claude = project / "CLAUDE.md"
    claude.write_text(claude.read_text() + "\n## Project notes\n\nReports are read by the risk team.\n")
    run([py, "harness/integrity.py", "lock"], project, **owner)
    git(project, "add", "-A")
    git(project, "commit", "-q", "-m", "Project work before the update", "-m", "Harness-Lock: owner")
    before = snapshot(project)
    version_before = (project / "harness/VERSION").read_text().strip()

    git(project, "switch", "-q", "-c", "harness/update")
    head_before_update = git(project, "rev-parse", "HEAD").strip()
    # The documented command (docs/harness.md, section 13). --trust only satisfies Copier's
    # check for a template with tasks; the setup task runs on `copy` only.
    update = copier("update", "--trust", "--defaults", "--vcs-ref", TARGET, cwd=project)
    head_after_update = git(project, "rev-parse", "HEAD").strip()
    lock_after_update = json.loads((project / "harness/protected.lock").read_text())
    run(["./init.sh"], project)
    refused = run([py, "harness/adopt.py", "--yes"], project, check=False, **owner)
    pyproject_after_merge = (project / "pyproject.toml").read_text()
    # The owner's migration (docs/harness.md, section 13): restore the product's entry point
    # and declare the architecture the product already has.
    (project / "pyproject.toml").write_text(pyproject_after_merge + f"\n[project.scripts]\n{SCRIPT}\n")
    (project / "config/architecture.toml").write_text(LAYERED)
    run(["./init.sh"], project)
    adopt = run([py, "harness/adopt.py", "--yes"], project, **owner)
    return {
        "project": project,
        "before": before,
        "version_before": version_before,
        "refused": refused,
        "pyproject_after_merge": pyproject_after_merge,
        "adopt": adopt.stdout,
        "update_output": update.stdout + update.stderr,
        "commits_by_update": head_before_update != head_after_update,
        "lock_template_after_update": lock_after_update.get("template"),
    }


def test_update_runs_no_task_and_adopts_nothing(updated: dict[str, object]) -> None:
    """The setup task (init.sh --bootstrap) is for `copier copy` only: an update commits
    nothing and leaves the lock at the old version until the owner runs adopt.py."""
    assert "Running task" not in str(updated["update_output"])
    assert "bootstrap" not in str(updated["update_output"])
    assert updated["commits_by_update"] is False
    assert updated["lock_template_after_update"] == BASE


def test_harness_was_updated(updated: dict[str, object]) -> None:
    project = updated["project"]
    assert isinstance(project, Path)
    assert updated["version_before"] == "1.4.0"
    assert (project / "harness/VERSION").read_text().strip() != "1.4.0"
    assert (project / "harness/checks/layers.py").is_file()
    assert (project / "harness/architecture.py").is_file()
    answers = (project / ".copier-answers.yml").read_text()
    assert not re.search(rf"(?m)^_commit: {re.escape(BASE)}$", answers)


def test_project_state_is_untouched(updated: dict[str, object]) -> None:
    project = updated["project"]
    assert isinstance(project, Path)
    assert snapshot(project) == updated["before"]
    approvals = json.loads((project / "harness/approvals.json").read_text())
    assert "0001-first-report" in approvals["changes"]
    assert "Q-001" in (project / "harness/questions.md").read_text()


def test_local_edit_of_a_template_file_survives(updated: dict[str, object]) -> None:
    project = updated["project"]
    assert isinstance(project, Path)
    text = (project / "CLAUDE.md").read_text()
    assert "Reports are read by the risk team." in text
    assert "config/architecture.toml" in text  # the template's own change merged in as well


def test_adoption_commit_records_the_new_version(updated: dict[str, object]) -> None:
    project = updated["project"]
    assert isinstance(project, Path)
    message = git(project, "log", "-1", "--format=%B")
    assert "Harness-Lock: owner" in message
    assert re.search(r"(?m)^Harness-Template: \S+$", message)
    assert git(project, "status", "--porcelain") == ""
    # uv.lock is re-locked by init.sh and committed by adopt.py when the template changed the
    # dependencies (1.4.0 added bandit); either way it is tracked and has no pending change.
    assert "uv.lock" in git(project, "ls-files", "uv.lock")


def test_checks_pass_after_the_update(updated: dict[str, object]) -> None:
    project = updated["project"]
    assert isinstance(project, Path)
    doctor = run([".venv/bin/python", "harness/doctor.py"], project).stdout
    assert "doctor: ok" in doctor and "not adopted" not in doctor
    check = run([".venv/bin/python", "harness/check_all.py"], project, check=False, timeout=1800)
    assert check.returncode == 0, check.stdout[-8000:]


def test_audit_names_the_harness_version(updated: dict[str, object]) -> None:
    project = updated["project"]
    assert isinstance(project, Path)
    report = run([".venv/bin/python", "harness/audit.py", "0001"], project).stdout
    assert "# Audit: change 0001-first-report" in report
    assert "| template adopted before the change |" in report


def test_update_keeps_every_product_file(updated: dict[str, object]) -> None:
    project = updated["project"]
    assert isinstance(project, Path)
    for layer in ("app", "scheduler", "agent", "usecases", "domain", "infra"):
        assert (project / "src" / PACKAGE / layer / "__init__.py").is_file(), layer
    assert (project / "src" / PACKAGE / "testing/cli.py").is_file()


def test_adopt_names_what_the_migration_needs(updated: dict[str, object]) -> None:
    refused = updated["refused"]
    assert isinstance(refused, subprocess.CompletedProcess)
    assert refused.returncode == 1
    out = refused.stdout
    assert "adopt: refused" in out
    assert f"removed [project.scripts] {PACKAGE}" in out
    assert "does not declare agent, app, domain, infra, scheduler, usecases" in out
    assert "appears to use an LLM" in out and "[llm] enabled = true" in out
    merged = updated["pyproject_after_merge"]
    assert isinstance(merged, str)
    assert "[tool.importlinter]" not in merged  # the fixed contracts are gone


def test_declared_architecture_gives_the_old_contracts(updated: dict[str, object]) -> None:
    project = updated["project"]
    assert isinstance(project, Path)
    printed = run([".venv/bin/python", "harness/checks/layers.py", "--print"], project).stdout
    for name in (
        "Layers: app > scheduler > agent > usecases > domain",
        "Only app imports infra",
        "Infra depends only on domain",
        f"Nothing in src imports {PACKAGE}.testing",
    ):
        assert name in printed
    steps = run([".venv/bin/python", "harness/check_all.py", "--list"], project).stdout.split()
    assert "prompts" in steps and "evals" in steps


def test_product_cli_still_runs(updated: dict[str, object]) -> None:
    project = updated["project"]
    assert isinstance(project, Path)
    out = run(["uv", "run", PACKAGE, "--version"], project).stdout
    assert out.strip() == f"{PACKAGE} 0.0.0"
