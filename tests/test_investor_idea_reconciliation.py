from __future__ import annotations

import hashlib
import os
from datetime import date, timedelta
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from fastapi.testclient import TestClient
from sqlalchemy import Engine, inspect, select, text
from sqlalchemy.engine import make_url
from test_import_authorization import manifest

from apps.api.main import create_app
from packages.auth import native
from packages.core.config import EXPECTED_SCHEMA_REVISION, Settings, get_settings
from packages.core.time import utc_now
from packages.database.base import Base
from packages.database.models import (
    LEGACY_USER_ID,
    LEGACY_WORKSPACE_ID,
    Asset,
    EvidenceRecord,
    ImportJob,
    MacroObservation,
    MacroSeries,
    Provider,
    ResearchHypothesis,
    UserProfile,
    Workspace,
    WorkspaceMembership,
)
from packages.database.phase5_reconciliation import inspect_release_reconciliation
from packages.database.session import create_database_engine, make_session_factory
from packages.hypothesis.fixtures import seed_reference_hypothesis_research
from packages.market_data.seed import seed_demonstration_data

PRODUCTION_HEAD = "f01700000001"
IDEA_TABLES = (
    "investor_ideas",
    "investor_idea_decision_records",
    "investor_idea_evidence",
)
PRESERVED = (
    "user_profiles",
    "workspaces",
    "workspace_memberships",
    "native_credentials",
    "native_sessions",
    "watchlists",
    "research_hypotheses",
    "evidence_records",
    *IDEA_TABLES,
    "backtest_runs",
    "paper_orders",
    "paper_fills",
)


def test_recovered_migration_identities() -> None:
    migrations = Path("migrations/versions")
    for name, digest in (
        (
            "f01600000001_investor_ideas.py",
            "0979cee1b6bdbbc3ef6501b7a736f182e88903415fd5bba6042f05eff3a9d5ba",
        ),
        (
            "f01700000001_durable_idea_provenance.py",
            "5afa63d50bb79d4b07f7249905b1b9f8080116ce1be1e6b19760e9638a369c7b",
        ),
    ):
        assert hashlib.sha256((migrations / name).read_bytes()).hexdigest() == digest

    graph = ScriptDirectory.from_config(Config("alembic.ini"))
    assert graph.get_heads() == [EXPECTED_SCHEMA_REVISION]
    assert graph.get_revision(EXPECTED_SCHEMA_REVISION).down_revision == PRODUCTION_HEAD
    assert graph.get_revision(PRODUCTION_HEAD).down_revision == "f01600000001"
    assert graph.get_revision("f01600000001").down_revision == ("a015a0020001", "f01500000001")


def _workflow(
    client: TestClient, engine: Engine, headers: dict[str, str] | None = None
) -> tuple[str, dict[str, Any]]:
    with make_session_factory(engine).begin() as session:
        asset_id = session.scalar(select(Asset.id).where(Asset.symbol == "AAPL"))
        hypothesis_id = session.scalar(select(ResearchHypothesis.id).limit(1))
        now = utc_now()
        evidence = EvidenceRecord(
            workspace_id=LEGACY_WORKSPACE_ID,
            source_record_identifier="fixture-idea-link",
            publication_time=now,
            simulation_eligible_time=now,
            evidence_type="fixture",
            checksum="a" * 64,
            parser_version="fixture",
            confidence=1,
        )
        session.add(evidence)
        session.flush()
        evidence_id = evidence.id

    create_response = client.post(
        "/api/v1/ideas",
        headers=headers,
        json={
            "title": "Fixture idea",
            "thesis": "Original thesis",
            "asset_id": str(asset_id),
            "hypothesis_id": str(hypothesis_id) if hypothesis_id else None,
        },
    )
    assert create_response.status_code == 201, create_response.text
    idea_id = create_response.json()["id"]
    path = f"/api/v1/ideas/{idea_id}"
    assert client.patch(path, headers=headers, json={"horizon": "INVALID"}).status_code == 422
    assert client.patch(path, headers=headers, json={"title": None}).status_code == 422

    decision_response = client.patch(
        path, headers=headers, json={"lifecycle": "DECIDED", "decision": "TRADE"}
    )
    assert decision_response.status_code == 200, decision_response.text
    history = client.get(f"{path}/history", headers=headers).json()
    decision = history["decisions"][0]
    assert decision["decision_context"]["thesis"] == "Original thesis"
    link = {"evidence_id": str(evidence_id), "relationship": "SUPPORTING"}
    assert client.post(f"{path}/evidence", headers=headers, json=link).status_code == 201
    assert client.post(f"{path}/evidence", headers=headers, json=link).status_code == 409

    strategies = client.get("/api/v1/strategies", headers=headers).json()["items"]
    version = next(
        item["latest_version"]["id"]
        for item in strategies
        if item["strategy_type"] == "buy_and_hold"
    )
    backtest_response = client.post(
        "/api/v1/backtests",
        headers=headers,
        json={
            "strategy_version_id": version,
            "symbols": ["AAPL"],
            "originating_idea_id": idea_id,
            "start_time": "2025-01-02T21:00:00Z",
            "end_time": "2025-06-18T21:00:00Z",
        },
    )
    assert backtest_response.status_code == 201, backtest_response.text
    assert backtest_response.json()["originating_idea_id"] == idea_id
    portfolio_response = client.post(
        "/api/v1/paper-portfolios",
        headers=headers,
        json={"name": "Fixture provenance portfolio", "starting_cash": "100000"},
    )
    assert portfolio_response.status_code == 201, portfolio_response.text
    orders = f"/api/v1/paper-portfolios/{portfolio_response.json()['id']}/orders"
    order = {
        "client_order_id": "fixture-idea-order",
        "originating_decision_id": decision["id"],
        "symbol": "AAPL",
        "side": "buy",
        "order_type": "market",
        "quantity": "1",
    }
    assert (
        client.post(
            f"{orders}/preview", headers=headers, json={**order, "symbol": "MSFT"}
        ).status_code
        == 422
    )
    preview = client.post(f"{orders}/preview", headers=headers, json=order)
    assert preview.status_code == 200, preview.text
    assert preview.json()["outcome"] == "would_fill"
    simulated = client.post(orders, headers=headers, json=order)
    assert simulated.status_code == 201, simulated.text
    assert simulated.json()["status"] == "filled"
    assert simulated.json()["originating_decision_id"] == decision["id"]
    replay = client.post(orders, headers=headers, json=order)
    assert replay.json()["id"] == simulated.json()["id"]
    assert replay.json()["idempotent_replay"] is True
    changed = client.patch(
        path, headers=headers, json={"decision": "NO_TRADE", "thesis": "Revised thesis"}
    )
    assert changed.status_code == 200, changed.text
    history = client.get(f"{path}/history", headers=headers).json()
    assert history["decisions"][0]["decision"] == "NO_TRADE"
    assert history["evidence"][0]["evidence_id"] == str(evidence_id)
    assert history["backtest_ids"] == [backtest_response.json()["id"]]
    assert history["paper_order_ids"] == [simulated.json()["id"]]
    outcome = history["paper_outcomes"][0]
    assert outcome["decision_context"]["thesis"] == "Original thesis"
    assert outcome["execution_decision"] == "TRADE"
    assert outcome["attribution_status"] == "UNAVAILABLE_SHARED_PORTFOLIO_POSITION"
    blocked = client.post(
        orders,
        headers=headers,
        json={
            **order,
            "client_order_id": "fixture-no-trade",
            "originating_decision_id": history["decisions"][0]["id"],
        },
    )
    assert blocked.status_code == 422
    return path, history


def test_linked_no_action_case_reopens_with_point_in_time_provenance(
    client: TestClient, engine: Engine
) -> None:
    path, history = _workflow(client, engine)
    past = utc_now() - timedelta(days=2)
    with make_session_factory(engine).begin() as session:
        job = ImportJob(
            provider_id=session.scalar(select(Provider.id).limit(1)),
            mode="fixture",
            status="completed",
        )
        session.add(job)
        session.flush()
        source = manifest(job.id, "synthetic-vintages", past)
        series = MacroSeries(
            source_id="alfred",
            external_id="SYNTHETIC_GDP",
            title="Synthetic GDP",
            units="index",
            frequency="quarterly",
            retrieved_at=past,
        )
        session.add_all([source, series])
        session.flush()
        rows = [
            MacroObservation(
                series_id=series.id,
                manifest_id=source.id,
                source_value=str(value),
                numeric_value=value,
                event_time=past,
                observation_time=past,
                publication_time=eligible,
                retrieval_time=past,
                effective_time=eligible,
                revision_time=eligible,
                simulation_eligible_time=eligible,
            )
            for value, eligible in [(100, past), (200, past + timedelta(days=3))]
        ]
        session.add_all(rows)
        session.flush()
        series_id, available, future = series.id, rows[0].id, rows[1].id
    cutoff = utc_now().isoformat()
    observed = client.get(f"/api/v1/macro/series/{series_id}/as-of", params={"as_of": cutoff})
    assert observed.status_code == 200
    assert [row["id"] for row in observed.json()["items"]] == [str(available)]
    case = {
        "cutoff": cutoff,
        "observation_id": str(available),
        "evidence_id": history["evidence"][0]["evidence_id"],
        "backtest_id": history["backtest_ids"][0],
        "portfolio_id": history["paper_outcomes"][0]["portfolio_id"],
        "conclusion": "Keep the simulated allocation unchanged.",
    }
    payload = {
        "supporting_reasoning": "Buy-and-hold on the synthetic fixture.",
        "risks": "A single historical path understates downside.",
        "linked_case": case,
    }
    for field, invalid in {
        "observation_id": str(future),
        "evidence_id": str(uuid4()),
        "backtest_id": str(uuid4()),
        "portfolio_id": str(uuid4()),
        "cutoff": cutoff.split("+")[0],
    }.items():
        rejected = client.patch(path, json={**payload, "linked_case": {**case, field: invalid}})
        assert rejected.status_code == 422, rejected.text
        assert client.get(f"{path}/history").json() == history
    response = client.patch(path, json=payload)
    assert response.status_code == 200, response.text
    assert client.patch(path, json={"risks": "New assessment"}).status_code == 200
    reopened = client.get(f"{path}/history").json()
    record = reopened["decisions"][0]["decision_context"]
    assert record["asset_symbol"] == "AAPL"
    saved = record["linked_case"]
    assert all(saved[key] == value for key, value in case.items() if key != "cutoff")
    assert saved["analysis_downside"] == payload["risks"]
    assert saved["macro_value"] == "100"
    assert saved["macro_manifest_checksum"] == "synthetic-vintages"
    assert saved["portfolio_implication"] == "No simulated allocation change"
    assert reopened["paper_order_ids"] == history["paper_order_ids"]


def test_idea_history_retains_execution_provenance(client: TestClient, engine: Engine) -> None:
    _workflow(client, engine)


@pytest.mark.postgres
@pytest.mark.parametrize("scenario", ["fresh", "provenance"])
def test_postgres18_reconciles_idea_release(scenario: str, monkeypatch: pytest.MonkeyPatch) -> None:
    base = os.environ.get("MIL_RECOVERED_PG_TEST_DATABASE_URL")
    if not base:
        pytest.skip("Requires explicitly configured disposable PostgreSQL 18 databases")
    url = make_url(base)
    assert url.get_backend_name() == "postgresql"
    assert url.host in {"127.0.0.1", "localhost"} and url.database == "mil_test"
    url = url.set(database=f"mil_reconcile_{scenario}")
    database_url = url.render_as_string(hide_password=False)
    monkeypatch.setenv("MIL_DATABASE_URL", database_url)
    monkeypatch.delenv("MIL_MIGRATION_DATABASE_URL", raising=False)
    get_settings.cache_clear()
    engine = create_database_engine(database_url)
    config = Config("alembic.ini")
    try:
        assert not inspect(engine).get_table_names()
        with engine.connect() as connection:
            assert connection.dialect.server_version_info[0] == 18
        if scenario == "fresh":
            command.upgrade(config, "head")
            with engine.connect() as connection:
                assert inspect_release_reconciliation(connection)["state"] == "RECONCILED"
            command.check(config)
        else:
            _exercise_existing_production_revision(config, engine, database_url)
    finally:
        engine.dispose()
        get_settings.cache_clear()


def _exercise_existing_production_revision(config: Config, engine: Engine, url: str) -> None:
    command.upgrade(config, PRODUCTION_HEAD)
    factory = make_session_factory(engine)
    origin = "https://mil.example.test"
    settings = Settings(
        auth_mode="native", environment="test", database_url=url, auth_allowed_origins=[origin]
    )
    viewer_id = uuid4()
    with factory.begin() as session:
        seed_demonstration_data(
            session, calendar_start=date(2025, 1, 1), calendar_end=date(2027, 12, 31)
        )
        seed_reference_hypothesis_research(session, LEGACY_WORKSPACE_ID)
        session.add(
            UserProfile(id=viewer_id, auth_subject="fixture-viewer", email="viewer@example.invalid")
        )
        second = Workspace(slug="fixture-other", name="Other", created_by_user_id=LEGACY_USER_ID)
        session.add(second)
        session.flush()
        session.add_all(
            [
                WorkspaceMembership(user_id=LEGACY_USER_ID, workspace_id=second.id, role="owner"),
                WorkspaceMembership(
                    user_id=viewer_id, workspace_id=LEGACY_WORKSPACE_ID, role="viewer"
                ),
            ]
        )
        other_workspace = str(second.id)

    fixture_password = uuid4().hex
    native.enroll(factory, engine, LEGACY_USER_ID, "fixture-owner", fixture_password)
    native.enroll(factory, engine, viewer_id, "fixture-viewer", fixture_password)

    def snapshot() -> dict[str, set[str]]:
        with engine.connect() as connection:
            return {
                table: {
                    hashlib.sha256(repr(tuple(row)).encode()).hexdigest()
                    for row in connection.execute(select(Base.metadata.tables[table]))
                }
                for table in PRESERVED
            }

    with TestClient(create_app(settings, engine), headers={"Origin": origin}) as client:
        login = {"login": "fixture-owner", "password": fixture_password}
        response = client.post("/api/v1/auth/login", json=login)
        assert response.status_code == 200
        owner = {"Authorization": "Bearer " + response.json()["access_token"]}
        assert (
            client.post(
                "/api/v1/watchlists", headers=owner, json={"name": "Preserve this watchlist"}
            ).status_code
            == 201
        )
        path, history = _workflow(client, engine, owner)
        with engine.begin() as connection:
            assert inspect_release_reconciliation(connection)["current_revisions"] == [
                PRODUCTION_HEAD
            ]
            for role in ("anon", "authenticated"):
                if not connection.scalar(
                    text("SELECT EXISTS(SELECT FROM pg_roles WHERE rolname=:role)"), {"role": role}
                ):
                    connection.execute(text(f'CREATE ROLE "{role}" NOLOGIN'))
            for table in IDEA_TABLES:
                connection.execute(
                    text(f'GRANT SELECT, INSERT ON TABLE "{table}" TO PUBLIC, anon, authenticated')
                )
        before = snapshot()
        assert all(before.values())
        command.upgrade(config, "head")
        command.upgrade(config, "head")
        command.check(config)
        assert snapshot() == before
        with engine.connect() as connection:
            assert inspect_release_reconciliation(connection)["state"] == "RECONCILED"
            for table in IDEA_TABLES:
                for role in ("anon", "authenticated"):
                    for privilege in ("SELECT", "INSERT"):
                        assert not connection.scalar(
                            text("SELECT has_table_privilege(:role, :table, :privilege)"),
                            {"role": role, "table": table, "privilege": privilege},
                        )
        assert client.get(f"{path}/history", headers=owner).json() == history
        first_order = client.get(f"{path}/history", headers=owner).json()["paper_outcomes"][0]
        assert first_order["execution_decision"] == "TRADE"
        assert client.get(path).status_code == 401
        assert client.get(path, headers={"Authorization": "Bearer malformed"}).status_code == 401
        other = {**owner, "X-Workspace-ID": other_workspace}
        assert client.get("/api/v1/ideas", headers=other).json() == []
        assert client.get(f"{path}/history", headers=other).status_code == 404
        assert (
            client.patch(path, headers=other, json={"title": "Wrong workspace"}).status_code == 404
        )
        other_portfolio = client.post(
            "/api/v1/paper-portfolios",
            headers=other,
            json={"name": "Other workspace fixture", "starting_cash": "100000"},
        )
        assert other_portfolio.status_code == 201
        rejected = client.post(
            f"/api/v1/paper-portfolios/{other_portfolio.json()['id']}/orders/preview",
            headers=other,
            json={
                "originating_decision_id": first_order["decision_id"],
                "symbol": "AAPL",
                "client_order_id": "fixture-wrong-workspace",
                "side": "buy",
                "order_type": "market",
                "quantity": "1",
            },
        )
        assert rejected.status_code == 404
        viewer_response = client.post(
            "/api/v1/auth/login", json={"login": "fixture-viewer", "password": fixture_password}
        )
        assert viewer_response.status_code == 200
        viewer = {"Authorization": "Bearer " + viewer_response.json()["access_token"]}
        assert client.get(path, headers=viewer).status_code == 200
        assert (
            client.patch(path, headers=viewer, json={"title": "Viewer change"}).status_code == 403
        )
        assert client.post("/api/v1/auth/logout", headers=owner).status_code == 204
        assert client.get(path, headers=owner).status_code == 401
        assert client.post("/api/v1/auth/login", json=login).status_code == 200
