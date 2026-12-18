from collections import Counter
from dataclasses import dataclass
from threading import Lock

from rag1999.application.retrieval import Retrieval
from rag1999.domain.matching import match, normalize, project
from rag1999.domain.people import People
from rag1999.domain.records import Record
from rag1999.domain.scope import Scope

SUPPLEMENTS = {"profile": "档案", "story": "人物故事", "item": "单品", "voice": "语音"}


@dataclass
class Finding:
    record: Record
    start: int
    end: int
    related: Record | None


@dataclass
class Findings:
    total: int
    hits: list[Finding]
    release: str
    mode: str
    excluded: dict[str, int]


class Explorer:
    def __init__(self, service: Retrieval):
        self.service = service
        self.lock = Lock()
        self.index = None

    def coverage(self):
        key, rows = self.service.library.snapshot()
        info = self.service.library.report(key)
        cats = {r.document: r.category for r in rows if r.document != "demo"}
        return {
            "release": key,
            "counts": dict(Counter(cats.values())),
            "missing": [v for k, v in SUPPLEMENTS.items() if k not in cats.values()],
            "statuses": info.get("statuses", {}),
            "source": info.get("source", "演示或试读"),
            "chapters": info.get("chapters", {}),
            "review": sum(d["review"] for d in info.get("decisions", [])),
            "expected_supplements": None,
        }

    def read(self, scope, document, unit, release):
        _, rows, _ = self.service.allowed(scope, release)
        return [r for r in rows if r.document == document and (not unit or r.entry.unit == unit)]

    def subset(self, scope, document, release):
        key, rows, excluded = self.service.allowed(scope, release)
        if document:
            rows = [r for r in rows if r.document == document]
        if not scope.kinds:
            excluded["variant"] = sum(r.entry.kind == "variant" for r in rows)
            rows = [r for r in rows if r.entry.kind != "variant"]
        return key, rows, excluded

    def people(self, key, rows):
        return People(rows, self.service.library.report(key).get("decisions", []))

    def candidates(self, scope, document, release, name):
        key, rows, _ = self.subset(scope, document, release)
        return self.people(key, rows).candidates(name)

    def projections(self, key):
        with self.lock:
            if self.index is None or self.index[0] != key:
                active, rows = self.service.library.snapshot()
                if active != key:
                    raise RuntimeError("资料已更新")
                self.index = (key, {r.atom: normalize(r.entry.body) for r in rows})
            return self.index[1]

    def search(self, scope: Scope, document, release, mode, q, person, other, offset):
        key, rows, excluded = self.subset(scope, document, release)
        terms = q.split()
        normalized = [normalize(t) for t in terms]
        if (
            (not terms and mode in {"all", "any", "fuzzy"})
            or not all(normalized)
            or len(terms) > 12
        ):
            raise ValueError("请输入 1 至 12 个有效关键词")
        if person or mode in {"speaker", "unit", "chapter", "mention"}:
            people = self.people(key, rows)
            if not person:
                raise ValueError("请选择人物")
            rows = people.appearances.get(person, [])
            if terms and mode in {"unit", "chapter", "mention"}:
                people.appearances[person] = [
                    r for r in rows if all(t in normalize(r.entry.body) for t in normalized)
                ]
        if mode in {"unit", "chapter", "mention"}:
            matches = people.related(mode, person, other)
        elif mode == "speaker" and not terms:
            matches = ((r, 0, len(r.entry.body), None) for r in rows)
        else:
            index = self.projections(key)
            matches = keyword(rows, index, terms, normalized, "all" if mode == "speaker" else mode)
        page = []
        total = 0
        for item in matches:
            if offset <= total < offset + 25:
                page.append(Finding(*item))
            total += 1
        return Findings(total, page, key, mode, excluded)


def keyword(rows, index, terms, normalized, mode):
    # One of k+1 disjoint parts must be intact after at most k edits.
    parts = []
    for t in normalized:
        n = 1 if len(t) < 3 else 2 if len(t) < 6 else 3
        parts.append([t[i * len(t) // n : (i + 1) * len(t) // n] for i in range(n)])
    for r in rows:
        text = index[r.atom]
        if mode == "all" and not all(t in text for t in normalized):
            continue
        if mode == "any" and not any(t in text for t in normalized):
            continue
        if mode == "fuzzy" and not all(any(piece in text for piece in group) for group in parts):
            continue
        for a, b in match(project(r.entry.body), terms, mode):
            yield r, a, b, None
