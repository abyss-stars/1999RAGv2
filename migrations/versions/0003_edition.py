"""Release-specific coverage and identity decisions."""

from alembic import op

revision = "0003_edition"
down_revision = "0002_archive"


def upgrade():
    op.execute("""CREATE TABLE edition_reports (
        release_id text PRIMARY KEY REFERENCES releases, report jsonb NOT NULL)""")
    op.execute("CREATE INDEX placement_reader ON placements(release_id, document, unit, line)")
    op.execute("CREATE INDEX signature_lookup ON revisions(speaker, document) WHERE speaker<>''")


def downgrade():
    op.execute("DROP INDEX signature_lookup")
    op.execute("DROP INDEX placement_reader")
    op.execute("DROP TABLE edition_reports")
