from pathlib import Path
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, HTTPException, Query, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from rag1999.application.explore import Explorer, Findings
from rag1999.application.export import render
from rag1999.application.retrieval import Context, Result, Retrieval
from rag1999.application.samples import Archive
from rag1999.bootstrap import archive, explorer, retrieval
from rag1999.domain.records import Record
from rag1999.domain.samples import Sample
from rag1999.domain.scope import Scope


class Health(BaseModel):
    status: Literal["ok"]
    mode: Literal["offline"]
    sample_count: int


app = FastAPI(title="1999RAG V2", version="0.1.0")
Service = Annotated[Archive, Depends(archive)]


@app.get("/api/health")
def health(service: Service) -> Health:
    return Health(status="ok", mode="offline", sample_count=service.count())


@app.get("/api/samples")
def samples(service: Service, q: str = Query("", max_length=256)) -> list[Sample]:
    return service.search(q)


LibraryService = Annotated[Retrieval, Depends(retrieval)]
Phrase = Annotated[str, Query(min_length=1, max_length=256)]


class DocumentInfo(BaseModel):
    key: str
    title: str
    category: str
    version: str
    confirmed: bool
    basis: str


class Catalog(BaseModel):
    release: str
    documents: list[DocumentInfo]
    kinds: list[str]


def filters(
    through: str | None = None,
    versions: str | None = None,
    categories: str | None = None,
    kinds: str | None = None,
) -> Scope:
    def items(value):
        return tuple(value.split(",")) if value is not None else None

    try:
        return Scope(through, items(versions), items(categories), items(kinds))
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


Allowed = Annotated[Scope, Depends(filters)]


@app.get("/api/catalog")
def catalog(service: LibraryService) -> Catalog:
    return Catalog(**service.catalog())


def run_search(service, q, scope, limit, cursor, release):
    try:
        return service.search(q, scope, limit, cursor, release)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(409, str(exc)) from exc


@app.get("/api/search")
def search(
    service: LibraryService,
    q: Phrase,
    scope: Allowed,
    limit: Annotated[int, Query(ge=1, le=100)] = 15,
    cursor: str | None = None,
    release: str | None = None,
) -> Result:
    return run_search(service, q, scope, limit, cursor, release)


@app.get("/api/export")
def export(
    service: LibraryService, q: Phrase, scope: Allowed, release: str, fmt: Literal["csv", "md"]
) -> Response:
    result = run_search(service, q, scope, None, None, release)
    content = render(result, q, scope, fmt)
    return Response(
        ("\ufeff" if fmt == "csv" else "") + content,
        media_type="text/csv" if fmt == "csv" else "text/markdown",
        headers={"Content-Disposition": f"attachment; filename=archive.{fmt}"},
    )


@app.get("/api/evidence/{atom}")
def evidence(
    service: LibraryService,
    scope: Allowed,
    atom: str,
    revision: str,
    start: int,
    end: int,
    full: bool = False,
) -> Context:
    try:
        return service.context(scope, atom, revision, start, end, full)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


ExploreService = Annotated[Explorer, Depends(explorer)]


class Coverage(BaseModel):
    release: str
    source: str
    counts: dict[str, int]
    missing: list[str]
    statuses: dict[str, int]
    chapters: dict[str, dict]
    review: int
    expected_supplements: int | None


class Candidate(BaseModel):
    id: str
    name: str
    aliases: list[str]
    count: int
    basis: str


def invoke(fn, *args):
    try:
        return fn(*args)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(409, str(exc)) from exc


@app.get("/api/coverage")
def coverage(service: ExploreService) -> Coverage:
    return Coverage(**service.coverage())


@app.get("/api/read/{document}")
def document_rows(
    service: ExploreService,
    scope: Allowed,
    document: str,
    unit: str | None = None,
    release: str | None = None,
) -> list[Record]:
    return invoke(service.read, scope, document, unit, release)


@app.get("/api/people")
def candidates(
    service: ExploreService,
    scope: Allowed,
    name: str = Query("", max_length=100),
    document: str | None = None,
    release: str | None = None,
) -> list[Candidate]:
    return invoke(service.candidates, scope, document, release, name)


@app.get("/api/explore")
def explore(
    service: ExploreService,
    scope: Allowed,
    mode: Literal["all", "any", "fuzzy", "speaker", "unit", "chapter", "mention"],
    q: str = Query("", max_length=256),
    person: str | None = None,
    other: str | None = None,
    document: str | None = None,
    release: str | None = None,
    offset: int = Query(0, ge=0),
) -> Findings:
    return invoke(service.search, scope, document, release, mode, q, person, other, offset)


dist = Path(__file__).resolve().parents[3] / "web" / "dist"
if dist.is_dir():
    app.mount("/", StaticFiles(directory=dist, html=True))
