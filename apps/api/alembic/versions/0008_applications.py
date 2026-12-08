"""Applications CRM: application, application_contact, append-only
application_event and follow_up_task (+ standard owner RLS).

Additive only: no existing table is changed.
"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql as pg

from alembic import op
from app.db.rls import disable_owner_rls_sql, enable_owner_rls_sql, grant_sql

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None

TS = sa.DateTime(timezone=True)
UUID = pg.UUID(as_uuid=True)
TABLES = ("application", "application_contact", "application_event", "follow_up_task")

STATUSES = (
    "saved",
    "preparing",
    "sent",
    "replied",
    "interview",
    "offer",
    "rejected",
    "withdrawn",
    "closed",
)
CHANNELS = ("email", "linkedin", "web", "other")
EVENT_TYPES = (
    "created",
    "status_changed",
    "sent",
    "reply_human",
    "reply_auto",
    "bounce",
    "interview_scheduled",
    "note",
    "follow_up_due",
    "contact_added",
    "contact_removed",
    "reverted",
)
ORIGINS = ("manual", "gmail", "ai", "system")


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} in (" + ", ".join(f"'{v}'" for v in values) + ")"


def _id() -> sa.Column[object]:
    return sa.Column("id", UUID, primary_key=True)


def _timestamps() -> list[sa.Column[object]]:
    return [
        sa.Column("created_at", TS, nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", TS, nullable=False, server_default=sa.func.now()),
    ]


def _user_id(table: str) -> sa.Column[object]:
    return sa.Column(
        "user_id",
        UUID,
        sa.ForeignKey("user.id", ondelete="CASCADE", name=f"fk_{table}_user_id_user"),
        nullable=False,
    )


def _same_user_application_fk(table: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        ["user_id", "application_id"],
        ["application.user_id", "application.id"],
        ondelete="CASCADE",
        name=f"fk_{table}_application_same_user",
    )


def upgrade() -> None:
    op.create_table(
        "application",
        _id(),
        _user_id("application"),
        sa.Column(
            "company_id",
            UUID,
            sa.ForeignKey("company.id", name="fk_application_company_id_company"),
            nullable=False,
        ),
        sa.Column(
            "job_id",
            UUID,
            sa.ForeignKey("job.id", name="fk_application_job_id_job"),
        ),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("title", sa.String(500)),
        sa.Column("status", sa.String(16), nullable=False, server_default="saved"),
        sa.Column(
            "status_origin", sa.String(16), nullable=False, server_default="manual"
        ),
        sa.Column(
            "channels",
            pg.ARRAY(sa.String(16)),
            nullable=False,
            server_default=sa.text("'{}'::varchar[]"),
        ),
        sa.Column("cv_label", sa.String(300)),
        sa.Column("notes", sa.Text()),
        sa.Column("applied_at", TS),
        sa.Column("last_human_reply_at", TS),
        sa.Column("last_activity_at", TS, nullable=False, server_default=sa.func.now()),
        *_timestamps(),
        sa.UniqueConstraint("user_id", "id", name="uq_application_user_id_id"),
        sa.CheckConstraint(
            _in("kind", ("posted", "spontaneous")), name="ck_application_kind"
        ),
        sa.CheckConstraint(
            "(kind = 'posted') = (job_id is not null)", name="ck_application_kind_job"
        ),
        sa.CheckConstraint(_in("status", STATUSES), name="ck_application_status"),
        sa.CheckConstraint(
            _in("status_origin", ORIGINS), name="ck_application_status_origin"
        ),
        sa.CheckConstraint(
            "channels <@ array["
            + ", ".join(f"'{c}'" for c in CHANNELS)
            + "]::varchar[]",
            name="ck_application_channels",
        ),
    )
    op.create_index(
        "ix_application_user_id_status", "application", ["user_id", "status"]
    )
    op.create_index(
        "ix_application_user_id_company_id", "application", ["user_id", "company_id"]
    )
    # At most one active application per (user, job); re-applying after a
    # terminal status is allowed.
    op.create_index(
        "uq_application_active_job",
        "application",
        ["user_id", "job_id"],
        unique=True,
        postgresql_where=sa.text(
            "job_id is not null and status not in ('rejected', 'withdrawn', 'closed')"
        ),
    )

    op.create_table(
        "application_contact",
        _id(),
        _user_id("application_contact"),
        sa.Column("application_id", UUID, nullable=False),
        sa.Column("contact_id", UUID, nullable=False),
        sa.Column("role", sa.String(100)),
        *_timestamps(),
        _same_user_application_fk("application_contact"),
        sa.ForeignKeyConstraint(
            ["user_id", "contact_id"],
            ["contact.user_id", "contact.id"],
            ondelete="CASCADE",
            name="fk_application_contact_contact_same_user",
        ),
        sa.UniqueConstraint(
            "user_id",
            "application_id",
            "contact_id",
            name="uq_application_contact_user_id_application_id_contact_id",
        ),
    )

    op.create_table(
        "application_event",
        _id(),
        _user_id("application_event"),
        sa.Column("application_id", UUID, nullable=False),
        sa.Column("type", sa.String(32), nullable=False),
        sa.Column("origin", sa.String(16), nullable=False, server_default="manual"),
        sa.Column("channel", sa.String(16)),
        sa.Column("from_status", sa.String(16)),
        sa.Column("to_status", sa.String(16)),
        sa.Column(
            "payload", pg.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")
        ),
        sa.Column("explanation", sa.Text()),
        sa.Column("occurred_at", TS, nullable=False),
        sa.Column("recorded_at", TS, nullable=False, server_default=sa.func.now()),
        sa.Column("idempotency_key", sa.String(200), nullable=False),
        sa.Column("reverts_event_id", UUID),
        _same_user_application_fk("application_event"),
        sa.ForeignKeyConstraint(
            ["user_id", "reverts_event_id"],
            ["application_event.user_id", "application_event.id"],
            name="fk_application_event_reverts_same_user",
        ),
        sa.UniqueConstraint("user_id", "id", name="uq_application_event_user_id_id"),
        sa.UniqueConstraint(
            "user_id",
            "idempotency_key",
            name="uq_application_event_user_id_idempotency_key",
        ),
        sa.CheckConstraint(_in("type", EVENT_TYPES), name="ck_application_event_type"),
        sa.CheckConstraint(_in("origin", ORIGINS), name="ck_application_event_origin"),
        sa.CheckConstraint(
            "channel is null or " + _in("channel", CHANNELS),
            name="ck_application_event_channel",
        ),
        sa.CheckConstraint(
            "to_status is null or " + _in("to_status", STATUSES),
            name="ck_application_event_to_status",
        ),
        sa.CheckConstraint(
            "from_status is null or " + _in("from_status", STATUSES),
            name="ck_application_event_from_status",
        ),
        sa.CheckConstraint(
            "(type = 'reverted') = (reverts_event_id is not null)",
            name="ck_application_event_reverts",
        ),
        sa.CheckConstraint(
            "type <> 'status_changed' or to_status is not null",
            name="ck_application_event_status_target",
        ),
    )
    op.create_index(
        "ix_application_event_application_id_occurred_at",
        "application_event",
        ["application_id", "occurred_at"],
    )
    op.create_index(
        "ix_application_event_user_id_type_occurred_at",
        "application_event",
        ["user_id", "type", "occurred_at"],
    )
    # An event can be reverted at most once.
    op.create_index(
        "uq_application_event_reverts_event_id",
        "application_event",
        ["reverts_event_id"],
        unique=True,
        postgresql_where=sa.text("reverts_event_id is not null"),
    )
    op.execute(
        "CREATE TRIGGER application_event_immutable BEFORE UPDATE ON application_event "
        "FOR EACH ROW EXECUTE FUNCTION reject_row_update()"
    )

    op.create_table(
        "follow_up_task",
        _id(),
        _user_id("follow_up_task"),
        sa.Column("application_id", UUID, nullable=False),
        sa.Column("source_event_id", UUID),
        sa.Column("due_at", TS, nullable=False),
        sa.Column("original_due_at", TS, nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="open"),
        sa.Column("origin", sa.String(16), nullable=False, server_default="system"),
        sa.Column("cancel_reason", sa.String(32)),
        sa.Column("cancelled_by_event_id", UUID),
        sa.Column("completed_at", TS),
        sa.Column("cancelled_at", TS),
        *_timestamps(),
        _same_user_application_fk("follow_up_task"),
        sa.ForeignKeyConstraint(
            ["user_id", "source_event_id"],
            ["application_event.user_id", "application_event.id"],
            name="fk_follow_up_task_source_event_same_user",
        ),
        sa.ForeignKeyConstraint(
            ["user_id", "cancelled_by_event_id"],
            ["application_event.user_id", "application_event.id"],
            name="fk_follow_up_task_cancelled_by_event_same_user",
        ),
        sa.UniqueConstraint("user_id", "id", name="uq_follow_up_task_user_id_id"),
        sa.CheckConstraint(
            _in("status", ("open", "done", "cancelled")),
            name="ck_follow_up_task_status",
        ),
        sa.CheckConstraint(
            _in("origin", ("system", "manual")), name="ck_follow_up_task_origin"
        ),
    )
    op.create_index(
        "uq_follow_up_task_open_application",
        "follow_up_task",
        ["application_id"],
        unique=True,
        postgresql_where=sa.text("status = 'open'"),
    )
    op.create_index(
        "ix_follow_up_task_user_id_status_due_at",
        "follow_up_task",
        ["user_id", "status", "due_at"],
    )

    for table in TABLES:
        for stmt in enable_owner_rls_sql(table):
            op.execute(stmt)
    op.execute(grant_sql("application", "SELECT, INSERT, UPDATE"))
    op.execute(grant_sql("application_contact", "SELECT, INSERT, UPDATE, DELETE"))
    # Events are append-only for the runtime role (plus the BEFORE UPDATE trigger).
    op.execute(grant_sql("application_event", "SELECT, INSERT"))
    op.execute(grant_sql("follow_up_task", "SELECT, INSERT, UPDATE"))


def downgrade() -> None:
    for table in reversed(TABLES):
        for stmt in disable_owner_rls_sql(table):
            op.execute(stmt)
    op.drop_table("follow_up_task")
    op.execute(
        "DROP TRIGGER IF EXISTS application_event_immutable ON application_event"
    )
    op.drop_table("application_event")
    op.drop_table("application_contact")
    op.drop_table("application")
