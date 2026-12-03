from fastapi import APIRouter, Depends, HTTPException, Request, Response

from apps.api.dependencies import get_principal
from packages.auth import AuthPrincipal, tailnet

router = APIRouter()


@router.get("/internal/owner/authorize", include_in_schema=False, status_code=204)
def authorize_frontend(
    request: Request, principal: AuthPrincipal = Depends(get_principal)
) -> Response:
    if request.app.state.settings.auth_mode != tailnet.OWNER_MODE:
        raise HTTPException(404, "Not found")
    return Response(status_code=204)


@router.post("/api/v1/auth/owner-admin")
def enable_admin(
    request: Request, principal: AuthPrincipal = Depends(get_principal)
) -> dict[str, str | int]:
    if request.app.state.settings.auth_mode != tailnet.OWNER_MODE:
        raise HTTPException(404, "Not found")
    return {
        "grant": request.app.state.tailnet_admin.issue(),
        "expires_in": tailnet.ADMIN_SECONDS,
    }


@router.delete("/api/v1/auth/owner-admin", status_code=204)
def disable_admin(request: Request, principal: AuthPrincipal = Depends(get_principal)) -> Response:
    if request.app.state.settings.auth_mode != tailnet.OWNER_MODE:
        raise HTTPException(404, "Not found")
    grants = request.headers.getlist(tailnet.ADMIN_HEADER)
    if len(grants) == 1 and len(grants[0]) == 43:
        request.app.state.tailnet_admin.revoke(grants[0])
    return Response(status_code=204)
