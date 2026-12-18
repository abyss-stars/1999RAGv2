from typing import Protocol

from rag1999.domain.samples import Sample


class SampleStore(Protocol):
    def count(self) -> int: ...
    def search(self, literal: str) -> list[Sample]: ...
