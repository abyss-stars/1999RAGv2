"""Read only the two verified Chinese pilot chapters. No network access."""

import hashlib
import re
from pathlib import Path

from rag1999.domain.records import Document, Entry

SOURCE_REV = "f6e18439f0aae81d74c3d9a8a9a80b7bcae53c08"
SOURCES = {
    "101": (
        "156c8b5deee5d0e0f918494b1cd2b391a474a5b1943b4a942e18c74fa7d5666c",
        16,
        23,
        "1.0",
        True,
        "metadata",
    ),
    "313": (
        "aa46ce7d07300ca4f26af06067119bee00e7078ebc507292da123694c26a6c7d",
        6,
        2,
        "4.0",
        False,
        "mainline_attached",
    ),
}


def parse(raw: str) -> tuple[list[Entry], list[str]]:
    rows, issues = [], []
    episode = section = ""
    branches: dict[int, str] = {}
    choices: dict[str, int] = {}
    nav = False
    for n, line in enumerate(raw.splitlines(), 1):
        s = line.strip()
        if s.startswith("<!-- reading-navigation:"):
            nav = ":start" in s
            continue
        if not s or nav or s == "---":
            continue
        if m := re.fullmatch(r'<a id="episode-(\d+)"></a>', s):
            episode = m[1]
            section = ""
            branches.clear()
            continue
        if not episode or s.startswith("## " + episode + " "):
            continue
        if m := re.match(r"### .*?· `script (\d+)", s):
            section = "script " + m[1]
            branches.clear()
            continue
        if s.startswith("### 小径"):
            section = "trail"
            branches.clear()
            continue
        if s.startswith("- 元素："):
            section = "trail " + s.split("：", 1)[1].strip("`")
            continue
        if s.startswith("- 操作："):
            continue
        depth = len(line) - len(line.lstrip())
        branches = {k: v for k, v in branches.items() if k < depth}
        speaker = ""
        if s.startswith("- **选项：**"):
            parent = "/".join([episode, section, *branches.values()])
            choices[parent] = choices.get(parent, 0) + 1
            branches[depth] = str(choices[parent])
            kind, body = "choice", s.removeprefix("- **选项：**").strip()
        elif m := re.fullmatch(r"(?:- )?\*\*(.+?)\*\*：(.*)", s):
            kind, speaker, body = "dialogue", m[1], m[2]
        elif m := re.fullmatch(r"> \*\*(标题卡|副标题)：\*\* (.*)", s):
            kind, body = ("title_card" if m[1] == "标题卡" else "subtitle"), m[2]
        elif s.startswith("- 说明："):
            kind, body = "description", s.removeprefix("- 说明：")
        elif s.startswith(("#", "<", ">", "- ", "**")):
            issues.append(f"line {n}: unsupported markup")
            continue
        else:
            kind, body = "narration", line
        if not body:
            issues.append(f"line {n}: empty body")
            continue
        rows.append(
            Entry(
                episode,
                section,
                "/".join(branches.values()),
                n,
                kind,
                speaker,
                re.sub(r"<br\s*/?>", "\n", body),
            )
        )
    return rows, issues


def read_chapters(root: Path) -> list[Document]:
    docs = []
    for key, (digest, episodes, trails, version, confirmed, basis) in SOURCES.items():
        files = list(root.glob(key + "-*.md"))
        if len(files) != 1:
            raise ValueError(f"{key}: expected exactly one source file")
        data = files[0].read_bytes().replace(b"\r\n", b"\n")
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError(f"{key}: unexpected source, expected {SOURCE_REV}")
        raw = data.decode("utf8")
        rows, issues = parse(raw)
        if issues or len({r.unit for r in rows}) != episodes or raw.count("### 小径") != trails:
            raise ValueError(f"{key}: failed coverage check: {issues}")
        docs.append(
            Document(
                key,
                raw.splitlines()[0].split(" · ")[1],
                "mainline",
                version,
                confirmed,
                basis,
                digest,
                tuple(rows),
            )
        )
    return docs
