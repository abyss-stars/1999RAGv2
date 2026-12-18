"""Versioned pilot archive. Each placement belongs to one catalog and unit."""

from alembic import op

revision = "0002_archive"
down_revision = "0001_demo"


def upgrade():
    for ddl in (
        """CREATE TABLE releases (
            id text PRIMARY KEY, state text NOT NULL CHECK(state IN ('building','published')),
            created_at timestamptz DEFAULT now())""",
        """CREATE TABLE active_release (
            singleton boolean PRIMARY KEY CHECK(singleton),
            release_id text NOT NULL REFERENCES releases)""",
        """CREATE TABLE catalog (
            release_id text REFERENCES releases, document text, title text NOT NULL,
            category text NOT NULL, version text NOT NULL, confirmed boolean NOT NULL,
            basis text NOT NULL, digest text NOT NULL, source_revision text NOT NULL,
            PRIMARY KEY(release_id,document))""",
        """CREATE TABLE units (
            release_id text, document text, unit text, section text, branch text,
            PRIMARY KEY(release_id,document,unit,section,branch),
            FOREIGN KEY(release_id,document) REFERENCES catalog)""",
        """CREATE TABLE atoms (
            document text, atom text, PRIMARY KEY(document,atom), UNIQUE(atom))""",
        """CREATE TABLE revisions (
            document text, atom text, revision text, kind text NOT NULL, speaker text NOT NULL,
            body text NOT NULL CHECK(body<>''), PRIMARY KEY(document,atom,revision),
            FOREIGN KEY(document,atom) REFERENCES atoms)""",
        """CREATE TABLE placements (
            release_id text, document text, unit text NOT NULL, section text NOT NULL, branch text NOT NULL,
            line integer NOT NULL CHECK(line>0), atom text, revision text NOT NULL,
            PRIMARY KEY(release_id,atom), UNIQUE(release_id,document,line),
            FOREIGN KEY(release_id,document,unit,section,branch) REFERENCES units,
            FOREIGN KEY(document,atom,revision) REFERENCES revisions)""",
    ):
        op.execute(ddl)


def downgrade():
    for name in (
        "placements",
        "revisions",
        "atoms",
        "units",
        "catalog",
        "active_release",
        "releases",
    ):
        op.execute(f"DROP TABLE {name}")
