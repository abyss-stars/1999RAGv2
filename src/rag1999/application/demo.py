from hashlib import sha256

from rag1999.domain.records import Document, Entry


def demo() -> Document:
    rows = tuple(
        Entry("log", "灯塔值夜簿", "", n, "profile_field", who, body)
        for n, (who, body) in enumerate(
            [
                ("记录员", "灯塔的钟慢了七分钟。"),
                ("守夜人", "我把最后一盏灯留给了返航的船。"),
                ("记录员", "潮水退去，沙滩上只剩一张车票。"),
            ],
            1,
        )
    )
    return Document(
        "demo",
        "灯塔值夜簿",
        "profile",
        "1.10",
        True,
        "synthetic",
        sha256(repr(rows).encode()).hexdigest(),
        rows,
    )
