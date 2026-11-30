"""Fast checks of a freshly rendered project (no init.sh, no network)."""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest
from conftest import ANSWERS, PACKAGE, TEMPLATE, generate

# Names of the product the harness was extracted from; none may reach a generated project.
FORBIDDEN = re.compile(r"(?i)supervisor|ai-supervisor-harness|telegram coach|erikrapcik")
DASHES = (chr(0x2014), chr(0x2013))


@pytest.fixture(scope="module")
def project(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return generate(tmp_path_factory.mktemp("copy") / "acme")


def text_files(root: Path) -> list[Path]:
    out: list[Path] = []
    for path in root.rglob("*"):
        if path.is_file() and ".git" not in path.parts:
            try:
                path.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                continue
            out.append(path)
    return out


def test_variables_are_rendered(project: Path) -> None:
    assert (project / "src" / PACKAGE / "app/cli.py").is_file()
    pyproject = (project / "pyproject.toml").read_text(encoding="utf-8")
    assert f'name = "{PACKAGE}"' in pyproject
    assert f'package = "{PACKAGE}"' in pyproject
    assert 'requires-python = ">=3.12,<3.13"' in pyproject
    assert (project / ".python-version").read_text(encoding="utf-8").strip() == "3.12"
    assert ANSWERS["owner_name"] in (project / "LICENSE").read_text(encoding="utf-8")
    assert f"`{PACKAGE}.testing`" in (project / "INVARIANTS.md").read_text(encoding="utf-8")


def test_no_unrendered_jinja_and_no_jinja_suffix(project: Path) -> None:
    for path in text_files(project):
        assert not path.name.endswith(".jinja"), path
        text = path.read_text(encoding="utf-8")
        assert "{{ package_name" not in text and "{{ project_name" not in text, path


def test_no_product_names_or_long_dashes(project: Path) -> None:
    for path in text_files(project):
        text = path.read_text(encoding="utf-8")
        rel = path.relative_to(project).as_posix()
        assert not FORBIDDEN.search(text), f"{rel}: {FORBIDDEN.search(text)}"
        assert not any(dash in text for dash in DASHES), rel


def test_template_repository_has_no_long_dashes() -> None:
    for path in text_files(TEMPLATE):
        if any(part in (".venv", ".pytest_cache", ".ruff_cache") for part in path.parts):
            continue
        text = path.read_text(encoding="utf-8")
        assert not any(dash in text for dash in DASHES), path


def test_project_state_starts_empty(project: Path) -> None:
    assert json.loads((project / "feature_list.json").read_text())["features"] == []
    assert json.loads((project / "harness/approvals.json").read_text())["changes"] == {}
    lock = json.loads((project / "harness/protected.lock").read_text())
    assert lock["files"] == {} and lock["frozen"] == {}
    assert not list((project / "changes").glob("0*"))
    assert sorted(p.name for p in (project / "specs").iterdir()) == [
        "README.md",
        "_conventions.md",
        "_retired.md",
    ]
    questions = (project / "harness/questions.md").read_text(encoding="utf-8")
    assert "## Q-" not in questions.split("<!-- Entries start below this line. -->")[1]
    assert "## 20" not in (project / "progress.md").read_text(encoding="utf-8")
    assert not (project / "uv.lock").exists(), "uv.lock belongs to the project (init.sh)"
    for folder in ("harness/logs", "harness/state", "evals/results", "evals/scenarios"):
        assert [p.name for p in (project / folder).iterdir()] == [".gitkeep"], folder


def test_answers_file_records_the_template_version(project: Path) -> None:
    answers = (project / ".copier-answers.yml").read_text(encoding="utf-8")
    assert re.search(r"(?m)^_commit: \S+", answers)
    assert re.search(r"(?m)^_src_path: \S+", answers)


@pytest.mark.parametrize("bad", ["1abc", "Acme", "acme-factory", ""])
def test_invalid_package_name_is_rejected(tmp_path: Path, bad: str) -> None:
    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "copier",
            "copy",
            "--defaults",
            "--vcs-ref",
            "HEAD",
            "-d",
            "project_name=X",
            "-d",
            "owner_name=Y",
            "-d",
            f"package_name={bad}",
            str(TEMPLATE),
            str(tmp_path / "out"),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode != 0


def test_python_313_variant(tmp_path: Path) -> None:
    project = generate(tmp_path / "p313", python_version="3.13")
    pyproject = (project / "pyproject.toml").read_text(encoding="utf-8")
    assert 'requires-python = ">=3.13,<3.14"' in pyproject
    assert 'target-version = "py313"' in pyproject
