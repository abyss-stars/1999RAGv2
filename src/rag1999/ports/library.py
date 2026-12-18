from typing import Protocol

from rag1999.domain.records import Record


class Library(Protocol):
    def snapshot(self) -> tuple[str, list[Record]]: ...

    def report(self, release: str) -> dict: ...
