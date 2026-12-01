"""One command makes a new project usable (template 2.2.0, slow).

- `copier copy --skip-tasks` (no --trust) renders the project, runs nothing, and its message
  names exactly one command, `./init.sh --bootstrap`; that command gives the same project as
  `copier copy --trust`: two commits, adopted, doctor and check_all green.
- `copier update` never runs the setup task and never adopts: the owner reviews the diff first.

`tests/test_generated_project.py` covers `copier copy --trust` itself (doctor, check_all and
the product shapes on a project nobody touched after the copy).
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest
from conftest import bootstrap, copier, copy, git, run

pytestmark = pytest.mark.slow
PY = ".venv/bin/python"


@pytest.fixture(scope="module")
def projects(tmp_path_factory: pytest.TempPathFactory) -> dict[str, object]:
    base = tmp_path_factory.mktemp("setup")
    trusted = base / "trusted"
    copied_trusted = copy(trusted, "--trust")
    manual = base / "manual"
    copied = copy(manual, "--skip-tasks")
    rendered_only = sorted(p.name for p in manual.iterdir())
    bootstrapped = bootstrap(manual)
    return {
        "trusted": trusted,
        "trusted_output": copied_trusted.stdout + copied_trusted.stderr,
        "manual": manual,
        "copy_output": copied.stdout + copied.stderr,
        "rendered_only": rendered_only,
        "bootstrap_output": bootstrapped.stdout,
    }


def test_copy_without_trust_runs_nothing_and_names_one_command(
    projects: dict[str, object],
) -> None:
    out = str(projects["copy_output"])
    assert "Running task" not in out
    assert ".git" not in projects["rendered_only"]
    assert ".venv" not in projects["rendered_only"]
    commands = [line.strip() for line in out.splitlines() if "./init.sh" in line]
    assert len(commands) == 1, commands
    assert commands[0].endswith("&& ./init.sh --bootstrap")
    message = out[out.index('Project "') :]  # Copier lists the rendered files before it
    for manual_step in ("git init -b", "git commit", "adopt.py", "check_all"):
        assert manual_step not in message


def test_copy_with_trust_runs_the_same_command(projects: dict[str, object]) -> None:
    out = str(projects["trusted_output"])
    assert "Running task 1 of 1: ./init.sh --bootstrap" in out
    assert "created and set up" in out


def test_bootstrap_gives_the_same_project_as_trust(projects: dict[str, object]) -> None:
    trusted, manual = Path(str(projects["trusted"])), Path(str(projects["manual"]))
    assert git(manual, "ls-files") == git(trusted, "ls-files")
    assert git(manual, "log", "--format=%s") == git(trusted, "log", "--format=%s")
    assert git(manual, "status", "--porcelain").strip() == ""
    assert git(manual, "config", "core.hooksPath").strip() == "harness/git-hooks"
    lock = json.loads((manual / "harness/protected.lock").read_text())
    assert lock["template"] and lock["files"]


def test_bootstrapped_project_is_green(projects: dict[str, object]) -> None:
    manual = Path(str(projects["manual"]))
    assert "doctor: ok" in str(projects["bootstrap_output"])
    doctor = run([PY, "harness/doctor.py"], manual).stdout
    assert "FAIL" not in doctor and "not adopted" not in doctor
    check = run([PY, "harness/check_all.py"], manual, check=False, timeout=1800)
    assert check.returncode == 0, check.stdout[-8000:]


def test_bootstrap_is_safe_to_repeat(projects: dict[str, object]) -> None:
    manual = Path(str(projects["manual"]))
    head = git(manual, "rev-parse", "HEAD")
    out = bootstrap(manual).stdout
    assert "repository has commits; nothing to do" in out
    assert "is already adopted; nothing to do" in out
    assert git(manual, "rev-parse", "HEAD") == head


def test_status_after_setup_starts_the_change_flow(projects: dict[str, object]) -> None:
    manual = Path(str(projects["manual"]))
    out = run(["harness/bin/py", "harness/flow.py", "status"], manual).stdout
    assert out.strip().splitlines()[-1].startswith("Next: /h:new ")


def test_update_runs_no_task(projects: dict[str, object]) -> None:
    """The documented update command on a project that already has the setup task."""
    trusted = Path(str(projects["trusted"]))
    head = git(trusted, "rev-parse", "HEAD")
    git(trusted, "switch", "-q", "-c", "harness/update-test")
    try:
        for flags in (("--trust", "--skip-tasks"), ("--trust",)):
            update = copier("update", *flags, "--defaults", "--vcs-ref", "HEAD", cwd=trusted)
            out = update.stdout + update.stderr
            assert "Running task" not in out, flags
            assert git(trusted, "rev-parse", "HEAD") == head, flags
            git(trusted, "checkout", "-q", "--", ".")
            git(trusted, "clean", "-qfd", "-e", ".venv")
    finally:
        git(trusted, "switch", "-q", "main")


def test_update_without_trust_is_refused_by_copier(projects: dict[str, object]) -> None:
    """Copier refuses to update a project whose template has tasks without --trust, even with
    --skip-tasks (9.19: it checks the old template's tasks). The docs say --trust for that."""
    trusted = Path(str(projects["trusted"]))
    proc = run(
        [
            sys.executable,
            "-m",
            "copier",
            "update",
            "--skip-tasks",
            "--defaults",
            "--vcs-ref",
            "HEAD",
        ],
        trusted,
        check=False,
    )
    assert proc.returncode != 0
    assert re.search(r"unsafe feature.*tasks", proc.stdout + proc.stderr)
