from dataclasses import dataclass


@dataclass(frozen=True)
class Entry:
    unit: str
    section: str
    branch: str
    line: int
    kind: str
    speaker: str
    body: str

    @property
    def group(self):
        return self.unit, self.section, self.branch

    @property
    def content(self):
        return self.kind, self.speaker, self.body


@dataclass(frozen=True)
class Document:
    key: str
    title: str
    category: str
    version: str
    confirmed: bool
    basis: str
    digest: str
    entries: tuple[Entry, ...]


@dataclass(frozen=True)
class Record:
    document: str
    title: str
    category: str
    version: str
    confirmed: bool
    basis: str
    entry: Entry
    atom: str
    revision: str
