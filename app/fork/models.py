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

from sqlalchemy import (Column, Date, DateTime, Float, Integer, MetaData,
                        String, Table, Text, event, inspect)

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
    """Delete fork rows when the upstream row they belong to is deleted.

    There are no database-level foreign keys (see above), so these listeners
    are what keep the fork tables free of orphans.
    """
    from app.models import Expense, FuelLog, FuelStation, Reminder, Trip, User, Vehicle

    def _delete(connection, table, *conditions):
        if inspect(connection).has_table(table.name):
            connection.execute(table.delete().where(*conditions))

    @event.listens_for(FuelLog, 'after_delete')
    def _fuel_deleted(mapper, connection, target):
        _delete(connection, fill_up_location, fill_up_location.c.fuel_log_id == target.id)
        _delete(connection, entry_money, entry_money.c.kind == 'fuel',
                entry_money.c.record_id == target.id)

    @event.listens_for(Expense, 'after_delete')
    def _expense_deleted(mapper, connection, target):
        _delete(connection, entry_money, entry_money.c.kind == 'expense',
                entry_money.c.record_id == target.id)

    @event.listens_for(Trip, 'after_delete')
    def _trip_deleted(mapper, connection, target):
        _delete(connection, trip_meta, trip_meta.c.trip_id == target.id)
        _delete(connection, trip_route, trip_route.c.trip_id == target.id)

    @event.listens_for(User, 'after_delete')
    def _user_deleted(mapper, connection, target):
        _delete(connection, user_settings, user_settings.c.user_id == target.id)
        _delete(connection, user_flags, user_flags.c.user_id == target.id)

    @event.listens_for(Reminder, 'after_delete')
    def _reminder_deleted(mapper, connection, target):
        _delete(connection, pt_deadline, pt_deadline.c.reminder_id == target.id)

    @event.listens_for(FuelStation, 'after_delete')
    def _station_deleted(mapper, connection, target):
        _delete(connection, station_dgeg, station_dgeg.c.station_id == target.id)

    @event.listens_for(Vehicle, 'after_delete')
    def _vehicle_deleted(mapper, connection, target):
        _delete(connection, vehicle_currency, vehicle_currency.c.vehicle_id == target.id)
        _delete(connection, vehicle_country, vehicle_country.c.vehicle_id == target.id)


# Each vehicle's own currency (the "official" currency of its costs). A
# vehicle without a row uses its owner's currency.
vehicle_currency = Table(
    'fork_vehicle_currency', metadata,
    Column('vehicle_id', Integer, primary_key=True, autoincrement=False),
    Column('currency', String(3), nullable=False),
)

# A fuel log or expense as the user typed it, when it was entered in another
# currency and/or volume unit. The upstream row holds the converted values
# (vehicle currency, user's volume unit), so all upstream statistics stay
# correct; this row keeps the original for display and editing.
entry_money = Table(
    'fork_entry_money', metadata,
    Column('kind', String(10), primary_key=True),       # 'fuel' or 'expense'
    Column('record_id', Integer, primary_key=True, autoincrement=False),
    Column('currency', String(3), nullable=False),      # as entered
    Column('base_currency', String(3), nullable=False), # vehicle currency at the time
    Column('rate', Float, nullable=False),              # base per 1 entered unit
    Column('rate_date', Date),
    Column('rate_source', String(10)),                  # 'ecb', 'manual', 'same'
    Column('volume_unit', String(10)),                  # fuel only: L, gal, us_gal
    Column('volume', Float),
    Column('price_per_unit', Float),
    Column('discount_per_unit', Float),
    Column('total', Float),                             # fuel total / expense cost
    Column('sales_tax', Float),
)

# Daily ECB reference rates fetched from Frankfurter, cached forever (past
# reference rates never change).
fx_rate = Table(
    'fork_fx_rate', metadata,
    Column('day', Date, primary_key=True),
    Column('base', String(3), primary_key=True),
    Column('quote', String(3), primary_key=True),
    Column('rate', Float, nullable=False),
    Column('rate_day', Date),   # the ECB business day the rate is from
)


# Times and positions of a trip recorded with the quick trip screen.
# Upstream's Trip has a date only; the Dawarich route needs the hours.
trip_meta = Table(
    'fork_trip_meta', metadata,
    Column('trip_id', Integer, primary_key=True, autoincrement=False),
    Column('started_at', DateTime),     # naive UTC, like every upstream DateTime
    Column('ended_at', DateTime),
    Column('start_lat', Float),
    Column('start_lon', Float),
    Column('end_lat', Float),
    Column('end_lon', Float),
)

# Route fetched from Dawarich for a closed trip, cached so the page does not
# query Dawarich on every view. ``points`` is a JSON list of [lat, lon].
trip_route = Table(
    'fork_trip_route', metadata,
    Column('trip_id', Integer, primary_key=True, autoincrement=False),
    Column('fetched_at', DateTime),
    Column('point_count', Integer),
    Column('distance_m', Float),
    Column('points', Text),
)

# Per-user settings of fork features (Dawarich connection).
user_settings = Table(
    'fork_user_settings', metadata,
    Column('user_id', Integer, primary_key=True, autoincrement=False),
    Column('dawarich_url', String(255)),
    Column('dawarich_api_key', String(255)),
)


# Country-specific data per vehicle. Only Portugal ('PT') has rules today:
# first registration date and category drive the inspection (IPO) and IUC
# reminders; insurance renewal drives the insurance reminder.
vehicle_country = Table(
    'fork_vehicle_country', metadata,
    Column('vehicle_id', Integer, primary_key=True, autoincrement=False),
    Column('country', String(2)),
    Column('first_registration', Date),
    Column('category', String(10)),        # PT: 'M1' passenger car, 'N1' light goods
    Column('insurance_renewal', Date),
    Column('dgeg_fuel', Integer),          # DGEG fuel type id for price look-ups
)

# Reminders created and kept up to date by the country rules. One open
# reminder per (vehicle, kind); ``inputs`` fingerprints the data it was
# computed from, ``stages_sent`` the extra notifications already sent.
pt_deadline = Table(
    'fork_pt_deadline', metadata,
    Column('reminder_id', Integer, primary_key=True, autoincrement=False),
    Column('vehicle_id', Integer, nullable=False),
    Column('kind', String(20), nullable=False),     # inspection, iuc, insurance
    Column('inputs', String(100)),
    Column('stages_sent', String(50), default=''),
)

# Per-user switches for fork features.
user_flags = Table(
    'fork_user_flags', metadata,
    Column('user_id', Integer, primary_key=True, autoincrement=False),
    Column('dgeg_enabled', Integer, default=0),
)

# Fuel prices from DGEG (Preços dos Combustíveis Online), one row per
# station and fuel type, refreshed at most every few hours.
dgeg_price = Table(
    'fork_dgeg_price', metadata,
    Column('station_id', Integer, primary_key=True, autoincrement=False),
    Column('fuel_type', Integer, primary_key=True, autoincrement=False),
    Column('price', Float),
    Column('updated_at', DateTime),
    Column('name', String(150)),
    Column('brand', String(80)),
    Column('address', String(200)),
    Column('locality', String(100)),
    Column('municipality', String(100)),
    Column('postcode', String(20)),
    Column('lat', Float),
    Column('lon', Float),
)

dgeg_sync = Table(
    'fork_dgeg_sync', metadata,
    Column('fuel_type', Integer, primary_key=True, autoincrement=False),
    Column('fetched_at', DateTime),
    Column('count', Integer),
)

# Saved May station ↔ DGEG station.
station_dgeg = Table(
    'fork_station_dgeg', metadata,
    Column('station_id', Integer, primary_key=True, autoincrement=False),
    Column('dgeg_id', Integer, nullable=False),
)
