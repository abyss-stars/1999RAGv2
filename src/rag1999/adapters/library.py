import json
from dataclasses import asdict
from hashlib import sha256
from threading import Lock

from sqlalchemy import Engine, text

from rag1999.domain.records import Document, Entry, Record


def read(conn):
    release = conn.scalar(text("SELECT release_id FROM active_release"))
    if not release:
        return "", []
    rows = conn.execute(
        text("""
        SELECT document,title,category,version,confirmed,basis,unit,section,branch,
               line,kind,speaker,body,atom,revision
        FROM placements JOIN catalog USING(release_id,document)
        JOIN revisions USING(document,atom,revision)
        WHERE release_id=:release ORDER BY document,line"""),
        {"release": release},
    )
    return release, [Record(*r[:6], Entry(*r[6:13]), *r[13:]) for r in rows]


class PostgresLibrary:
    def __init__(self, engine: Engine):
        self.engine = engine
        self.lock = Lock()
        self.cached = None

    def snapshot(self):
        with self.lock, self.engine.connect() as conn:
            active = conn.scalar(text("SELECT release_id FROM active_release"))
            if self.cached is None or self.cached[0] != active:
                self.cached = read(conn)
            return self.cached

    def report(self, release):
        with self.engine.connect() as conn:
            return (
                conn.scalar(
                    text("SELECT report FROM edition_reports WHERE release_id=:r"), {"r": release}
                )
                or {}
            )

    def publish(self, docs: list[Document], source: str, align, only_empty=False, report=None):
        if not docs or any(not d.entries for d in docs):
            raise ValueError("Empty source")
        if report:
            signature = sha256(json.dumps([source, report], sort_keys=True).encode())
            for doc in docs:
                signature.update(json.dumps(asdict(doc), sort_keys=True).encode())
            release = signature.hexdigest()
        else:
            signature = json.dumps([source, *map(asdict, docs)], sort_keys=True)
            release = sha256(signature.encode()).hexdigest()
        with self.engine.begin() as c:
            c.execute(text("SELECT pg_advisory_xact_lock(19990002)"))
            active = c.scalar(text("SELECT release_id FROM active_release"))
            if active and (only_empty or active == release):
                return active
            if not c.scalar(text("SELECT 1 FROM releases WHERE id=:r"), {"r": release}):
                _, previous = read(c)
                c.execute(
                    text("INSERT INTO releases(id,state) VALUES(:r,'building')"), {"r": release}
                )
                if report:
                    c.execute(
                        text("INSERT INTO edition_reports VALUES(:r,:data)"),
                        {"r": release, "data": json.dumps(report)},
                    )
                    c.execute(
                        text("""CREATE TEMP TABLE incoming (
                        document text, unit text, section text, branch text, line integer,
                        atom text, revision text, kind text, speaker text, body text
                    ) ON COMMIT DROP""")
                    )
                for d in docs:
                    values = {
                        "release": release,
                        "document": d.key,
                        "title": d.title,
                        "category": d.category,
                        "version": d.version,
                        "confirmed": d.confirmed,
                        "basis": d.basis,
                        "digest": d.digest,
                        "source": "synthetic"
                        if d.key == "demo"
                        else d.basis
                        if not d.key.isdigit()
                        else source,
                    }
                    c.execute(
                        text("""INSERT INTO catalog VALUES
                        (:release,:document,:title,:category,:version,:confirmed,:basis,:digest,:source)"""),
                        values,
                    )
                    records = align(d, previous)
                    if [r.entry for r in records] != list(d.entries):
                        raise ValueError("Incomplete or unordered placements")
                    if report:
                        with (
                            c.connection.driver_connection.cursor() as cur,
                            cur.copy("COPY incoming FROM STDIN") as copy,
                        ):
                            for r in records:
                                e = r.entry
                                copy.write_row(
                                    (
                                        d.key,
                                        e.unit,
                                        e.section,
                                        e.branch,
                                        e.line,
                                        r.atom,
                                        r.revision,
                                        e.kind,
                                        e.speaker,
                                        e.body,
                                    )
                                )
                        continue
                    batch = [
                        dict(
                            release=release,
                            document=d.key,
                            atom=r.atom,
                            revision=r.revision,
                            **asdict(r.entry),
                        )
                        for r in records
                    ]
                    for sql in (
                        "INSERT INTO units VALUES (:release,:document,:unit,:section,:branch) ON CONFLICT DO NOTHING",
                        "INSERT INTO atoms VALUES (:document,:atom) ON CONFLICT DO NOTHING",
                        "INSERT INTO revisions VALUES (:document,:atom,:revision,:kind,:speaker,:body) ON CONFLICT DO NOTHING",
                        "INSERT INTO placements VALUES (:release,:document,:unit,:section,:branch,:line,:atom,:revision)",
                    ):
                        c.execute(text(sql), batch)
                if report:
                    for sql in (
                        "INSERT INTO units SELECT DISTINCT :r,document,unit,section,branch FROM incoming",
                        "INSERT INTO atoms SELECT document,atom FROM incoming ON CONFLICT DO NOTHING",
                        "INSERT INTO revisions SELECT document,atom,revision,kind,speaker,body FROM incoming ON CONFLICT DO NOTHING",
                        "INSERT INTO placements SELECT :r,document,unit,section,branch,line,atom,revision FROM incoming",
                    ):
                        c.execute(text(sql), {"r": release})
                c.execute(text("UPDATE releases SET state='published' WHERE id=:r"), {"r": release})
            c.execute(
                text("""INSERT INTO active_release VALUES(true,:r)
                ON CONFLICT(singleton) DO UPDATE SET release_id=excluded.release_id"""),
                {"r": release},
            )
        return release
