"""20261218_merge_all_heads

Fuehrt alle parallelen Migrationszweige wieder zusammen (6 Heads):
- 20260825_apichk            (Wizard-API-Gate, PR #105)
- 20260922_add_oidc          (OIDC-Login, PR #97)
- 20260901_mss_default       (Max Active Sessions, PR #104)
- 20261026_signup_requests   (Signup-Requests, PR #86)
- 20261201_admin_session_token (Session-Token-Hardening, Upstream)
- a1c2d3e4f5a6               (User-Expiry-Reminder, SMTP-PR)

Revision ID: 20261218_merge_heads
Revises: 20260825_apichk, 20260922_add_oidc, 20260901_mss_default, 20261026_signup_requests, 20261201_admin_session_token, a1c2d3e4f5a6
Create Date: 2026-12-18

"""

# revision identifiers, used by Alembic.
revision = "20261218_merge_heads"
down_revision = (
    "20260825_apichk",
    "20260922_add_oidc",
    "20260901_mss_default",
    "20261026_signup_requests",
    "20261201_admin_session_token",
    "a1c2d3e4f5a6",
    "20261022_navidrome_admin_username",
    "20260713_emby_connect",
)
branch_labels = None
depends_on = None


def upgrade():
    pass


def downgrade():
    pass
