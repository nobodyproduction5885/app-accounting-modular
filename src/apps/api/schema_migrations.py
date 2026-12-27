"""Explicit repository-owned schema migrations.

The project deliberately avoids adding an external migration dependency to the
hash-locked runtime. Migrations use SQLAlchemy inspection/DDL and are versioned
in the database. Unknown/non-supported legacy shapes fail closed.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import inspect, text
from sqlalchemy.engine import Connection, Engine
from sqlmodel import SQLModel

CURRENT_SCHEMA_VERSION = 8
_MIGRATION_TABLE = "modacct_schema_migration"


def _table_names(connection: Connection) -> set[str]:
    return set(inspect(connection).get_table_names())


def _columns(connection: Connection, table: str) -> dict[str, dict[str, Any]]:
    return {str(item["name"]): dict(item) for item in inspect(connection).get_columns(table)}


def _ensure_migration_table(connection: Connection) -> None:
    connection.execute(
        text(
            f"""
            CREATE TABLE IF NOT EXISTS {_MIGRATION_TABLE} (
                version INTEGER PRIMARY KEY,
                name VARCHAR(160) NOT NULL,
                applied_at VARCHAR(64) NOT NULL
            )
            """
        )
    )


def _current_version(connection: Connection) -> int:
    row = connection.execute(text(f"SELECT MAX(version) FROM {_MIGRATION_TABLE}")).scalar_one_or_none()
    return int(row or 0)


def _record(connection: Connection, version: int, name: str) -> None:
    connection.execute(
        text(f"INSERT INTO {_MIGRATION_TABLE} (version, name, applied_at) VALUES (:version, :name, :applied_at)"),
        {
            "version": version,
            "name": name,
            "applied_at": datetime.now(UTC).isoformat(),
        },
    )


def _migration_workspace_settings(connection: Connection) -> None:
    if "organization" not in _table_names(connection):
        raise RuntimeError("Legacy database is missing organization table")
    columns = _columns(connection, "organization")
    additions = (
        ("profile", "VARCHAR(32) NOT NULL DEFAULT 'ORGANIZATION'"),
        ("base_currency", "VARCHAR(3) NOT NULL DEFAULT 'USD'"),
        ("fiscal_year_start_month", "INTEGER NOT NULL DEFAULT 1"),
        ("timezone", "VARCHAR(64) NOT NULL DEFAULT 'UTC'"),
        ("locale", "VARCHAR(32) NOT NULL DEFAULT 'en-US'"),
    )
    for name, ddl in additions:
        if name not in columns:
            connection.execute(text(f'ALTER TABLE organization ADD COLUMN "{name}" {ddl}'))


def _is_decimal_column(connection: Connection, table: str, column: str) -> bool:
    info = _columns(connection, table).get(column)
    if info is None:
        raise RuntimeError(f"Legacy database is missing {table}.{column}")
    rendered = str(info["type"]).upper()
    return "NUMERIC" in rendered or "DECIMAL" in rendered


def _rebuild_sqlite_money_table(connection: Connection, table: str) -> None:
    if table == "journalentry":
        connection.execute(
            text(
                """
                CREATE TABLE __modacct_journalentry_new (
                    id INTEGER NOT NULL PRIMARY KEY,
                    transaction_id INTEGER NOT NULL,
                    account_id INTEGER NOT NULL,
                    debit NUMERIC(20, 4) NOT NULL,
                    credit NUMERIC(20, 4) NOT NULL,
                    currency VARCHAR NOT NULL,
                    FOREIGN KEY(transaction_id) REFERENCES "transaction" (id),
                    FOREIGN KEY(account_id) REFERENCES account (id)
                )
                """
            )
        )
        connection.execute(
            text(
                """
                INSERT INTO __modacct_journalentry_new
                    (id, transaction_id, account_id, debit, credit, currency)
                SELECT id, transaction_id, account_id,
                       ROUND(COALESCE(debit, 0), 4),
                       ROUND(COALESCE(credit, 0), 4),
                       currency
                FROM journalentry
                """
            )
        )
        connection.execute(text("DROP TABLE journalentry"))
        connection.execute(text("ALTER TABLE __modacct_journalentry_new RENAME TO journalentry"))
        return

    if table == "stagedposting":
        connection.execute(
            text(
                """
                CREATE TABLE __modacct_stagedposting_new (
                    id INTEGER NOT NULL PRIMARY KEY,
                    staged_transaction_id INTEGER NOT NULL,
                    account_id INTEGER,
                    account_code VARCHAR,
                    account_name VARCHAR,
                    debit NUMERIC(20, 4) NOT NULL,
                    credit NUMERIC(20, 4) NOT NULL,
                    currency VARCHAR,
                    context JSON,
                    FOREIGN KEY(staged_transaction_id) REFERENCES stagedtransaction (id)
                )
                """
            )
        )
        connection.execute(
            text(
                """
                INSERT INTO __modacct_stagedposting_new
                    (id, staged_transaction_id, account_id, account_code, account_name,
                     debit, credit, currency, context)
                SELECT id, staged_transaction_id, account_id, account_code, account_name,
                       ROUND(COALESCE(debit, 0), 4),
                       ROUND(COALESCE(credit, 0), 4),
                       currency, context
                FROM stagedposting
                """
            )
        )
        connection.execute(text("DROP TABLE stagedposting"))
        connection.execute(text("ALTER TABLE __modacct_stagedposting_new RENAME TO stagedposting"))
        return
    raise RuntimeError(f"Unsupported money table migration: {table}")


def _migration_decimal_money(connection: Connection) -> None:
    tables = _table_names(connection)
    for table in ("journalentry", "stagedposting"):
        if table not in tables:
            raise RuntimeError(f"Legacy database is missing {table} table")
        if _is_decimal_column(connection, table, "debit") and _is_decimal_column(connection, table, "credit"):
            continue
        dialect = connection.dialect.name
        if dialect == "sqlite":
            _rebuild_sqlite_money_table(connection, table)
            continue
        if dialect == "postgresql":
            connection.execute(
                text(
                    f"ALTER TABLE {table} "
                    "ALTER COLUMN debit TYPE NUMERIC(20,4) USING ROUND(debit::numeric, 4), "
                    "ALTER COLUMN credit TYPE NUMERIC(20,4) USING ROUND(credit::numeric, 4)"
                )
            )
            continue
        raise RuntimeError(f"Money-column migration is not implemented for database dialect '{dialect}'")


def _migration_workspace_modules(connection: Connection) -> None:
    if "workspacemodule" in _table_names(connection):
        return
    table = SQLModel.metadata.tables.get("workspacemodule")
    if table is None:
        raise RuntimeError("Workspace module metadata is not registered")
    table.create(connection, checkfirst=True)


def _migration_financial_accounts(connection: Connection) -> None:
    for name in ("financialaccount", "statementimport", "statementline", "reconciliationsession"):
        table = SQLModel.metadata.tables.get(name)
        if table is None:
            raise RuntimeError(f"Financial-account metadata table is not registered: {name}")
        table.create(connection, checkfirst=True)


def _migration_account_lifecycle(connection: Connection) -> None:
    columns = _columns(connection, "account")
    if "is_active" not in columns:
        connection.execute(text('ALTER TABLE account ADD COLUMN "is_active" BOOLEAN NOT NULL DEFAULT 1'))


def _migration_decimal_budget_amounts(connection: Connection) -> None:
    tables = _table_names(connection)
    for name in ("budget", "budgetline"):
        if name in tables:
            continue
        table = SQLModel.metadata.tables.get(name)
        if table is None:
            raise RuntimeError(f"Budget metadata table is not registered: {name}")
        table.create(connection, checkfirst=True)
    if "budgetline" not in tables:
        return
    if _is_decimal_column(connection, "budgetline", "amount"):
        return
    dialect = connection.dialect.name
    if dialect == "sqlite":
        connection.execute(
            text(
                """
                CREATE TABLE __modacct_budgetline_new (
                    id INTEGER NOT NULL PRIMARY KEY,
                    budget_id INTEGER NOT NULL,
                    account_id INTEGER NOT NULL,
                    period_start DATE NOT NULL,
                    amount NUMERIC(20, 4) NOT NULL,
                    FOREIGN KEY(budget_id) REFERENCES budget (id),
                    FOREIGN KEY(account_id) REFERENCES account (id),
                    CONSTRAINT uq_budget_line UNIQUE (budget_id, account_id, period_start)
                )
                """
            )
        )
        connection.execute(
            text(
                """
                INSERT INTO __modacct_budgetline_new (id, budget_id, account_id, period_start, amount)
                SELECT id, budget_id, account_id, period_start, ROUND(COALESCE(amount, 0), 4)
                FROM budgetline
                """
            )
        )
        connection.execute(text("DROP TABLE budgetline"))
        connection.execute(text("ALTER TABLE __modacct_budgetline_new RENAME TO budgetline"))
        return
    if dialect == "postgresql":
        connection.execute(
            text("ALTER TABLE budgetline ALTER COLUMN amount TYPE NUMERIC(20,4) USING ROUND(amount::numeric, 4)")
        )
        return
    raise RuntimeError(f"Budget money migration is not implemented for database dialect '{dialect}'")


def _migration_ar_ap_documents(connection: Connection) -> None:
    for name in (
        "contact",
        "arapsettings",
        "businessdocument",
        "businessdocumentline",
        "businessdocumentpayment",
    ):
        table = SQLModel.metadata.tables.get(name)
        if table is None:
            raise RuntimeError(f"AR/AP metadata table is not registered: {name}")
        table.create(connection, checkfirst=True)


def _migration_categorization_rules(connection: Connection) -> None:
    table = SQLModel.metadata.tables.get("categorizationrule")
    if table is None:
        raise RuntimeError("Categorization-rule metadata is not registered")
    table.create(connection, checkfirst=True)


_MIGRATIONS = (
    (1, "workspace-settings", _migration_workspace_settings),
    (2, "decimal-ledger-money", _migration_decimal_money),
    (3, "workspace-modules", _migration_workspace_modules),
    (4, "financial-accounts-and-reconciliation", _migration_financial_accounts),
    (5, "account-lifecycle", _migration_account_lifecycle),
    (6, "decimal-budget-money", _migration_decimal_budget_amounts),
    (7, "ar-ap-documents", _migration_ar_ap_documents),
    (8, "categorization-rules", _migration_categorization_rules),
)


def _migrate_connection(connection: Connection) -> None:
    from .models import models  # noqa: F401 - register current metadata

    tables = _table_names(connection)
    application_tables = tables - {_MIGRATION_TABLE}
    if not application_tables:
        SQLModel.metadata.create_all(connection)
        _ensure_migration_table(connection)
        for version, name, _action in _MIGRATIONS:
            _record(connection, version, name)
        return

    _ensure_migration_table(connection)
    version = _current_version(connection)
    if version > CURRENT_SCHEMA_VERSION:
        raise RuntimeError(
            f"Database schema version {version} is newer than supported version {CURRENT_SCHEMA_VERSION}"
        )
    for target, name, action in _MIGRATIONS:
        if target <= version:
            continue
        action(connection)
        _record(connection, target, name)


def migrate_schema(bind: Engine | Connection) -> None:
    """Advance a database to the current supported schema version."""

    if isinstance(bind, Engine):
        with bind.begin() as connection:
            _migrate_connection(connection)
        return
    _migrate_connection(bind)
