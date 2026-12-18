from rag1999.domain.samples import Sample
from rag1999.ports.samples import SampleStore


class Archive:
    def __init__(self, store: SampleStore):
        self.store = store

    def count(self) -> int:
        return self.store.count()

    def search(self, query: str) -> list[Sample]:
        return self.store.search(query.strip())
