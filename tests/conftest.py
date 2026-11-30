"""Helpers for the template tests: generate a project, set it up, adopt it."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

TEMPLATE = Path(__file__).resolve().parents[1]
ANSWERS = {
    "project_name": "Acme Factory",
    "owner_name": "Template Tester",
    "description": "A product used only by the template tests.",
}
PACKAGE = "acme_factory"

# Variables of the developer's shell that would change how the generated project behaves.
_DROP = ("HARNESS_ROLE", "HARNESS_ROOT", "VIRTUAL_ENV", "CLAUDECODE", "CLAUDE_CODE_CHILD_SESSION")


def clean_env(**extra: str) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if k not in _DROP and not k.startswith("GIT_")}
    env.update(
        GIT_AUTHOR_NAME="Template Tester",
        GIT_AUTHOR_EMAIL="tester@example.com",
        GIT_COMMITTER_NAME="Template Tester",
        GIT_COMMITTER_EMAIL="tester@example.com",
        GIT_CONFIG_GLOBAL=os.devnull,
        GIT_CONFIG_NOSYSTEM="1",
    )
    env.update(extra)
    return env


def run(
    cmd: list[str], cwd: Path, *, check: bool = True, timeout: int = 1200, **env: str
) -> subprocess.CompletedProcess[str]:
    proc = subprocess.run(
        cmd,
        cwd=cwd,
        env=clean_env(**env),
        capture_output=True,
        text=True,
        check=False,
        timeout=timeout,
    )
    if check and proc.returncode != 0:
        raise AssertionError(
            f"{' '.join(cmd)} exited {proc.returncode}\n--- stdout\n{proc.stdout[-6000:]}"
            f"\n--- stderr\n{proc.stderr[-4000:]}"
        )
    return proc


def copier(*args: str, cwd: Path = TEMPLATE) -> subprocess.CompletedProcess[str]:
    return run([sys.executable, "-m", "copier", *args], cwd)


def generate(dest: Path, ref: str = "HEAD", src: Path = TEMPLATE, **answers: str) -> Path:
    data = {**ANSWERS, **answers}
    flags = [arg for key, value in data.items() for arg in ("-d", f"{key}={value}")]
    copier("copy", "--defaults", "--vcs-ref", ref, *flags, str(src), str(dest))
    return dest


def git(project: Path, *args: str) -> str:
    return run(["git", *args], project).stdout


def bootstrap(project: Path) -> None:
    """What the README tells a team to do after `copier copy`."""
    git(project, "init", "-q", "-b", "main")
    git(project, "add", "-A")
    git(project, "commit", "-q", "-m", "Initial import from the template")
    run(["./init.sh"], project)
    run([".venv/bin/python", "harness/adopt.py", "--yes"], project, HARNESS_ROLE="owner")


@pytest.fixture
def workdir(tmp_path: Path) -> Path:
    return tmp_path
