import json

import pytest

from rag1999.games.reverse1999.supplements import read_supplements


def write(root, source, **fields):
    path = root / source / "one.json"
    path.parent.mkdir(exist_ok=True)
    data = {
        "origin": "in_game",
        "id": "s1",
        "reference": "fixture-1",
        "title": "示例",
        "category": "profile",
        **fields,
    }
    path.write_text(json.dumps(data), encoding="utf8")


@pytest.mark.parametrize("category", ["profile", "story", "voice", "item"])
def test_transcript_only(tmp_path, category):
    write(
        tmp_path,
        "wiki",
        category=category,
        blocks=[
            {"kind": "comment", "text": "编者评论"},
            {"kind": "transcript", "text": "虚构档案"},
        ],
    )
    write(
        tmp_path,
        "export",
        category=category,
        entries=[{"kind": "in_game", "text": "虚构语音", "speaker": "某甲"}],
    )
    docs = read_supplements(tmp_path)
    assert docs == read_supplements(tmp_path)
    assert [(d.key, d.category, d.entries[0].line) for d in docs] == [
        ("wiki-s1", category, 2),
        ("export-s1", category, 1),
    ]
    assert "编者评论" not in str(docs)


@pytest.mark.parametrize(
    "origin,kind",
    [("external_official", "transcript"), ("in_game", "official"), ("in_game", "comment")],
)
def test_exclusion(tmp_path, origin, kind):
    write(tmp_path, "wiki", origin=origin, blocks=[{"kind": kind, "text": "不可入库"}])
    with pytest.raises(ValueError):
        read_supplements(tmp_path)
