from sqlalchemy import URL, Engine, create_engine, text

from rag1999.domain.samples import Sample
from rag1999.settings import Settings


def engine(settings: Settings) -> Engine:
    url = URL.create(
        "postgresql+psycopg",
        host=settings.postgres_host,
        username=settings.postgres_user,
        database=settings.postgres_db,
        password=settings.postgres_password.get_secret_value(),
    )
    return create_engine(url, pool_pre_ping=True, connect_args={"connect_timeout": 5})


class Samples:
    def __init__(self, db: Engine):
        self.db = db

    def count(self) -> int:
        with self.db.connect() as conn:
            return conn.execute(text("SELECT count(*) FROM demo_samples")).scalar_one()

    def search(self, literal: str) -> list[Sample]:
        sql = text(
            "SELECT id, speaker, body FROM demo_samples WHERE strpos(body, :q)>0 ORDER BY id"
        )
        with self.db.connect() as conn:
            return [Sample(**r) for r in conn.execute(sql, {"q": literal}).mappings()]
