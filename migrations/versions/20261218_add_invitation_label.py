"""Add an internal admin-only label to invitation codes

The label helps admins tell invite codes apart. It is never shown to the
invitee. Existing rows get NULL.

Revision ID: 20261218_invitation_label
Revises: 20261218_merge_heads
Create Date: 2026-12-18 00:00:00.000000

"""

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision = "20261218_invitation_label"
down_revision = "20261218_merge_heads"
branch_labels = None
depends_on = None

COLUMN = "label"


def _has_column() -> bool:
    columns = sa.inspect(op.get_bind()).get_columns("invitation")
    return any(c["name"] == COLUMN for c in columns)


def upgrade():
    # A plain ALTER TABLE ADD COLUMN does not rebuild the table, so the rows
    # that reference invitation stay. Guarded because SQLite has no
    # transactional DDL and a prior failed run may have added the column.
    if not _has_column():
        op.add_column("invitation", sa.Column(COLUMN, sa.String(), nullable=True))


def downgrade():
    op.execute("DROP TABLE IF EXISTS _alembic_tmp_invitation")
    if not _has_column():
        return

    # SQLite batch mode rebuilds the table to drop a column. Disable FK
    # enforcement so that the DROP TABLE does not delete the child rows.
    conn = op.get_bind()
    is_sqlite = conn.dialect.name == "sqlite"
    if is_sqlite:
        conn.execute(sa.text("PRAGMA foreign_keys=OFF"))
    try:
        with op.batch_alter_table("invitation", schema=None) as batch_op:
            batch_op.drop_column(COLUMN)
    finally:
        if is_sqlite:
            conn.execute(sa.text("PRAGMA foreign_keys=ON"))
