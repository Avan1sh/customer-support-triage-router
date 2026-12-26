"""Database engine + session factory.

- engine: the connection manager to the actual DB file.
- SessionLocal: a factory that hands out short-lived 'sessions' (work units).
"""
import os
from datetime import timedelta

from sqlalchemy import create_engine, inspect, select, text
from sqlalchemy.orm import sessionmaker

from app.db.models import Base, Ticket

# Config from the environment (12-factor): defaults to a local file, but in
# Docker we point it at a mounted volume so data survives container restarts.
# To move to Postgres later, ONLY this URL changes (e.g. postgresql+psycopg://...).
_DB_URL = os.getenv("DATABASE_URL", "sqlite:///support.db")

engine = create_engine(_DB_URL, echo=False)  # echo=True prints every SQL statement

# expire_on_commit=False -> objects stay usable after the session closes,
# so we can return them from the repository without surprise lazy-load errors.
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


def init_db() -> None:
    """Create missing tables and columns. Safe to call repeatedly (idempotent)."""
    Base.metadata.create_all(engine)
    _upgrade_tickets_table()


def _upgrade_tickets_table() -> None:
    """Bring a tickets table from an earlier release up to date, keeping its rows.

    create_all() skips tables that already exist, so new columns and indexes have
    to be added here. This only ever ADDS nullable columns; a change beyond that
    is the point at which to adopt Alembic.
    """
    table = Ticket.__table__
    existing = {column["name"] for column in inspect(engine).get_columns(table.name)}
    missing = [column for column in table.columns if column.name not in existing]
    with engine.begin() as conn:
        for column in missing:
            column_type = column.type.compile(engine.dialect)
            conn.execute(
                text(f"ALTER TABLE {table.name} ADD COLUMN {column.name} {column_type}")
            )
    for index in table.indexes:
        index.create(engine, checkfirst=True)

    if "due_at" in existing:
        return
    with SessionLocal() as session:  # give older tickets the values triage now sets
        for ticket in session.scalars(select(Ticket).where(Ticket.due_at.is_(None))):
            ticket.due_at = ticket.created_at + timedelta(hours=ticket.sla_hours)
            ticket.escalated = ticket.assigned_team.startswith("Senior Escalation")
        session.commit()
