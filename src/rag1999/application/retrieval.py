import json
from collections import Counter
from dataclasses import dataclass
from hashlib import sha256

from rag1999.domain.literal import make_cursor, read_cursor, spans
from rag1999.domain.records import Record
from rag1999.domain.scope import Scope
from rag1999.ports.library import Library


@dataclass
class Hit:
    record: Record
    start: int
    end: int


@dataclass
class Result:
    release: str
    hits: list[Hit]
    total: int
    entries: int
    excluded: dict[str, int]
    cursor: str | None


@dataclass
class Context:
    release: str
    status: str
    target: Hit | None
    rows: list[Record]


class Retrieval:
    def __init__(self, library: Library):
        self.library = library

    def catalog(self):
        release, rows = self.library.snapshot()
        docs = {
            r.document: {
                "key": r.document,
                "title": r.title,
                "category": r.category,
                "version": r.version,
                "confirmed": r.confirmed,
                "basis": r.basis,
            }
            for r in rows
        }
        return {
            "release": release,
            "documents": list(docs.values()),
            "kinds": sorted({r.entry.kind for r in rows}),
        }

    def allowed(self, scope: Scope, release: str | None = None):
        current, rows = self.library.snapshot()
        if release is not None and current != release:
            raise RuntimeError("资料已更新，请重新检索")
        for requested, available in (
            (
                scope.versions or ((scope.through,) if scope.through else ()),
                {r.version for r in rows},
            ),
            (scope.categories, {r.category for r in rows}),
            (scope.kinds, {r.entry.kind for r in rows}),
        ):
            if requested and not set(requested) <= available:
                raise ValueError("检索条件不在当前目录中")
        allowed = []
        excluded = Counter()
        for r in rows:
            reason = scope.exclude(r.version, r.confirmed, r.category, r.entry.kind)
            if reason:
                excluded[reason] += 1
            else:
                allowed.append(r)
        return current, allowed, dict(excluded)

    def search(
        self,
        q: str,
        scope: Scope,
        limit: int | None = None,
        cursor: str | None = None,
        release: str | None = None,
    ) -> Result:
        if not q.strip():
            raise ValueError("请输入检索内容")
        current, rows, excluded = self.allowed(scope, release)
        fingerprint = sha256(
            json.dumps([current, vars(scope), q], sort_keys=True).encode()
        ).hexdigest()
        offset = read_cursor(cursor, fingerprint) if cursor is not None else 0
        hits = [Hit(row, a, b) for row in rows for a, b in spans(row.entry.body, q)]
        if cursor is not None and offset >= len(hits):
            raise ValueError("游标越界")
        stop = offset + limit if limit else len(hits)
        more = make_cursor(stop, fingerprint) if stop < len(hits) else None
        return Result(
            current,
            hits[offset:stop],
            len(hits),
            len({h.record.atom for h in hits}),
            excluded,
            more,
        )

    def context(
        self, scope: Scope, atom: str, revision: str, start: int, end: int, full: bool
    ) -> Context:
        release, rows, _ = self.allowed(scope)
        row = next((r for r in rows if r.atom == atom), None)
        if not row:
            return Context(release, "unavailable", None, [])
        if row.revision != revision:
            return Context(release, "revised", None, [])
        if not 0 <= start < end <= len(row.entry.body):
            raise ValueError("引用偏移无效")
        nearby = [
            r for r in rows if r.document == row.document and r.entry.group == row.entry.group
        ]
        i = nearby.index(row)
        return Context(
            release,
            "current",
            Hit(row, start, end),
            nearby if full else nearby[max(i - 3, 0) : i + 4],
        )
