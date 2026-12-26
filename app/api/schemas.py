"""API request/response models - the PUBLIC contract of the service.

These are deliberately SEPARATE from app/schemas.py (the internal domain
models) and app/db/models.py (the storage models). Why: the API contract
should stay stable and minimal even when internals change. This boundary is
the DTO (Data Transfer Object) pattern.
"""
import re
from datetime import datetime, timezone
from typing import Annotated, Literal
from uuid import UUID

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    model_validator,
)

from app.db.models import TicketStatus
from app.schemas import Category, ChatDetail, Priority

# The DB stores UTC without an offset. Add it back, or browsers would read the
# time as local and show SLA countdowns that are hours off.
UtcDatetime = Annotated[
    datetime,
    AfterValidator(lambda d: d.replace(tzinfo=timezone.utc) if d.tzinfo is None else d),
]


_LONG_NUMBER = re.compile(r"\b\d(?:[ -]?\d){12,18}\b")


def _hide_card(match: re.Match) -> str:
    """Blank out a number that passes the check every card number passes (Luhn)."""
    digits = [int(c) for c in match[0] if c.isdigit()][::-1]
    doubled = [sum(divmod(2 * d, 10)) for d in digits[1::2]]
    is_card = (sum(digits[::2]) + sum(doubled)) % 10 == 0
    return "[card number removed]" if is_card else match[0]


# Customers sometimes write their card number. Neither the AI nor the database
# should ever get it.
CustomerText = Annotated[str, AfterValidator(lambda s: _LONG_NUMBER.sub(_hide_card, s))]


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: CustomerText = Field(min_length=1, max_length=4000)


# --- POST /tickets (public) ----------------------------------------------
class TicketRequest(BaseModel):
    """What a client POSTs to create/triage a ticket."""

    text: CustomerText = Field(
        min_length=3,
        max_length=5000,  # input guardrail: reject absurd inputs BEFORE the LLM
        description="The raw customer-support ticket text.",
        examples=["I was double-charged for my subscription and want a refund."],
    )
    email: EmailStr | None = Field(
        default=None,
        description="Customer email; if given, we send a confirmation there, "
        "and later the reply.",
        examples=["customer@example.com"],
    )
    chat_id: UUID | None = Field(
        default=None,
        description="A new random UUID for each chat. Sending it again returns the "
        "ticket that the chat already has.",
    )
    messages: list[ChatMessage] = Field(
        default=[],
        max_length=60,
        description="The chat that led to the ticket, for the agent to read.",
    )


class TicketResponse(BaseModel):
    """What the CUSTOMER gets back from POST /tickets.

    Internal judgments (the escalation signals, the AI's reasoning, the draft
    reply nobody has reviewed yet) are left out on purpose.
    """

    ticket_id: int
    category: str
    priority: str
    summary: str
    assigned_team: str
    sla_hours: int
    escalated: bool
    email_queued: bool = False  # True only if a real email will actually be sent


# --- POST /chat (public) -------------------------------------------------
class ChatRequest(BaseModel):
    """The conversation so far, oldest first, ending with the customer."""

    messages: list[ChatMessage] = Field(min_length=1, max_length=20)

    @model_validator(mode="after")
    def check_customer_messages(self) -> "ChatRequest":
        if self.messages[-1].role != "user":
            raise ValueError("The last message must be from the user.")
        if any(m.role == "user" and len(m.content) > 1000 for m in self.messages):
            raise ValueError("Keep each message to 1000 characters.")
        return self


class TicketDraft(BaseModel):
    """A ticket the chatbot wrote. It isn't saved until the customer sends it."""

    text: str
    email: str | None  # if the customer mentioned one


class ChatResponse(BaseModel):
    reply: str
    needs_human: bool  # true when there is a ticket; for chat windows that predate it
    asking_for: ChatDetail | None
    ticket: TicketDraft | None


# --- Agent sign-in -------------------------------------------------------
class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(max_length=200)


class AgentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    email: str
    name: str


# --- Agent workspace -----------------------------------------------------
class TicketRecord(BaseModel):
    """A ticket as it appears in the list.

    from_attributes=True lets Pydantic build this straight from a SQLAlchemy
    ORM object (reading .id, .category, ... as attributes).
    """

    model_config = ConfigDict(from_attributes=True)

    id: int
    text: str
    category: str
    priority: str
    summary: str
    assigned_team: str
    assignee: str | None
    sla_hours: int
    status: str
    escalated: bool | None
    created_at: UtcDatetime
    due_at: UtcDatetime | None
    first_reply_at: UtcDatetime | None
    resolved_at: UtcDatetime | None


class TicketEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    actor: str
    kind: str
    data: dict
    created_at: UtcDatetime


class TicketDetail(TicketRecord):
    """Everything an agent needs to work one ticket."""

    customer_email: str | None
    reasoning: str
    escalation_severity: str | None
    escalation_signals: list[str] | None
    escalation_reasoning: str | None
    draft_subject: str | None
    draft_body: str | None
    conversation: list[ChatMessage] | None
    events: list[TicketEventOut] = []


class TicketUpdate(BaseModel):
    """Fields an agent can change. Leave a field out to keep it as it is."""

    model_config = ConfigDict(extra="forbid")

    # The defaults are never applied: the route only reads fields that were sent.
    status: TicketStatus = TicketStatus.OPEN
    category: Category = Category.TECHNICAL
    priority: Priority = Priority.LOW
    assigned_team: str = ""
    assignee: EmailStr | None = None  # null unassigns


class ReplyRequest(BaseModel):
    # One line only: a line break in an email subject could inject headers.
    subject: str = Field(min_length=1, max_length=200, pattern=r"^[^\r\n]+$")
    body: str = Field(min_length=1, max_length=10000)


class ReplyResponse(BaseModel):
    delivery: Literal["sent", "not_configured", "failed", "no_email"]
    ticket: TicketDetail


# --- GET /analytics ------------------------------------------------------
class AnalyticsResponse(BaseModel):
    total: int
    escalated: int
    by_priority: dict[str, int]
    by_category: dict[str, int]
    by_status: dict[str, int]
    by_team: dict[str, int]
