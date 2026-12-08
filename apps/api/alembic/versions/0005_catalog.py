"""Shared catalog: company, source, job, job_source, sync_run.

``company`` and ``job`` carry a nullable ``owner_user_id`` (NULL = shared,
set = private manual entry) and get a visibility RLS policy: the runtime role
sees shared rows plus its own. ``source``, ``job_source`` and ``sync_run`` hold
only public posting data and are scoped by the repositories.
"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql as pg

from alembic import op
from app.db.rls import (
    disable_catalog_visibility_rls_sql,
    enable_catalog_visibility_rls_sql,
    grant_sql,
)

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

TS = sa.DateTime(timezone=True)
UUID = pg.UUID(as_uuid=True)
JSONB = pg.JSONB()


def _id() -> sa.Column[object]:
    return sa.Column("id", UUID, primary_key=True)


def _timestamps() -> list[sa.Column[object]]:
    return [
        sa.Column("created_at", TS, nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", TS, nullable=False, server_default=sa.func.now()),
    ]


ATS_TYPES = (
    "greenhouse",
    "ashby",
    "lever",
    "personio",
    "workable",
    "teamtailor",
    "smartrecruiters",
    "recruitee",
    "other",
    "unknown",
)


def upgrade() -> None:
    op.create_table(
        "company",
        _id(),
        sa.Column(
            "owner_user_id",
            UUID,
            sa.ForeignKey(
                "user.id", ondelete="CASCADE", name="fk_company_owner_user_id_user"
            ),
        ),
        sa.Column("name", sa.String(300), nullable=False),
        sa.Column("name_norm", sa.String(300), nullable=False),
        sa.Column("website", sa.String(2000)),
        sa.Column("domain", sa.String(253)),
        sa.Column("description", sa.Text()),
        sa.Column("sector", sa.String(200)),
        sa.Column("city", sa.String(200)),
        sa.Column("country", sa.String(100)),
        sa.Column("careers_url", sa.String(2000)),
        sa.Column("linkedin_company_url", sa.String(2000)),
        sa.Column("ats_type", sa.String(32)),
        sa.Column("ats_token", sa.String(128)),
        sa.Column(
            "ats_verified", sa.Boolean(), nullable=False, server_default=sa.false()
        ),
        sa.Column(
            "is_startup", sa.Boolean(), nullable=False, server_default=sa.false()
        ),
        sa.Column("founded_year", sa.Integer()),
        sa.Column("size_hint", sa.String(100)),
        sa.Column("stage", sa.String(200)),
        sa.Column(
            "tech_tags", JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")
        ),
        sa.Column(
            "provenance", JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")
        ),
        *_timestamps(),
        sa.CheckConstraint(
            "ats_type is null or ats_type in ("
            + ", ".join(f"'{t}'" for t in ATS_TYPES)
            + ")",
            name="ck_company_ats_type",
        ),
    )
    op.create_index("ix_company_name_norm", "company", ["name_norm"])
    op.create_index("ix_company_owner_user_id", "company", ["owner_user_id"])
    op.create_index(
        "uq_company_shared_domain",
        "company",
        ["domain"],
        unique=True,
        postgresql_where=sa.text("owner_user_id is null and domain is not null"),
    )

    op.create_table(
        "source",
        _id(),
        sa.Column("source_type", sa.String(32), nullable=False),
        sa.Column("board_token", sa.String(128)),
        sa.Column("name", sa.String(300), nullable=False),
        sa.Column(
            "config", JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")
        ),
        sa.Column(
            "company_id",
            UUID,
            sa.ForeignKey(
                "company.id", ondelete="SET NULL", name="fk_source_company_id_company"
            ),
        ),
        sa.Column("health", sa.String(16), nullable=False, server_default="unknown"),
        sa.Column("last_attempt_at", TS),
        sa.Column("last_success_at", TS),
        sa.Column(
            "consecutive_failures", sa.Integer(), nullable=False, server_default="0"
        ),
        sa.Column("last_error", sa.Text()),
        *_timestamps(),
        sa.UniqueConstraint(
            "source_type", "board_token", name="uq_source_source_type_board_token"
        ),
        sa.CheckConstraint(
            "source_type in ('greenhouse', 'ashby', 'lever', 'manual')",
            name="ck_source_source_type",
        ),
        sa.CheckConstraint(
            "health in ('unknown', 'ok', 'degraded', 'failing', 'unsupported')",
            name="ck_source_health",
        ),
        sa.CheckConstraint(
            "source_type = 'manual' or board_token is not null",
            name="ck_source_board_token_required",
        ),
    )
    op.create_index("ix_source_company_id", "source", ["company_id"])

    op.create_table(
        "job",
        _id(),
        sa.Column(
            "owner_user_id",
            UUID,
            sa.ForeignKey(
                "user.id", ondelete="CASCADE", name="fk_job_owner_user_id_user"
            ),
        ),
        sa.Column(
            "company_id",
            UUID,
            sa.ForeignKey(
                "company.id", ondelete="SET NULL", name="fk_job_company_id_company"
            ),
        ),
        sa.Column("company_name", sa.String(300)),
        sa.Column("title", sa.String(500), nullable=False),
        sa.Column("canonical_url", sa.String(2000), nullable=False),
        sa.Column("canonical_url_hash", sa.String(64), nullable=False),
        sa.Column("apply_url", sa.String(2000)),
        sa.Column("location_raw", sa.String(500)),
        sa.Column("city", sa.String(200)),
        sa.Column("country", sa.String(100)),
        sa.Column("workplace", sa.String(16), nullable=False, server_default="unknown"),
        sa.Column("employment_type", sa.String(100)),
        sa.Column("department", sa.String(300)),
        sa.Column("seniority", sa.String(32)),
        sa.Column("seniority_evidence", sa.String(200)),
        sa.Column("description_html", sa.Text()),
        sa.Column("description_html_safe", sa.Text()),
        sa.Column("description_text", sa.Text()),
        sa.Column("posted_at", TS),
        sa.Column("source_updated_at", TS),
        sa.Column("first_seen_at", TS, nullable=False),
        sa.Column("last_seen_at", TS, nullable=False),
        sa.Column("status", sa.String(24), nullable=False, server_default="open"),
        sa.Column("closed_at", TS),
        sa.Column("closed_evidence", JSONB),
        sa.Column("content_hash", sa.String(64), nullable=False),
        sa.Column("fingerprint", sa.String(64)),
        sa.Column(
            "possible_duplicate_of_id",
            UUID,
            sa.ForeignKey(
                "job.id",
                ondelete="SET NULL",
                name="fk_job_possible_duplicate_of_id_job",
            ),
        ),
        *_timestamps(),
        sa.CheckConstraint(
            "status in ('open', 'closed_evidence', 'unknown')", name="ck_job_status"
        ),
        sa.CheckConstraint(
            "workplace in ('remote', 'hybrid', 'onsite', 'unknown')",
            name="ck_job_workplace",
        ),
        sa.CheckConstraint(
            "status <> 'closed_evidence' or closed_at is not null",
            name="ck_job_closed_has_timestamp",
        ),
    )
    op.create_index("ix_job_canonical_url_hash", "job", ["canonical_url_hash"])
    op.create_index("ix_job_company_id", "job", ["company_id"])
    op.create_index("ix_job_fingerprint", "job", ["fingerprint"])
    op.create_index("ix_job_owner_user_id", "job", ["owner_user_id"])
    op.create_index(
        "ix_job_status_last_seen_at",
        "job",
        ["status", sa.literal_column("last_seen_at desc")],
    )

    op.create_table(
        "job_source",
        _id(),
        sa.Column(
            "job_id",
            UUID,
            sa.ForeignKey(
                "job.id", ondelete="CASCADE", name="fk_job_source_job_id_job"
            ),
            nullable=False,
        ),
        sa.Column(
            "source_id",
            UUID,
            sa.ForeignKey(
                "source.id", ondelete="CASCADE", name="fk_job_source_source_id_source"
            ),
            nullable=False,
        ),
        sa.Column("external_id", sa.String(200), nullable=False),
        sa.Column("source_url", sa.String(2000), nullable=False),
        sa.Column("payload_hash", sa.String(64)),
        sa.Column("endpoint", sa.String(2000)),
        sa.Column("first_seen_at", TS, nullable=False),
        sa.Column("last_seen_at", TS, nullable=False),
        sa.Column("missing_runs", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("gone_at", TS),
        *_timestamps(),
        sa.UniqueConstraint(
            "source_id", "external_id", name="uq_job_source_source_id_external_id"
        ),
    )
    op.create_index("ix_job_source_job_id", "job_source", ["job_id"])

    op.create_table(
        "sync_run",
        _id(),
        sa.Column(
            "source_id",
            UUID,
            sa.ForeignKey(
                "source.id", ondelete="CASCADE", name="fk_sync_run_source_id_source"
            ),
            nullable=False,
        ),
        sa.Column("trigger", sa.String(16), nullable=False),
        sa.Column(
            "triggered_by_user_id",
            UUID,
            sa.ForeignKey(
                "user.id",
                ondelete="SET NULL",
                name="fk_sync_run_triggered_by_user_id_user",
            ),
        ),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("started_at", TS, nullable=False),
        sa.Column("finished_at", TS),
        sa.Column(
            "is_full_listing", sa.Boolean(), nullable=False, server_default=sa.false()
        ),
        sa.Column("fetched_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("updated_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("unchanged_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("closed_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("reopened_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("item_error_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("error_code", sa.String(64)),
        sa.Column("error_message", sa.Text()),
        sa.Column(
            "errors", JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")
        ),
        sa.CheckConstraint(
            "trigger in ('schedule', 'manual', 'import')", name="ck_sync_run_trigger"
        ),
        sa.CheckConstraint(
            "status in ('running', 'succeeded', 'partial', 'failed')",
            name="ck_sync_run_status",
        ),
    )
    op.create_index(
        "ix_sync_run_source_id_started_at",
        "sync_run",
        ["source_id", sa.literal_column("started_at desc")],
    )
    op.create_index(
        "uq_sync_run_one_running_per_source",
        "sync_run",
        ["source_id"],
        unique=True,
        postgresql_where=sa.text("status = 'running'"),
    )

    for table in ("company", "job"):
        for stmt in enable_catalog_visibility_rls_sql(table):
            op.execute(stmt)

    # Catalog rows are never deleted by the runtime role (closing is a status).
    for table in ("company", "source", "job", "job_source", "sync_run"):
        op.execute(grant_sql(table, "SELECT, INSERT, UPDATE"))


def downgrade() -> None:
    for table in ("job", "company"):
        for stmt in disable_catalog_visibility_rls_sql(table):
            op.execute(stmt)
    op.drop_table("sync_run")
    op.drop_table("job_source")
    op.drop_table("job")
    op.drop_table("source")
    op.drop_table("company")
