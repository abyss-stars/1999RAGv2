import base64
import json

import pytest

from rag1999.domain.literal import MAX_CURSOR_LEN, make_cursor, read_cursor, spans


def test_spans():
    assert spans("aaaa", "aa") == [(0, 2), (1, 3), (2, 4)]
    assert spans("ababa", "aba") == [(0, 3), (2, 5)]
    assert spans("a-b-a", "a") == [(0, 1), (4, 5)]
    assert spans("abc", "abcd") == []
    assert spans("你好你好", "你好") == [(0, 2), (2, 4)]
    for body, query in [("abc", ""), ("", "")]:
        pytest.raises(ValueError, spans, body, query)


def test_cursor_roundtrip():
    for offset in (0, 1, 10**30):
        cursor = make_cursor(offset, "fp/中文")
        assert read_cursor(cursor, "fp/中文") == offset
        assert set(cursor) <= set(
            "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_="
        )
    payload = base64.urlsafe_b64decode(make_cursor(7, "fp"))
    assert json.loads(payload) == {"offset": 7, "fingerprint": "fp"}


def test_cursor_rejects_bad_inputs():
    for offset in (-1, True, 1.0, "1", None):
        pytest.raises(ValueError, make_cursor, offset, "fp")
    pytest.raises(ValueError, make_cursor, 0, 2)
    pytest.raises(ValueError, make_cursor, 0, "x" * MAX_CURSOR_LEN)
    cursor = make_cursor(3, "fp")
    for fp in ("other", "", None):
        pytest.raises(ValueError, read_cursor, cursor, fp)


def _enc(obj):
    return base64.urlsafe_b64encode(json.dumps(obj).encode()).decode()


def test_cursor_rejects_malformed():
    bad = [
        "",
        "!!!!",
        "A",
        make_cursor(1, "fp") + "=",
        "A" * (MAX_CURSOR_LEN + 1),
        1,
        None,
        base64.urlsafe_b64encode(b"\xff").decode(),
        _enc([]),
        _enc({}),
        _enc({"offset": -1, "fingerprint": "fp"}),
        _enc({"offset": True, "fingerprint": "fp"}),
        _enc({"offset": 1.0, "fingerprint": "fp"}),
        _enc({"offset": "1", "fingerprint": "fp"}),
        _enc({"offset": 1, "fingerprint": "x"}),
        _enc({"offset": 1, "fingerprint": 1}),
        _enc({"offset": 1, "fingerprint": "fp", "x": 0}),
        _enc({"offset": 1}),
        base64.urlsafe_b64encode(b'{"offset":1,"offset":2,"fingerprint":"fp"}').decode(),
    ]
    for cursor in bad:
        pytest.raises(ValueError, read_cursor, cursor, "fp")
