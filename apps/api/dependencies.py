import logging
from collections.abc import Callable, Iterator
from dataclasses import replace
from uuid import UUID

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from packages.auth import AuthError, AuthPrincipal, authenticate_request, native, tailnet
from packages.auth.bootstrap import ensure_legacy_workspace
from packages.database.models import ImportJob, UserProfile, WorkspaceMembership
from packages.security import WorkspaceContext
from packages.security.authorization import permission_for_request


def get_db(request: Request) -> Iterator[Session]:
    session = request.app.state.session_factory()
    try:
        yield session
    finally:
        session.close()


def get_import_job(session: Session, job_id: UUID) -> ImportJob:
    """Resolve the authoritative scoped parent before HTTP child access."""
    job = session.scalar(select(ImportJob).where(ImportJob.id == job_id))
    if job is None:
        raise HTTPException(status_code=404, detail="Import job was not found")
    return job


def get_principal(request: Request, session: Session = Depends(get_db)) -> AuthPrincipal:
    if request.app.state.settings.auth_mode == tailnet.OWNER_MODE:
        owner: AuthPrincipal | None = getattr(request.state, "tailnet_principal", None)
        if owner is None:
            raise HTTPException(401, "Owner account is unavailable")
        grants = request.headers.getlist(tailnet.ADMIN_HEADER)
        session.info["tailnet_admin"] = len(grants) == 1 and request.app.state.tailnet_admin.active(
            grants[0]
        )
        session.info["actor_user_id"] = owner.user_id
        session.info["correlation_id"] = getattr(request.state, "correlation_id", None)
        return owner
    if request.app.state.settings.auth_mode == "native":
        try:
            principal = native.authenticate(
                request.app.state.session_factory,
                request.app.state.settings,
                request.headers.get("Authorization"),
            )
        except SQLAlchemyError as exc:
            logging.getLogger(__name__).warning("Database unavailable during native authentication")
            raise HTTPException(503, "Authentication unavailable") from exc
        except AuthError as exc:
            raise HTTPException(401, "Invalid or expired session") from exc
        session.info["actor_user_id"] = principal.user_id
        session.info["correlation_id"] = getattr(request.state, "correlation_id", None)
        return principal
    try:
        principal = authenticate_request(
            request.app.state.settings, request.headers.get("Authorization")
        )
    except AuthError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "authentication_failed", "message": str(exc)},
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc
    if request.app.state.settings.auth_mode == "disabled":
        ensure_legacy_workspace(session)
    profile = session.scalar(
        select(UserProfile).where(UserProfile.auth_subject == principal.subject)
    )
    if profile is None:
        profile = session.get(UserProfile, principal.user_id)
    if profile is None:
        profile = UserProfile(
            id=principal.user_id,
            auth_subject=principal.subject,
            email=principal.email,
            email_verified=principal.email_verified,
        )
        session.add(profile)
        session.flush()
    elif profile.is_disabled:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "user_disabled", "message": "This user account is disabled"},
        )
    principal = replace(principal, user_id=profile.id)
    session.info["actor_user_id"] = principal.user_id
    session.info["correlation_id"] = getattr(request.state, "correlation_id", None)
    session.info["user_agent_summary"] = request.headers.get("User-Agent", "")[:160] or None
    return principal


def get_workspace_context(
    request: Request,
    principal: AuthPrincipal = Depends(get_principal),
    session: Session = Depends(get_db),
) -> WorkspaceContext:
    memberships = session.query(WorkspaceMembership).filter_by(user_id=principal.user_id).all()
    requested = request.headers.get("X-Workspace-ID")
    try:
        requested_id = UUID(requested) if requested else None
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="X-Workspace-ID is not a valid UUID") from exc
    membership = next(
        (item for item in memberships if requested_id is None or item.workspace_id == requested_id),
        None,
    )
    if membership is None:
        raise HTTPException(status_code=404, detail="Workspace was not found")
    context = WorkspaceContext(
        workspace_id=membership.workspace_id,
        user_id=principal.user_id,
        role=tailnet.workspace_role(session, membership.role),
    )
    session.info["workspace_id"] = context.workspace_id
    session.info["workspace_role"] = context.role
    permission = permission_for_request(request.method, request.url.path)
    if permission == "unmapped.write" or not context.allows(permission):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"code": "permission_denied", "message": "Permission denied"},
        )
    return context


def require_permission(permission: str) -> Callable[..., WorkspaceContext]:
    def dependency(context: WorkspaceContext = Depends(get_workspace_context)) -> WorkspaceContext:
        if not context.allows(permission):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail={"code": "permission_denied", "message": "Permission denied"},
            )
        return context

    return dependency
