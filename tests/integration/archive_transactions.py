"""Run only inside a disposable M1 test database, with an outer rollback."""

from contextlib import contextmanager
from dataclasses import replace

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from rag1999.adapters.library import PostgresLibrary, read
from rag1999.application.demo import demo
from rag1999.application.identity import align
from rag1999.bootstrap import library


class Savepoints:
    def __init__(self, conn):
        self.conn = conn

    @contextmanager
    def begin(self):
        with self.conn.begin_nested():
            yield self.conn


with library().engine.connect() as db:
    with db.begin() as outer:
        repo = PostgresLibrary(Savepoints(db))
        original, rows = read(db)
        assert rows and original
        changed = replace(
            demo(), entries=tuple(replace(e, line=e.line + 5) for e in demo().entries)
        )
        release = repo.publish([changed], "test", align)
        assert release != original
        assert repo.publish([changed], "test", align) == release
        assert len(read(db)[1]) == 3
        assert [r.atom for r in rows if r.document == "demo"] == [r.atom for r in read(db)[1]]
        db.execute(
            text("""INSERT INTO units
            SELECT release_id, document, 'other-snapshot-only', section, branch
            FROM units WHERE release_id=:r AND document='demo' LIMIT 1"""),
            {"r": original},
        )
        for test in ("invalid", "cross"):
            try:
                with db.begin_nested():
                    if test == "invalid":
                        duplicate = replace(demo(), entries=(demo().entries[0],) * 2)
                        repo.publish([duplicate], "bad", align)
                    else:
                        db.execute(
                            text(
                                "UPDATE placements SET unit='other-snapshot-only' WHERE release_id=:r"
                            ),
                            {"r": release},
                        )
            except IntegrityError:
                assert read(db)[0] == release
            else:
                raise AssertionError(test)
        outer.rollback()
    assert read(db)[0] == original
    print("PASS: same identities, idempotent publication, invalid batch rollback, FK isolation")
