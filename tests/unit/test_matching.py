from array import array

import pytest

from rag1999.domain.matching import Projected, match, normalize, project


def test_normalize_ignores_case_width_punctuation_and_space():
    assert normalize("ＡＢＣ，１２３！ abc") == "abc123abc"
    assert normalize("Hello—World,\n 你好！") == "helloworld你好"
    assert normalize("Straße") == "strasse"
    assert normalize("ﬁle ①") == "file1"
    assert normalize("A_B+C~D") == "abcd"
    assert normalize("～！？") == ""
    assert normalize("e\u0301") == "é"
    assert normalize("ｶﾞ") == "ガ"


def test_project_maps_back_to_original_codepoints():
    body = "ＡＢ，c d！e\u0301"
    projected = project(body)
    assert isinstance(projected, Projected)
    assert projected.text == "abcdé"
    assert list(projected.starts) == [0, 1, 3, 5, 7]
    assert projected.ends is not None
    assert list(projected.ends) == [1, 2, 4, 6, 9]
    assert match(projected, ["ab"], "all") == [(0, 2)]
    assert match(projected, ["cd"], "all") == [(3, 6)]
    assert match(projected, ["cdé"], "all") == [(3, 9)]

    simple = project("A，B")
    assert simple.text == "ab"
    assert isinstance(simple.starts, array)
    assert list(simple.starts) == [0, 2]
    assert simple.ends is None
    assert match(simple, ["ab"], "all") == [(0, 3)]


def test_project_casefold_and_expansion_spans():
    projected = project("Straße")
    assert projected.text == "strasse"
    assert list(projected.starts) == [0, 1, 2, 3, 4, 4, 5]
    assert projected.ends is None
    assert match(projected, ["ss"], "all") == [(4, 5)]
    assert match(projected, ["s"], "all") == [(0, 1), (4, 5)]

    astral = project("𠮷a")
    assert astral.text == "𠮷a"
    assert match(astral, ["𠮷"], "all") == [(0, 1)]
    assert match(astral, ["a"], "all") == [(1, 2)]


def test_match_all_and_any_modes_on_original_offsets():
    body = "Alpha，beta；ALPHA beta!"
    projected = project(body)
    assert match(projected, ["alpha", "beta"], "all") == [
        (0, 5),
        (6, 10),
        (11, 16),
        (17, 21),
    ]
    assert match(projected, ["alpha", "gamma"], "all") == []
    assert match(projected, ["gamma"], "any") == []
    assert match(projected, ["gamma", "beta"], "any") == [(6, 10), (17, 21)]

    assert match(projected, ["alpha"], "any") == [(0, 5), (11, 16)]
    assert match(projected, ["alpha"]) == [(0, 5), (11, 16)]
    assert match(projected, ["ＡＬＰＨＡ"], "all") == [(0, 5), (11, 16)]
    assert match(projected, ["alpha", "ALPHA"], "all") == [(0, 5), (11, 16)]


def test_overlapping_occurrences_and_punctuation_gaps():
    assert match(project("aaaa"), ["aa"], "all") == [(0, 2), (1, 3), (2, 4)]
    assert match(project("abc"), ["ab", "bc"], "any") == [(0, 2), (1, 3)]
    assert match(project("a-b"), ["ab"], "all") == [(0, 3)]


def test_empty_and_ignored_terms_have_no_matches():
    projected = project("abc")
    for mode in ("all", "any", "fuzzy"):
        assert match(projected, [], mode) == []
        assert match(projected, ["", "，。！", "  "], mode) == []
        assert match(projected, ["z"], mode) == []
    assert match(projected, ["", "，", "abc"], "all") == [(0, 3)]
    assert match(project(""), ["a"], "all") == []


def test_fuzzy_typos_and_original_spans():
    body = "The quick brown fox"
    projected = project(body)
    assert match(projected, ["quik"], "fuzzy") == [(4, 9)]
    assert match(projected, ["quack"], "fuzzy") == [(4, 9)]
    assert match(projected, ["qick"], "fuzzy") == [(4, 9)]
    assert match(projected, ["brwn"], "fuzzy") == [(10, 15)]
    assert match(projected, ["quik", "brwn"], "fuzzy") == [(4, 9), (10, 15)]
    assert match(projected, ["quik", "zzzz"], "fuzzy") == []
    assert match(projected, ["quik", "brwn"], "fuzzy") == [(4, 9), (10, 15)]

    repeated = project("Hello, World! Hello, there.")
    assert match(repeated, ["helo"], "fuzzy") == [(0, 5), (14, 19)]
    assert match(repeated, ["wrld"], "fuzzy") == [(7, 12)]
    assert match(project("hello world"), ["helloo"], "fuzzy") == [(0, 5)]
    assert match(project("hello world"), ["helo"], "fuzzy") == [(0, 5)]


def test_fuzzy_longer_terms_allow_two_edits():
    projected = project("orange fox")
    assert match(projected, ["orxnye"], "fuzzy") == [(0, 6)]
    assert match(projected, ["orxnge"], "fuzzy") == [(0, 6)]


def test_fuzzy_short_terms_fall_back_to_exact():
    projected = project("灯下黑，灯")
    assert match(projected, ["灯"], "fuzzy") == [(0, 1), (4, 5)]
    assert match(projected, ["灯下"], "fuzzy") == [(0, 2)]
    assert match(projected, ["登"], "fuzzy") == []
    assert match(projected, ["灯夏"], "fuzzy") == []


def test_invalid_inputs():
    projected = project("abc")
    for bad in (None, 1, b"abc"):
        with pytest.raises(TypeError):
            project(bad)
        with pytest.raises(TypeError):
            normalize(bad)
    with pytest.raises(TypeError):
        match("abc", ["a"], "all")
    with pytest.raises(TypeError):
        match(projected, "a", "all")
    with pytest.raises(TypeError):
        match(projected, ["a", 1], "all")
    with pytest.raises(TypeError):
        match(projected, ["a"], None)
    with pytest.raises(ValueError):
        match(projected, ["a"], "regex")


def test_projection_is_compact_for_many_records():
    body = "角色：Hello，World！"
    projected = [project(body) for _ in range(20_000)]
    assert len(projected) == 20_000
    sample = projected[123]
    assert isinstance(sample.starts, array)
    assert sample.starts.itemsize == 4
    assert sample.ends is None
    assert not hasattr(sample, "body")
    assert match(sample, ["helloworld"], "all") == [(3, 14)]
