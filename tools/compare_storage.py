"""M2-07 storage comparison: PostgreSQL COPY vs SQLite on one JSONL file.

Each JSONL line must be ``[document, unit, line, speaker, body]``. The run uses
an isolated random PostgreSQL schema (dropped afterwards) and a temporary
SQLite database (removed afterwards). Keep the input and JSON report local.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import secrets
import sqlite3
import statistics
import sys
import tempfile
import threading
import time
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

import psycopg
from psycopg import sql

PAGE_LIMIT = 500
WARM_REPEATS = 5
CHUNK_SIZE = 5000
SQLITE_BATCH = 5000
CONCURRENCY_SECONDS = 2.0
CONCURRENCY_READERS = 4
PROBE_PAYLOAD = "x" * 256
QUERY_KINDS = ("range", "speaker", "exact")
MAX_BIGINT = 9223372036854775807

PG_LINES_SQL = """
CREATE TABLE lines (
    seq bigint NOT NULL,
    document text COLLATE "C" NOT NULL,
    unit text COLLATE "C" NOT NULL,
    line bigint NOT NULL,
    speaker text COLLATE "C" NOT NULL,
    body text NOT NULL
)
"""

PG_PROBE_SQL = """
CREATE TABLE write_probe (
    seq bigint PRIMARY KEY,
    payload text NOT NULL
)
"""

SQLITE_LINES_SQL = """
CREATE TABLE lines (
    seq INTEGER PRIMARY KEY,
    document TEXT COLLATE BINARY NOT NULL,
    unit TEXT COLLATE BINARY NOT NULL,
    line INTEGER NOT NULL,
    speaker TEXT COLLATE BINARY NOT NULL,
    body TEXT NOT NULL
)
"""

SQLITE_PROBE_SQL = """
CREATE TABLE write_probe (
    seq INTEGER PRIMARY KEY,
    payload TEXT NOT NULL
)
"""


@dataclass(frozen=True)
class QueryPlan:
    rows: int
    range_document: str
    range_start: int
    range_end: int
    speaker: str
    needle: str


def _ms(seconds: float) -> float:
    return round(seconds * 1000.0, 3)


def _sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _hash_values(hasher, values) -> None:
    for value in values:
        raw = str(value).encode("utf-8")
        hasher.update(len(raw).to_bytes(8, "big"))
        hasher.update(raw)


def _execute(conn, statement, params=None) -> None:
    cur = conn.execute(statement) if params is None else conn.execute(statement, params)
    cur.close()


def _fetchall(conn, statement, params=None) -> list[tuple]:
    cur = conn.execute(statement) if params is None else conn.execute(statement, params)
    try:
        return cur.fetchall()
    finally:
        cur.close()


def _fetchone(conn, statement, params=None) -> tuple | None:
    cur = conn.execute(statement) if params is None else conn.execute(statement, params)
    try:
        return cur.fetchone()
    finally:
        cur.close()


def iter_rows(path: Path):
    """Yield validated ``(document, unit, line, speaker, body)`` tuples."""
    with path.open("r", encoding="utf-8") as handle:
        for number, raw in enumerate(handle, 1):
            if not raw.strip():
                continue
            try:
                item = json.loads(raw)
            except json.JSONDecodeError as exc:
                raise ValueError(f"line {number}: invalid JSON ({exc.msg})") from None
            if not isinstance(item, list) or len(item) != 5:
                raise ValueError(f"line {number}: expected [document, unit, line, speaker, body]")
            document, unit, line, speaker, body = item
            if not all(isinstance(value, str) for value in (document, unit, speaker, body)):
                raise ValueError(f"line {number}: document, unit, speaker and body must be strings")
            if type(line) is not int or not 0 < line <= MAX_BIGINT:
                raise ValueError(f"line {number}: line must be a positive 64-bit integer")
            if any("\x00" in value for value in (document, unit, speaker, body)):
                raise ValueError(f"line {number}: NUL characters are not supported")
            yield document, unit, line, speaker, body


def scan_input(path: Path) -> QueryPlan:
    """Validate the file once and choose deterministic, bounded query parameters."""
    if not path.is_file():
        raise ValueError(f"input JSONL file not found: {path}")
    count = 0
    documents: dict[str, list[int]] = {}
    speakers: Counter[str] = Counter()
    first_nonempty_body: str | None = None
    for document, _unit, line, speaker, body in iter_rows(path):
        count += 1
        stat = documents.get(document)
        if stat is None:
            documents[document] = [1, line, line]
        else:
            stat[0] += 1
            stat[1] = min(stat[1], line)
            stat[2] = max(stat[2], line)
        speakers[speaker] += 1
        if first_nonempty_body is None and body:
            first_nonempty_body = body
    if count == 0:
        raise ValueError("input JSONL has no rows")
    range_doc = min(documents, key=lambda key: (-documents[key][0], key))
    min_line, max_line = documents[range_doc][1], documents[range_doc][2]
    width = max_line - min_line + 1
    span = max(1, min(500, width // 20))
    range_start = min_line
    range_end = min(max_line, range_start + span - 1)
    if len(speakers) > 1:
        speakers.pop("", None)
    speaker = min(speakers, key=lambda key: (-speakers[key], key))
    needle = first_nonempty_body if first_nonempty_body is not None else ""
    return QueryPlan(
        rows=count,
        range_document=range_doc,
        range_start=range_start,
        range_end=range_end,
        speaker=speaker,
        needle=needle,
    )


def _load_settings():
    src = str(Path(__file__).resolve().parents[1] / "src")
    if src not in sys.path:
        sys.path.insert(0, src)
    from rag1999.settings import Settings

    return Settings()


def _connect_postgres(settings):
    return psycopg.connect(
        host=settings.postgres_host,
        dbname=settings.postgres_db,
        user=settings.postgres_user,
        password=settings.postgres_password.get_secret_value(),
        connect_timeout=5,
        autocommit=True,
    )


class _Store:
    name = ""
    ph = ""
    literal_expr = ""
    conn = None

    def connect(self):
        raise NotImplementedError

    def close_main(self) -> None:
        raise NotImplementedError

    def cleanup(self) -> None:
        raise NotImplementedError

    def probe_cycle(self, conn, seq: int) -> None:
        raise NotImplementedError

    def fetch_page(self, conn, kind: str, plan: QueryPlan) -> list[tuple]:
        if kind == "range":
            statement = (
                "SELECT document, unit, line, speaker, body FROM lines "
                f"WHERE document = {self.ph} AND line BETWEEN {self.ph} AND {self.ph} "
                f"ORDER BY line, seq LIMIT {PAGE_LIMIT}"
            )
            params = (plan.range_document, plan.range_start, plan.range_end)
            return _fetchall(conn, statement, params)
        if kind == "speaker":
            statement = (
                "SELECT document, unit, line, speaker, body FROM lines "
                f"WHERE speaker = {self.ph} ORDER BY document, line, seq LIMIT {PAGE_LIMIT}"
            )
            return _fetchall(conn, statement, (plan.speaker,))
        raise ValueError(f"unknown page query: {kind}")

    def match_count(self, conn, kind: str, plan: QueryPlan) -> int:
        if kind == "range":
            statement = (
                "SELECT count(*) FROM lines WHERE document = "
                f"{self.ph} AND line BETWEEN {self.ph} AND {self.ph}"
            )
            params = (plan.range_document, plan.range_start, plan.range_end)
        elif kind == "speaker":
            statement = f"SELECT count(*) FROM lines WHERE speaker = {self.ph}"
            params = (plan.speaker,)
        elif kind == "exact":
            statement = f"SELECT count(*) FROM lines WHERE {self.literal_expr}"
            params = (plan.needle,)
        else:
            raise ValueError(f"unknown count query: {kind}")
        row = _fetchone(conn, statement, params)
        return int(row[0]) if row is not None else 0

    def timed_query(self, conn, kind: str, plan: QueryPlan):
        if kind == "exact":
            return self.match_count(conn, kind, plan)
        return self.fetch_page(conn, kind, plan)

    def probe_count(self) -> int:
        row = _fetchone(self.conn, "SELECT count(*) FROM write_probe")
        return int(row[0]) if row is not None else 0


class PostgresStore(_Store):
    name = "postgresql"
    ph = "%s"
    literal_expr = "strpos(body, %s) > 0"

    def __init__(self, settings):
        self.settings = settings
        self.schema: str | None = None
        self.admin = None
        self.conn = None
        self.server_version = "unknown"
        self._cleaned = False
        try:
            self.admin = _connect_postgres(settings)
            self.schema = f"cmp_storage_{secrets.token_hex(8)}"
            with self.admin.cursor() as cur:
                cur.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(self.schema)))
            self.conn = self.connect()
            _execute(self.conn, PG_LINES_SQL)
            _execute(self.conn, PG_PROBE_SQL)
            row = _fetchone(self.conn, "SHOW server_version")
            if row is not None:
                self.server_version = str(row[0])
        except BaseException:
            try:
                self.cleanup()
            except (psycopg.Error, sqlite3.Error, OSError, ValueError, RuntimeError) as exc:
                print(f"compare_storage: postgres cleanup failed: {exc}", file=sys.stderr)
            raise

    def connect(self):
        conn = _connect_postgres(self.settings)
        if self.schema is not None:
            with conn.cursor() as cur:
                cur.execute(sql.SQL("SET search_path TO {}").format(sql.Identifier(self.schema)))
        return conn

    def load(self, path: Path, plan: QueryPlan) -> dict:
        started = time.perf_counter()
        total = 0
        with (
            self.conn.cursor() as cur,
            cur.copy("COPY lines (seq, document, unit, line, speaker, body) FROM STDIN") as copy,
        ):
            for seq, row in enumerate(iter_rows(path), 1):
                copy.write_row((seq, *row))
                total += 1
        bulk_elapsed = time.perf_counter() - started
        if total != plan.rows:
            raise RuntimeError(f"input changed between scan and load: {plan.rows} vs {total}")
        index_started = time.perf_counter()
        _execute(self.conn, "ALTER TABLE lines ADD PRIMARY KEY (seq)")
        _execute(self.conn, "CREATE INDEX idx_lines_doc_line ON lines (document, line, seq)")
        _execute(
            self.conn,
            "CREATE INDEX idx_lines_speaker ON lines (speaker, document, line, seq)",
        )
        _execute(self.conn, "ANALYZE lines")
        index_elapsed = time.perf_counter() - index_started
        return {
            "rows": total,
            "bulk_ms": _ms(bulk_elapsed),
            "index_ms": _ms(index_elapsed),
            "total_ms": _ms(bulk_elapsed + index_elapsed),
            "method": "COPY FROM STDIN, indexes built after load",
        }

    def probe_cycle(self, conn, seq: int) -> None:
        with conn.transaction(), conn.cursor() as cur:
            cur.execute(
                "INSERT INTO write_probe (seq, payload) VALUES (%s, %s)",
                (seq, PROBE_PAYLOAD),
            )
            cur.execute("DELETE FROM write_probe WHERE seq = %s", (seq,))

    def close_main(self) -> None:
        conn, self.conn = self.conn, None
        if conn is not None:
            conn.close()

    def cleanup(self) -> None:
        if self._cleaned:
            return
        errors: list[Exception] = []
        try:
            self.close_main()
        except (psycopg.Error, sqlite3.Error, OSError, ValueError, RuntimeError) as exc:
            errors.append(exc)
        admin, self.admin = self.admin, None
        if admin is not None:
            try:
                if self.schema is not None:
                    with admin.cursor() as cur:
                        cur.execute(
                            sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(
                                sql.Identifier(self.schema)
                            )
                        )
            except (psycopg.Error, sqlite3.Error, OSError, ValueError, RuntimeError) as exc:
                errors.append(exc)
            finally:
                try:
                    admin.close()
                except (psycopg.Error, sqlite3.Error, OSError, ValueError, RuntimeError) as exc:
                    errors.append(exc)
        if errors:
            raise RuntimeError(f"failed to clean PostgreSQL schema: {errors[0]}") from errors[0]
        self._cleaned = True


class SqliteStore(_Store):
    name = "sqlite"
    ph = "?"
    literal_expr = "instr(body, ?) > 0"

    def __init__(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="rag1999-compare-")
        self.path = Path(self._tmp.name) / "data.sqlite3"
        self.conn = None
        self.sqlite_version = sqlite3.sqlite_version
        self.journal_mode = "unknown"
        self._cleaned = False
        try:
            self.conn = self.connect()
            mode_row = _fetchone(self.conn, "PRAGMA journal_mode = WAL")
            if mode_row is not None:
                self.journal_mode = str(mode_row[0]).lower()
            _execute(self.conn, SQLITE_LINES_SQL)
            _execute(self.conn, SQLITE_PROBE_SQL)
            row = _fetchone(self.conn, "SELECT sqlite_version()")
            if row is not None:
                self.sqlite_version = str(row[0])
        except BaseException:
            try:
                self.cleanup()
            except (psycopg.Error, sqlite3.Error, OSError, ValueError, RuntimeError) as exc:
                print(f"compare_storage: sqlite cleanup failed: {exc}", file=sys.stderr)
            raise

    def connect(self):
        conn = sqlite3.connect(str(self.path), timeout=15.0, isolation_level=None)
        try:
            _execute(conn, "PRAGMA busy_timeout = 15000")
            _execute(conn, "PRAGMA synchronous = FULL")
        except BaseException:
            conn.close()
            raise
        return conn

    def load(self, path: Path, plan: QueryPlan) -> dict:
        started = time.perf_counter()
        total = 0
        insert_sql = (
            "INSERT INTO lines (seq, document, unit, line, speaker, body) VALUES (?, ?, ?, ?, ?, ?)"
        )
        cur = self.conn.cursor()
        try:
            _execute(self.conn, "BEGIN")
            try:
                batch: list[tuple] = []
                for seq, row in enumerate(iter_rows(path), 1):
                    batch.append((seq, *row))
                    total += 1
                    if len(batch) >= SQLITE_BATCH:
                        cur.executemany(insert_sql, batch)
                        batch.clear()
                if batch:
                    cur.executemany(insert_sql, batch)
                _execute(self.conn, "COMMIT")
            except BaseException:
                try:
                    _execute(self.conn, "ROLLBACK")
                except sqlite3.Error as rollback_error:
                    print(rollback_error, file=sys.stderr)
                raise
        finally:
            cur.close()
        bulk_elapsed = time.perf_counter() - started
        if total != plan.rows:
            raise RuntimeError(f"input changed between scan and load: {plan.rows} vs {total}")
        index_started = time.perf_counter()
        _execute(self.conn, "CREATE INDEX idx_lines_doc_line ON lines (document, line, seq)")
        _execute(
            self.conn,
            "CREATE INDEX idx_lines_speaker ON lines (speaker, document, line, seq)",
        )
        _execute(self.conn, "ANALYZE")
        index_elapsed = time.perf_counter() - index_started
        return {
            "rows": total,
            "bulk_ms": _ms(bulk_elapsed),
            "index_ms": _ms(index_elapsed),
            "total_ms": _ms(bulk_elapsed + index_elapsed),
            "method": "batched executemany in one transaction, indexes built after load",
        }

    def probe_cycle(self, conn, seq: int) -> None:
        _execute(conn, "BEGIN IMMEDIATE")
        try:
            cur = conn.cursor()
            try:
                cur.execute(
                    "INSERT INTO write_probe (seq, payload) VALUES (?, ?)",
                    (seq, PROBE_PAYLOAD),
                )
                cur.execute("DELETE FROM write_probe WHERE seq = ?", (seq,))
            finally:
                cur.close()
            _execute(conn, "COMMIT")
        except BaseException:
            try:
                _execute(conn, "ROLLBACK")
            except sqlite3.Error as rollback_error:
                print(rollback_error, file=sys.stderr)
            raise

    def close_main(self) -> None:
        conn, self.conn = self.conn, None
        if conn is not None:
            conn.close()

    def cleanup(self) -> None:
        if self._cleaned:
            return
        errors: list[Exception] = []
        try:
            self.close_main()
        except (psycopg.Error, sqlite3.Error, OSError, ValueError, RuntimeError) as exc:
            errors.append(exc)
        try:
            self._tmp.cleanup()
        except (psycopg.Error, sqlite3.Error, OSError, ValueError, RuntimeError) as exc:
            errors.append(exc)
        if not errors and Path(self._tmp.name).exists():
            errors.append(RuntimeError("temporary directory still exists"))
        if errors:
            raise RuntimeError(f"failed to clean SQLite temporary store: {errors[0]}") from errors[
                0
            ]
        self._cleaned = True


def _benchmark_queries(store: _Store, plan: QueryPlan) -> dict:
    queries: dict = {}
    cold_total = 0.0
    warm_total = 0.0
    for kind in QUERY_KINDS:
        conn = store.connect()
        try:
            started = time.perf_counter()
            cold_value = store.timed_query(conn, kind, plan)
            cold_elapsed = time.perf_counter() - started
        finally:
            conn.close()
        conn = store.connect()
        try:
            store.timed_query(conn, kind, plan)
            samples: list[float] = []
            warm_value = None
            for _ in range(WARM_REPEATS):
                started = time.perf_counter()
                warm_value = store.timed_query(conn, kind, plan)
                samples.append(time.perf_counter() - started)
        finally:
            conn.close()
        warm_elapsed = statistics.median(samples)
        result_count = int(warm_value) if kind == "exact" else len(warm_value)
        cold_count = int(cold_value) if kind == "exact" else len(cold_value)
        if kind == "range":
            params = {
                "document_sha256": _sha256_text(plan.range_document),
                "start_line": plan.range_start,
                "end_line": plan.range_end,
            }
        elif kind == "speaker":
            params = {"speaker_sha256": _sha256_text(plan.speaker)}
        else:
            params = {
                "needle_chars": len(plan.needle),
                "needle_sha256": _sha256_text(plan.needle),
                "mode": "case-sensitive literal substring, count(*)",
            }
        queries[kind] = {
            "cold_ms": _ms(cold_elapsed),
            "warm_ms": round(warm_elapsed * 1000.0, 3),
            "warm_repeats": WARM_REPEATS,
            "cold_result_count": cold_count,
            "result_count": result_count,
            "cold_warm_agree": cold_count == result_count,
            "params": params,
        }
        cold_total += cold_elapsed
        warm_total += warm_elapsed
    queries["totals"] = {
        "cold_ms": round(cold_total * 1000.0, 3),
        "warm_ms": round(warm_total * 1000.0, 3),
    }
    return queries


def _stream_digest(store: _Store, plan: QueryPlan, kind: str) -> dict:
    hasher = hashlib.sha256()
    count = 0
    last_seq = 0
    conn = store.connect()
    try:
        while True:
            if kind == "all":
                statement = (
                    "SELECT seq, document, unit, line, speaker, body FROM lines "
                    f"WHERE seq > {store.ph} ORDER BY seq LIMIT {CHUNK_SIZE}"
                )
                params = (last_seq,)
            elif kind == "exact":
                statement = (
                    "SELECT seq, document, unit, line, speaker, body FROM lines "
                    f"WHERE seq > {store.ph} AND {store.literal_expr} "
                    f"ORDER BY seq LIMIT {CHUNK_SIZE}"
                )
                params = (last_seq, plan.needle)
            else:
                raise ValueError(f"unknown digest query: {kind}")
            rows = _fetchall(conn, statement, params)
            if not rows:
                break
            for row in rows:
                _hash_values(hasher, row)
            count += len(rows)
            last_seq = int(rows[-1][0])
            if len(rows) < CHUNK_SIZE:
                break
    finally:
        conn.close()
    return {"rows": count, "sha256": hasher.hexdigest()}


def _rows_digest(rows: list[tuple]) -> tuple[int, str]:
    hasher = hashlib.sha256()
    for row in rows:
        _hash_values(hasher, row)
    return len(rows), hasher.hexdigest()


def _snapshot_consistency(store: _Store, plan: QueryPlan) -> dict:
    conn = store.connect()
    try:
        pages: dict[str, tuple[int, str]] = {}
        counts: dict[str, int] = {}
        for kind in ("range", "speaker"):
            rows = store.fetch_page(conn, kind, plan)
            pages[kind] = _rows_digest(rows)
            counts[kind] = store.match_count(conn, kind, plan)
        exact_count = store.match_count(conn, "exact", plan)
    finally:
        conn.close()
    exact_digest = _stream_digest(store, plan, "exact")
    dataset = _stream_digest(store, plan, "all")
    return {
        "dataset": dataset,
        "range": {
            "page_rows": pages["range"][0],
            "page_sha256": pages["range"][1],
            "matches": counts["range"],
        },
        "speaker": {
            "page_rows": pages["speaker"][0],
            "page_sha256": pages["speaker"][1],
            "matches": counts["speaker"],
        },
        "exact": {
            "matches": exact_count,
            "rows_hashed": exact_digest["rows"],
            "sha256": exact_digest["sha256"],
        },
    }


def _latency_summary(samples: list[float]) -> dict:
    if not samples:
        return {
            "samples": 0,
            "mean_ms": None,
            "p50_ms": None,
            "p95_ms": None,
            "max_ms": None,
        }
    ordered = sorted(samples)
    count = len(ordered)

    def percentile(fraction: float) -> float:
        index = min(count - 1, max(0, math.ceil(fraction * count) - 1))
        return ordered[index]

    return {
        "samples": count,
        "mean_ms": round(sum(ordered) / count, 3),
        "p50_ms": round(percentile(0.5), 3),
        "p95_ms": round(percentile(0.95), 3),
        "max_ms": round(ordered[-1], 3),
    }


def _run_concurrency(store: _Store, plan: QueryPlan) -> dict:
    barrier = threading.Barrier(CONCURRENCY_READERS + 1)
    abort = threading.Event()
    start_gate = threading.Event()
    start_time: dict[str, float] = {}
    errors: list[tuple[str, str]] = []
    samples: dict[str, list[float]] = {}

    def record_error(role: str, exc: BaseException) -> None:
        errors.append((role, f"{type(exc).__name__}: {exc}"))
        abort.set()
        barrier.abort()
        start_gate.set()

    def reader(index: int) -> None:
        role = f"reader-{index}"
        local: list[float] = []
        conn = None
        try:
            conn = store.connect()
            barrier.wait(timeout=20)
            if not start_gate.wait(timeout=20):
                raise TimeoutError("start gate timed out")
            if abort.is_set():
                return
            base = start_time.get("value", time.perf_counter())
            deadline = base + CONCURRENCY_SECONDS
            iteration = 0
            while not abort.is_set() and time.perf_counter() < deadline:
                kind = "range" if iteration % 2 == 0 else "speaker"
                started = time.perf_counter()
                store.fetch_page(conn, kind, plan)
                local.append((time.perf_counter() - started) * 1000.0)
                iteration += 1
        except threading.BrokenBarrierError:
            if not abort.is_set():
                record_error(role, RuntimeError("barrier broken"))
        except (psycopg.Error, sqlite3.Error, OSError, ValueError, RuntimeError, TypeError) as exc:
            record_error(role, exc)
        finally:
            if conn is not None:
                conn.close()
            samples[role] = local

    def writer() -> None:
        role = "writer"
        local: list[float] = []
        conn = None
        try:
            conn = store.connect()
            barrier.wait(timeout=20)
            started_at = time.perf_counter()
            start_time["value"] = started_at
            start_gate.set()
            deadline = started_at + CONCURRENCY_SECONDS
            seq = 1
            while not abort.is_set() and time.perf_counter() < deadline:
                started = time.perf_counter()
                store.probe_cycle(conn, seq)
                local.append((time.perf_counter() - started) * 1000.0)
                seq += 1
        except threading.BrokenBarrierError:
            if not abort.is_set():
                record_error(role, RuntimeError("barrier broken"))
            start_gate.set()
        except (psycopg.Error, sqlite3.Error, OSError, ValueError, RuntimeError, TypeError) as exc:
            record_error(role, exc)
        finally:
            if conn is not None:
                conn.close()
            samples[role] = local

    threads = [
        threading.Thread(target=reader, args=(index,), name=f"reader-{index}", daemon=True)
        for index in range(CONCURRENCY_READERS)
    ]
    threads.append(threading.Thread(target=writer, name="writer", daemon=True))
    for thread in threads:
        thread.start()
    join_timeout = CONCURRENCY_SECONDS + 30.0
    for thread in threads:
        thread.join(timeout=join_timeout)
    wall_end = time.perf_counter()
    for thread in threads:
        if thread.is_alive():
            errors.append(("system", f"{thread.name} did not finish"))
    try:
        probe_rows: int | None = store.probe_count()
    except (sqlite3.Error, psycopg.Error) as exc:
        probe_rows = None
        errors.append(("system", f"probe count failed: {type(exc).__name__}: {exc}"))
    if probe_rows not in (None, 0):
        errors.append(("system", f"write_probe left {probe_rows} rows"))
    started_at = start_time.get("value")
    duration_s = (wall_end - started_at) if started_at is not None else None
    read_samples = [
        value for name, values in samples.items() if name.startswith("reader-") for value in values
    ]
    write_samples = samples.get("writer", [])

    def rate(count: int) -> float | None:
        if not duration_s or duration_s <= 0:
            return None
        return round(count / duration_s, 2)

    read_errors = sum(1 for role, _ in errors if role.startswith("reader-"))
    write_errors = sum(1 for role, _ in errors if role == "writer")
    return {
        "readers": CONCURRENCY_READERS,
        "writer_threads": 1,
        "duration_ms": round(duration_s * 1000.0, 3) if duration_s is not None else None,
        "read_ops": len(read_samples),
        "read_ops_per_s": rate(len(read_samples)),
        "write_cycles": len(write_samples),
        "write_cycles_per_s": rate(len(write_samples)),
        "read_latency_ms": _latency_summary(read_samples),
        "write_transaction_ms": _latency_summary(write_samples),
        "read_errors": read_errors,
        "write_errors": write_errors,
        "probe_rows_after": probe_rows,
        "errors": [f"{role}: {message}" for role, message in errors[:10]],
        "ok": not errors and probe_rows == 0,
    }


def _recover(store: _Store, expected_rows: int) -> dict:
    store.close_main()
    started = time.perf_counter()
    conn = store.connect()
    try:
        row = _fetchone(conn, "SELECT count(*) FROM lines")
        rows = int(row[0]) if row is not None else -1
    finally:
        conn.close()
    return {
        "ms": _ms(time.perf_counter() - started),
        "rows": rows,
        "ok": rows == expected_rows,
    }


def _consistency_summary(
    pg: dict,
    lite: dict,
    after_pg: dict,
    after_lite: dict,
    expected_rows: int,
) -> dict:
    mismatches: list[str] = []
    dataset_match = pg["dataset"] == lite["dataset"] and pg["dataset"]["rows"] == expected_rows
    if pg["dataset"] != lite["dataset"]:
        mismatches.append("dataset digest differs between engines")
    if pg["dataset"]["rows"] != expected_rows or lite["dataset"]["rows"] != expected_rows:
        mismatches.append("dataset row count differs from input")
    queries: dict = {}
    query_match = True
    for kind in ("range", "speaker"):
        match = pg[kind] == lite[kind]
        if not match:
            mismatches.append(f"{kind} query result differs between engines")
            query_match = False
        queries[kind] = {"match": match, "postgresql": pg[kind], "sqlite": lite[kind]}
    exact_internal = (
        pg["exact"]["matches"] == pg["exact"]["rows_hashed"]
        and lite["exact"]["matches"] == lite["exact"]["rows_hashed"]
    )
    exact_match = pg["exact"] == lite["exact"] and exact_internal
    if not exact_internal:
        mismatches.append("literal count disagrees with streamed digest")
    if pg["exact"] != lite["exact"]:
        mismatches.append("exact query result differs between engines")
    if not exact_match:
        query_match = False
    queries["exact"] = {"match": exact_match, "postgresql": pg["exact"], "sqlite": lite["exact"]}
    after_match = (
        after_pg == pg["dataset"] and after_lite == lite["dataset"] and after_pg == after_lite
    )
    if after_pg != pg["dataset"] or after_lite != lite["dataset"]:
        mismatches.append("dataset changed after concurrency")
    if after_pg != after_lite:
        mismatches.append("dataset digest differs after concurrency")
    all_match = not mismatches
    return {
        "all_match": all_match,
        "mismatches": mismatches,
        "dataset": {
            "match": dataset_match,
            "expected_rows": expected_rows,
            "postgresql": pg["dataset"],
            "sqlite": lite["dataset"],
        },
        "queries": {"match": query_match, **queries},
        "after_concurrency": {
            "match": after_match,
            "postgresql": after_pg,
            "sqlite": after_lite,
        },
    }


def _ratio(left, right):
    if left is None or right is None or right == 0:
        return None
    return round(left / right, 3)


def _pair(pg_value, lite_value) -> dict:
    return {
        "postgresql": pg_value,
        "sqlite": lite_value,
        "postgresql_over_sqlite": _ratio(pg_value, lite_value),
    }


def _methodology() -> dict:
    return {
        "isolation": (
            "PostgreSQL uses a random dedicated schema dropped after the run; "
            "SQLite uses a temporary directory/file removed after the run."
        ),
        "schema": (
            "lines(seq, document, unit, line, speaker, body); logical indexes: "
            "PRIMARY KEY(seq), (document, line, seq), (speaker, document, line, seq). "
            "write_probe(seq PRIMARY KEY, payload)."
        ),
        "collation": (
            'PostgreSQL key text columns use COLLATE "C"; SQLite uses BINARY; '
            "ordering and equality are bytewise UTF-8 in both."
        ),
        "load": (
            "PostgreSQL: psycopg COPY FROM STDIN, then primary key and secondary indexes "
            "built, ANALYZE. SQLite: batched executemany in one transaction, then indexes "
            "built, ANALYZE; WAL with synchronous=FULL."
        ),
        "cold_ms": (
            "First execution of the query on a fresh connection right after load; "
            "connection time excluded; server/OS caches are not forcibly dropped."
        ),
        "warm_ms": (
            f"Median of {WARM_REPEATS} executions on one connection after one untimed "
            "warm-up; connection time excluded."
        ),
        "queries": {
            "range": (
                "document equality + line BETWEEN, ORDER BY line, seq, "
                f"LIMIT {PAGE_LIMIT}; rows fetched."
            ),
            "speaker": (
                f"speaker equality, ORDER BY document, line, seq, LIMIT {PAGE_LIMIT}; rows fetched."
            ),
            "exact": (
                "Case-sensitive literal substring: strpos(body, needle) > 0 in "
                "PostgreSQL, instr(body, needle) > 0 in SQLite; result is count(*) "
                "over all rows (full scan)."
            ),
        },
        "concurrency": (
            f"{CONCURRENCY_READERS} reader threads alternate range/speaker page reads "
            "against one writer running insert+delete transactions on write_probe for "
            f"{CONCURRENCY_SECONDS} s; lines is read-only."
        ),
        "recovery_ms": (
            "Main connection closed; wall time to open a new connection, apply session "
            "setup, and SELECT count(*) FROM lines."
        ),
        "consistency": (
            "Full dataset SHA-256 ordered by seq; query results compared by count and "
            "SHA-256; dataset re-hashed after concurrency."
        ),
        "page_limit": PAGE_LIMIT,
        "warm_repeats": WARM_REPEATS,
        "concurrency_seconds": CONCURRENCY_SECONDS,
        "concurrency_readers": CONCURRENCY_READERS,
    }


def _measure(pg: PostgresStore, lite: SqliteStore, plan: QueryPlan, path: Path) -> dict:
    pg_load = pg.load(path, plan)
    lite_load = lite.load(path, plan)
    pg_queries = _benchmark_queries(pg, plan)
    lite_queries = _benchmark_queries(lite, plan)
    pg_snapshot = _snapshot_consistency(pg, plan)
    lite_snapshot = _snapshot_consistency(lite, plan)
    pg_concurrency = _run_concurrency(pg, plan)
    lite_concurrency = _run_concurrency(lite, plan)
    after_pg = _stream_digest(pg, plan, "all")
    after_lite = _stream_digest(lite, plan, "all")
    pg_recovery = _recover(pg, plan.rows)
    lite_recovery = _recover(lite, plan.rows)
    consistency = _consistency_summary(pg_snapshot, lite_snapshot, after_pg, after_lite, plan.rows)
    pg_engine = {
        "version": pg.server_version,
        "load": pg_load,
        "queries": pg_queries,
        "concurrency": pg_concurrency,
        "recovery": pg_recovery,
        "consistency": pg_snapshot,
        "consistency_after_concurrency": after_pg,
    }
    lite_engine = {
        "version": lite.sqlite_version,
        "journal_mode": lite.journal_mode,
        "load": lite_load,
        "queries": lite_queries,
        "concurrency": lite_concurrency,
        "recovery": lite_recovery,
        "consistency": lite_snapshot,
        "consistency_after_concurrency": after_lite,
    }
    cold = {
        kind: _pair(pg_queries[kind]["cold_ms"], lite_queries[kind]["cold_ms"])
        for kind in QUERY_KINDS
    }
    cold["total"] = _pair(pg_queries["totals"]["cold_ms"], lite_queries["totals"]["cold_ms"])
    warm = {
        kind: _pair(pg_queries[kind]["warm_ms"], lite_queries[kind]["warm_ms"])
        for kind in QUERY_KINDS
    }
    warm["total"] = _pair(pg_queries["totals"]["warm_ms"], lite_queries["totals"]["warm_ms"])
    comparison = {
        "load_ms": _pair(pg_load["total_ms"], lite_load["total_ms"]),
        "cold_ms": cold,
        "warm_ms": warm,
        "recovery_ms": _pair(pg_recovery["ms"], lite_recovery["ms"]),
        "concurrency": {
            "read_ops_per_s": _pair(
                pg_concurrency["read_ops_per_s"],
                lite_concurrency["read_ops_per_s"],
            ),
            "write_cycles_per_s": _pair(
                pg_concurrency["write_cycles_per_s"],
                lite_concurrency["write_cycles_per_s"],
            ),
            "read_p95_ms": _pair(
                pg_concurrency["read_latency_ms"]["p95_ms"],
                lite_concurrency["read_latency_ms"]["p95_ms"],
            ),
            "write_p95_ms": _pair(
                pg_concurrency["write_transaction_ms"]["p95_ms"],
                lite_concurrency["write_transaction_ms"]["p95_ms"],
            ),
        },
    }
    cold_warm_agree = all(
        entry["cold_warm_agree"]
        for queries in (pg_queries, lite_queries)
        for kind, entry in queries.items()
        if kind != "totals"
    )
    ok = bool(
        consistency["all_match"]
        and pg_concurrency["ok"]
        and lite_concurrency["ok"]
        and pg_recovery["ok"]
        and lite_recovery["ok"]
        and cold_warm_agree
    )
    return {
        "task": "M2-07",
        "ok": ok,
        "input": {"path": str(path), "rows": plan.rows},
        "methodology": _methodology(),
        "engines": {"postgresql": pg_engine, "sqlite": lite_engine},
        "comparison": comparison,
        "consistency": consistency,
        "consistent": consistency["all_match"],
    }


def run(path: Path) -> dict:
    plan = scan_input(path)
    settings = _load_settings()
    pg: PostgresStore | None = None
    lite: SqliteStore | None = None
    primary: BaseException | None = None
    result: dict | None = None
    try:
        pg = PostgresStore(settings)
        lite = SqliteStore()
        result = _measure(pg, lite, plan, path)
    except BaseException as exc:  # noqa: BLE001 - re-raised after both cleanups
        primary = exc
    cleanup_errors: list[Exception] = []
    for store in (lite, pg):
        if store is not None:
            try:
                store.cleanup()
            except (psycopg.Error, sqlite3.Error, OSError, ValueError, RuntimeError) as exc:
                cleanup_errors.append(exc)
    if primary is not None:
        for error in cleanup_errors:
            print(f"compare_storage: cleanup failed: {error}", file=sys.stderr)
        raise primary
    if cleanup_errors:
        raise cleanup_errors[0]
    assert result is not None
    result["cleanup"] = {"postgresql_schema": "dropped", "sqlite_temp": "removed"}
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "jsonl",
        type=Path,
        help="JSONL file; each line is [document, unit, line, speaker, body]",
    )
    args = parser.parse_args(argv)
    try:
        result = run(args.jsonl)
    except (psycopg.Error, sqlite3.Error, OSError, ValueError, RuntimeError) as exc:
        print(f"compare_storage: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=True, indent=2))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
