"""Agent sign-in. The session lives in an httpOnly cookie, out of reach of JS."""
import time
from collections import defaultdict

from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response

from app import auth
from app.api.dependencies import SESSION_COOKIE, current_agent
from app.api.rate_limit import visitor_address
from app.api.schemas import AgentOut, LoginRequest
from app.config import COOKIE_SECURE
from app.db.models import Agent

router = APIRouter(prefix="/auth", tags=["auth"])

# Slows down password guessing. Kept in memory, so it is per server process.
_MAX_FAILURES = 5
_FAILURE_WINDOW_S = 15 * 60
_failures: dict[tuple[str, str], list[float]] = defaultdict(list)


@router.post("/login", response_model=AgentOut)
def login(req: LoginRequest, request: Request, response: Response) -> Agent:
    key = (visitor_address(request), req.email.lower())
    cutoff = time.monotonic() - _FAILURE_WINDOW_S
    recent = [failed_at for failed_at in _failures.pop(key, []) if failed_at > cutoff]
    if len(recent) >= _MAX_FAILURES:
        _failures[key] = recent
        raise HTTPException(
            status_code=429, detail="Too many attempts. Try again in 15 minutes."
        )

    signed_in = auth.sign_in(req.email, req.password)
    if signed_in is None:
        _failures[key] = [*recent, time.monotonic()]
        raise HTTPException(status_code=401, detail="Wrong email or password.")

    agent, token = signed_in
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=int(auth.SESSION_LIFETIME.total_seconds()),
        httponly=True,
        secure=COOKIE_SECURE,
        samesite="strict",  # other sites can't act as a signed-in agent (CSRF)
    )
    return agent


@router.post("/logout", status_code=204)
def logout(response: Response, agent_session: str | None = Cookie(default=None)) -> None:
    if agent_session:
        auth.sign_out(agent_session)
    response.delete_cookie(SESSION_COOKIE)


@router.get("/me", response_model=AgentOut)
def me(agent: Agent = Depends(current_agent)) -> Agent:
    return agent


@router.get("/agents", response_model=list[AgentOut])
def agents(_: Agent = Depends(current_agent)) -> list[Agent]:
    """Everyone a ticket can be assigned to."""
    return auth.list_agents()
