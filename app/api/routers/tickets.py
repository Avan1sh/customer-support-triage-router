"""Ticket endpoints: customers create, signed-in agents read and work them.

An APIRouter is a mini-app: a group of related routes you mount onto the main
app with app.include_router(). It keeps main.py thin and features cohesive.
"""
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query

from app.api.dependencies import current_agent, get_ticket_repository
from app.api.rate_limit import ticket_limit
from app.api.schemas import (
    ReplyRequest,
    ReplyResponse,
    TicketDetail,
    TicketEventOut,
    TicketRecord,
    TicketRequest,
    TicketResponse,
    TicketUpdate,
)
from app.auth import list_agents
from app.db.models import Agent, Ticket, TicketStatus
from app.db.repository import TicketRepository
from app.notifications.email import (
    is_email_configured,
    send_reply_email,
    send_ticket_email,
)
from app.observability.logger import get_logger
from app.observability.runner import run_draft, run_draft_in_background, run_triage
from app.precedent import index_ticket
from app.routing import ALL_TEAMS
from app.schemas import Priority

_log = get_logger()

router = APIRouter(prefix="/tickets", tags=["tickets"])


def _detail(ticket: Ticket, repo: TicketRepository) -> TicketDetail:
    detail = TicketDetail.model_validate(
        {
            field: getattr(ticket, field)
            for field in TicketDetail.model_fields
            if field != "events"
        }
    )
    detail.events = [TicketEventOut.model_validate(e) for e in repo.events(ticket.id)]
    return detail


def _get_or_404(ticket_id: int, repo: TicketRepository) -> Ticket:
    ticket = repo.get(ticket_id)
    if ticket is None:
        raise HTTPException(status_code=404, detail=f"Ticket {ticket_id} not found.")
    return ticket


def _receipt(ticket: Ticket) -> TicketResponse:
    return TicketResponse(
        ticket_id=ticket.id,
        category=ticket.category,
        priority=ticket.priority,
        summary=ticket.summary,
        assigned_team=ticket.assigned_team,
        sla_hours=ticket.sla_hours,
        escalated=bool(ticket.escalated),
        # Only claim "emailed" if we can actually send (real credentials configured).
        email_queued=bool(ticket.customer_email) and is_email_configured(),
    )


@router.post("", response_model=TicketResponse, dependencies=[Depends(ticket_limit)])
def create_ticket(
    req: TicketRequest,
    background_tasks: BackgroundTasks,
    repo: TicketRepository = Depends(get_ticket_repository),
) -> TicketResponse:
    """Triage, route and save a ticket, then confirm it to the customer.

    The confirmation email and the draft reply run IN THE BACKGROUND, so the
    customer doesn't wait on a mail server or on an LLM call only agents need.
    """
    chat_id = str(req.chat_id) if req.chat_id else None
    if chat_id and (ticket := repo.get_by_chat(chat_id)):
        return _receipt(ticket)
    try:
        # A ticket is saved even if the AI is down, so this only fails if saving
        # does. run_triage() logs the exception; here it becomes a clean 502.
        state = run_triage(
            req.text,
            customer_email=req.email,
            chat_id=chat_id,
            conversation=[m.model_dump() for m in req.messages] or None,
        )
    except Exception as exc:
        # A second tap can overtake the check above. Then the first one has saved it.
        if chat_id and (ticket := repo.get_by_chat(chat_id)):
            return _receipt(ticket)
        raise HTTPException(
            status_code=502, detail="Your message could not be saved; please retry."
        ) from exc

    ticket = repo.get(state["ticket_id"])
    if ticket.customer_email:
        background_tasks.add_task(
            send_ticket_email,
            to=ticket.customer_email,
            ticket_id=ticket.id,
            escalated=bool(ticket.escalated),
        )
    if not ticket.escalated:  # humans write to escalated customers personally
        background_tasks.add_task(run_draft_in_background, ticket.id)
    return _receipt(ticket)


@router.get("", response_model=list[TicketRecord])
def list_tickets(
    limit: int = Query(50, ge=1, le=200, description="Max rows to return."),
    offset: int = Query(0, ge=0, description="Rows to skip (pagination)."),
    status: TicketStatus | None = None,
    priority: Priority | None = None,
    team: str | None = None,
    search: str | None = Query(None, max_length=200),
    repo: TicketRepository = Depends(get_ticket_repository),
    _: Agent = Depends(current_agent),
) -> list[Ticket]:
    """List tickets, most recent first. Paginated via limit/offset."""
    return repo.list_all(
        limit=limit,
        offset=offset,
        status=status.value if status else None,
        priority=priority.value if priority else None,
        team=team,
        search=search,
    )


@router.get("/teams", response_model=list[str])
def list_teams(_: Agent = Depends(current_agent)) -> list[str]:
    """Every team a ticket can be reassigned to."""
    return ALL_TEAMS


@router.get("/{ticket_id}", response_model=TicketDetail)
def get_ticket(
    ticket_id: int,
    repo: TicketRepository = Depends(get_ticket_repository),
    _: Agent = Depends(current_agent),
) -> TicketDetail:
    """Fetch one ticket with its draft and history, or 404 if it doesn't exist."""
    return _detail(_get_or_404(ticket_id, repo), repo)


@router.patch("/{ticket_id}", response_model=TicketDetail)
def update_ticket(
    ticket_id: int,
    req: TicketUpdate,
    repo: TicketRepository = Depends(get_ticket_repository),
    agent: Agent = Depends(current_agent),
) -> TicketDetail:
    """Change status, team or assignee, or correct the AI's category or priority."""
    changes = req.model_dump(exclude_unset=True, mode="json")
    if "assigned_team" in changes and changes["assigned_team"] not in ALL_TEAMS:
        raise HTTPException(status_code=422, detail="Unknown team.")
    if changes.get("assignee"):
        changes["assignee"] = changes["assignee"].lower()
        if changes["assignee"] not in {a.email for a in list_agents()}:
            raise HTTPException(status_code=422, detail="Unknown agent.")

    before = _get_or_404(ticket_id, repo)
    ticket = repo.update(ticket_id, changes, actor=agent.email)
    if ticket.category != before.category:
        # The precedent reads the corrected category by itself. This is for a ticket
        # that isn't indexed yet, because the AI was unavailable when it came in.
        try:
            index_ticket(ticket_id, ticket.text)
        except Exception:
            _log.error(
                "index_failed",
                extra={"fields": {"ticket_id": ticket_id}},
                exc_info=True,
            )
    return _detail(ticket, repo)


@router.post("/{ticket_id}/draft", response_model=TicketDetail)
def create_draft(
    ticket_id: int,
    repo: TicketRepository = Depends(get_ticket_repository),
    _: Agent = Depends(current_agent),
) -> TicketDetail:
    """Write a new AI draft, replacing the saved one. Nothing is sent."""
    _get_or_404(ticket_id, repo)
    try:
        run_draft(ticket_id)
    except Exception as exc:
        _log.error(
            "draft_failed", extra={"fields": {"ticket_id": ticket_id}}, exc_info=True
        )
        raise HTTPException(
            status_code=502, detail="Drafting failed; please retry."
        ) from exc
    return _detail(_get_or_404(ticket_id, repo), repo)


@router.post("/{ticket_id}/reply", response_model=ReplyResponse)
def send_reply(
    ticket_id: int,
    req: ReplyRequest,
    repo: TicketRepository = Depends(get_ticket_repository),
    agent: Agent = Depends(current_agent),
) -> ReplyResponse:
    """Email the customer a reply the agent has approved.

    This waits for the mail server, so the agent learns if it didn't go out.
    """
    ticket = _get_or_404(ticket_id, repo)
    if ticket.customer_email:
        delivery = send_reply_email(
            ticket.customer_email, ticket_id, req.subject, req.body
        ).value
    else:
        delivery = "no_email"
    repo.add_reply(ticket_id, agent.email, req.subject, req.body, delivery)
    return ReplyResponse(
        delivery=delivery, ticket=_detail(_get_or_404(ticket_id, repo), repo)
    )
