"""Database engine, session and declarative base."""
from collections.abc import Generator

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker, Session

from .config import settings

DATABASE_URL = settings.sqlalchemy_database_url

connect_args = {}
engine_kwargs = {}
if DATABASE_URL.startswith("sqlite"):
    # Needed for SQLite when used across threads (FastAPI workers).
    connect_args = {"check_same_thread": False}
else:
    # Supabase's transaction pooler (port 6543) does not support prepared
    # statements; pre_ping drops connections the pooler has closed.
    connect_args = {"prepare_threshold": None}
    engine_kwargs = {"pool_pre_ping": True, "pool_recycle": 300}

engine = create_engine(DATABASE_URL, connect_args=connect_args, future=True, **engine_kwargs)
SessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False, future=True)


class Base(DeclarativeBase):
    pass


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db() -> None:
    """Create all tables. Import models so they register with Base.metadata."""
    from . import models  # noqa: F401

    Base.metadata.create_all(bind=engine)
    _add_missing_columns()
    _add_missing_indexes()
    _rename_to_caremybit()


def _rename_to_caremybit() -> None:
    """HealthPass is now CareMyBit: IDs HP-... become CMB-..., and the demo accounts'
    @healthpass.in emails become @caremybit.in. Runs at every start; does nothing once done.
    Old cards and typed HP- IDs still work (services.card_id)."""
    from sqlalchemy import inspect, text

    insp = inspect(engine)
    with engine.begin() as conn:
        for table, col in (("citizens", "healthpass_id"), ("family_members", "member_healthpass_id")):
            if insp.has_table(table):
                conn.execute(text(f"UPDATE {table} SET {col} = 'CMB' || substr({col}, 3) WHERE {col} LIKE 'HP-%'"))
        for table in insp.get_table_names():
            if "email" in {c["name"] for c in insp.get_columns(table)}:
                conn.execute(text(f"UPDATE \"{table}\" SET email = replace(email, '@healthpass.in', '@caremybit.in') "
                                  "WHERE email LIKE '%@healthpass.in'"))


def _add_missing_columns() -> None:
    """Tiny forward-only migration: add nullable columns that were added to a model
    after its table was created (create_all never alters existing tables)."""
    from sqlalchemy import inspect, text

    insp = inspect(engine)
    with engine.begin() as conn:
        for table in Base.metadata.sorted_tables:
            if not insp.has_table(table.name):
                continue
            existing = {c["name"] for c in insp.get_columns(table.name)}
            for col in table.columns:
                if col.name in existing or not col.nullable:
                    continue
                coltype = col.type.compile(dialect=engine.dialect)
                conn.execute(text(f'ALTER TABLE "{table.name}" ADD COLUMN "{col.name}" {coltype}'))


def _add_missing_indexes() -> None:
    """Indexes added to a model after its table existed (e.g. the activity log's date)."""
    from sqlalchemy import inspect

    insp = inspect(engine)
    for table in Base.metadata.sorted_tables:
        if not insp.has_table(table.name):
            continue
        have = {i["name"] for i in insp.get_indexes(table.name)}
        cols = {c["name"] for c in insp.get_columns(table.name)}
        for idx in table.indexes:
            if idx.name not in have and all(c.name in cols for c in idx.columns):
                idx.create(bind=engine, checkfirst=True)
