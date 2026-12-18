"""Synthetic dialogue only; no game text."""

import sqlalchemy as sa
from alembic import op

revision = "0001_demo"
down_revision = None


def upgrade():
    samples = op.create_table(
        "demo_samples",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=False),
        sa.Column("speaker", sa.Text, nullable=False),
        sa.Column("body", sa.Text, nullable=False),
    )
    op.bulk_insert(
        samples,
        [
            {"id": 1, "speaker": "记录员", "body": "灯塔的钟慢了七分钟。"},
            {"id": 2, "speaker": "守夜人", "body": "我把最后一盏灯留给了返航的船。"},
            {"id": 3, "speaker": "记录员", "body": "潮水退去，沙滩上只剩一张车票。"},
        ],
    )


def downgrade():
    op.drop_table("demo_samples")
