import pytest

from tools.check_story import audit


def sample():
    return {
        "README.md": "共收录 **1 章、1 个剧情单元、0 条小径**。\n- [7 · 甲](cat/9.md) — 1 · 0".encode(),
        "cat/9.md": """# 7 · 甲
- 剧情单元：`1`
- 小径：`0`
- [2 · 乙](#episode-2)
<a id="episode-1"></a>
<a id="episode-2"></a>
## 2 · 乙
<!-- reader-body:start -->
**某人:** 示例
<!-- reader-body:end -->
""".encode(),
    }


META = {"chapters": 1, "episodes": 1, "trails": 0}


def test_anchor_alias():
    report = audit(sample(), META)
    assert report["anchors"] == 2
    assert report["episodes"]["2"]["aliases"] == ["1"]
    assert report["chapters"]["7"]["episodes"] == ["2"]


@pytest.mark.parametrize("broken", [b"episode-1", b"reader-body:end", b"#episode-2"])
def test_reject_broken_structure(broken):
    files = sample()
    files["cat/9.md"] = files["cat/9.md"].replace(
        broken, b"episode-2" if broken == b"episode-1" else b""
    )
    with pytest.raises(ValueError):
        audit(files, META)
