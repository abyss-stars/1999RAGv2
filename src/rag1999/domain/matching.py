"""Normalized literal, multi-term and typo-tolerant matching against original offsets.

Projection is intentionally compact: the normalized string plus one ``array('I')``
entry per normalized character mapping it back to its source code point.  No
original text or per-character Python integer objects are retained, which keeps
200k projected records practical.  Fuzzy matching uses the pigeonhole split of
the query into ``edits + 1`` exact pieces as a fast candidate filter, so edit
distance is only evaluated on a handful of candidate windows per hit instead of
across every position of every record.
"""

from __future__ import annotations

import unicodedata
from array import array
from functools import lru_cache

__all__ = ["Projected", "match", "normalize", "project"]

_MIN_FUZZY_LEN = 3
_FUZZY_MAX_EDITS_SHORT = 1
_FUZZY_LONG_TERM = 6


def _keep_char(ch: str) -> bool:
    # Keep letters, numbers and combining marks.  Punctuation, symbols,
    # whitespace and controls are ignored; variation selectors are invisible
    # marks that must not survive on their own after their base symbol is gone.
    code = ord(ch)
    if 0xFE00 <= code <= 0xFE0F or 0xE0100 <= code <= 0xE01EF:
        return False
    return unicodedata.category(ch)[0] in ("L", "N", "M")


def _normalize_raw(value: str) -> str:
    folded = unicodedata.normalize("NFKC", value).casefold()
    return "".join(ch for ch in folded if _keep_char(ch))


@lru_cache(maxsize=8192)
def _normalize_cached(value: str) -> str:
    return _normalize_raw(value)


_ASCII_NORMAL = tuple(_normalize_raw(chr(code)) for code in range(128))


def _is_continuation(ch: str) -> bool:
    code = ord(ch)
    if code < 0x0300:
        return False
    if 0x3400 <= code <= 0x4DBF or 0x4E00 <= code <= 0x9FFF:
        return False
    return _is_continuation_cached(ch)


@lru_cache(maxsize=4096)
def _is_continuation_cached(ch: str) -> bool:
    code = ord(ch)
    # Half-width voiced marks and Hangul Jamo compose with their neighbours
    # under NFKC, so they must stay in the same normalization cluster.
    if ch in ("\uff9e", "\uff9f"):
        return True
    if (
        0x1100 <= code <= 0x11FF
        or 0x3130 <= code <= 0x318F
        or 0xA960 <= code <= 0xA97F
        or 0xD7B0 <= code <= 0xD7FF
    ):
        return True
    return unicodedata.category(ch)[0] == "M"


def _is_cjk_fast(code: int) -> bool:
    return 0x3400 <= code <= 0x4DBF or 0x4E00 <= code <= 0x9FFF


class Projected:
    """Normalized text plus source mappings, built by :func:`project`.

    ``starts[i]`` is the source code-point offset of normalized character
    ``i``.  When source text contains multi-code-point normalization clusters
    (e.g. a letter followed by a combining mark), ``ends`` is populated with
    each normalized character's exclusive source end; otherwise ``ends`` is
    ``None`` and the end is ``starts[i] + 1``.
    """

    __slots__ = ("ends", "starts", "text")

    def __init__(self, text: str, starts: array, ends: array | None = None) -> None:
        self.text = text
        self.starts = starts
        self.ends = ends

    def __repr__(self) -> str:
        return f"Projected(text={self.text!r}, length={len(self.text)})"


def project(body: str) -> Projected:
    """Normalize *body* and retain a compact mapping back to source offsets."""
    if not isinstance(body, str):
        raise TypeError("body must be str")

    chars: list[str] = []
    starts: list[int] = []
    multi_ranges: list[tuple[int, int, int]] = []
    index = 0
    length = len(body)
    while index < length:
        end = index + 1
        while end < length and _is_continuation(body[end]):
            end += 1
        if end == index + 1:
            ch = body[index]
            code = ord(ch)
            if code < 128:
                out = _ASCII_NORMAL[code]
            elif _is_cjk_fast(code):
                out = ch
            else:
                out = _normalize_cached(ch)
        else:
            out = _normalize_cached(body[index:end])
        if out:
            first = len(chars)
            chars.extend(out)
            starts.extend([index] * len(out))
            if end - index > 1:
                multi_ranges.append((first, len(chars), end))
        index = end

    start_array = array("I", starts)
    ends: array | None = None
    if multi_ranges:
        ends = array("I", (start + 1 for start in starts))
        for first, last, end in multi_ranges:
            for position in range(first, last):
                ends[position] = end
    return Projected("".join(chars), start_array, ends)


def normalize(text: str) -> str:
    """Apply the same normalization as :func:`project` and return plain text."""
    if not isinstance(text, str):
        raise TypeError("text must be str")

    parts: list[str] = []
    index = 0
    length = len(text)
    while index < length:
        end = index + 1
        while end < length and _is_continuation(text[end]):
            end += 1
        if end == index + 1:
            ch = text[index]
            code = ord(ch)
            if code < 128:
                out = _ASCII_NORMAL[code]
            elif _is_cjk_fast(code):
                out = ch
            else:
                out = _normalize_cached(ch)
        else:
            out = _normalize_cached(text[index:end])
        if out:
            parts.append(out)
        index = end
    return "".join(parts)


def _exact_positions(text: str, term: str) -> list[int]:
    positions: list[int] = []
    start = 0
    while True:
        found = text.find(term, start)
        if found < 0:
            return positions
        positions.append(found)
        start = found + 1


def _bounded_cost(left: str, right: str, limit: int) -> tuple[int, int] | None:
    """Return ``(edits, substitutions)`` for an edit distance within *limit*.

    Costs compare lexicographically: fewest edits first, then fewest
    substitutions among equally close alignments.  Ties therefore prefer an
    insertion/deletion explanation over silently replacing a neighbour.
    """
    left_len = len(left)
    right_len = len(right)
    if abs(left_len - right_len) > limit:
        return None
    if left == right:
        return (0, 0)

    base = max(left_len, right_len) + 1
    over = (limit + 1) * base

    previous = [min(j * base, over) for j in range(right_len + 1)]
    for i in range(1, left_len + 1):
        current = [over] * (right_len + 1)
        current[0] = min(i * base, over)
        low = max(1, i - limit)
        high = min(right_len, i + limit)
        row_min = current[0]
        ca = left[i - 1]
        for j in range(low, high + 1):
            cost = 0 if ca == right[j - 1] else base + 1
            value = min(
                previous[j] + base,
                current[j - 1] + base,
                previous[j - 1] + cost,
            )
            value = min(value, over)
            current[j] = value
            row_min = min(row_min, value)
        if row_min >= over:
            return None
        previous = current
    result = previous[right_len]
    if result >= over or result // base > limit:
        return None
    return result // base, result % base


def _fuzzy_limit(length: int) -> int:
    return _FUZZY_MAX_EDITS_SHORT if length < _FUZZY_LONG_TERM else 2


def _gap_count(starts: array, ends: array | None, start: int, end: int) -> int:
    gaps = 0
    for position in range(start, end - 1):
        previous_end = starts[position] + 1 if ends is None else ends[position]
        if starts[position + 1] > previous_end:
            gaps += 1
    return gaps


def _fuzzy_normalized_spans(
    text: str, term: str, starts: array, ends: array | None
) -> list[tuple[int, int]]:
    length = len(term)
    exact = [(pos, pos + length) for pos in _exact_positions(text, term)]
    if length < _MIN_FUZZY_LEN:
        return exact

    edits = _fuzzy_limit(length)
    text_length = len(text)
    if text_length == 0:
        return exact

    # Pigeonhole filter: with at most ``edits`` operations, at least one of
    # ``edits + 1`` disjoint query pieces must occur verbatim in any match.
    pieces_count = edits + 1
    bounds = [(i * length) // pieces_count for i in range(pieces_count + 1)]
    candidates: set[tuple[int, int]] = set()
    for piece_index in range(pieces_count):
        piece_start = bounds[piece_index]
        piece_end = bounds[piece_index + 1]
        if piece_start >= piece_end:
            continue
        piece = term[piece_start:piece_end]
        piece_len = piece_end - piece_start
        pos = text.find(piece)
        while pos >= 0:
            base = pos - piece_start
            start_low = max(0, base - edits)
            start_high = min(text_length - 1, base + edits)
            for start in range(start_low, start_high + 1):
                length_low = max(1, length - edits)
                length_high = min(text_length - start, length + edits)
                for window_len in range(length_low, length_high + 1):
                    end = start + window_len
                    if start <= pos and end >= pos + piece_len:
                        candidates.add((start, end))
            pos = text.find(piece, pos + 1)

    exact_set = set(exact)
    selected = list(exact)
    scored: list[tuple[int, int, int, int, int, int]] = []
    for start, end in candidates:
        if (start, end) in exact_set:
            continue
        if any(start < exact_end and end > exact_start for exact_start, exact_end in exact):
            continue
        cost = _bounded_cost(term, text[start:end], edits)
        if cost is not None:
            distance, substitutions = cost
            gaps = _gap_count(starts, ends, start, end)
            scored.append((distance, substitutions, gaps, -(end - start), start, end))
    scored.sort()
    for _distance, _substitutions, _gaps, _neg_length, start, end in scored:
        if all(end <= chosen_start or start >= chosen_end for chosen_start, chosen_end in selected):
            selected.append((start, end))
    selected.sort()
    return selected


def match(projected: Projected, terms: list[str], mode: str = "all") -> list[tuple[int, int]]:
    """Return sorted, deduplicated half-open source spans for matching *terms*.

    Modes:
      * ``all``: every effective term must occur exactly after normalization.
      * ``any``: at least one effective term must occur exactly.
      * ``fuzzy``: every effective term must match (short terms fall back to
        exact substring search; longer terms tolerate typos).

    Terms that normalize to nothing are ignored.  No effective terms or no
    qualifying match yields an empty list.
    """
    if not isinstance(projected, Projected):
        raise TypeError("projected must be a value returned by project()")
    if not isinstance(terms, list):
        raise TypeError("terms must be list[str]")
    for term in terms:
        if not isinstance(term, str):
            raise TypeError("terms must be list[str]")
    if not isinstance(mode, str):
        raise TypeError("mode must be str")
    if mode not in ("all", "any", "fuzzy"):
        raise ValueError("mode must be 'all', 'any' or 'fuzzy'")

    normalized_terms: list[str] = []
    seen: set[str] = set()
    for term in terms:
        normalized = normalize(term)
        if normalized and normalized not in seen:
            seen.add(normalized)
            normalized_terms.append(normalized)
    if not normalized_terms:
        return []

    text = projected.text
    normalized_spans: list[tuple[int, int]] = []
    if mode == "fuzzy":
        for term in normalized_terms:
            found = _fuzzy_normalized_spans(text, term, projected.starts, projected.ends)
            if not found:
                return []
            normalized_spans.extend(found)
    elif mode == "all":
        for term in normalized_terms:
            positions = _exact_positions(text, term)
            if not positions:
                return []
            end_offset = len(term)
            normalized_spans.extend((pos, pos + end_offset) for pos in positions)
    else:
        for term in normalized_terms:
            positions = _exact_positions(text, term)
            end_offset = len(term)
            normalized_spans.extend((pos, pos + end_offset) for pos in positions)
        if not normalized_spans:
            return []

    starts = projected.starts
    ends = projected.ends
    original: set[tuple[int, int]] = set()
    for start, end in normalized_spans:
        source_start = starts[start]
        source_end = starts[end - 1] + 1 if ends is None else ends[end - 1]
        original.add((source_start, source_end))
    return sorted(original)
