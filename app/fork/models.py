"""Fork-owned tables.

These tables live on their own ``MetaData``, outside ``db.Model`` and outside
upstream's Alembic history. Upstream adds migrations regularly; a fork
migration in the same chain would create a second Alembic head on every
merge and stop the container from starting. Instead the fork creates its
tables itself (``CREATE TABLE IF NOT EXISTS``) the first time they are used.

Rule for future changes: only ever *add* tables here. A column change to an
existing fork table needs a hand-written ``ALTER TABLE`` in ``ensure_tables``.
"""

import threading

from sqlalchemy import (Column, DateTime, Float, Integer, MetaData, String,
                        Table, event, inspect)

from app import db

metadata = MetaData()

# Where a fill-up was recorded, as captured by the quick fill-up screen.
fill_up_location = Table(
    'fork_fill_up_location', metadata,
    # References fuel_logs.id. No ForeignKey object: this table sits on its
    # own MetaData, which cannot resolve upstream tables; cleanup on delete is
    # done by the FuelLog after_delete listener below.
    Column('fuel_log_id', Integer, primary_key=True, autoincrement=False),
    Column('latitude', Float),   # null when the phone had no GPS fix
    Column('longitude', Float),
    Column('accuracy_m', Float),
    # Random id generated on the phone, so a fill-up queued offline and sent
    # twice (flaky network) is only stored once.
    Column('client_uuid', String(36), unique=True),
    Column('created_at', DateTime),
)

_lock = threading.Lock()
_READY_ATTR = '_may_fork_tables_ready'


def ensure_tables():
    """Create the fork tables on the current engine if they do not exist.

    The "done" flag lives on the engine object itself, so a new engine (a new
    app, as in each test) is always checked again.
    """
    engine = db.engine
    if getattr(engine, _READY_ATTR, False):
        return
    with _lock:
        if getattr(engine, _READY_ATTR, False):
            return
        # Only once upstream's schema is in place (fresh databases are built
        # by the entrypoint's migrations before the first request).
        if inspect(engine).has_table('fuel_logs'):
            metadata.create_all(engine, checkfirst=True)
            setattr(engine, _READY_ATTR, True)


def register_cleanup():
    """Delete a fill-up's location when its fuel log is deleted.

    There is no database-level foreign key (see the table definition), so
    this listener is what keeps the table free of orphans.
    """
    from app.models import FuelLog

    @event.listens_for(FuelLog, 'after_delete')
    def _delete_location(mapper, connection, target):
        if inspect(connection).has_table(fill_up_location.name):
            connection.execute(
                fill_up_location.delete().where(
                    fill_up_location.c.fuel_log_id == target.id))
