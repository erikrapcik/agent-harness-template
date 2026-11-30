"""A generated project sets up, adopts the template and passes every check (slow)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from conftest import bootstrap, generate, git, run

pytestmark = pytest.mark.slow


@pytest.fixture(scope="module")
def project(tmp_path_factory: pytest.TempPathFactory) -> Path:
    project = generate(tmp_path_factory.mktemp("gen") / "acme")
    bootstrap(project)
    return project


def test_doctor_is_green(project: Path) -> None:
    out = run([".venv/bin/python", "harness/doctor.py"], project).stdout
    assert "doctor: ok" in out
    assert "FAIL" not in out
    assert "not adopted" not in out


def test_check_all_is_green(project: Path) -> None:
    proc = run([".venv/bin/python", "harness/check_all.py"], project, check=False, timeout=1800)
    assert proc.returncode == 0, proc.stdout[-8000:]


def test_adoption_is_recorded(project: Path) -> None:
    lock = json.loads((project / "harness/protected.lock").read_text())
    assert lock["template"]
    assert lock["files"]
    message = git(project, "log", "-1", "--format=%B")
    assert "Harness-Lock: owner" in message
    assert f"Harness-Template: {lock['template']}" in message
    assert git(project, "status", "--porcelain") == ""


def test_uv_lock_is_created_by_init_and_committed(project: Path) -> None:
    assert (project / "uv.lock").is_file()
    assert "uv.lock" in git(project, "ls-files", "uv.lock")


def test_adopt_refuses_without_owner_role(project: Path) -> None:
    proc = run([".venv/bin/python", "harness/adopt.py", "--yes"], project, check=False)
    assert proc.returncode == 2
    assert "owner only" in proc.stderr + proc.stdout


def test_product_cli_runs(project: Path) -> None:
    out = run(["uv", "run", "acme_factory", "--version"], project).stdout
    assert out.strip() == "acme_factory 0.0.0"
