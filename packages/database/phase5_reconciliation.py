from __future__ import annotations

import hashlib
import json
from typing import Any

from sqlalchemy import Connection, inspect, text
from sqlalchemy.engine import Inspector

from packages.core.config import EXPECTED_SCHEMA_REVISION

LEGACY_REVISION = "3b2f6c7d8e90"
OFFICIAL_V014_REVISION = "5595df1fe1cf"
RECONCILIATION_REVISION = "a141c0de0001"
REAL_MARKET_FOUNDATION_REVISION = "f01500000001"
NATIVE_AUTH_REVISION = "a015a0020001"
IDEAS_REVISION = "f01600000001"
PROVENANCE_REVISION = "f01700000001"

LEGACY_TABLES = {
    "compute_jobs",
    "compute_job_transitions",
    "cloud_usage_ledger",
    "market_supervisor_heartbeats",
    "data_freshness_observations",
    "decision_signals",
    "alert_events",
}

LEGACY_COLUMN_REQUIREMENTS = {
    "compute_jobs": {"id", "workspace_id", "requested_by_user_id", "submission_key", "state"},
    "compute_job_transitions": {"id", "job_id", "to_state", "created_at"},
    "cloud_usage_ledger": {"id", "workspace_id", "job_id", "provider"},
    "market_supervisor_heartbeats": {"id", "instance_id", "heartbeat_at"},
    "data_freshness_observations": {"id", "workspace_id", "source", "classification"},
    "decision_signals": {"id", "workspace_id", "symbol", "decision"},
    "alert_events": {"id", "workspace_id", "dedupe_key", "status"},
}

V016_TABLE_COLUMNS = {
    "investor_ideas": {"workspace_id", "title", "thesis", "horizon", "lifecycle", "decision"},
    "investor_idea_decision_records": {
        "workspace_id",
        "idea_id",
        "decision",
        "decision_context",
        "recorded_at",
    },
    "investor_idea_evidence": {"workspace_id", "idea_id", "evidence_id", "relationship"},
    "backtest_runs": {"originating_idea_id"},
    "paper_orders": {"originating_decision_id"},
}

V016_INDEXES = {
    "backtest_runs": {"ix_backtest_runs_originating_idea_id"},
    "paper_orders": {"ix_paper_orders_originating_decision_id"},
    "investor_idea_decision_records": {"ix_investor_idea_decision_workspace_recorded"},
}

OFFICIAL_REVISIONS = {
    "eb1ff477509f",
    "e2517ff0412b",
    "4e398fc4c9a1",
    OFFICIAL_V014_REVISION,
}


def _count(connection: Connection, table: str) -> int:
    return int(connection.scalar(text(f'SELECT count(*) FROM "{table}"')) or 0)  # noqa: S608


def _orphan_count(connection: Connection, query: str) -> int:
    return int(connection.scalar(text(query)) or 0)


def _has_foreign_key(inspector: Inspector, table: str, column: str, referred_table: str) -> bool:
    return any(
        foreign_key["constrained_columns"] == [column]
        and foreign_key["referred_table"] == referred_table
        for foreign_key in inspector.get_foreign_keys(table)
    )


def _v016_schema_invariants(inspector: Inspector, tables: set[str]) -> dict[str, bool]:
    columns_present = all(
        required.issubset({column["name"] for column in inspector.get_columns(table)})
        for table, required in V016_TABLE_COLUMNS.items()
        if table in tables
    ) and set(V016_TABLE_COLUMNS).issubset(tables)
    if not columns_present:
        return {"tables_and_columns": False}
    indexes_present = all(
        required.issubset({index["name"] for index in inspector.get_indexes(table)})
        for table, required in V016_INDEXES.items()
    )
    foreign_keys_present = all(
        _has_foreign_key(inspector, table, column, referred_table)
        for table, column, referred_table in (
            ("investor_idea_decision_records", "workspace_id", "workspaces"),
            ("investor_idea_decision_records", "idea_id", "investor_ideas"),
            ("investor_idea_evidence", "workspace_id", "workspaces"),
            ("investor_idea_evidence", "idea_id", "investor_ideas"),
            ("investor_idea_evidence", "evidence_id", "evidence_records"),
            ("backtest_runs", "originating_idea_id", "investor_ideas"),
            ("paper_orders", "originating_decision_id", "investor_idea_decision_records"),
        )
    )
    evidence_unique = any(
        constraint["name"] == "uq_investor_idea_evidence"
        and constraint["column_names"] == ["idea_id", "evidence_id", "relationship"]
        for constraint in inspector.get_unique_constraints("investor_idea_evidence")
    )
    return {
        "tables_and_columns": columns_present,
        "indexes": indexes_present,
        "foreign_keys": foreign_keys_present,
        "evidence_unique_constraint": evidence_unique,
    }


def inspect_release_reconciliation(connection: Connection) -> dict[str, Any]:
    """Inspect release migration compatibility without changing database state."""
    inspector = inspect(connection)
    tables = set(inspector.get_table_names())
    if "alembic_version" not in tables:
        return {
            "status": "FAIL",
            "state": "UNVERSIONED",
            "current_revisions": [],
            "recognized_legacy_revision": False,
            "expected_legacy_tables_present": False,
            "model_schema_compatibility": False,
            "v016_schema_invariants": {},
            "preservation_checks": {},
            "migration_path_available": True,
            "target_revision": EXPECTED_SCHEMA_REVISION,
        }

    revisions = sorted(connection.scalars(text("SELECT version_num FROM alembic_version")))
    at_target = revisions == [EXPECTED_SCHEMA_REVISION]
    legacy_present = LEGACY_TABLES.issubset(tables)
    required_identity = {"user_profiles", "workspaces", "workspace_memberships"}
    identity_present = required_identity.issubset(tables)
    columns_ok = legacy_present and all(
        required.issubset({column["name"] for column in inspector.get_columns(table)})
        for table, required in LEGACY_COLUMN_REQUIREMENTS.items()
    )

    counts = {table: _count(connection, table) for table in sorted(LEGACY_TABLES & tables)}
    preservation: dict[str, Any] = {"row_counts": counts}
    if legacy_present and identity_present:
        preservation["orphan_compute_workspaces"] = _orphan_count(
            connection,
            "SELECT count(*) FROM compute_jobs c LEFT JOIN workspaces w "
            "ON w.id=c.workspace_id WHERE w.id IS NULL",
        )
        preservation["orphan_compute_users"] = _orphan_count(
            connection,
            "SELECT count(*) FROM compute_jobs c LEFT JOIN user_profiles u "
            "ON u.id=c.requested_by_user_id WHERE u.id IS NULL",
        )
        preservation["orphan_transitions"] = _orphan_count(
            connection,
            "SELECT count(*) FROM compute_job_transitions t LEFT JOIN compute_jobs j "
            "ON j.id=t.job_id WHERE j.id IS NULL",
        )
        identity_rows = connection.execute(
            text(
                "SELECT u.id, u.auth_subject, w.id, m.role "
                "FROM user_profiles u JOIN workspace_memberships m ON m.user_id=u.id "
                "JOIN workspaces w ON w.id=m.workspace_id ORDER BY u.id, w.id"
            )
        ).all()
        preservation["identity_linkage_checksum"] = hashlib.sha256(
            json.dumps([[str(value) for value in row] for row in identity_rows]).encode()
        ).hexdigest()
        preservation["identity_linkage_count"] = len(identity_rows)

    known_revisions = OFFICIAL_REVISIONS | {
        LEGACY_REVISION,
        RECONCILIATION_REVISION,
        REAL_MARKET_FOUNDATION_REVISION,
        NATIVE_AUTH_REVISION,
        IDEAS_REVISION,
        PROVENANCE_REVISION,
        EXPECTED_SCHEMA_REVISION,
    }
    path_available = bool(revisions) and set(revisions).issubset(known_revisions)
    recognized = path_available
    orphan_free = all(
        preservation.get(key, 0) == 0
        for key in ("orphan_compute_workspaces", "orphan_compute_users", "orphan_transitions")
    )
    compatible = identity_present and columns_ok and orphan_free
    v016_schema_invariants = _v016_schema_invariants(inspector, tables) if at_target else {}
    if at_target and connection.dialect.name == "postgresql":
        protected_tables = set(connection.scalars(text("""
            SELECT c.relname
            FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
            WHERE n.nspname = current_schema() AND c.relrowsecurity
        """)))
        v016_schema_invariants["idea_tables_row_security"] = {
            "investor_ideas", "investor_idea_decision_records", "investor_idea_evidence"
        }.issubset(protected_tables)
    v016_compatible = at_target and all(v016_schema_invariants.values())
    if at_target and compatible and v016_compatible:
        status, state = "PASS", "RECONCILED"
    elif not at_target and compatible and path_available:
        status, state = "WARN", "RECONCILIATION_REQUIRED"
    else:
        status, state = "FAIL", "INCOMPATIBLE"
    return {
        "status": status,
        "state": state,
        "current_revisions": revisions,
        "recognized_legacy_revision": recognized,
        "expected_legacy_tables_present": legacy_present,
        "model_schema_compatibility": compatible and (not at_target or v016_compatible),
        "v016_schema_invariants": v016_schema_invariants,
        "preservation_checks": preservation,
        "migration_path_available": path_available,
        "target_revision": EXPECTED_SCHEMA_REVISION,
    }


def inspect_phase5_reconciliation(connection: Connection) -> dict[str, Any]:
    """Backward-compatible name for the release-aware reconciliation inspection."""

    return inspect_release_reconciliation(connection)
