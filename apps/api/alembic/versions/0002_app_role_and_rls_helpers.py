"""Runtime role ynr_app and RLS helper functions.

The role is cluster-wide, so it is created only if missing and is never dropped
by a downgrade (other databases on the same server, e.g. the test database,
share it). It is created NOLOGIN; alembic/env.py grants LOGIN + password from
APP_DATABASE_URL after upgrading.
"""

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'ynr_app') THEN
                CREATE ROLE ynr_app NOLOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB
                    NOCREATEROLE NOREPLICATION;
            END IF;
        END
        $$;
        """
    )
    # Defensive: if the role pre-existed with dangerous attributes, strip them.
    op.execute("ALTER ROLE ynr_app NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE")
    op.execute("GRANT USAGE ON SCHEMA public TO ynr_app")

    # Fail-closed accessors for the per-transaction context (set_config(..., true)).
    op.execute(
        """
        CREATE FUNCTION app_current_user_id() RETURNS uuid
        LANGUAGE sql STABLE PARALLEL SAFE AS
        $$ SELECT nullif(current_setting('app.user_id', true), '')::uuid $$
        """
    )
    op.execute(
        """
        CREATE FUNCTION app_current_session_token_hash() RETURNS text
        LANGUAGE sql STABLE PARALLEL SAFE AS
        $$ SELECT nullif(current_setting('app.session_token_hash', true), '') $$
        """
    )
    # Trigger function for append-only / immutable tables.
    op.execute(
        """
        CREATE FUNCTION reject_row_update() RETURNS trigger
        LANGUAGE plpgsql AS
        $$
        BEGIN
            RAISE EXCEPTION 'rows of % are immutable', TG_TABLE_NAME
                USING ERRCODE = 'restrict_violation';
        END
        $$
        """
    )


def downgrade() -> None:
    op.execute("DROP FUNCTION IF EXISTS reject_row_update()")
    op.execute("DROP FUNCTION IF EXISTS app_current_session_token_hash()")
    op.execute("DROP FUNCTION IF EXISTS app_current_user_id()")
    op.execute("REVOKE USAGE ON SCHEMA public FROM ynr_app")
