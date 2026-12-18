import csv
import io
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from rag1999.application.demo import demo
from rag1999.application.identity import align
from rag1999.application.retrieval import Retrieval
from rag1999.domain.scope import Scope
from rag1999.entrypoints.api import app, retrieval
from rag1999.games.reverse1999.reader import parse, read_chapters


def doc(*texts):
    base = demo()
    return replace(
        base,
        entries=tuple(replace(base.entries[0], body=t, line=n + 1) for n, t in enumerate(texts)),
    )


class Memory:
    def __init__(self, d):
        self.rows = align(d, [])

    def snapshot(self):
        return "fixture", self.rows


def test_revision_relocation_and_ambiguous_identity():
    lib = Memory(doc("甲", "乙", "丙"))
    search = Retrieval(lib)
    target = lib.rows[1]

    def follow():
        return search.context(Scope(), target.atom, target.revision, 0, 1, False)

    lib.rows = align(doc("插入", "甲", "乙", "丙"), lib.rows)
    assert follow().target.record.entry.line == 3
    lib.rows = align(doc("插入", "甲", "修订", "丙"), lib.rows)
    assert follow().status == "revised"
    lib.rows = align(doc("插入", "甲", "丙"), lib.rows)
    assert follow().status == "unavailable"
    old = align(doc("相同", "相同"), [])
    assert old[0].atom != old[1].atom
    assert align(doc("相同"), old)[0].atom not in {r.atom for r in old}


def test_branch_parser():
    raw = """<a id="episode-12"></a>
## 12 · 测试
> **标题卡：** 合成
旁白内容
### 小径 · 测试
- 元素：T1
- **选项：** 左
  - **？？？**：左边
  - **选项：** 子
    - **甲**：子分支
- **选项：** 右
  - **？？？**：右边
> 未知标记"""
    rows, issues = parse(raw)
    assert issues == ["line 13: unsupported markup"]
    assert [r.kind for r in rows[:3]] == ["title_card", "narration", "choice"]
    assert rows[3].speaker == "？？？"
    assert [r.branch for r in rows[2:]] == ["1", "1", "1/1", "1/1", "2", "2"]
    r = Retrieval(Memory(replace(demo(), entries=tuple(rows))))
    h = r.search("左边", Scope()).hits[0]
    context = r.context(Scope(), h.record.atom, h.record.revision, 0, 2, True)
    assert [row.entry.body for row in context.rows] == ["左", "左边"]
    assert r.context(
        Scope(kinds=("dialogue",)), h.record.atom, h.record.revision, 0, 2, True
    ).rows == [h.record]


def test_bad_digest(tmp_path):
    (tmp_path / "101-sample.md").write_text("fake")
    with pytest.raises(ValueError, match="unexpected source"):
        read_chapters(tmp_path)


def test_versions():
    assert Scope(through="1.10").exclude("1.9", True, "a", "b") is None
    assert Scope(through="1.9").exclude("1.10", True, "a", "b") == "version"
    assert Scope().exclude("4.0", False, "a", "b") is None
    assert Scope(versions=("4.0",)).exclude("4.0", False, "a", "b") == "inferred"


@pytest.fixture
def client():
    service = Retrieval(Memory(doc("aaa", "aaa", "𠮷%_\n乙", "=danger")))
    app.dependency_overrides[retrieval] = lambda: service
    try:
        with TestClient(app) as c:
            yield c
    finally:
        app.dependency_overrides.clear()


@pytest.mark.parametrize(
    "args",
    [
        {"versions": ""},
        {"through": "1.10", "versions": "1.10"},
        {"categories": ""},
        {"kinds": "no"},
        {"through": "1.01"},
        {"q": " "},
        {"cursor": "invalid"},
    ],
)
def test_bad_filter(client, args):
    assert client.get("/api/search", params={"q": "a", **args}).status_code == 422


def test_search_export_context(client):
    params = {"q": "aa", "limit": 1}
    first = client.get("/api/search", params=params).json()
    assert (first["entries"], first["total"]) == (2, 4)
    more = {**params, "cursor": first["cursor"]}
    assert client.get("/api/search", params=more).json()["hits"][0]["start"] == 1
    assert client.get("/api/search", params={**more, "q": "a"}).status_code == 422
    assert client.get("/api/search", params={**more, "categories": "profile"}).status_code == 422
    assert client.get("/api/export?q=aa&fmt=csv&release=old").status_code == 409
    base = "/api/export?q=aa&release=fixture&fmt="
    data = client.get(base + "csv").content.decode("utf-8-sig")
    rows = list(csv.DictReader(io.StringIO(data)))
    assert [(r["line"], r["start_cp"]) for r in rows] == [
        ("1", "0"),
        ("1", "1"),
        ("2", "0"),
        ("2", "1"),
    ]
    assert client.get(base + "md").text.count("## ") == 4
    hit = client.get("/api/search", params={"q": "%_\n乙"}).json()["hits"][0]
    assert (hit["start"], hit["end"]) == (1, 5)
    record = hit["record"]
    route = "/api/evidence/" + record["atom"]
    p = {"revision": record["revision"], "start": 1, "end": 5}
    assert client.get(route, params=p).json()["target"] == hit
    assert client.get(route, params={**p, "end": 8}).status_code == 422
