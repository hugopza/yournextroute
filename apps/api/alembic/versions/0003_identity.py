"""Identity: user, session, user_settings (+ RLS on session and user_settings)."""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql as pg

from alembic import op
from app.db.rls import disable_owner_rls_sql, enable_owner_rls_sql, grant_sql

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

TS = sa.DateTime(timezone=True)


def _timestamps() -> list[sa.Column[object]]:
    return [
        sa.Column("created_at", TS, nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", TS, nullable=False, server_default=sa.func.now()),
    ]


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS citext")

    op.create_table(
        "user",
        sa.Column("id", pg.UUID(as_uuid=True), primary_key=True),
        sa.Column("email", pg.CITEXT(), nullable=False),
        sa.Column("password_hash", sa.Text(), nullable=False),
        sa.Column("display_name", sa.String(200)),
        sa.Column("timezone", sa.String(64), nullable=False, server_default="UTC"),
        sa.Column("role", sa.String(16), nullable=False, server_default="member"),
        sa.Column("status", sa.String(16), nullable=False, server_default="active"),
        sa.Column("last_login_at", TS),
        *_timestamps(),
        sa.CheckConstraint("role in ('owner', 'member')", name="ck_user_role"),
        sa.CheckConstraint("status in ('active', 'disabled')", name="ck_user_status"),
        sa.UniqueConstraint("email", name="uq_user_email"),
    )
    op.create_index(
        "uq_user_single_owner",
        "user",
        ["role"],
        unique=True,
        postgresql_where=sa.text("role = 'owner'"),
    )

    op.create_table(
        "session",
        sa.Column("id", pg.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "user_id",
            pg.UUID(as_uuid=True),
            sa.ForeignKey(
                "user.id", ondelete="CASCADE", name="fk_session_user_id_user"
            ),
            nullable=False,
        ),
        sa.Column("token_hash", sa.String(64), nullable=False),
        sa.Column("created_at", TS, nullable=False),
        sa.Column("last_seen_at", TS, nullable=False),
        sa.Column("expires_at", TS, nullable=False),
        sa.Column("user_agent", sa.String(512)),
        sa.UniqueConstraint("token_hash", name="uq_session_token_hash"),
    )
    op.create_index("ix_session_user_id", "session", ["user_id"])
    op.create_index("ix_session_expires_at", "session", ["expires_at"])

    op.create_table(
        "user_settings",
        sa.Column("id", pg.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "user_id",
            pg.UUID(as_uuid=True),
            sa.ForeignKey(
                "user.id", ondelete="CASCADE", name="fk_user_settings_user_id_user"
            ),
            nullable=False,
        ),
        sa.Column("theme", sa.String(16), nullable=False, server_default="system"),
        sa.Column("followup_days", sa.Integer(), nullable=False, server_default="7"),
        sa.Column(
            "sync_interval_hours", sa.Integer(), nullable=False, server_default="6"
        ),
        sa.Column(
            "ai_enabled", sa.Boolean(), nullable=False, server_default=sa.false()
        ),
        sa.Column(
            "ai_monthly_budget_microusd",
            sa.BigInteger(),
            nullable=False,
            server_default="0",
        ),
        sa.Column(
            "matching_config",
            pg.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("matching_config_hash", sa.String(64)),
        sa.Column(
            "tone_prefs",
            pg.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        *_timestamps(),
        sa.UniqueConstraint("user_id", name="uq_user_settings_user_id"),
        sa.CheckConstraint(
            "theme in ('system', 'light', 'dark')", name="ck_user_settings_theme"
        ),
        sa.CheckConstraint(
            "followup_days between 1 and 90", name="ck_user_settings_followup_days"
        ),
        sa.CheckConstraint(
            "sync_interval_hours between 1 and 168",
            name="ck_user_settings_sync_interval_hours",
        ),
        sa.CheckConstraint(
            "ai_monthly_budget_microusd >= 0",
            name="ck_user_settings_ai_budget_non_negative",
        ),
    )

    # session: owner policy, plus lookup by the presented token before the user
    # is known (the caller must already hold the token, i.e. the credential).
    op.execute('ALTER TABLE "session" ENABLE ROW LEVEL SECURITY')
    op.execute(
        'CREATE POLICY session_owner_isolation ON "session" '
        "USING (user_id = app_current_user_id() "
        "OR token_hash = app_current_session_token_hash()) "
        "WITH CHECK (user_id = app_current_user_id())"
    )
    for stmt in enable_owner_rls_sql("user_settings"):
        op.execute(stmt)

    # "user" has no user_id column and no RLS: login must find a user by email
    # before any context exists. It holds no profile data; access is via the
    # identity repository only. No DELETE grant until account deletion exists.
    op.execute(grant_sql("user", "SELECT, INSERT, UPDATE"))
    op.execute(grant_sql("session", "SELECT, INSERT, UPDATE, DELETE"))
    op.execute(grant_sql("user_settings", "SELECT, INSERT, UPDATE"))


def downgrade() -> None:
    for stmt in disable_owner_rls_sql("user_settings"):
        op.execute(stmt)
    op.execute('DROP POLICY IF EXISTS session_owner_isolation ON "session"')
    op.drop_table("user_settings")
    op.drop_table("session")
    op.drop_index("uq_user_single_owner", table_name="user")
    op.drop_table("user")
