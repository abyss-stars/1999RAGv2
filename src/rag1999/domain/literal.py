import base64
import binascii
import json

MAX_CURSOR_LEN = 1024


def spans(body: str, query: str) -> list[tuple[int, int]]:
    if not isinstance(body, str) or not isinstance(query, str):
        raise TypeError("body and query must be str")
    if not query:
        raise ValueError("query must not be empty")
    n = len(query)
    matches = []
    i = body.find(query)
    while i != -1:
        matches.append((i, i + n))
        i = body.find(query, i + 1)
    return matches


def make_cursor(offset: int, fingerprint: str) -> str:
    if type(offset) is not int or offset < 0 or not isinstance(fingerprint, str):
        raise ValueError("offset must be a non-negative int and fingerprint a str")
    raw = json.dumps({"offset": offset, "fingerprint": fingerprint}, separators=(",", ":"))
    cursor = base64.urlsafe_b64encode(raw.encode("ascii")).decode("ascii")
    if len(cursor) > MAX_CURSOR_LEN:
        raise ValueError("cursor too long")
    return cursor


def _unique(pairs: list[tuple[str, object]]) -> dict[str, object]:
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError("duplicate key")
    return data


def read_cursor(cursor: str, fingerprint: str) -> int:
    if (
        not isinstance(cursor, str)
        or not isinstance(fingerprint, str)
        or not 0 < len(cursor) <= MAX_CURSOR_LEN
    ):
        raise ValueError("invalid cursor or fingerprint")
    try:
        raw = base64.b64decode(cursor.encode("ascii"), altchars=b"-_", validate=True)
        if base64.urlsafe_b64encode(raw).decode("ascii") != cursor:
            raise ValueError("non-canonical base64")
        obj = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)
        if type(obj) is not dict or set(obj) != {"offset", "fingerprint"}:
            raise ValueError("invalid payload shape")
        offset, fp = obj["offset"], obj["fingerprint"]
        if type(offset) is not int or offset < 0 or fp != fingerprint:
            raise ValueError("invalid payload values")
        return offset
    except (ValueError, TypeError, binascii.Error, RecursionError) as exc:
        raise ValueError("invalid cursor") from exc
