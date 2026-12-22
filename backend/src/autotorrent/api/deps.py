"""Shared request dependencies."""

from typing import Annotated
from urllib.parse import urlsplit

from fastapi import Depends, HTTPException, Path, Request

from autotorrent.auth import SESSION_COOKIE
from autotorrent.services import Services


def get_services(request: Request) -> Services:
    services: Services = request.app.state.services
    return services


ServicesDep = Annotated[Services, Depends(get_services)]
TorrentHash = Annotated[str, Path(pattern=r"^[0-9a-f]{40}$")]


def check_origin(request: Request, services: ServicesDep) -> None:
    """Reject state changes sent by other websites."""
    if request.method in {"GET", "HEAD", "OPTIONS"}:
        return
    origin = request.headers.get("origin", "")
    expected = services.settings.public_origin
    if expected:
        allowed = origin == expected
    else:
        # The TLS proxy hides the original scheme, so only the host is compared.
        allowed = bool(origin) and urlsplit(origin).netloc == request.headers.get("host")
    if not allowed:
        raise HTTPException(403, "Invalid request origin")


def require_login(request: Request, services: ServicesDep) -> None:
    if not services.sessions.is_valid(request.cookies.get(SESSION_COOKIE)):
        raise HTTPException(401, "Authentication required")
