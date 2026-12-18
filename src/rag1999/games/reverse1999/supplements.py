"""Local, curated transcriptions only. No HTML scraping or network access."""

import json
import re
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from typing import Protocol

from rag1999.domain.records import Document, Entry

TYPES = {"profile", "story", "voice", "item"}


class Source(Protocol):
    def read(self) -> list[Document]: ...


def field(data, name):
    value = data.get(name)
    if not isinstance(value, str) or not value.strip() or "\x00" in value:
        raise ValueError(f"Invalid supplement field: {name}")
    return value


@dataclass
class Transcripts:
    root: Path

    def blocks(self, data):
        raise NotImplementedError

    def read(self):
        docs = []
        for path in sorted(self.root.glob("*.json")):
            raw = path.read_bytes()
            data = json.loads(raw)
            if not isinstance(data, dict) or data.get("origin") != "in_game":
                raise ValueError("Only in-game material can be imported")
            key = field(data, "id")
            category = field(data, "category")
            if not re.fullmatch(r"[A-Za-z0-9_-]+", key) or category not in TYPES:
                raise ValueError("Invalid supplement ID or category")
            doc = f"{self.prefix}-{key}"
            entries = []
            for i, block in self.blocks(data):
                speaker = field(block, "speaker") if "speaker" in block else ""
                entries.append(Entry(doc, category, "", i, category, speaker, field(block, "text")))
            if not entries:
                raise ValueError("Missing transcript")
            docs.append(
                Document(
                    doc,
                    field(data, "title"),
                    category,
                    "unknown",
                    False,
                    self.prefix + ":" + field(data, "reference"),
                    sha256(raw).hexdigest(),
                    tuple(entries),
                )
            )
        return docs


def records(data, name):
    rows = data.get(name)
    if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
        raise ValueError("Expected an array of objects")
    return enumerate(rows, 1)


class Wiki(Transcripts):
    prefix = "wiki"

    def blocks(self, data):
        for n, row in records(data, "blocks"):
            kind = field(row, "kind")
            if kind == "comment":
                continue
            if kind != "transcript":
                raise ValueError("Unverified wiki block")
            yield n, row


class Structured(Transcripts):
    prefix = "export"

    def blocks(self, data):
        for n, row in records(data, "entries"):
            if field(row, "kind") != "in_game":
                raise ValueError("Non-game export entry")
            yield n, row


def collect(sources: list[Source]):
    docs = [doc for source in sources for doc in source.read()]
    if len({doc.key for doc in docs}) != len(docs):
        raise ValueError("Duplicate source key")
    return docs


def read_supplements(root: Path):
    return collect([Wiki(root / "wiki"), Structured(root / "export")])
