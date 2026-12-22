"""Create library_items."""

import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "library_items",
        sa.Column("torrent_hash", sa.String(64), primary_key=True),
        sa.Column("media_type", sa.String(8), nullable=False),
        sa.Column("tmdb_id", sa.Integer, nullable=False),
        sa.Column("season", sa.Integer),
        sa.Column("episode", sa.Integer),
        sa.Column("title", sa.String, nullable=False),
        sa.Column("release_name", sa.String, nullable=False),
        sa.Column("poster_path", sa.String),
        sa.Column("backdrop_path", sa.String),
        sa.Column("added_at", sa.DateTime, nullable=False),
        sa.Column("last_watched_at", sa.DateTime),
        sa.Column("watched_at", sa.DateTime),
        sa.Column("position_seconds", sa.Double, nullable=False),
        sa.Column("duration_seconds", sa.Double),
    )


def downgrade() -> None:
    op.drop_table("library_items")
