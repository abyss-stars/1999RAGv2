from functools import lru_cache
from pathlib import Path

from rag1999.adapters.library import PostgresLibrary
from rag1999.adapters.postgres import Samples, engine
from rag1999.application.demo import demo
from rag1999.application.explore import Explorer
from rag1999.application.identity import align
from rag1999.application.retrieval import Retrieval
from rag1999.application.samples import Archive
from rag1999.games.reverse1999.reader import SOURCE_REV, read_chapters
from rag1999.settings import Settings


@lru_cache
def archive() -> Archive:
    return Archive(Samples(engine(Settings())))


@lru_cache
def library() -> PostgresLibrary:
    return PostgresLibrary(engine(Settings()))


def retrieval() -> Retrieval:
    return Retrieval(library())


@lru_cache
def explorer() -> Explorer:
    return Explorer(retrieval())


def initialize(source: Path | None) -> str:
    docs = read_chapters(source) if source else []
    return library().publish(
        [*docs, demo()], SOURCE_REV if source else "synthetic", align, only_empty=source is None
    )
