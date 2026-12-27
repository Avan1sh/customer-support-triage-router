"""Typed contracts - single source of truth for ticket data shapes."""
from enum import Enum
from pydantic import BaseModel, Field


class Category(str, Enum):
    BILLING = "Billing"
    TECHNICAL = "Technical"
    ACCOUNT = "Account"
    FEATURE_REQUEST = "Feature Request"
    COMPLAINT = "Complaint"


class Priority(str, Enum):
    LOW = "Low"
    MEDIUM = "Medium"
    HIGH = "High"
    CRITICAL = "Critical"


class TicketTriage(BaseModel):
    """Structured triage result for one support ticket."""

    category: Category = Field(description="The single best-fit category.")
    priority: Priority = Field(
        description="Urgency: Critical=service down/money lost; Low=minor question."
    )
    summary: str = Field(description="Neutral one-sentence summary of the issue.")
    reasoning: str = Field(description="Brief justification for category and priority.")


class RoutedTicket(TicketTriage):
    """A triaged ticket plus its routing decision. Inherits all triage fields."""

    assigned_team: str
    sla_hours: int


# --- Escalation (Phase 4) -------------------------------------------------
class EscalationSignal(str, Enum):
    # Keep values SHORT and SINGLE-CONCEPT - long compound values invite
    # the model to paraphrase them, breaking structured-output validation.
    ANGRY_TONE = "Angry tone"
    CHURN_RISK = "Churn risk"
    LEGAL_THREAT = "Legal threat"
    PUBLIC_THREAT = "Public threat"
    REPEAT_CONTACT = "Repeat contact"
    VIP_CUSTOMER = "VIP customer"
    MULTIPLE_ISSUES = "Multiple issues"


class EscalationSeverity(str, Enum):
    LOW = "Low"
    MEDIUM = "Medium"
    HIGH = "High"


class EscalationDecision(BaseModel):
    """Whether a ticket needs senior-human attention beyond normal queue routing."""

    should_escalate: bool = Field(
        description="True if a senior agent should personally own this ticket."
    )
    signals: list[EscalationSignal] = Field(
        default_factory=list,
        description="Specific signals detected. Empty if should_escalate is False.",
    )
    severity: EscalationSeverity = Field(
        description="How urgent the escalation is, independent of priority."
    )
    reasoning: str = Field(description="One-sentence justification.")


# --- Chatbot --------------------------------------------------------------
class ChatProblem(str, Enum):
    ORDER = "Order late, damaged, wrong or missing"
    RETURN = "Return or exchange"
    PAYMENT = "Payment"
    ACCOUNT = "Account or website"
    OTHER = "Something else"


class ChatDetail(str, Enum):
    """What the chatbot can ask for. The values are ChatTurn's field names."""

    ORDER_NUMBER = "order_number"
    ITEM = "item"
    AMOUNT = "amount"
    DEVICE = "device"
    DESCRIPTION = "description"
    WANTED = "wanted"


class ChatTurn(BaseModel):
    """What the AI returns for one chat message: details first, then the reply.

    The details come from the whole conversation. They are null until known.
    """

    problem: ChatProblem | None = Field(
        description="The problem you are collecting details for, or null if none."
    )
    wants_person: bool = Field(
        description="True if the customer asks for a person or is very upset."
    )
    order_number: str | None = Field(description="Exactly as the customer wrote it.")
    item: str | None = Field(description="The product it is about, in the customer's words.")
    amount: str | None = Field(description="The sum of money, with its currency.")
    device: str | None = Field(description="The device or browser they use.")
    description: str | None = Field(
        description="What happened or why, in one or two sentences, in their language. Keep "
        "the dates, times and sizes they mention."
    )
    wanted: str | None = Field(description="What they would like to happen. Null if they haven't said.")
    asking_for: ChatDetail | None = Field(
        description="The one detail that your reply asks for, or null if it asks for none."
    )
    reply: str = Field(description="The message to show the customer, in plain text.")


# --- Draft reply (Phase 4 Module 3) --------------------------------------
class ReplyTone(str, Enum):
    APOLOGETIC = "Apologetic"
    INFORMATIVE = "Informative"
    REASSURING = "Reassuring"
    NEUTRAL = "Neutral"


class DraftReply(BaseModel):
    """A suggested reply for a HUMAN agent to review/edit before sending."""

    subject: str = Field(description="Concise email subject line.")
    body: str = Field(
        description="The full reply body, 2-5 short paragraphs. No signoff/signature."
    )
    tone: ReplyTone = Field(description="The tone the reply takes.")
