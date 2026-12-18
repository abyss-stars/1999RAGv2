from dataclasses import replace

import pytest

from rag1999.application.identity import align
from rag1999.domain.people import People, replay
from rag1999.domain.records import Document, Entry
from rag1999.games.reverse1999.edition import checked, parse, version


def test_mixed_format():
    raw = """<a id="episode-741"></a>
<a id="episode-41"></a>
## 41 · 试读
<!-- reader-body:start -->
> **选项 1：** 向左
**甲:** 出发
> **选项 2：** 向右
**乙:** 留下
<!-- reader-body:end -->
<details>
<!-- client-body:start -->
**丙**：异文
<!-- client-body:end -->
</details>
### 小径 · 窗外
脚步声
"""
    rows = list(parse(raw, {"41": {"status": "reader"}}))
    assert {r.unit for r in rows} == {"41"}
    assert rows[2].speaker == "甲" and rows[2].branch != rows[4].branch
    assert rows[5].kind == "variant" and rows[5].speaker == "丙"
    assert rows[-2].body == "窗外" and rows[-1].kind == "trail"
    assert rows[2].line == 6


def test_lock_and_versions(tmp_path):
    p = tmp_path / "bad.md"
    p.write_bytes(b"changed")
    with pytest.raises(ValueError):
        checked(p, "other")
    assert version("900011", "character", "", {})[0] == "unknown"
    assert version("313", "mainline", "", {})[:2] == ("4.0", False)
    assert not version("21101", "activity", "", {})[1]


def fixture(key):
    return Document(
        key,
        "测试",
        "character",
        "1.2",
        True,
        "test",
        "digest",
        (
            Entry("1", "body", "a", 1, "dialogue", "甲", "我叫小青"),
            Entry("1", "body", "b", 2, "dialogue", "乙", "小青在哪里"),
            Entry("2", "body", "", 3, "dialogue", "？？？", "谁"),
        ),
    )


def test_replay_scope_and_ambiguity():
    a, b = fixture("1"), fixture("2")
    rule = {
        "document": "1",
        "line": 1,
        "digest": "digest",
        "speaker": "甲",
        "identity": "person-a",
        "alias": "小青",
        "reason": "自述",
    }
    decisions = replay([a, b], [rule])
    x, y = align(a, []), align(b, [])
    p = People(x + y, decisions)
    assert len(p.candidates("甲")) == len(p.candidates("？？？")) == 2
    assert not People(y, decisions).candidates("小青")
    assert not People(x[1:], decisions).candidates("小青")
    changed = replay([replace(a, digest="updated")], [rule])
    assert changed[0]["review"] and changed[0]["alias"] == "小青"
    assert not People(x, changed).candidates("小青")
    p = People(x, decisions)
    other = p.candidates("乙")[0]["id"]
    assert list(p.related("mention", other, "person-a")) == [(x[1], 0, 2, None)]
    assert not list(p.related("mention", "person-a", other))
    assert next(iter(p.related("unit", other, "person-a")))[-1] == x[0]
    assert len(list(p.related("chapter", other, "person-a"))) == 1
    assert all(r["review"] for r in replay([a], [rule, dict(rule, identity="collision")]))
