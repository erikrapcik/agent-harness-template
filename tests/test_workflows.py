"""GitHub Actions workflows of the template repository and of a generated project are valid.

A workflow GitHub cannot parse fails at once with "workflow file issue" and no logs, so the
check runs here, before a push: YAML parse and a structural check always, actionlint when it
is on PATH (template CI installs it, see .github/workflows/template-ci.yml).
"""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml
from conftest import TEMPLATE, generate

PINNED = re.compile(r"^[\w.-]+/[\w./-]+@[0-9a-f]{40}$")


@pytest.fixture(scope="module")
def generated(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return generate(tmp_path_factory.mktemp("workflows") / "acme")


def workflow_files(root: Path) -> list[Path]:
    files = sorted((root / ".github" / "workflows").glob("*.y*ml"))
    assert files, f"no workflows under {root}/.github/workflows"
    return files


def check_workflow(path: Path) -> None:
    try:
        doc = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise AssertionError(f"{path} is not valid YAML:\n{exc}") from exc
    assert isinstance(doc, dict), f"{path}: top level must be a mapping"
    # PyYAML reads the bare key `on` as the boolean True (YAML 1.1).
    assert "on" in doc or True in doc, f"{path}: no `on` trigger"
    jobs = doc.get("jobs")
    assert isinstance(jobs, dict) and jobs, f"{path}: no jobs"
    for job_id, job in jobs.items():
        assert isinstance(job, dict), f"{path}: job {job_id} must be a mapping"
        assert "runs-on" in job, f"{path}: job {job_id} has no runs-on"
        steps = job.get("steps")
        assert isinstance(steps, list) and steps, f"{path}: job {job_id} has no steps"
        for i, step in enumerate(steps):
            where = f"{path}: job {job_id} step {i}"
            assert isinstance(step, dict), f"{where} must be a mapping"
            assert ("uses" in step) != ("run" in step), f"{where} needs exactly one of uses/run"
            if "name" in step:
                assert isinstance(step["name"], str), f"{where}: name must be a string"
            uses = step.get("uses")
            if uses is not None and not uses.startswith("./"):
                assert PINNED.match(uses), f"{where}: action not pinned to a commit SHA: {uses}"


def actionlint(files: list[Path]) -> None:
    exe = shutil.which("actionlint")
    if exe is None:
        pytest.skip("actionlint is not on PATH (YAML and structure were still checked)")
    proc = subprocess.run(
        [exe, "-no-color", *map(str, files)], capture_output=True, text=True, check=False
    )
    assert proc.returncode == 0, f"actionlint found problems:\n{proc.stdout}{proc.stderr}"


def test_template_repository_workflows_parse() -> None:
    for path in workflow_files(TEMPLATE):
        check_workflow(path)


def test_generated_project_workflows_parse(generated: Path) -> None:
    for path in workflow_files(generated):
        check_workflow(path)


def test_template_repository_workflows_actionlint() -> None:
    actionlint(workflow_files(TEMPLATE))


def test_generated_project_workflows_actionlint(generated: Path) -> None:
    actionlint(workflow_files(generated))
