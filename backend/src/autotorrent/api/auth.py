import asyncio

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from autotorrent.api.deps import ServicesDep, check_origin
from autotorrent.auth import SESSION_COOKIE

router = APIRouter(prefix="/auth", tags=["auth"], dependencies=[Depends(check_origin)])


class LoginRequest(BaseModel):
    password: str = Field(min_length=1, max_length=256)


class SessionStatus(BaseModel):
    authenticated: bool


@router.get("/session")
async def session_status(request: Request, services: ServicesDep) -> SessionStatus:
    valid = services.sessions.is_valid(request.cookies.get(SESSION_COOKIE))
    return SessionStatus(authenticated=valid)


@router.post("/login")
async def login(
    body: LoginRequest, request: Request, response: Response, services: ServicesDep
) -> SessionStatus:
    client = request.client.host if request.client else "unknown"
    if not services.limiter.allowed(client):
        raise HTTPException(429, "Too many login attempts. Try again later.")
    # Counted before the slow check so parallel guesses cannot slip past.
    services.limiter.record_failure(client)
    if not await asyncio.to_thread(services.passwords.verify, body.password):
        await asyncio.sleep(1)
        raise HTTPException(401, "Invalid password")
    services.limiter.reset(client)
    response.set_cookie(
        SESSION_COOKIE,
        services.sessions.issue(),
        max_age=services.sessions.ttl_seconds,
        httponly=True,
        secure=services.settings.cookie_secure,
        samesite="strict",
    )
    return SessionStatus(authenticated=True)


@router.post("/logout")
async def logout(response: Response) -> SessionStatus:
    response.delete_cookie(SESSION_COOKIE)
    return SessionStatus(authenticated=False)
