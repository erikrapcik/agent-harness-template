"""Fast checks of a freshly rendered project (no init.sh, no network)."""

from __future__ import annotations

import json
import re
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest
import yaml
from conftest import ANSWERS, PACKAGE, TEMPLATE, copy, generate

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


def test_product_shape_is_not_decided_by_the_template(project: Path) -> None:
    files = sorted(p.relative_to(project / "src").as_posix() for p in (project / "src").rglob("*"))
    assert files == [
        PACKAGE,
        f"{PACKAGE}/__init__.py",
        f"{PACKAGE}/py.typed",
        f"{PACKAGE}/testing",
        f"{PACKAGE}/testing/__init__.py",
    ]
    declaration = tomllib.loads((project / "config/architecture.toml").read_text(encoding="utf-8"))
    assert declaration == {
        "layers": {"order": [], "adapters": "", "pure": [], "testing": "testing"},
        "llm": {"enabled": False},
    }
    pyproject = tomllib.loads((project / "pyproject.toml").read_text(encoding="utf-8"))
    assert "scripts" not in pyproject["project"]
    assert "importlinter" not in pyproject["tool"]
    for name in ("scheduler", "usecases", "infra"):
        assert name not in (project / "pyproject.toml").read_text(encoding="utf-8"), name
    # The LLM tooling ships with every project, inactive until LLM use is declared.
    assert (project / "evals/run_evals.py").is_file()
    assert (project / "harness/checks/prompt_versions.py").is_file()
    invariants = (project / "INVARIANTS.md").read_text(encoding="utf-8")
    for inv in ("INV-009", "INV-010", "INV-013"):
        row = next(line for line in invariants.splitlines() if line.startswith(f"| {inv} |"))
        assert "Not active until `config/architecture.toml` declares LLM use" in row, inv


def render_v14_contracts(package: str) -> list[dict[str, object]]:
    """The import-linter contracts that template v1.4.0 rendered into pyproject.toml."""
    import jinja2

    source = subprocess.run(
        ["git", "show", "v1.4.0:template/pyproject.toml.jinja"],
        cwd=TEMPLATE,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    rendered = jinja2.Template(source).render(
        package_name=package, description="x", python_version="3.12"
    )
    return tomllib.loads(rendered)["tool"]["importlinter"]["contracts"]


def test_layered_declaration_gives_exactly_the_v1_4_contracts() -> None:
    from shapes import LAYERED, architecture_module

    arch = architecture_module()
    derived = arch.contracts(arch.parse(LAYERED), PACKAGE)
    assert derived == render_v14_contracts(PACKAGE)
    assert len(derived) == 4


def test_every_src_path_an_older_version_rendered_is_excluded() -> None:
    """`copier update` deletes files the new version no longer renders; _exclude prevents it."""
    import fnmatch

    import yaml

    config = yaml.safe_load((TEMPLATE / "copier.yml").read_text(encoding="utf-8"))
    excluded: list[str] = config["_exclude"]
    head = {
        path.relative_to(TEMPLATE / "template").as_posix().removesuffix(".jinja")
        for path in (TEMPLATE / "template/src").rglob("*")
        if path.is_file()
    }
    for tag in ("v1.3.0", "v1.4.0"):
        listed = subprocess.run(
            ["git", "ls-tree", "-r", "--name-only", tag, "template/src"],
            cwd=TEMPLATE,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.splitlines()
        for name in listed:
            rel = name.removeprefix("template/").removesuffix(".jinja")
            if rel in head:
                continue
            covered = any(
                fnmatch.fnmatch(rel, pattern) or rel.startswith(pattern.rstrip("/") + "/")
                for pattern in excluded
            )
            assert covered, f"{tag} rendered {rel}; add it to _exclude in copier.yml"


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
            "--skip-tasks",  # else Copier refuses for the task, before the validator runs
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
    assert "unsafe" not in proc.stdout + proc.stderr


def test_setup_task_runs_on_copy_only() -> None:
    config = yaml.safe_load((TEMPLATE / "copier.yml").read_text(encoding="utf-8"))
    tasks = config["_tasks"]
    assert len(tasks) == 1
    assert tasks[0]["command"].startswith("./init.sh --bootstrap ||")
    assert tasks[0]["when"] == "{{ _copier_operation == 'copy' }}"
    major, minor = (int(x) for x in str(config["_min_copier_version"]).split(".")[:2])
    assert (major, minor) >= (9, 6)  # the first Copier with _copier_operation


def test_copy_without_trust_or_skip_tasks_is_refused(tmp_path: Path) -> None:
    """Copier, not the template, refuses: the README names --trust and --skip-tasks."""
    dest = tmp_path / "out"
    proc = subprocess.run(
        [sys.executable, "-m", "copier", "copy", "--defaults", "--vcs-ref", "HEAD",
         "-d", "project_name=X", "-d", "owner_name=Y", str(TEMPLATE), str(dest)],
        capture_output=True, text=True, check=False,
    )  # fmt: skip
    assert proc.returncode != 0
    assert "unsafe feature" in proc.stdout + proc.stderr
    assert not dest.exists()


def test_copy_with_skip_tasks_names_one_setup_command(tmp_path: Path) -> None:
    proc = copy(tmp_path / "out", "--skip-tasks")
    out = proc.stdout + proc.stderr
    assert "Running task" not in out
    commands = [line.strip() for line in out.splitlines() if "./init.sh" in line]
    assert commands == [f"cd {tmp_path / 'out'} && ./init.sh --bootstrap"]
    assert not (tmp_path / "out/.git").exists()


def test_python_313_variant(tmp_path: Path) -> None:
    project = generate(tmp_path / "p313", python_version="3.13")
    pyproject = (project / "pyproject.toml").read_text(encoding="utf-8")
    assert 'requires-python = ">=3.13,<3.14"' in pyproject
    assert 'target-version = "py313"' in pyproject
