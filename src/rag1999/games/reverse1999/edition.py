"""Immutable CN reading edition. Physical line numbers are source coordinates."""

import json
import re
from collections import Counter
from hashlib import sha256
from pathlib import Path

from rag1999.domain.records import Document, Entry

COMMIT = "fc630e6dd5421247a86d72eb2d68dd456ed7fea0"
ROOT = "readable/story_reader_linked/zh-CN"
LEGACY = "ce9f404a467120957f1c8b555f62cc94097ad0815c672b0e1417da117db12027"
VERIFIED = {"109": "2.6", "111": "3.0", "112": "3.3", "113": "3.7", "114": "4.0"}


def checked(path, digest):
    data = path.read_bytes()
    if sha256(data).hexdigest() != digest:
        raise ValueError(f"Checksum mismatch: {path.name}")
    return data.decode("utf8")


def version(key, category, title, metadata):
    prior = metadata.get(key, {})
    if (
        prior.get("version")
        and prior.get("category") == category
        and prior.get("name_zh_CN_archive") == title
    ):
        return prior["version"], True, "f6e18439:metadata"
    if category == "mainline":
        if key in VERIFIED:
            return VERIFIED[key], True, "verified_table:2026-09-26"
        if key == "313":
            return "4.0", False, "mainline_attached"
    if (
        category in ("activity", "character", "anecdote")
        and len(key) >= 3
        and "10" <= key[:2] <= "41"
    ):
        return key[0] + "." + key[1], False, "number_candidate"
    return "unknown", False, "not_applicable"


def parse(text, episodes):
    unit = section = branch = ""
    variant = False
    for n, line in enumerate(text.splitlines(), 1):
        s = line.strip()
        if m := re.match(r"^## (\d+) · (.+)", s):
            unit = m[1]
            branch = ""
            section = "body"
            status = episodes[unit]["status"]
            yield Entry(
                unit,
                "heading",
                "",
                n,
                "unit_title" if status in ("legacy", "reader") else status,
                "",
                m[2],
            )
            continue
        if not unit or not s or s in ("***", "---", "<details>", "</details>"):
            continue
        if s.startswith("<!-- reading-navigation:start"):
            break
        if s.startswith("<!-- client-body:"):
            variant = ":start" in s
            section = "variant" if variant else "body"
            branch = ""
            continue
        if s.startswith(
            ("<a id=", "<!--", "<summary>", "- 元素：", "- 操作：", "> **操作：**", "[Image](")
        ):
            continue
        if s.startswith("### 小径 · "):
            section = f"trail:{n}"
            branch = ""
            yield Entry(unit, section, "", n, "trail_title", "", s[9:].strip())
            continue
        if s.startswith("### 段落 "):
            section = ("variant:" if variant else "") + s[4:]
            branch = ""
            continue
        if (
            status in ("group", "missing", "combat")
            and not variant
            and section == "body"
            and (not s.startswith("> ") or s.startswith(("> 来源未提供", "> 本节为分组")))
        ):
            continue
        speaker = ""
        kind = "narration"
        body = s
        if m := re.match(r"(?:> |- )?\*\*选项\s*(\d*)：\*\*\s*(.*)", s):
            branch = f"choice:{n}"
            kind, body = "choice", m[2] or s
        elif m := re.fullmatch(r"(?:- )?\*\*([^*]+?)(?::\*\*|\*\*：)\s*(.+)", s):
            speaker, body = m.groups()
            kind = "dialogue"
        elif s.startswith("> "):
            body = re.sub(r"^> (?:\*\*(?:说明|副标题|标题卡)：\*\*\s*)?", "", s)
            kind = "caption"
        elif s.startswith("#"):
            kind = "heading"
            branch = ""
        elif s in ("COMBAT:", "**COMBAT ONLY**"):
            kind = "combat"
        if variant:
            kind = "variant"
        elif section.startswith("trail:"):
            kind = "trail"
        yield Entry(unit, section, branch, n, kind, speaker, body or s)


class Edition:
    def __init__(self, base: Path):
        self.base = base
        lock = json.loads((base / "m2.lock.json").read_bytes())
        if lock["commit"] != COMMIT or lock["manifest"] != f"baselines/{COMMIT}/m2.json":
            raise ValueError("Unexpected edition")
        raw=checked(base / lock["manifest"], lock["sha256"])
        if sha256(raw.replace("\r\n","\n").encode()).hexdigest() != (
            "acde1e7e4d172e575017cb5b75b5642da726679a0117804623e8a283ee990c46"
        ):
            raise ValueError("Unapproved manifest")
        self.index = json.loads(raw)
        if self.index["commit"] != COMMIT:
            raise ValueError("Unexpected manifest")
        self.root = base / "snapshots" / COMMIT / ROOT
        self.report = {}

    def read(self):
        index = self.index
        checked(self.root / "README.md", index["index"])
        if {p.relative_to(self.root).as_posix() for p in self.root.rglob("*.md")} != {
            "README.md",
            *(c["path"] for c in index["chapters"].values()),
        }:
            raise ValueError("Unexpected directory contents")
        legacy = self.base / "legacy-metadata.json"
        meta = {str(x["chapter_id"]): x for x in json.loads(checked(legacy, LEGACY))["chapters"]}
        docs = []
        seen = []
        counts = {}
        for key, c in index["chapters"].items():
            path = c["path"]
            cat = path.split("/")[0]
            text = checked(self.root / path, c["sha256"])
            rows = tuple(parse(text, index["episodes"]))
            units = list(dict.fromkeys(r.unit for r in rows))
            trails = sum(r.kind == "trail_title" for r in rows)
            if (
                text.splitlines()[0] != f"# {key} · {c['title']}"
                or units != c["episodes"]
                or trails != c["trails"]
                or any(index["episodes"][u]["chapter"] != key for u in units)
            ):
                raise ValueError(f"Chapter mismatch: {key}")
            seen.extend(units)
            totals = counts.setdefault(cat, [0, 0, 0])
            for i, value in enumerate((1, len(units), trails)):
                totals[i] += value
            ver = version(key, cat, c["title"], meta)
            docs.append(Document(key, c["title"], cat, *ver, c["sha256"], rows))
            self.report[key] = {
                "category": cat,
                "version": ver[0],
                "confirmed": ver[1],
                "basis": ver[2],
                "units": len(units),
                "trails": trails,
                "rows": len(rows),
                "sha256": c["sha256"],
                "path": path,
                "variants": text.count("<!-- client-body:start -->"),
                "differences": [],
            }
        if (
            len(set(seen)) != len(seen)
            or set(seen) != index["episodes"].keys()
            or counts != index["counts"]
        ):
            raise ValueError("Edition coverage mismatch")
        self.statuses = dict(Counter(x["status"] for x in index["episodes"].values()))
        self.statuses["variants"] = sum(c["variants"] for c in self.report.values())
        return docs
