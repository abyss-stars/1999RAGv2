from pathlib import Path
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, Query
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from rag1999.application.samples import Archive
from rag1999.bootstrap import archive
from rag1999.domain.samples import Sample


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


dist = Path(__file__).resolve().parents[3] / "web" / "dist"
if dist.is_dir():
    app.mount("/", StaticFiles(directory=dist, html=True))
