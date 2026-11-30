"""The update path: a project generated from v1.3.0 is updated with `copier update`; project
state stays untouched and every check passes (slow).

The target is TEMPLATE_UPDATE_REF (default HEAD, so the test also runs before a release is
tagged). The base is TEMPLATE_BASE_REF (default v1.3.0).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path

import pytest
from conftest import PACKAGE, bootstrap, copier, generate, git, run

pytestmark = pytest.mark.slow

BASE = os.environ.get("TEMPLATE_BASE_REF", "v1.3.0")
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
    f"src/{PACKAGE}/app/cli.py",
)


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def snapshot(project: Path) -> dict[str, str]:
    files = list(STATE)
    files += [p.relative_to(project).as_posix() for p in (project / "changes").glob("0*/**/*") if p.is_file()]
    files += [p.relative_to(project).as_posix() for p in (project / "tests/features").glob("*.py")]
    return {rel: digest(project / rel) for rel in sorted(files)}


@pytest.fixture(scope="module")
def updated(tmp_path_factory: pytest.TempPathFactory) -> dict[str, object]:
    project = generate(tmp_path_factory.mktemp("upd") / "acme", ref=BASE)
    bootstrap(project)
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
    claude = project / "CLAUDE.md"
    claude.write_text(claude.read_text() + "\n## Project notes\n\nReports are read by the risk team.\n")
    run([py, "harness/integrity.py", "lock"], project, **owner)
    git(project, "add", "-A")
    git(project, "commit", "-q", "-m", "Project work before the update", "-m", "Harness-Lock: owner")
    before = snapshot(project)
    version_before = (project / "harness/VERSION").read_text().strip()

    git(project, "switch", "-q", "-c", "harness/update")
    copier("update", "--defaults", "--vcs-ref", TARGET, cwd=project)
    run(["./init.sh"], project)
    adopt = run([py, "harness/adopt.py", "--yes"], project, **owner)
    return {
        "project": project,
        "before": before,
        "version_before": version_before,
        "adopt": adopt.stdout,
    }


def test_harness_was_updated(updated: dict[str, object]) -> None:
    project = updated["project"]
    assert isinstance(project, Path)
    assert updated["version_before"] == "1.3.0"
    assert (project / "harness/VERSION").read_text().strip() != "1.3.0"
    assert (project / "harness/audit.py").is_file()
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
    assert "harness/audit.py" in text  # the template's own change merged in as well


def test_adoption_commit_records_the_new_version(updated: dict[str, object]) -> None:
    project = updated["project"]
    assert isinstance(project, Path)
    message = git(project, "log", "-1", "--format=%B")
    assert "Harness-Lock: owner" in message
    assert re.search(r"(?m)^Harness-Template: \S+$", message)
    assert git(project, "status", "--porcelain") == ""
    assert "uv.lock" in git(project, "show", "--name-only", "--format=", "HEAD")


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
