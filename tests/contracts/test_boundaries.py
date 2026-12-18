"""AST dependency-boundary contracts for the ``rag1999`` package."""

from __future__ import annotations

import ast
import sys
from dataclasses import dataclass
from pathlib import Path

import pytest

SRC_DIR = Path(__file__).resolve().parents[2] / "src"
PACKAGE_DIR = SRC_DIR / "rag1999"
STDLIB = frozenset(sys.stdlib_module_names) | {"__future__", "builtins"}
API_ALLOWED_INTERNAL = (
    "rag1999.bootstrap",
    "rag1999.settings",
    "rag1999.domain",
    "rag1999.ports",
    "rag1999.application",
)
API_FORBIDDEN_INTERNAL = ("rag1999.adapters", "rag1999.games")


@dataclass(frozen=True)
class ImportRef:
    line: int
    module: str
    error: str = ""


def _within(module: str, package: str) -> bool:
    return module == package or module.startswith(f"{package}.")


def _is_stdlib(module: str) -> bool:
    return module.split(".", 1)[0] in STDLIB


def _layer_for(filename: str) -> str | None:
    parts = Path(filename.replace("\\", "/")).parts
    if parts[:1] != ("rag1999",) or len(parts) < 3:
        return None
    if parts[1] in {"domain", "application", "ports"}:
        return parts[1]
    if parts[1:3] in (("entrypoints", "api"), ("entrypoints", "api.py")):
        return "entrypoints_api"
    return None


def _package_for(filename: str) -> str:
    return ".".join(Path(filename.replace("\\", "/")).parts[:-1])


def _resolve_from(node: ast.ImportFrom, package: str) -> str | None:
    if node.level == 0:
        return node.module or ""
    parts = package.split(".") if package else []
    up = node.level - 1
    if up >= len(parts):
        return None
    anchor = parts[: len(parts) - up]
    if node.module:
        anchor.extend(node.module.split("."))
    return ".".join(anchor)


def imported_modules(source: str, filename: str) -> list[ImportRef]:
    """Resolve every static import in *source* to absolute module paths."""
    tree = ast.parse(source, filename=filename)
    package = _package_for(filename)
    refs: list[ImportRef] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            refs.extend(ImportRef(node.lineno, alias.name) for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            base = _resolve_from(node, package)
            if base is None:
                refs.append(ImportRef(node.lineno, "", "relative import escapes top-level package"))
                continue
            for alias in node.names:
                target = (
                    base if alias.name == "*" else (f"{base}.{alias.name}" if base else alias.name)
                )
                refs.append(ImportRef(node.lineno, target))
    return refs


def _allowed(module: str, layer: str) -> bool:
    if _is_stdlib(module):
        return True
    if layer == "domain":
        return _within(module, "rag1999.domain")
    if layer == "application":
        return any(
            _within(module, package)
            for package in ("rag1999.domain", "rag1999.ports", "rag1999.application")
        )
    if layer == "ports":
        return any(_within(module, package) for package in ("rag1999.domain", "rag1999.ports"))
    if layer == "entrypoints_api":
        if any(_within(module, package) for package in API_FORBIDDEN_INTERNAL):
            return False
        if module == "rag1999" or module.startswith("rag1999."):
            return any(_within(module, package) for package in API_ALLOWED_INTERNAL)
        return True
    return True


def boundary_violations(source: str, filename: str) -> list[str]:
    layer = _layer_for(filename)
    if layer is None:
        return []
    violations: list[str] = []
    for ref in imported_modules(source, filename):
        if ref.error:
            violations.append(f"{filename}:{ref.line}: {ref.error}")
        elif not _allowed(ref.module, layer):
            violations.append(f"{filename}:{ref.line}: forbidden import '{ref.module}' in {layer}")
    return violations


@pytest.mark.parametrize(
    ("filename", "source"),
    [
        (
            "rag1999/domain/entity.py",
            ("from __future__ import annotations\n"
            "import json\n"
            "from pathlib import Path\n"
            "from rag1999.domain.value import Value\n"
            "from . import sibling\n"),
        ),
        (
            "rag1999/application/use_case.py",
            ("import json\n"
            "from rag1999.domain.entity import Entity\n"
            "from rag1999.ports.repository import Repository\n"
            "from rag1999.application.dto import DTO\n"
            "from .. import ports\n"
            "from . import dto\n"),
        ),
        (
            "rag1999/ports/repository.py",
            ("from typing import Protocol\n"
            "from rag1999.domain.entity import Entity\n"
            "from rag1999.ports.errors import PortError\n"
            "from .. import domain\n"
            "from . import errors\n"),
        ),
        (
            "rag1999/entrypoints/api/routes.py",
            ("import json\n"
            "from fastapi import APIRouter\n"
            "from pydantic import BaseModel\n"
            "from rag1999 import bootstrap, settings, domain, ports, application\n"
            "from rag1999.bootstrap import create_app\n"
            "from rag1999.settings import Settings\n"
            "from rag1999.domain.entity import Entity\n"
            "from rag1999.ports.repository import Repository\n"
            "from rag1999.application.use_case import UseCase\n"
            "from ... import bootstrap, settings, domain, ports, application\n"),
        ),
    ],
)
def test_allowed_dependency_samples(filename: str, source: str) -> None:
    assert boundary_violations(source, filename) == []


@pytest.mark.parametrize(
    "source",
    [
        "import sqlalchemy",
        "from sqlalchemy import Column",
        "from sqlalchemy.orm import Mapped",
        "def f():\n    from sqlalchemy import text\n",
    ],
)
def test_domain_rejects_sqlalchemy(source: str) -> None:
    violations = boundary_violations(source, "rag1999/domain/entity.py")
    assert violations
    assert any("sqlalchemy" in violation for violation in violations)


@pytest.mark.parametrize(
    ("filename", "source", "expected"),
    [
        ("rag1999/domain/entity.py", "from rag1999 import adapters", "rag1999.adapters"),
        ("rag1999/domain/entity.py", "from .. import adapters", "rag1999.adapters"),
        (
            "rag1999/domain/entity.py",
            "import rag1999.application.service",
            "rag1999.application",
        ),
        (
            "rag1999/application/use_case.py",
            "from rag1999.adapters import SqlRepo",
            "rag1999.adapters",
        ),
        ("rag1999/application/use_case.py", "import sqlalchemy", "sqlalchemy"),
        (
            "rag1999/application/use_case.py",
            "from rag1999.settings import Settings",
            "rag1999.settings",
        ),
        (
            "rag1999/ports/repository.py",
            "from rag1999.application import Service",
            "rag1999.application",
        ),
        ("rag1999/ports/repository.py", "import httpx", "httpx"),
        ("rag1999/ports/repository.py", "from rag1999.adapters import Db", "rag1999.adapters"),
        ("rag1999/entrypoints/api/routes.py", "from rag1999 import adapters", "rag1999.adapters"),
        ("rag1999/entrypoints/api/routes.py", "from rag1999 import games", "rag1999.games"),
        (
            "rag1999/entrypoints/api/routes.py",
            "from rag1999.adapters.sql import Repo",
            "rag1999.adapters",
        ),
        ("rag1999/entrypoints/api/routes.py", "from ... import adapters", "rag1999.adapters"),
        ("rag1999/entrypoints/api/routes.py", "from ...games import engine", "rag1999.games"),
        (
            "rag1999/entrypoints/api/routes.py",
            "from . import helper",
            "rag1999.entrypoints.api.helper",
        ),
        ("rag1999/domain/entity.py", "from ... import anything", "escapes top-level"),
    ],
)
def test_forbidden_dependency_samples(filename: str, source: str, expected: str) -> None:
    violations = boundary_violations(source, filename)
    assert violations
    assert any(expected in violation for violation in violations)


def test_repository_import_boundaries() -> None:
    assert PACKAGE_DIR.is_dir()
    violations: list[str] = []
    for path in sorted(PACKAGE_DIR.rglob("*.py")):
        rel = path.relative_to(SRC_DIR).as_posix()
        if _layer_for(rel) is not None:
            violations.extend(boundary_violations(path.read_text(encoding="utf-8"), rel))
    assert not violations, "\n".join(violations)


def test_single_file_api_cannot_bypass_ports():
    assert boundary_violations("from .. import adapters", "rag1999/entrypoints/api.py")
