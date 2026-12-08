"""CV import/tailoring/export and message drafts (additive only).

New private tables (standard owner RLS, composite same-user FKs):
``stored_file`` (immutable metadata of private files), ``resume``,
``resume_version`` (append-only; only ``locked_at`` may be set, once),
``resume_tailoring`` (patch suggestions), ``resume_export`` (rendered files)
and ``draft_message`` (frozen once ``used``).

Existing tables only gain nullable columns: ``application.resume_version_id``
and ``application_event.resume_version_id`` (the version sent).
"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql as pg

from alembic import op
from app.db.rls import disable_owner_rls_sql, enable_owner_rls_sql, grant_sql

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None

TS = sa.DateTime(timezone=True)
UUID = pg.UUID(as_uuid=True)
TABLES = (
    "stored_file",
    "resume",
    "resume_version",
    "resume_tailoring",
    "resume_export",
    "draft_message",
)

RESUME_VERSION_GUARD = """
CREATE FUNCTION resume_version_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF OLD.locked_at IS NOT NULL THEN
        RAISE EXCEPTION 'resume_version is locked (used in a sent application)'
            USING ERRCODE = 'check_violation';
    END IF;
    IF (to_jsonb(NEW) - 'locked_at') IS DISTINCT FROM (to_jsonb(OLD) - 'locked_at')
       OR NEW.locked_at IS NULL THEN
        RAISE EXCEPTION 'resume_version rows are immutable; create a new version'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END;
$$
"""

DRAFT_MESSAGE_GUARD = """
CREATE FUNCTION draft_message_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF OLD.status = 'used' THEN
        RAISE EXCEPTION 'a used message cannot be changed or deleted'
            USING ERRCODE = 'check_violation';
    END IF;
    IF TG_OP = 'DELETE' THEN
        RETURN OLD;
    END IF;
    RETURN NEW;
END;
$$
"""


def _user_id(table: str) -> sa.Column[object]:
    return sa.Column(
        "user_id",
        UUID,
        sa.ForeignKey("user.id", ondelete="CASCADE", name=f"fk_{table}_user_id_user"),
        nullable=False,
    )


def _same_user(
    table: str, column: str, target: str, name: str, ondelete: str | None = None
) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        ["user_id", column],
        [f"{target}.user_id", f"{target}.id"],
        ondelete=ondelete,
        name=f"fk_{table}_{name}_same_user",
    )


def upgrade() -> None:
    op.create_table(
        "stored_file",
        sa.Column("id", UUID, primary_key=True),
        _user_id("stored_file"),
        sa.Column("kind", sa.String(32), nullable=False),
        sa.Column("storage_key", sa.String(200), nullable=False),
        sa.Column("original_name", sa.String(255), nullable=False),
        sa.Column("mime", sa.String(100), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("created_at", TS, nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("user_id", "id", name="uq_stored_file_user_id_id"),
        sa.UniqueConstraint("storage_key", name="uq_stored_file_storage_key"),
        sa.CheckConstraint(
            "kind in ('cv_upload', 'cv_export')", name="ck_stored_file_kind"
        ),
        sa.CheckConstraint("size_bytes >= 0", name="ck_stored_file_size_non_negative"),
    )
    op.create_index(
        "ix_stored_file_user_id_sha256", "stored_file", ["user_id", "sha256"]
    )

    op.create_table(
        "resume",
        sa.Column("id", UUID, primary_key=True),
        _user_id("resume"),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("is_base", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", TS, nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", TS, nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("user_id", "id", name="uq_resume_user_id_id"),
    )
    op.create_index("ix_resume_user_id", "resume", ["user_id"])

    op.create_table(
        "resume_version",
        sa.Column("id", UUID, primary_key=True),
        _user_id("resume_version"),
        sa.Column("resume_id", UUID, nullable=False),
        sa.Column("version_no", sa.Integer(), nullable=False),
        sa.Column("parent_version_id", UUID),
        sa.Column("kind", sa.String(32), nullable=False),
        sa.Column("content", pg.JSONB(), nullable=False),
        sa.Column("content_hash", sa.String(64), nullable=False),
        sa.Column("source_file_id", UUID),
        sa.Column(
            "job_id",
            UUID,
            sa.ForeignKey("job.id", name="fk_resume_version_job_id_job"),
        ),
        sa.Column(
            "company_id",
            UUID,
            sa.ForeignKey("company.id", name="fk_resume_version_company_id_company"),
        ),
        sa.Column(
            "change_notes",
            pg.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("locked_at", TS),
        sa.Column("created_at", TS, nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("user_id", "id", name="uq_resume_version_user_id_id"),
        sa.UniqueConstraint(
            "resume_id", "version_no", name="uq_resume_version_resume_id_version_no"
        ),
        _same_user("resume_version", "resume_id", "resume", "resume", "CASCADE"),
        _same_user("resume_version", "parent_version_id", "resume_version", "parent"),
        _same_user("resume_version", "source_file_id", "stored_file", "source_file"),
        sa.CheckConstraint(
            "version_no >= 1", name="ck_resume_version_version_no_positive"
        ),
        sa.CheckConstraint(
            "kind in ('original_import', 'manual', 'tailored')",
            name="ck_resume_version_kind",
        ),
    )
    op.create_index(
        "ix_resume_version_user_id_resume_id",
        "resume_version",
        ["user_id", "resume_id"],
    )

    op.create_table(
        "resume_tailoring",
        sa.Column("id", UUID, primary_key=True),
        _user_id("resume_tailoring"),
        sa.Column("base_version_id", UUID, nullable=False),
        sa.Column(
            "job_id",
            UUID,
            sa.ForeignKey("job.id", name="fk_resume_tailoring_job_id_job"),
        ),
        sa.Column(
            "company_id",
            UUID,
            sa.ForeignKey("company.id", name="fk_resume_tailoring_company_id_company"),
        ),
        sa.Column("status", sa.String(16), nullable=False, server_default="open"),
        sa.Column("engine", sa.String(32), nullable=False),
        sa.Column(
            "keywords",
            pg.JSONB(),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "patches", pg.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")
        ),
        sa.Column("result_version_id", UUID),
        sa.Column("created_at", TS, nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", TS, nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("user_id", "id", name="uq_resume_tailoring_user_id_id"),
        _same_user(
            "resume_tailoring",
            "base_version_id",
            "resume_version",
            "base_version",
            "CASCADE",
        ),
        _same_user(
            "resume_tailoring", "result_version_id", "resume_version", "result_version"
        ),
        sa.CheckConstraint(
            "status in ('open', 'materialised', 'discarded')",
            name="ck_resume_tailoring_status",
        ),
    )
    op.create_index(
        "ix_resume_tailoring_user_id_base_version_id",
        "resume_tailoring",
        ["user_id", "base_version_id"],
    )

    op.create_table(
        "resume_export",
        sa.Column("id", UUID, primary_key=True),
        _user_id("resume_export"),
        sa.Column("resume_version_id", UUID, nullable=False),
        sa.Column("file_id", UUID, nullable=False),
        sa.Column("format", sa.String(8), nullable=False),
        sa.Column("template", sa.String(64), nullable=False),
        sa.Column("created_at", TS, nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("user_id", "id", name="uq_resume_export_user_id_id"),
        _same_user(
            "resume_export",
            "resume_version_id",
            "resume_version",
            "resume_version",
            "CASCADE",
        ),
        _same_user("resume_export", "file_id", "stored_file", "file"),
        sa.CheckConstraint("format in ('pdf', 'docx')", name="ck_resume_export_format"),
    )
    op.create_index(
        "ix_resume_export_user_id_resume_version_id",
        "resume_export",
        ["user_id", "resume_version_id"],
    )

    op.create_table(
        "draft_message",
        sa.Column("id", UUID, primary_key=True),
        _user_id("draft_message"),
        sa.Column("application_id", UUID),
        sa.Column(
            "company_id",
            UUID,
            sa.ForeignKey("company.id", name="fk_draft_message_company_id_company"),
        ),
        sa.Column(
            "job_id", UUID, sa.ForeignKey("job.id", name="fk_draft_message_job_id_job")
        ),
        sa.Column("contact_id", UUID),
        sa.Column("channel", sa.String(32), nullable=False),
        sa.Column("subject", sa.String(300)),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("attached_cv_version_id", UUID),
        sa.Column("origin", sa.String(16), nullable=False, server_default="template"),
        sa.Column("template_version", sa.String(64)),
        sa.Column("prompt_version", sa.String(64)),
        sa.Column("language", sa.String(8), nullable=False, server_default="en"),
        sa.Column("status", sa.String(16), nullable=False, server_default="draft"),
        sa.Column(
            "meta", pg.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")
        ),
        sa.Column("used_at", TS),
        sa.Column("created_at", TS, nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", TS, nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("user_id", "id", name="uq_draft_message_user_id_id"),
        _same_user(
            "draft_message", "application_id", "application", "application", "CASCADE"
        ),
        _same_user(
            "draft_message",
            "attached_cv_version_id",
            "resume_version",
            "attached_cv",
        ),
        sa.CheckConstraint(
            "channel in ('email', 'linkedin_invite', 'linkedin_message', "
            "'cover_letter', 'follow_up')",
            name="ck_draft_message_channel",
        ),
        sa.CheckConstraint(
            "status in ('draft', 'used')", name="ck_draft_message_status"
        ),
        sa.CheckConstraint(
            "origin in ('template', 'manual')", name="ck_draft_message_origin"
        ),
    )
    # Deleting a contact keeps the draft but forgets the recipient (PG 15+).
    op.execute(
        "ALTER TABLE draft_message ADD CONSTRAINT fk_draft_message_contact_same_user "
        "FOREIGN KEY (user_id, contact_id) REFERENCES contact (user_id, id) "
        "ON DELETE SET NULL (contact_id)"
    )
    op.create_index(
        "ix_draft_message_user_id_application_id",
        "draft_message",
        ["user_id", "application_id"],
    )
    op.create_index(
        "ix_draft_message_user_id_company_id",
        "draft_message",
        ["user_id", "company_id"],
    )

    # The version sent with an application / a sent event.
    for table in ("application", "application_event"):
        op.add_column(table, sa.Column("resume_version_id", UUID))
        op.create_foreign_key(
            f"fk_{table}_resume_version_same_user",
            table,
            "resume_version",
            ["user_id", "resume_version_id"],
            ["user_id", "id"],
        )

    # Immutability guards.
    op.execute(
        "CREATE TRIGGER stored_file_immutable BEFORE UPDATE ON stored_file "
        "FOR EACH ROW EXECUTE FUNCTION reject_row_update()"
    )
    op.execute(
        "CREATE TRIGGER resume_export_immutable BEFORE UPDATE ON resume_export "
        "FOR EACH ROW EXECUTE FUNCTION reject_row_update()"
    )
    op.execute(RESUME_VERSION_GUARD)
    op.execute(
        "CREATE TRIGGER resume_version_guard BEFORE UPDATE ON resume_version "
        "FOR EACH ROW EXECUTE FUNCTION resume_version_guard()"
    )
    op.execute(DRAFT_MESSAGE_GUARD)
    op.execute(
        "CREATE TRIGGER draft_message_guard BEFORE UPDATE OR DELETE ON draft_message "
        "FOR EACH ROW EXECUTE FUNCTION draft_message_guard()"
    )

    for table in TABLES:
        for stmt in enable_owner_rls_sql(table):
            op.execute(stmt)
    op.execute(grant_sql("stored_file", "SELECT, INSERT"))
    op.execute(grant_sql("resume", "SELECT, INSERT, UPDATE"))
    op.execute(grant_sql("resume_version", "SELECT, INSERT"))
    op.execute('GRANT UPDATE (locked_at) ON "resume_version" TO ynr_app')
    op.execute(grant_sql("resume_tailoring", "SELECT, INSERT, UPDATE"))
    op.execute(grant_sql("resume_export", "SELECT, INSERT"))
    op.execute(grant_sql("draft_message", "SELECT, INSERT, UPDATE, DELETE"))


def downgrade() -> None:
    for table in ("application_event", "application"):
        op.drop_constraint(
            f"fk_{table}_resume_version_same_user", table, type_="foreignkey"
        )
        op.drop_column(table, "resume_version_id")
    for table in reversed(TABLES):
        for stmt in disable_owner_rls_sql(table):
            op.execute(stmt)
    op.execute("DROP TRIGGER IF EXISTS draft_message_guard ON draft_message")
    op.execute("DROP TRIGGER IF EXISTS resume_version_guard ON resume_version")
    op.execute("DROP TRIGGER IF EXISTS resume_export_immutable ON resume_export")
    op.execute("DROP TRIGGER IF EXISTS stored_file_immutable ON stored_file")
    for table in reversed(TABLES):
        op.drop_table(table)
    op.execute("DROP FUNCTION IF EXISTS draft_message_guard()")
    op.execute("DROP FUNCTION IF EXISTS resume_version_guard()")
