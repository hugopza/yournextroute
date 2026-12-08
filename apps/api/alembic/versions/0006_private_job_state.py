"""Private per-user tables: source_subscription, user_job, user_company,
contact (+ standard owner RLS)."""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql as pg

from alembic import op
from app.db.rls import disable_owner_rls_sql, enable_owner_rls_sql, grant_sql

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None

TS = sa.DateTime(timezone=True)
UUID = pg.UUID(as_uuid=True)
PRIVATE_TABLES = ("source_subscription", "user_job", "user_company", "contact")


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


def upgrade() -> None:
    op.create_table(
        "source_subscription",
        _id(),
        _user_id("source_subscription"),
        sa.Column(
            "source_id",
            UUID,
            sa.ForeignKey(
                "source.id",
                ondelete="CASCADE",
                name="fk_source_subscription_source_id_source",
            ),
            nullable=False,
        ),
        sa.Column("status", sa.String(16), nullable=False, server_default="active"),
        sa.Column("interval_hours", sa.Integer(), nullable=False, server_default="6"),
        *_timestamps(),
        sa.UniqueConstraint(
            "user_id", "source_id", name="uq_source_subscription_user_id_source_id"
        ),
        sa.UniqueConstraint("user_id", "id", name="uq_source_subscription_user_id_id"),
        sa.CheckConstraint(
            "status in ('active', 'paused', 'removed')",
            name="ck_source_subscription_status",
        ),
        sa.CheckConstraint(
            "interval_hours between 1 and 168",
            name="ck_source_subscription_interval_hours",
        ),
    )

    op.create_table(
        "user_job",
        _id(),
        _user_id("user_job"),
        sa.Column(
            "job_id",
            UUID,
            sa.ForeignKey("job.id", ondelete="CASCADE", name="fk_user_job_job_id_job"),
            nullable=False,
        ),
        sa.Column("state", sa.String(16), nullable=False, server_default="new"),
        sa.Column("state_changed_at", TS),
        sa.Column("notes", sa.Text()),
        *_timestamps(),
        sa.UniqueConstraint("user_id", "job_id", name="uq_user_job_user_id_job_id"),
        sa.UniqueConstraint("user_id", "id", name="uq_user_job_user_id_id"),
        sa.CheckConstraint(
            "state in ('new', 'saved', 'dismissed')", name="ck_user_job_state"
        ),
    )
    op.create_index("ix_user_job_user_id_state", "user_job", ["user_id", "state"])

    op.create_table(
        "user_company",
        _id(),
        _user_id("user_company"),
        sa.Column(
            "company_id",
            UUID,
            sa.ForeignKey(
                "company.id",
                ondelete="CASCADE",
                name="fk_user_company_company_id_company",
            ),
            nullable=False,
        ),
        sa.Column("watching", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("notes", sa.Text()),
        sa.Column("fit_reason", sa.Text()),
        *_timestamps(),
        sa.UniqueConstraint(
            "user_id", "company_id", name="uq_user_company_user_id_company_id"
        ),
        sa.UniqueConstraint("user_id", "id", name="uq_user_company_user_id_id"),
    )

    op.create_table(
        "contact",
        _id(),
        _user_id("contact"),
        sa.Column(
            "company_id",
            UUID,
            sa.ForeignKey(
                "company.id", ondelete="CASCADE", name="fk_contact_company_id_company"
            ),
            nullable=False,
        ),
        sa.Column("kind", sa.String(32), nullable=False),
        sa.Column("name", sa.String(300)),
        sa.Column("role", sa.String(300)),
        sa.Column("email", sa.String(320)),
        sa.Column("profile_url", sa.String(2000)),
        sa.Column(
            "verification", sa.String(16), nullable=False, server_default="unverified"
        ),
        sa.Column("confidence", sa.String(16)),
        sa.Column("source_url", sa.String(2000)),
        sa.Column("verified_at", TS),
        sa.Column("notes", sa.Text()),
        *_timestamps(),
        sa.UniqueConstraint("user_id", "id", name="uq_contact_user_id_id"),
        sa.CheckConstraint(
            "kind in ('generic_email', 'person')", name="ck_contact_kind"
        ),
        sa.CheckConstraint(
            "verification in ('verified', 'unverified', 'inferred')",
            name="ck_contact_verification",
        ),
        sa.CheckConstraint(
            "confidence is null or confidence in ('high', 'medium', 'low')",
            name="ck_contact_confidence",
        ),
        sa.CheckConstraint(
            "name is not null or email is not null", name="ck_contact_name_or_email"
        ),
    )
    op.create_index(
        "ix_contact_user_id_company_id", "contact", ["user_id", "company_id"]
    )
    op.create_index(
        "uq_contact_user_company_email",
        "contact",
        ["user_id", "company_id", sa.literal_column("lower(email)")],
        unique=True,
        postgresql_where=sa.text("email is not null"),
    )

    for table in PRIVATE_TABLES:
        for stmt in enable_owner_rls_sql(table):
            op.execute(stmt)
        op.execute(grant_sql(table, "SELECT, INSERT, UPDATE, DELETE"))


def downgrade() -> None:
    for table in reversed(PRIVATE_TABLES):
        for stmt in disable_owner_rls_sql(table):
            op.execute(stmt)
        op.drop_table(table)
