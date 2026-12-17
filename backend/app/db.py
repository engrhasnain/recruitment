"""Database engine, demo clock and the clean-state snapshot used by the Reset button.

Two layouts, same code:
- Laptop: SQLite in one file. Reset is a one-second file restore.
- Hosted (Vercel): set DATABASE_URL to PostgreSQL (Neon). Many short-lived copies of the app share
  that one database. Reset copies every table back from a "clean" schema written when the data is
  loaded. The demo clock lives in the database too, so every copy of the app sees the same time.
"""
import os
import re
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

from sqlalchemy import Integer, create_engine, event
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

URL = os.environ.get("DATABASE_URL", "").strip()
PG = URL.startswith(("postgres://", "postgresql"))
DATA = Path(os.environ.get("AGENCY_DATA_DIR", "/tmp/agency" if PG else Path(__file__).resolve().parent.parent / "data"))
DATA.mkdir(parents=True, exist_ok=True)
LIVE = DATA / "agency.db"
SNAPSHOT = DATA / "clean-state.db"
CLEAN = "clean"   # PostgreSQL schema that holds the clean copy

if PG:
    # prepare_threshold=None keeps it working behind Neon's connection pooler.
    engine = create_engine(re.sub(r"^postgres(ql)?(\+\w+)?://", "postgresql+psycopg://", URL), pool_pre_ping=True, pool_size=3, max_overflow=4,
                           pool_recycle=240, connect_args={"prepare_threshold": None})
else:
    engine = create_engine(f"sqlite:///{LIVE.as_posix()}", connect_args={"check_same_thread": False, "timeout": 30})

    @event.listens_for(engine, "connect")
    def _pragmas(conn, _):
        c = conn.cursor()
        c.execute("PRAGMA journal_mode=WAL")
        c.execute("PRAGMA synchronous=NORMAL")
        c.close()


Session = sessionmaker(engine, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


class DemoState(Base):
    """One row. Kept in the database so that every running copy of the app agrees on the demo clock."""
    __tablename__ = "demo_state"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    clock_offset_hours: Mapped[int] = mapped_column(Integer, default=0)


def get_db():
    with Session() as db:
        yield db


_offset = timedelta(0)


def now() -> datetime:
    """Demo clock. Moves forward when the presenter fast-forwards time."""
    return (datetime.now() + _offset).replace(microsecond=0)


def load_clock(db):
    """Reads the shared clock. Called at the start of every request."""
    global _offset
    s = db.get(DemoState, 1)
    _offset = timedelta(hours=s.clock_offset_hours if s else 0)


def advance(hours: int) -> datetime:
    global _offset
    with Session() as db:
        s = db.get(DemoState, 1) or DemoState(id=1, clock_offset_hours=0)
        s.clock_offset_hours += hours
        db.add(s)
        db.commit()
        _offset = timedelta(hours=s.clock_offset_hours)
    return now()


def reset_clock():
    global _offset
    _offset = timedelta(0)


def clock_offset_hours() -> int:
    return int(_offset.total_seconds() // 3600)


def fix_sequences(conn):
    """After rows are inserted with their own ids, the next new row must not reuse one."""
    if not PG:
        return
    for t in Base.metadata.sorted_tables:
        if "id" in t.c and isinstance(t.c.id.type, Integer):
            conn.exec_driver_sql(f"SELECT setval(pg_get_serial_sequence('public.\"{t.name}\"', 'id'), COALESCE(MAX(id), 0) + 1, false) FROM public.\"{t.name}\"")


def _copy(src: Path, dst: Path):
    a, b = sqlite3.connect(src), sqlite3.connect(dst, timeout=30)
    try:
        a.backup(b)
    finally:
        a.close()
        b.close()


def has_snapshot() -> bool:
    if not PG:
        return SNAPSHOT.exists() and LIVE.exists()
    with engine.connect() as c:
        return bool(c.exec_driver_sql(f"SELECT to_regclass('{CLEAN}.demo_state') IS NOT NULL").scalar())


def save_snapshot():
    if not PG:
        SNAPSHOT.unlink(missing_ok=True)
        _copy(LIVE, SNAPSHOT)
        return
    with engine.begin() as c:
        fix_sequences(c)
        c.exec_driver_sql(f"DROP SCHEMA IF EXISTS {CLEAN} CASCADE")
        c.exec_driver_sql(f"CREATE SCHEMA {CLEAN}")
        for t in Base.metadata.sorted_tables:
            c.exec_driver_sql(f'CREATE TABLE {CLEAN}."{t.name}" AS TABLE public."{t.name}"')


def restore_snapshot():
    if not PG:
        engine.dispose()
        _copy(SNAPSHOT, LIVE)
    else:
        tables = Base.metadata.sorted_tables   # parents before children, so foreign keys hold
        with engine.begin() as c:
            c.exec_driver_sql("SET LOCAL lock_timeout = '15s'")   # report a busy database instead of waiting forever
            c.exec_driver_sql("TRUNCATE " + ", ".join(f'public."{t.name}"' for t in tables) + " RESTART IDENTITY CASCADE")
            for t in tables:
                cols = ", ".join(f'"{x.name}"' for x in t.c)
                c.exec_driver_sql(f'INSERT INTO public."{t.name}" ({cols}) SELECT {cols} FROM {CLEAN}."{t.name}"')
            fix_sequences(c)
    reset_clock()
