"""Profile: user_profile and immutable profile_version (+ RLS)."""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql as pg

from alembic import op
from app.db.rls import disable_owner_rls_sql, enable_owner_rls_sql, grant_sql

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

TS = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.create_table(
        "profile_version",
        sa.Column("id", pg.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "user_id",
            pg.UUID(as_uuid=True),
            sa.ForeignKey(
                "user.id", ondelete="CASCADE", name="fk_profile_version_user_id_user"
            ),
            nullable=False,
        ),
        sa.Column("version_no", sa.Integer(), nullable=False),
        sa.Column("facts", pg.JSONB(), nullable=False),
        sa.Column("preferences", pg.JSONB(), nullable=False),
        sa.Column("content_hash", sa.String(64), nullable=False),
        sa.Column("origin", sa.String(32), nullable=False, server_default="manual"),
        sa.Column("created_at", TS, nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint(
            "user_id", "version_no", name="uq_profile_version_user_id_version_no"
        ),
        sa.UniqueConstraint("user_id", "id", name="uq_profile_version_user_id_id"),
        sa.CheckConstraint(
            "version_no >= 1", name="ck_profile_version_version_no_positive"
        ),
        sa.CheckConstraint(
            "origin in ('manual', 'import', 'ai_extract_confirmed')",
            name="ck_profile_version_origin",
        ),
    )
    op.execute(
        "CREATE TRIGGER profile_version_immutable BEFORE UPDATE ON profile_version "
        "FOR EACH ROW EXECUTE FUNCTION reject_row_update()"
    )

    op.create_table(
        "user_profile",
        sa.Column("id", pg.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "user_id",
            pg.UUID(as_uuid=True),
            sa.ForeignKey(
                "user.id", ondelete="CASCADE", name="fk_user_profile_user_id_user"
            ),
            nullable=False,
        ),
        sa.Column(
            "facts", pg.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")
        ),
        sa.Column(
            "preferences",
            pg.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("current_version_id", pg.UUID(as_uuid=True)),
        sa.Column("created_at", TS, nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", TS, nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("user_id", name="uq_user_profile_user_id"),
        sa.ForeignKeyConstraint(
            ["user_id", "current_version_id"],
            ["profile_version.user_id", "profile_version.id"],
            name="fk_user_profile_current_version_same_user",
        ),
    )

    for table in ("profile_version", "user_profile"):
        for stmt in enable_owner_rls_sql(table):
            op.execute(stmt)

    # Versions are append-only for the runtime role.
    op.execute(grant_sql("profile_version", "SELECT, INSERT"))
    op.execute(grant_sql("user_profile", "SELECT, INSERT, UPDATE"))


def downgrade() -> None:
    for table in ("user_profile", "profile_version"):
        for stmt in disable_owner_rls_sql(table):
            op.execute(stmt)
    op.drop_table("user_profile")
    op.execute("DROP TRIGGER IF EXISTS profile_version_immutable ON profile_version")
    op.drop_table("profile_version")
