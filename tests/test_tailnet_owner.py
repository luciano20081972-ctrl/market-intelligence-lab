from __future__ import annotations

import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select
from starlette.types import ASGIApp, Receive, Scope, Send

from apps.api.main import create_app
from packages.auth import tailnet
from packages.core.config import Settings
from packages.database.models import LEGACY_USER_ID, UserProfile, WorkspaceMembership
from packages.database.session import make_session_factory

ORIGIN = "https://mil.example.ts.net"
LOGIN = "owner@example.invalid"
OWNER = {"Tailscale-User-Login": LOGIN}
MUTATION = {**OWNER, "Origin": ORIGIN}
ADMIN_ROUTE = "/api/v1/auth/owner-admin"


def owner_settings(user_id: uuid.UUID = LEGACY_USER_ID) -> Settings:
    return Settings(
        environment="test",
        auth_mode=tailnet.OWNER_MODE,
        auth_allowed_origins=[ORIGIN],
        cors_origins=[ORIGIN],
        trusted_hosts=["mil.example.ts.net", "mil-internal"],
        tailnet_owner_login=LOGIN,
        tailnet_owner_user_id=user_id,
        seed_demo_data=False,
    )


def unix_socket(app: ASGIApp) -> ASGIApp:
    async def forward(scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http":
            scope.update(client=None, server=(tailnet.API_SOCKET, None))
        await app(scope, receive, send)

    return forward


@pytest.fixture
def owner_client(engine: Engine) -> Iterator[TestClient]:
    with TestClient(unix_socket(create_app(owner_settings(), engine)), base_url=ORIGIN) as client:
        yield client


def test_owner_uses_existing_identity_and_workspace(engine: Engine, owner_client: TestClient):
    factory = make_session_factory(engine)
    with factory() as session:
        before = session.scalar(
            select(WorkspaceMembership).where(WorkspaceMembership.user_id == LEGACY_USER_ID)
        )
        assert before is not None
        stored_role = before.role
        workspace_id = before.workspace_id
    response = owner_client.get("/api/v1/auth/me", headers=OWNER)
    assert response.status_code == 200
    assert response.json()["id"] == str(LEGACY_USER_ID)
    assert response.json()["provider"] == "tailscale"
    assert response.headers["cache-control"] == "no-store"
    assert "set-cookie" not in response.headers
    workspaces = owner_client.get("/api/v1/workspaces", headers=OWNER).json()
    assert any(item["id"] == str(workspace_id) and item["role"] == "member" for item in workspaces)
    assert owner_client.get("/api/v1/watchlists", headers=OWNER).status_code == 200
    assert owner_client.get("/api/v1/ideas", headers=OWNER).status_code == 200
    with factory() as session:
        assert (
            session.scalar(
                select(WorkspaceMembership.role).where(
                    WorkspaceMembership.user_id == LEGACY_USER_ID,
                    WorkspaceMembership.workspace_id == workspace_id,
                )
            )
            == stored_role
        )


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"Tailscale-User-Login": "someone-else@example.invalid"},
        {"X-Forwarded-User": LOGIN},
        {**OWNER, "Tailscale-Funnel-Request": "?1"},
        {"Tailscale-User-Login": f"{LOGIN}, {LOGIN}"},
        [("Tailscale-User-Login", LOGIN), ("Tailscale-User-Login", LOGIN)],
    ],
)
def test_ingress_identity_negatives(owner_client: TestClient, headers: Any) -> None:
    for path in ("/internal/owner/authorize", "/api/v1/auth/me", "/api/v1/watchlists"):
        assert owner_client.get(path, headers=headers).status_code == 401


def test_direct_tcp_forged_owner_denied(engine: Engine) -> None:
    with TestClient(create_app(owner_settings(), engine), base_url=ORIGIN) as client:
        assert client.get("/health/ready", headers={"Host": "mil-internal"}).status_code == 403
        assert (
            client.get(
                "/api/v1/auth/me",
                headers={
                    **OWNER,
                    "X-Forwarded-For": "127.0.0.1",
                    "X-Forwarded-Proto": "https",
                },
            ).status_code
            == 403
        )


def test_no_fallback_for_disabled_or_missing_owner(
    engine: Engine, owner_client: TestClient
) -> None:
    with make_session_factory(engine).begin() as session:
        profile = session.get(UserProfile, LEGACY_USER_ID)
        assert profile is not None
        profile.is_disabled = True
    assert owner_client.get("/internal/owner/authorize", headers=OWNER).status_code == 401
    assert owner_client.get("/health/deployment", headers=OWNER).status_code == 401
    with TestClient(
        unix_socket(create_app(owner_settings(uuid.uuid4()), engine)), base_url=ORIGIN
    ) as missing:
        assert missing.get("/api/v1/auth/me", headers=OWNER).status_code == 401


def test_admin_mode_is_origin_bound_revocable_and_workspace_scoped(
    engine: Engine, owner_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    workspace = owner_client.get("/api/v1/workspaces", headers=OWNER).json()[0]["id"]
    update = f"/api/v1/workspaces/{workspace}"
    assert owner_client.post(ADMIN_ROUTE, headers=OWNER).status_code == 403
    assert (
        owner_client.post(
            ADMIN_ROUTE, headers={**OWNER, "Origin": "https://other.example"}
        ).status_code
        == 403
    )
    assert owner_client.post(ADMIN_ROUTE, headers={"Origin": ORIGIN}).status_code == 401
    assert owner_client.patch(update, headers=MUTATION, json={"name": "blocked"}).status_code == 403
    issued = owner_client.post(ADMIN_ROUTE, headers=MUTATION)
    assert issued.status_code == 200
    grant = issued.json()["grant"]
    admin = {**MUTATION, "X-MIL-Admin-Grant": grant}
    assert (
        owner_client.patch(update, headers=admin, json={"name": "Updated fixture"}).status_code
        == 200
    )
    assert (
        owner_client.patch(
            update,
            headers={
                **MUTATION,
                "X-MIL-Admin-Grant": "f" * 43,
            },
            json={"name": "blocked"},
        ).status_code
        == 403
    )
    another = f"/api/v1/workspaces/{uuid.uuid4()}"
    assert owner_client.patch(another, headers=admin, json={"name": "blocked"}).status_code == 404
    with make_session_factory(engine).begin() as session:
        membership = session.scalar(
            select(WorkspaceMembership).where(WorkspaceMembership.user_id == LEGACY_USER_ID)
        )
        assert membership is not None
        membership.role = "viewer"
    assert owner_client.patch(update, headers=admin, json={"name": "blocked"}).status_code == 403
    assert owner_client.delete(ADMIN_ROUTE, headers=admin).status_code == 204
    with make_session_factory(engine).begin() as session:
        membership = session.scalar(
            select(WorkspaceMembership).where(WorkspaceMembership.user_id == LEGACY_USER_ID)
        )
        assert membership is not None
        membership.role = "owner"
    assert owner_client.patch(update, headers=admin, json={"name": "blocked"}).status_code == 403
    next_grant = owner_client.post(ADMIN_ROUTE, headers=MUTATION).json()["grant"]
    now = tailnet.time.monotonic()
    monkeypatch.setattr(tailnet.time, "monotonic", lambda: now + tailnet.ADMIN_SECONDS + 1)
    assert (
        owner_client.patch(
            update,
            headers={
                **MUTATION,
                "X-MIL-Admin-Grant": next_grant,
            },
            json={"name": "blocked"},
        ).status_code
        == 403
    )


def test_native_password_and_bearer_cannot_fall_back(owner_client: TestClient):
    creds = {"login": "owner", "password": "fixture-password"}
    assert owner_client.post("/api/v1/auth/login", headers=MUTATION, json=creds).status_code == 404
    assert owner_client.post("/api/v1/auth/logout", headers=MUTATION).status_code == 404
    assert (
        owner_client.get(
            "/api/v1/auth/me",
            headers={
                **OWNER,
                "Authorization": "Bearer fixture",
            },
        ).status_code
        == 400
    )


def test_owner_endpoints_are_only_registered_in_the_owner_mode(engine: Engine) -> None:
    with TestClient(create_app(Settings(environment="test"), engine)) as client:
        assert client.get("/internal/owner/authorize", headers=OWNER).status_code == 404
        assert client.post(ADMIN_ROUTE, headers=MUTATION).status_code == 404
        assert client.delete(ADMIN_ROUTE, headers=MUTATION).status_code == 404


def test_release_readiness_checks_the_bound_owner(engine: Engine, tmp_path: Path) -> None:
    from scripts.private_beta_readiness import evaluate

    settings = owner_settings().model_copy(update={"database_url": str(engine.url)})
    assert evaluate(settings, root=tmp_path)["checks"]["AUTH"]["status"] == "PASS"
    with make_session_factory(engine).begin() as session:
        profile = session.get(UserProfile, LEGACY_USER_ID)
        assert profile is not None
        profile.is_disabled = True
    assert evaluate(settings, root=tmp_path)["checks"]["AUTH"]["status"] == "WARN"
