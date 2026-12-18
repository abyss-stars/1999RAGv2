"""Scope filtering; through is inclusive, and inferred versions are allowed only without a version restriction."""

from __future__ import annotations

import re
from dataclasses import dataclass

_VERSION_RE = re.compile(r"(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)")


def _version_key(version: str, field: str) -> tuple[int, int]:
    if not isinstance(version, str) or _VERSION_RE.fullmatch(version) is None:
        raise ValueError(f"{field} must be X.Y numeric without leading zeros")
    major, minor = version.split(".")
    return int(major), int(minor)


def _validate_members(values: tuple[str, ...] | None, field: str) -> None:
    if values is None:
        return
    if not values:
        raise ValueError(f"{field} must not be empty when provided")
    for value in values:
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{field} members must be non-empty strings")


@dataclass(frozen=True)
class Scope:
    through: str | None = None
    versions: tuple[str, ...] | None = None
    categories: tuple[str, ...] | None = None
    kinds: tuple[str, ...] | None = None

    def __post_init__(self) -> None:
        if self.through is not None:
            _version_key(self.through, "through")
        if self.versions is not None:
            if not self.versions:
                raise ValueError("versions must not be empty when provided")
            for version in self.versions:
                _version_key(version, "versions")
        if self.through is not None and self.versions is not None:
            raise ValueError("through and versions are mutually exclusive")
        _validate_members(self.categories, "categories")
        _validate_members(self.kinds, "kinds")

    def exclude(
        self,
        version: str | None,
        confirmed: bool,
        category: str,
        kind: str,
    ) -> str | None:
        if self.kinds is not None and kind not in self.kinds:
            return "kind"
        if self.categories is not None and category not in self.categories:
            return "category"
        if self.through is None and self.versions is None:
            return None
        if not confirmed:
            return "inferred"
        if version is None:
            return "version"
        try:
            candidate = _version_key(version, "version")
        except ValueError:
            return "version"
        if self.through is not None:
            if candidate > _version_key(self.through, "through"):
                return "version"
            return None
        assert self.versions is not None
        if candidate not in {_version_key(v, "versions") for v in self.versions}:
            return "version"
        return None
