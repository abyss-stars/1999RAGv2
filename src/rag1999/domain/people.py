"""Evidence-bound local decisions; ambiguous labels never imply interaction."""

import re
from collections import defaultdict
from dataclasses import asdict, dataclass
from hashlib import sha256


@dataclass(frozen=True)
class Decision:
    document: str
    line: int
    digest: str
    speaker: str
    identity: str
    alias: str
    reason: str


def replay(docs, decisions):
    catalog = {d.key: d for d in docs}
    results = []
    for data in decisions:
        rule = Decision(**data)
        if not all(x.strip() for x in (rule.reason, rule.identity, rule.speaker)) or rule.line < 1:
            raise ValueError("Missing identity evidence")
        doc = catalog.get(rule.document)
        valid = (
            doc
            and doc.digest == rule.digest
            and any(
                e.line == rule.line
                and e.speaker == rule.speaker
                and (not rule.alias or rule.alias in e.body)
                for e in doc.entries
            )
        )
        results.append({**asdict(rule), "review": not valid})
    groups = defaultdict(set)
    for r in results:
        groups[r["document"], r["speaker"]].add(r["identity"])
    for r in results:
        if len(groups[r["document"], r["speaker"]]) > 1:
            r["review"] = True
    return results


def ambiguous(s):
    return bool(
        re.search(
            r"[?？]|匿名|未知|不明|神秘人|陌生人|众人|路人|^(男|女|男孩|女孩|男人|女人|守卫|士兵|记者|医生|孩子|店员|警察|老人|旁白)[甲乙丙丁A-Z\d]*$",
            s,
        )
    )


def identity(speaker, document):
    key = f"{document}:{speaker}" if ambiguous(speaker) else speaker
    return sha256(key.encode()).hexdigest()[:24]


class People:
    def __init__(self, rows, decisions):
        evidence = {(r.document, r.entry.line) for r in rows} if decisions else set()
        self.names = {}
        self.aliases = defaultdict(set)
        self.appearances = defaultdict(list)
        self.basis = {}
        mapping = {}
        for rule in decisions:
            if rule["review"] or (rule["document"], rule["line"]) not in evidence:
                continue
            key = rule["identity"]
            mapping[rule["document"], rule["speaker"]] = key
            self.basis[key] = f"{rule['document']} L{rule['line']} · {rule['reason']}"
            if rule["alias"]:
                self.aliases[key].add(rule["alias"])
        for r in rows:
            s = r.entry.speaker
            if not s:
                continue
            key = mapping.get((r.document, s)) or identity(s, r.document)
            self.names.setdefault(key, s)
            self.appearances[key].append(r)
            self.basis.setdefault(key, f"署名 · {r.document} L{r.entry.line}")
        owners = defaultdict(set)
        for k, s in self.names.items():
            owners[s].add(k)
            for a in self.aliases[k]:
                owners[a].add(k)
        self.owners = owners

    def candidates(self, name):
        needle = name.casefold()
        keys = [
            k
            for k, s in self.names.items()
            if any(needle in n.casefold() for n in (s, *self.aliases[k]))
        ]
        keys.sort(key=lambda k: (self.names[k] != name, -len(self.appearances[k]), k))
        return [
            {
                "id": k,
                "name": self.names[k],
                "aliases": sorted(self.aliases[k]),
                "count": len(self.appearances[k]),
                "basis": self.basis[k],
            }
            for k in keys[:100]
        ]

    def related(self, mode, person, other):
        if person not in self.names or other not in self.names or other == person:
            raise ValueError("请选择两位不同的范围内人物")
        if mode == "mention":
            names = [
                n
                for n in [self.names[other], *sorted(self.aliases[other])]
                if len(self.owners[n]) == 1 and not ambiguous(n)
            ]
            for a in self.appearances[person]:
                for n in names:
                    pattern = (
                        r"(?<![A-Za-z0-9])" + re.escape(n) + r"(?![A-Za-z0-9])"
                        if n.isascii()
                        else re.escape(n)
                    )
                    if m := re.search(pattern, a.entry.body):
                        yield a, m.start(), m.end(), None
                        break
            return

        def group(r):
            return (r.document, r.entry.unit if mode == "unit" else "")

        targets = {}
        for b in self.appearances[other]:
            targets.setdefault(group(b), b)
        for a in self.appearances[person]:
            if b := targets.pop(group(a), None):
                yield a, 0, len(a.entry.body), b
