"""Repository pattern - the ONLY place that talks SQL/ORM for tickets.

Why: business logic and API routes should ask for data in plain terms
('save this ticket', 'list open ones') without knowing HOW it's stored.
If we later switch DBs or queries, only this file changes.
"""
from datetime import timedelta

from sqlalchemy import func, or_, select

from app.db.models import Ticket, TicketEvent, TicketStatus, utcnow
from app.db.session import SessionLocal
from app.routing import sla_hours_for, team_for
from app.schemas import (
    Category,
    DraftReply,
    EscalationDecision,
    Priority,
    RoutedTicket,
)


class TicketRepository:
    def add(
        self,
        raw_text: str,
        routed: RoutedTicket,
        escalation: EscalationDecision | None = None,
        customer_email: str | None = None,
        chat_id: str | None = None,
        conversation: list[dict] | None = None,
    ) -> Ticket:
        """Persist a triaged + routed ticket; return the saved row (with id)."""
        created_at = utcnow()
        ticket = Ticket(
            text=raw_text,
            category=routed.category.value,
            priority=routed.priority.value,
            summary=routed.summary,
            reasoning=routed.reasoning,
            assigned_team=routed.assigned_team,
            sla_hours=routed.sla_hours,
            created_at=created_at,
            due_at=created_at + timedelta(hours=routed.sla_hours),
            customer_email=customer_email,
            chat_id=chat_id,
            conversation=conversation,
        )
        if escalation is not None:
            ticket.escalated = escalation.should_escalate
            ticket.escalation_severity = escalation.severity.value
            ticket.escalation_signals = [s.value for s in escalation.signals]
            ticket.escalation_reasoning = escalation.reasoning
        with SessionLocal() as session:  # opens a transaction; auto-closes
            session.add(ticket)      # stage the insert
            session.commit()         # write to disk (transaction commits here)
            session.refresh(ticket)  # reload DB-generated fields (id)
            return ticket

    def get(self, ticket_id: int) -> Ticket | None:
        with SessionLocal() as session:
            return session.get(Ticket, ticket_id)  # primary-key lookup

    def get_by_chat(self, chat_id: str) -> Ticket | None:
        with SessionLocal() as session:
            return session.scalar(select(Ticket).where(Ticket.chat_id == chat_id))

    def list_all(
        self,
        limit: int = 50,
        offset: int = 0,
        status: str | None = None,
        priority: str | None = None,
        team: str | None = None,
        search: str | None = None,
    ) -> list[Ticket]:
        """Most-recent-first, PAGINATED. Never return an unbounded result set."""
        stmt = select(Ticket).order_by(Ticket.created_at.desc(), Ticket.id.desc())
        if status:
            stmt = stmt.where(Ticket.status == status)
        if priority:
            stmt = stmt.where(Ticket.priority == priority)
        if team:
            stmt = stmt.where(Ticket.assigned_team == team)
        if search:
            stmt = stmt.where(
                or_(
                    Ticket.text.icontains(search, autoescape=True),
                    Ticket.summary.icontains(search, autoescape=True),
                    Ticket.customer_email.icontains(search, autoescape=True),
                )
            )
        with SessionLocal() as session:
            return list(session.scalars(stmt.limit(limit).offset(offset)))

    def events(self, ticket_id: int) -> list[TicketEvent]:
        """A ticket's history, oldest first."""
        with SessionLocal() as session:
            stmt = (
                select(TicketEvent)
                .where(TicketEvent.ticket_id == ticket_id)
                .order_by(TicketEvent.id)
            )
            return list(session.scalars(stmt))

    def save_draft(self, ticket_id: int, draft: DraftReply) -> None:
        with SessionLocal() as session:
            ticket = session.get(Ticket, ticket_id)
            ticket.draft_subject = draft.subject
            ticket.draft_body = draft.body
            session.commit()

    def update(self, ticket_id: int, changes: dict, actor: str) -> Ticket | None:
        """Apply an agent's changes and record each one in the ticket's history."""
        with SessionLocal() as session:
            ticket = session.get(Ticket, ticket_id)
            if ticket is None:
                return None
            changes = self._with_rerouting(ticket, changes)
            diff = {
                field: {"from": getattr(ticket, field), "to": value}
                for field, value in changes.items()
                if getattr(ticket, field) != value
            }
            if not diff:
                return ticket
            for field, value in changes.items():
                setattr(ticket, field, value)
            if "sla_hours" in diff:
                ticket.due_at = ticket.created_at + timedelta(hours=ticket.sla_hours)
            if "status" in diff:
                resolved = ticket.status == TicketStatus.RESOLVED.value
                ticket.resolved_at = utcnow() if resolved else None
            session.add(
                TicketEvent(ticket_id=ticket_id, actor=actor, kind="change", data=diff)
            )
            session.commit()
            return ticket

    @staticmethod
    def _with_rerouting(ticket: Ticket, changes: dict) -> dict:
        """Work out the team and SLA that follow from a new category or priority.

        The team only follows if routing chose it. A team that an agent picked,
        now or earlier, stays.
        """
        if not changes.keys() & {"category", "priority"}:
            return changes
        escalated = bool(ticket.escalated)
        old = Category(ticket.category), Priority(ticket.priority)
        new = (
            Category(changes.get("category", ticket.category)),
            Priority(changes.get("priority", ticket.priority)),
        )
        changes = dict(changes)
        if new[1] != old[1]:
            changes["sla_hours"] = sla_hours_for(new[1], escalated)
        if ticket.assigned_team == team_for(*old, escalated):
            changes.setdefault("assigned_team", team_for(*new, escalated))
        return changes

    def add_reply(
        self, ticket_id: int, actor: str, subject: str, body: str, delivery: str
    ) -> None:
        """Record a reply. Only one that reached the customer moves the ticket on."""
        with SessionLocal() as session:
            ticket = session.get(Ticket, ticket_id)
            session.add(
                TicketEvent(
                    ticket_id=ticket_id,
                    actor=actor,
                    kind="reply",
                    data={"subject": subject, "body": body, "delivery": delivery},
                )
            )
            if delivery == "sent":
                ticket.first_reply_at = ticket.first_reply_at or utcnow()
                ticket.status = TicketStatus.WAITING.value
                ticket.resolved_at = None
            session.commit()

    # --- Analytics: aggregate queries (the data layer for the dashboard) ----

    def total_count(self) -> int:
        with SessionLocal() as session:
            return session.scalar(select(func.count()).select_from(Ticket)) or 0

    def _count_by(self, column) -> dict[str, int]:
        """GROUP BY <column> -> {value: count}. Aggregation happens IN the DB,
        not by pulling every row into Python - that's the whole point of SQL."""
        with SessionLocal() as session:
            stmt = select(column, func.count()).group_by(column)
            return {key: count for key, count in session.execute(stmt).all()}

    def count_by_priority(self) -> dict[str, int]:
        return self._count_by(Ticket.priority)

    def count_by_category(self) -> dict[str, int]:
        return self._count_by(Ticket.category)

    def count_by_status(self) -> dict[str, int]:
        return self._count_by(Ticket.status)

    def count_by_team(self) -> dict[str, int]:
        return self._count_by(Ticket.assigned_team)

    def count_escalated(self) -> int:
        with SessionLocal() as session:
            stmt = select(func.count()).select_from(Ticket).where(Ticket.escalated)
            return session.scalar(stmt) or 0
