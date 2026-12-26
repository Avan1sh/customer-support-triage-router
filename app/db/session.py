"""Database engine + session factory.

- engine: the connection manager to the actual database.
- SessionLocal: a factory that hands out short-lived 'sessions' (work units).
"""
import json
import os
from datetime import timedelta

import numpy as np
from sqlalchemy import create_engine, event, inspect, select, text
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.orm import sessionmaker

from app.db.models import Base, Ticket



def _create_engine(url: str) -> Engine:
    """Connect to SQLite or Postgres. Takes a Postgres URL as Neon displays it."""
    if url.startswith(("postgres://", "postgresql://")):
        url = "postgresql+psycopg://" + url.split("://", 1)[1]
    if make_url(url).get_backend_name() == "sqlite":
        engine = create_engine(url)
        event.listen(engine, "connect", _add_vector_function)
        return engine
    return create_engine(
        url,
        # Neon closes idle connections when it goes to sleep, so test each one
        # before using it instead of failing the first request afterwards.
        pool_pre_ping=True,
        # A pooler such as PgBouncer can switch servers between transactions, and
        # the next one wouldn't know our prepared statements.
        connect_args={"prepare_threshold": None},
    )


def _add_vector_function(connection, _) -> None:
    """Give SQLite the one pgvector function we use, so both run the same query."""

    def cosine_distance(a: str, b: str) -> float:
        x, y = np.array(json.loads(a)), np.array(json.loads(b))
        return float(1 - x @ y / (np.linalg.norm(x) * np.linalg.norm(y)))

    connection.create_function("cosine_distance", 2, cosine_distance, deterministic=True)


# Config from the environment (12-factor): a local file by default, Postgres
# where the service is hosted.
engine = _create_engine(os.getenv("DATABASE_URL", "sqlite:///support.db"))

# expire_on_commit=False -> objects stay usable after the session closes,
# so we can return them from the repository without surprise lazy-load errors.
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


def init_db() -> None:
    """Create missing tables and columns. Safe to call repeatedly (idempotent)."""
    if engine.dialect.name == "postgresql":
        with engine.begin() as conn:
            conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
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
