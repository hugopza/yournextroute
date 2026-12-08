"""Applications hardening after review R-111 (additive only).

* ``idempotency_request``: a client key is reserved (unique per user) with a
  fingerprint of the request *before* any work, so concurrent identical
  requests serialise on the key and a reused key with another payload is
  rejected.
* Same-application event references: undo (``reverts_event_id``) and
  follow-up event references must point at an event of the *same*
  application (new composite FKs including ``application_id``; the older,
  weaker FKs stay and are implied by the new ones).
* ``application_catalog_visibility`` trigger: an application may reference
  only shared or own companies/jobs, even if a write bypasses the service.
"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql as pg

from alembic import op
from app.db.rls import disable_owner_rls_sql, enable_owner_rls_sql, grant_sql

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None

TS = sa.DateTime(timezone=True)
UUID = pg.UUID(as_uuid=True)

CATALOG_TRIGGER_FN = """
CREATE FUNCTION application_check_catalog_visibility() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM company c
        WHERE c.id = NEW.company_id
          AND (c.owner_user_id IS NULL OR c.owner_user_id = NEW.user_id)
    ) THEN
        RAISE EXCEPTION 'application references a company not visible to its owner'
            USING ERRCODE = 'foreign_key_violation';
    END IF;
    IF NEW.job_id IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM job j
        WHERE j.id = NEW.job_id
          AND (j.owner_user_id IS NULL OR j.owner_user_id = NEW.user_id)
    ) THEN
        RAISE EXCEPTION 'application references a job not visible to its owner'
            USING ERRCODE = 'foreign_key_violation';
    END IF;
    RETURN NEW;
END;
$$
"""


def upgrade() -> None:
    op.create_table(
        "idempotency_request",
        sa.Column("id", UUID, primary_key=True),
        sa.Column(
            "user_id",
            UUID,
            sa.ForeignKey(
                "user.id",
                ondelete="CASCADE",
                name="fk_idempotency_request_user_id_user",
            ),
            nullable=False,
        ),
        sa.Column("key", sa.String(100), nullable=False),
        sa.Column("scope", sa.String(64), nullable=False),
        sa.Column("fingerprint", sa.String(64), nullable=False),
        sa.Column("application_id", UUID),
        sa.Column("event_id", UUID),
        sa.Column("created_at", TS, nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint(
            "user_id", "key", name="uq_idempotency_request_user_id_key"
        ),
        sa.ForeignKeyConstraint(
            ["user_id", "application_id"],
            ["application.user_id", "application.id"],
            ondelete="CASCADE",
            name="fk_idempotency_request_application_same_user",
        ),
    )
    for stmt in enable_owner_rls_sql("idempotency_request"):
        op.execute(stmt)
    op.execute(grant_sql("idempotency_request", "SELECT, INSERT, UPDATE"))

    op.create_unique_constraint(
        "uq_application_event_user_id_application_id_id",
        "application_event",
        ["user_id", "application_id", "id"],
    )
    op.create_foreign_key(
        "fk_application_event_reverts_same_application",
        "application_event",
        "application_event",
        ["user_id", "application_id", "reverts_event_id"],
        ["user_id", "application_id", "id"],
    )
    for column in ("source_event_id", "cancelled_by_event_id"):
        op.create_foreign_key(
            f"fk_follow_up_task_{column}_same_application",
            "follow_up_task",
            "application_event",
            ["user_id", "application_id", column],
            ["user_id", "application_id", "id"],
        )

    op.execute(CATALOG_TRIGGER_FN)
    op.execute(
        "CREATE TRIGGER application_catalog_visibility "
        "BEFORE INSERT OR UPDATE OF company_id, job_id, user_id ON application "
        "FOR EACH ROW EXECUTE FUNCTION application_check_catalog_visibility()"
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS application_catalog_visibility ON application")
    op.execute("DROP FUNCTION IF EXISTS application_check_catalog_visibility()")
    for column in ("source_event_id", "cancelled_by_event_id"):
        op.drop_constraint(
            f"fk_follow_up_task_{column}_same_application",
            "follow_up_task",
            type_="foreignkey",
        )
    op.drop_constraint(
        "fk_application_event_reverts_same_application",
        "application_event",
        type_="foreignkey",
    )
    op.drop_constraint(
        "uq_application_event_user_id_application_id_id",
        "application_event",
        type_="unique",
    )
    for stmt in disable_owner_rls_sql("idempotency_request"):
        op.execute(stmt)
    op.drop_table("idempotency_request")
