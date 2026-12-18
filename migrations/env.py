from alembic import context
from sqlalchemy import text

from rag1999.adapters.postgres import engine
from rag1999.settings import Settings

with engine(Settings()).begin() as conn:
    conn.execute(text("SELECT pg_advisory_xact_lock(19990001)"))
    context.configure(connection=conn)
    context.run_migrations()
