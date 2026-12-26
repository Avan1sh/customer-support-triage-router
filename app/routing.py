"""Routing rules: triaged ticket -> team + SLA. Pure Python, NO LLM call."""
from app.schemas import Category, Priority, TicketTriage, RoutedTicket

_TEAM_BY_CATEGORY = {
    Category.BILLING: "Billing Team",
    Category.TECHNICAL: "Technical Support",
    Category.ACCOUNT: "Account Management",
    Category.FEATURE_REQUEST: "Product Team",
    Category.COMPLAINT: "Customer Success",
}

_SLA_HOURS = {
    Priority.CRITICAL: 1,
    Priority.HIGH: 4,
    Priority.MEDIUM: 24,
    Priority.LOW: 72,
}


def team_for(category: Category, priority: Priority, escalated: bool = False) -> str:
    team = _TEAM_BY_CATEGORY[category]
    # Business rule: Critical tickets always jump to a senior escalation queue.
    if priority == Priority.CRITICAL:
        team = f"{team} (Escalation)"
    return f"Senior Escalation - {team}" if escalated else team


def sla_hours_for(priority: Priority, escalated: bool = False) -> int:
    hours = _SLA_HOURS[priority]
    return max(1, hours // 2) if escalated else hours


# Every team a ticket can be routed or reassigned to.
ALL_TEAMS = sorted(
    {team_for(c, p, e) for c in Category for p in Priority for e in (False, True)}
)


def route(triage: TicketTriage, escalated: bool = False) -> RoutedTicket:
    return RoutedTicket(
        **triage.model_dump(),
        assigned_team=team_for(triage.category, triage.priority, escalated),
        sla_hours=sla_hours_for(triage.priority, escalated),
    )
