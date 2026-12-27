from __future__ import annotations

from decimal import Decimal

from apps.api.models.models import JournalEntry, Organization, WorkspaceProfile
from apps.api.schema_migrations import CURRENT_SCHEMA_VERSION, migrate_schema
from sqlalchemy import inspect, text
from sqlmodel import Session, create_engine


def test_fresh_database_is_created_at_current_schema() -> None:
    engine = create_engine("sqlite://")
    migrate_schema(engine)

    with engine.connect() as connection:
        tables = set(inspect(connection).get_table_names())
        assert "organization" in tables
        assert "journalentry" in tables
        assert "modacct_schema_migration" in tables
        version = connection.execute(text("SELECT MAX(version) FROM modacct_schema_migration")).scalar_one()
        assert version == CURRENT_SCHEMA_VERSION

    with Session(engine) as session:
        workspace = Organization(name="Personal Books", profile=WorkspaceProfile.PERSONAL)
        session.add(workspace)
        session.commit()
        session.refresh(workspace)
        assert workspace.profile == WorkspaceProfile.PERSONAL
        assert workspace.base_currency == "USD"


def test_legacy_workspace_and_money_schema_migrates_in_place() -> None:
    engine = create_engine("sqlite://")
    with engine.begin() as connection:
        connection.execute(
            text(
                "CREATE TABLE organization ("
                "id INTEGER PRIMARY KEY, name VARCHAR NOT NULL, "
                "is_active BOOLEAN NOT NULL, created_at DATETIME, updated_at DATETIME)"
            )
        )
        connection.execute(
            text(
                'CREATE TABLE "transaction" ('
                "id INTEGER PRIMARY KEY, organization_id INTEGER, date DATE NOT NULL, "
                "description VARCHAR NOT NULL, external_ref VARCHAR)"
            )
        )
        connection.execute(
            text(
                "CREATE TABLE account ("
                "id INTEGER PRIMARY KEY, organization_id INTEGER, name VARCHAR NOT NULL, "
                "code VARCHAR, type VARCHAR NOT NULL, currency VARCHAR NOT NULL)"
            )
        )
        connection.execute(
            text(
                "CREATE TABLE stagedtransaction ("
                "id INTEGER PRIMARY KEY, date DATE NOT NULL, description VARCHAR NOT NULL, "
                "source VARCHAR NOT NULL, source_reference VARCHAR, source_metadata JSON NOT NULL, "
                "status VARCHAR NOT NULL, transaction_id INTEGER, validation_errors JSON, "
                "ingest_diagnostics JSON NOT NULL, ingested_at DATETIME NOT NULL, "
                "updated_at DATETIME NOT NULL)"
            )
        )
        connection.execute(
            text(
                "CREATE TABLE journalentry ("
                "id INTEGER PRIMARY KEY, transaction_id INTEGER NOT NULL, "
                "account_id INTEGER NOT NULL, debit FLOAT NOT NULL, "
                "credit FLOAT NOT NULL, currency VARCHAR NOT NULL)"
            )
        )
        connection.execute(
            text(
                "CREATE TABLE stagedposting ("
                "id INTEGER PRIMARY KEY, staged_transaction_id INTEGER NOT NULL, "
                "account_id INTEGER, account_code VARCHAR, account_name VARCHAR, "
                "debit FLOAT NOT NULL, credit FLOAT NOT NULL, currency VARCHAR, context JSON)"
            )
        )
        connection.execute(text("INSERT INTO organization (id, name, is_active) VALUES (1, 'Legacy Org', 1)"))
        connection.execute(
            text(
                'INSERT INTO "transaction" (id, organization_id, date, description) '
                'VALUES (1, 1, "2026-09-28", "Legacy")'
            )
        )
        connection.execute(
            text(
                "INSERT INTO account (id, organization_id, name, code, type, currency) "
                "VALUES (1, 1, 'Cash', '1000', 'ASSET', 'USD')"
            )
        )
        connection.execute(
            text(
                "INSERT INTO journalentry "
                "(id, transaction_id, account_id, debit, credit, currency) "
                "VALUES (1, 1, 1, 0.1001, 0, 'USD')"
            )
        )

    migrate_schema(engine)

    with Session(engine) as session:
        organization = session.get(Organization, 1)
        entry = session.get(JournalEntry, 1)
        assert organization is not None
        assert organization.profile == WorkspaceProfile.ORGANIZATION
        assert organization.fiscal_year_start_month == 1
        assert entry is not None
        assert entry.debit == Decimal("0.1001")

    tables = set(inspect(engine).get_table_names())
    assert "budget" in tables
    assert "budgetline" in tables

    columns = {column["name"]: str(column["type"]).upper() for column in inspect(engine).get_columns("journalentry")}
    assert "NUMERIC" in columns["debit"] or "DECIMAL" in columns["debit"]
    assert "NUMERIC" in columns["credit"] or "DECIMAL" in columns["credit"]


def test_future_schema_version_fails_closed() -> None:
    engine = create_engine("sqlite://")
    migrate_schema(engine)
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO modacct_schema_migration (version, name, applied_at) VALUES (:version, 'future', 'future')"
            ),
            {"version": CURRENT_SCHEMA_VERSION + 1},
        )

    try:
        migrate_schema(engine)
    except RuntimeError as exc:
        assert "newer than supported" in str(exc)
    else:
        raise AssertionError("Future schema version must fail closed")
