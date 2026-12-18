from functools import lru_cache

from rag1999.adapters.postgres import Samples, engine
from rag1999.application.samples import Archive
from rag1999.settings import Settings


@lru_cache
def archive() -> Archive:
    return Archive(Samples(engine(Settings())))
