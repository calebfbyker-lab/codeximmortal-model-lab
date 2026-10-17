from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from .auth import verify_token
from .services import BackendServices
from .settings import get_settings

_bearer = HTTPBearer(auto_error=False)


def get_services(request: Request) -> BackendServices:
    return request.app.state.services


def require_auth(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
) -> str:
    settings = get_settings()
    if settings.auth_token is None:
        if settings.profile == "local":
            # Unauthenticated is only permitted under the local (loopback) profile.
            return "local"
        raise HTTPException(status_code=403,
                             detail="This profile requires SAM_AUTH_TOKEN to be configured.")
    provided = credentials.credentials if credentials is not None else None
    if not verify_token(settings.auth_token, provided):
        raise HTTPException(status_code=401, detail="Invalid or missing bearer token.")
    return "token"
