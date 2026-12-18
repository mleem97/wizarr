"""Add the Kavita age restriction options to invitations.

An invitation can carry the maximum Kavita AgeRating and whether series
without an age rating are included. Both columns stay NULL for invitations
that keep Kavita's no-restriction default.

Revision ID: 20261218_kavita_age_restriction
Revises: 20261218_merge_heads
Create Date: 2026-12-18 00:00:00.000000
"""

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision = "20261218_kavita_age_restriction"
down_revision = "20261218_merge_heads"
branch_labels = None
depends_on = None


def _has_column(name: str) -> bool:
    columns = sa.inspect(op.get_bind()).get_columns("invitation")
    return any(column["name"] == name for column in columns)


def upgrade():
    if not _has_column("kavita_age_rating"):
        op.add_column(
            "invitation", sa.Column("kavita_age_rating", sa.Integer(), nullable=True)
        )
    if not _has_column("kavita_include_unknowns"):
        op.add_column(
            "invitation",
            sa.Column("kavita_include_unknowns", sa.Boolean(), nullable=True),
        )


def downgrade():
    # SQLite supports DROP COLUMN on supported runtime versions; use the native
    # operation rather than rebuilding the invitation table, which has
    # cascading foreign-key dependents (invite_library, invitation_server, ...).
    if _has_column("kavita_include_unknowns"):
        op.drop_column("invitation", "kavita_include_unknowns")
    if _has_column("kavita_age_rating"):
        op.drop_column("invitation", "kavita_age_rating")
