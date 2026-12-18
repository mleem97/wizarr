"""20261218_merge_heads_2

Fuehrt die beiden parallelen Migrationszweige aus den Issue-Implementierungen
wieder zusammen (Invite-Label #61, Kavita-Altersbeschraenkung #47).

Revision ID: 20261218_merge_heads_2
Revises: 20261218_invitation_label, 20261218_kavita_age_restriction
Create Date: 2026-12-18

"""

# revision identifiers, used by Alembic.
revision = "20261218_merge_heads_2"
down_revision = ("20261218_invitation_label", "20261218_kavita_age_restriction")
branch_labels = None
depends_on = None


def upgrade():
    pass


def downgrade():
    pass
