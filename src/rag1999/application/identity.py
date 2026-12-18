"""Align within a single source branch. Never guess across ambiguous edits."""

from collections import Counter, defaultdict
from difflib import SequenceMatcher
from uuid import uuid4

from rag1999.domain.records import Document, Record


def align(doc: Document, previous: list[Record]) -> list[Record]:
    old = defaultdict(list)
    new = defaultdict(list)
    for row in previous:
        if row.document == doc.key:
            old[row.entry.group].append(row)
    for entry in doc.entries:
        new[entry.group].append(entry)
    result = []
    for group, entries in new.items():
        before = old[group]
        a = [r.entry.content for r in before]
        b = [e.content for e in entries]
        ca, cb = Counter(a), Counter(b)
        links = {}
        for tag, i, j, k, l in SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
            if tag == "equal":
                for x, y in zip(range(i, j), range(k, l)):
                    if a == b or ca[a[x]] == cb[a[x]] == 1:
                        links[y] = before[x]
            elif (
                tag == "replace"
                and j - i == l - k == 1
                and a[i][:2] == b[k][:2]
                and ca[a[i]] == cb[b[k]] == 1
                and not cb[a[i]]
                and not ca[b[k]]
            ):
                links[k] = before[i]
        for idx, e in enumerate(entries):
            prior = links.get(idx)
            atom = prior.atom if prior else uuid4().hex
            revision = prior.revision if prior and prior.entry.content == e.content else uuid4().hex
            result.append(
                Record(
                    doc.key,
                    doc.title,
                    doc.category,
                    doc.version,
                    doc.confirmed,
                    doc.basis,
                    e,
                    atom,
                    revision,
                )
            )
    return sorted(result, key=lambda r: r.entry.line)
