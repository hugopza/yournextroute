"""Row-level security conventions shared by migrations and schema tests.

Every private table (one with a ``user_id`` column) gets RLS enabled and the
standard owner policy. The policy is fail-closed: when ``app.user_id`` is not
set for the current transaction, ``app_current_user_id()`` returns NULL and no
row matches. The runtime role ``ynr_app`` is neither the table owner nor
``BYPASSRLS``, so policies always apply to it.

Do not change the SQL emitted for an existing helper: migrations that already
ran depend on it. Add a new helper instead.
"""

APP_ROLE = "ynr_app"
USER_ID_SETTING = "app.user_id"
SESSION_TOKEN_SETTING = "app.session_token_hash"
STANDARD_POLICY_SUFFIX = "_owner_isolation"


def enable_owner_rls_sql(table: str) -> list[str]:
    """Statements enabling RLS + the standard ``user_id`` policy on ``table``."""
    policy = f"{table}{STANDARD_POLICY_SUFFIX}"
    return [
        f'ALTER TABLE "{table}" ENABLE ROW LEVEL SECURITY',
        (
            f'CREATE POLICY {policy} ON "{table}" '
            "USING (user_id = app_current_user_id()) "
            "WITH CHECK (user_id = app_current_user_id())"
        ),
    ]


def disable_owner_rls_sql(table: str) -> list[str]:
    policy = f"{table}{STANDARD_POLICY_SUFFIX}"
    return [
        f'DROP POLICY IF EXISTS {policy} ON "{table}"',
        f'ALTER TABLE "{table}" DISABLE ROW LEVEL SECURITY',
    ]


VISIBILITY_POLICY_SUFFIX = "_visibility"


def enable_catalog_visibility_rls_sql(table: str) -> list[str]:
    """RLS for shared catalog tables with a nullable ``owner_user_id``.

    A row is visible and writable when it is shared (``owner_user_id IS NULL``)
    or owned by the current user. Without a user context only shared rows
    match, so background sync never sees or creates private rows by accident.
    """
    policy = f"{table}{VISIBILITY_POLICY_SUFFIX}"
    condition = "(owner_user_id IS NULL OR owner_user_id = app_current_user_id())"
    return [
        f'ALTER TABLE "{table}" ENABLE ROW LEVEL SECURITY',
        f'CREATE POLICY {policy} ON "{table}" USING {condition} WITH CHECK {condition}',
    ]


def disable_catalog_visibility_rls_sql(table: str) -> list[str]:
    policy = f"{table}{VISIBILITY_POLICY_SUFFIX}"
    return [
        f'DROP POLICY IF EXISTS {policy} ON "{table}"',
        f'ALTER TABLE "{table}" DISABLE ROW LEVEL SECURITY',
    ]


def grant_sql(table: str, privileges: str) -> str:
    return f'GRANT {privileges} ON "{table}" TO {APP_ROLE}'
