"""Architecture rules that import-linter cannot express, as reusable functions.

Every rule takes the repository root and returns a list of violations
("<path>:<line>: <message> (<invariant>)"). tests/architecture/ applies them to this
repository; tests/harness/test_architecture_rules.py proves each one fails on a planted
violation (H21). Package names and paths come from [tool.harness] in pyproject.toml.
"""

from __future__ import annotations

import ast
import re
import sys
import tomllib
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    root: Path
    package: str
    src_dir: Path
    clock_modules: tuple[str, ...]
    random_modules: tuple[str, ...]
    adapter_package: str
    prompts_dir: Path
    llm_packages: tuple[str, ...]
    copy_modules: tuple[str, ...] = ()
    copy_letters: str = ""
    max_module_lines: int = 300
    module_size_exceptions: tuple[tuple[str, str], ...] = ()
    schemas_dir: Path | None = None


def load_settings(root: Path) -> Settings:
    with (root / "pyproject.toml").open("rb") as handle:
        document = tomllib.load(handle)
    harness = document.get("tool", {}).get("harness", {})
    arch = harness.get("architecture", {})
    package = (
        harness.get("package")
        or re.sub(r"[^A-Za-z0-9_]", "_", str(document.get("project", {}).get("name", ""))).lower()
    )
    return Settings(
        root=root,
        package=package,
        src_dir=root / harness.get("src_dir", f"src/{package}"),
        clock_modules=tuple(arch.get("clock_modules", [f"{package}.infra.clock"])),
        random_modules=tuple(arch.get("random_modules", [f"{package}.infra.random_source"])),
        adapter_package=arch.get("adapter_package", f"{package}.infra"),
        prompts_dir=root / arch.get("prompts_dir", f"src/{package}/agent/prompts"),
        llm_packages=tuple(arch.get("llm_packages", ["anthropic", "openai"])),
        copy_modules=tuple(arch.get("copy_modules", [])),
        copy_letters=str(arch.get("copy_letters", "")),
        max_module_lines=int(arch.get("max_module_lines", 300)),
        module_size_exceptions=tuple(sorted(arch.get("module_size_exceptions", {}).items())),
        schemas_dir=root / arch.get("schemas_dir", f"src/{package}/schemas"),
    )


def module_name(settings: Settings, path: Path) -> str:
    rel = path.relative_to(settings.src_dir.parent).with_suffix("")
    parts = list(rel.parts)
    if parts[-1] == "__init__":
        parts.pop()
    return ".".join(parts)


def repository_files(root: Path, folder: Path) -> list[Path]:
    """Files under `folder` that git does not ignore (all files when root is not a git repository).

    OS artifacts such as .DS_Store are gitignored and never count as repository content.
    """
    import subprocess

    rel = folder.relative_to(root).as_posix()
    result = subprocess.run(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z", "--", rel],
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode == 0:
        return sorted(
            root / name for name in result.stdout.split("\0") if name and (root / name).is_file()
        )
    return sorted(path for path in folder.rglob("*") if path.is_file())


def source_files(settings: Settings) -> Iterator[tuple[Path, str, ast.Module]]:
    for path in sorted(settings.src_dir.rglob("*.py")):
        yield path, module_name(settings, path), ast.parse(path.read_text(encoding="utf-8"))


def in_package(module: str, package: str) -> bool:
    return module == package or module.startswith(package + ".")


def imports(tree: ast.Module) -> Iterator[tuple[int, str, list[str]]]:
    """(line, imported module, imported names) for every import statement."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield node.lineno, alias.name, []
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            yield node.lineno, node.module, [alias.name for alias in node.names]


def where(settings: Settings, path: Path, line: int) -> str:
    return f"{path.relative_to(settings.root).as_posix()}:{line}"


CLOCK_CALLS = {
    ("datetime", "now"),
    ("datetime", "utcnow"),
    ("datetime", "today"),
    ("date", "today"),
    ("time", "time"),
    ("time", "time_ns"),
    ("time", "localtime"),
    ("time", "gmtime"),
}
RANDOM_MODULES = {"random", "secrets"}
RANDOM_CALLS = {("uuid", "uuid1"), ("uuid", "uuid4"), ("os", "urandom")}


def _attribute_pair(node: ast.AST) -> tuple[str, str] | None:
    if isinstance(node, ast.Attribute):
        base = node.value
        if isinstance(base, ast.Name):
            return base.id, node.attr
        if isinstance(base, ast.Attribute):
            return base.attr, node.attr
    return None


def clock_and_randomness(root: Path) -> list[str]:
    """INV-008: time and randomness only through the Clock port and an injected source."""
    settings = load_settings(root)
    violations: list[str] = []
    for path, module, tree in source_files(settings):
        clock_ok = module in settings.clock_modules
        random_ok = module in settings.random_modules
        for line, imported, names in imports(tree):
            top = imported.split(".")[0]
            if top in RANDOM_MODULES and not random_ok:
                violations.append(f"{where(settings, path, line)}: imports {imported} (INV-008)")
            for name in names:
                if (imported, name) in CLOCK_CALLS and not clock_ok:
                    violations.append(
                        f"{where(settings, path, line)}: imports {imported}.{name} (INV-008)"
                    )
                if (imported, name) in RANDOM_CALLS and not random_ok:
                    violations.append(
                        f"{where(settings, path, line)}: imports {imported}.{name} (INV-008)"
                    )
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                pair = _attribute_pair(node.func)
                if pair in CLOCK_CALLS and not clock_ok:
                    violations.append(
                        f"{where(settings, path, node.lineno)}: calls {pair[0]}.{pair[1]}() (INV-008)"
                    )
                if pair in RANDOM_CALLS and not random_ok:
                    violations.append(
                        f"{where(settings, path, node.lineno)}: calls {pair[0]}.{pair[1]}() (INV-008)"
                    )
    return violations


IO_MODULES = {
    "subprocess",
    "socket",
    "urllib",
    "http",
    "ssl",
    "ftplib",
    "smtplib",
    "imaplib",
    "poplib",
    "telnetlib",
    "requests",
    "httpx",
    "aiohttp",
    "websockets",
    "asyncio.subprocess",
}


def io_only_in_adapters(root: Path) -> list[str]:
    """INV-007, INV-012: processes and network only in the adapter package."""
    settings = load_settings(root)
    violations: list[str] = []
    for path, module, tree in source_files(settings):
        if in_package(module, settings.adapter_package):
            continue
        for line, imported, _ in imports(tree):
            if imported in IO_MODULES or imported.split(".")[0] in IO_MODULES:
                violations.append(
                    f"{where(settings, path, line)}: imports {imported} outside {settings.adapter_package} (INV-007)"
                )
    return violations


def llm_sdks_only_in_adapters(root: Path) -> list[str]:
    """INV-009: LLM SDKs only in adapters; everything else uses the ModelRunner port."""
    settings = load_settings(root)
    violations: list[str] = []
    for path, module, tree in source_files(settings):
        if in_package(module, settings.adapter_package):
            continue
        for line, imported, _ in imports(tree):
            if any(in_package(imported, sdk) for sdk in settings.llm_packages):
                violations.append(
                    f"{where(settings, path, line)}: imports LLM SDK {imported}; use the ModelRunner port (INV-009)"
                )
    return violations


def domain_is_stdlib_only(root: Path) -> list[str]:
    """INV-007: the domain layer imports only the standard library and itself."""
    settings = load_settings(root)
    domain = f"{settings.package}.domain"
    violations: list[str] = []
    for path, module, tree in source_files(settings):
        if not in_package(module, domain):
            continue
        for line, imported, _ in imports(tree):
            top = imported.split(".")[0]
            if (
                in_package(imported, domain)
                or top in sys.stdlib_module_names
                or top == "__future__"
            ):
                continue
            violations.append(f"{where(settings, path, line)}: domain imports {imported} (INV-007)")
    return violations


def prompts_only_in_prompts_dir(root: Path) -> list[str]:
    """INV-013: prompt files live only in the prompts directory and carry versioned front matter.

    The only other non-code files allowed in the package are JSON Schemas in `schemas_dir`.
    """
    settings = load_settings(root)
    violations: list[str] = []
    for path in repository_files(settings.root, settings.src_dir):
        if (
            path.suffix == ".py"
            or path.name in ("py.typed", ".gitkeep")
            or "__pycache__" in path.parts
        ):
            continue
        if (
            path.suffix == ".json"
            and settings.schemas_dir is not None
            and settings.schemas_dir in path.parents
        ):
            continue
        if settings.prompts_dir not in path.parents:
            violations.append(
                f"{where(settings, path, 1)}: non-code file outside {settings.prompts_dir.relative_to(root)} (INV-013)"
            )
        elif path.suffix == ".md":
            head = path.read_text(encoding="utf-8").split("---")
            front = head[1] if len(head) >= 3 else ""
            for key in ("name", "version", "inputs", "output_schema"):
                if not re.search(rf"(?m)^{key}:", front):
                    violations.append(
                        f"{where(settings, path, 1)}: prompt front matter lacks '{key}' (INV-013)"
                    )
    return violations


def _interfaces(root: Path) -> dict[str, list[str]]:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "harness"))
    try:
        import common  # type: ignore[import-not-found]

        return dict(common.load_specs(root).interfaces)
    finally:
        sys.path.pop(0)


def acceptance_tests_use_public_interface(root: Path) -> list[str]:
    """Specs convention: acceptance tests import only the area's test-facing interface."""
    settings = load_settings(root)
    interfaces = _interfaces(root)
    testing = f"{settings.package}.testing"
    violations: list[str] = []
    base = root / "tests/acceptance"
    for path in sorted(base.rglob("*.py")) if base.exists() else []:
        area = (
            path.relative_to(base).parts[0].upper() if len(path.relative_to(base).parts) > 1 else ""
        )
        allowed = interfaces.get(area, [])
        modules = {entry.split(" ")[0] for entry in allowed}
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for line, imported, names in imports(tree):
            top = imported.split(".")[0]
            if top in sys.stdlib_module_names or top in ("pytest", "__future__"):
                continue
            if in_package(imported, testing) or imported in modules:
                continue
            if names and all(f"{imported}.{name}" in modules for name in names):
                continue
            violations.append(
                f"{path.relative_to(root).as_posix()}:{line}: imports {imported}"
                f"{' (' + ', '.join(names) + ')' if names else ''}, not in the test-facing interface of area {area or '?'}"
            )
    return violations


def _docstring_nodes(tree: ast.Module) -> set[int]:
    found: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            body = node.body
            if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
                found.add(id(body[0].value))
    return found


def no_copy_literals_outside_copy(root: Path) -> list[str]:
    """Copy catalogue: user-facing text lives in configuration, not in code.

    Heuristic: a string constant (not a docstring) containing one of the characters in
    `copy_letters` (for example the letters with diacritics of the product's language), in a
    module outside `copy_modules`. Text without those letters is not detected. An empty
    `copy_letters` turns the rule off.
    """
    settings = load_settings(root)
    violations: list[str] = []
    if not settings.copy_letters:
        return violations
    letters = re.compile(f"[{re.escape(settings.copy_letters)}]", re.IGNORECASE)
    for path, module, tree in source_files(settings):
        if any(in_package(module, allowed) for allowed in settings.copy_modules):
            continue
        docstrings = _docstring_nodes(tree)
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Constant)
                and isinstance(node.value, str)
                and id(node) not in docstrings
                and letters.search(node.value)
            ):
                violations.append(
                    f"{where(settings, path, node.lineno)}: user-facing text {node.value[:30]!r} belongs "
                    "in the copy catalogue (copy catalogue)"
                )
    return violations


def module_size_limit(root: Path) -> list[str]:
    """Small modules: no module over `max_module_lines` lines unless listed with a reason."""
    settings = load_settings(root)
    exceptions = dict(settings.module_size_exceptions)
    violations: list[str] = []
    for path, module, _ in source_files(settings):
        lines = len(path.read_text(encoding="utf-8").splitlines())
        if lines > settings.max_module_lines and module not in exceptions:
            violations.append(
                f"{where(settings, path, 1)}: {lines} lines, limit {settings.max_module_lines}; split "
                "it or list it in module_size_exceptions with an ADR (module size)"
            )
    return violations
