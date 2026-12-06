"""Fuel prices from DGEG — Preços dos Combustíveis Online (fork).

One request per fuel type (``PesquisarPostos?idsTiposComb=<id>``) returns
every station in mainland Portugal with its posted price. Results are kept
in ``fork_dgeg_price`` and refreshed when older than ``REFRESH_HOURS`` and a
page needs them. Data source: DGEG, reused with attribution.
"""

import logging
import math
import threading
from datetime import datetime, timedelta

import requests
from flask import current_app

from app import db
from app.fork.models import dgeg_price, dgeg_sync, ensure_tables, station_dgeg, user_flags
from app.fork.osm import haversine_m
from app.utils import utcnow

log = logging.getLogger(__name__)

API_URL = 'https://precoscombustiveis.dgeg.gov.pt/api/PrecoComb/PesquisarPostos'
ATTRIBUTION = 'DGEG – Preços dos Combustíveis Online'
REFRESH_HOURS = 3
STALE_DAYS = 7           # older posted prices are not offered as a default
MATCH_RADIUS_M = 150

FUEL_TYPES = {
    3201: 'Gasolina simples 95',
    3205: 'Gasolina especial 95',
    3400: 'Gasolina 98',
    3405: 'Gasolina especial 98',
    2101: 'Gasóleo simples',
    2105: 'Gasóleo especial',
    1120: 'GPL Auto',
}
# Default DGEG fuel for a May vehicle fuel type.
DEFAULT_FOR_VEHICLE = {
    'petrol': 3201, 'hybrid': 3201, 'plugin_hybrid': 3201,
    'diesel': 2101, 'lpg': 1120,
}

_lock = threading.Lock()


def enabled_for(user):
    if not getattr(user, 'is_authenticated', False):
        return False
    ensure_tables()
    row = db.session.execute(user_flags.select().where(user_flags.c.user_id == user.id)).first()
    return bool(row and row.dgeg_enabled)


def set_enabled(user_id, value):
    ensure_tables()
    db.session.execute(user_flags.delete().where(user_flags.c.user_id == user_id))
    db.session.execute(user_flags.insert().values(user_id=user_id, dgeg_enabled=1 if value else 0))
    db.session.commit()


def fuel_for_vehicle(vehicle):
    from app.fork.pt_rules import country_info
    chosen = country_info(vehicle.id).get('dgeg_fuel')
    if chosen in FUEL_TYPES:
        return chosen
    return DEFAULT_FOR_VEHICLE.get((vehicle.fuel_type or '').lower())


def _price(text):
    try:
        return float(str(text).replace('€', '').replace('/litro', '').replace(',', '.').strip())
    except ValueError:
        return None


def _when(text):
    try:
        return datetime.strptime(str(text), '%Y-%m-%d %H:%M')
    except ValueError:
        return None


def refresh(fuel_type, force=False):
    """Download all mainland prices for one fuel type if the cache is old.

    Returns True when the cache is usable afterwards. Never raises.
    """
    ensure_tables()
    sync = db.session.execute(dgeg_sync.select().where(dgeg_sync.c.fuel_type == fuel_type)).first()
    fresh = sync and sync.fetched_at and utcnow() - sync.fetched_at < timedelta(hours=REFRESH_HOURS)
    if fresh and not force:
        return True
    if not _lock.acquire(blocking=False):
        return bool(sync)  # another request is refreshing; use what we have
    try:
        url = current_app.config.get('FORK_DGEG_URL', API_URL)
        resp = requests.get(url, timeout=30, params={
            'idsTiposComb': fuel_type, 'qtdPorPagina': 10000, 'pagina': 1},
            headers={'Accept': 'application/json',
                     'User-Agent': 'May vehicle tracker (self-hosted; github.com/jjpmaia/may)'})
        resp.raise_for_status()
        items = resp.json().get('resultado') or []
        rows = []
        for it in items:
            try:
                lat, lon = float(it['Latitude']), float(it['Longitude'])
            except (KeyError, TypeError, ValueError):
                continue
            price = _price(it.get('Preco'))
            if price is None:
                continue
            rows.append({
                'station_id': int(it['Id']), 'fuel_type': fuel_type, 'price': price,
                'updated_at': _when(it.get('DataAtualizacao')),
                'name': (it.get('Nome') or '')[:150], 'brand': (it.get('Marca') or '')[:80],
                'address': (it.get('Morada') or '')[:200], 'locality': (it.get('Localidade') or '')[:100],
                'municipality': (it.get('Municipio') or '')[:100],
                'postcode': (it.get('CodPostal') or '')[:20], 'lat': lat, 'lon': lon,
            })
        if not rows:
            log.warning('DGEG returned no usable prices for fuel %s', fuel_type)
            return bool(sync)
        db.session.execute(dgeg_price.delete().where(dgeg_price.c.fuel_type == fuel_type))
        db.session.execute(dgeg_price.insert(), rows)
        db.session.execute(dgeg_sync.delete().where(dgeg_sync.c.fuel_type == fuel_type))
        db.session.execute(dgeg_sync.insert().values(fuel_type=fuel_type, fetched_at=utcnow(),
                                                     count=len(rows)))
        db.session.commit()
        return True
    except (requests.RequestException, ValueError, KeyError, TypeError) as e:
        log.warning('DGEG refresh failed for fuel %s: %s', fuel_type, e)
        db.session.rollback()
        return bool(sync)
    finally:
        _lock.release()


def nearby(lat, lon, fuel_type, radius_m=5000, limit=50):
    """Stations with a price for ``fuel_type`` within ``radius_m``, nearest first."""
    if fuel_type not in FUEL_TYPES or not refresh(fuel_type):
        return []
    # Rough bounding box first (1° lat ≈ 111 km).
    dlat = radius_m / 111000.0
    dlon = radius_m / (111000.0 * max(0.2, abs(math.cos(math.radians(lat)))))
    rows = db.session.execute(dgeg_price.select().where(
        dgeg_price.c.fuel_type == fuel_type,
        dgeg_price.c.lat.between(lat - dlat, lat + dlat),
        dgeg_price.c.lon.between(lon - dlon, lon + dlon))).all()
    out = []
    for r in rows:
        d = haversine_m(lat, lon, r.lat, r.lon)
        if d <= radius_m:
            out.append(dict(r._asdict(), distance_m=round(d),
                            stale=bool(r.updated_at and utcnow() - r.updated_at > timedelta(days=STALE_DAYS))))
    out.sort(key=lambda s: s['distance_m'])
    return out[:limit]


def station_link(station_id):
    row = db.session.execute(station_dgeg.select().where(station_dgeg.c.station_id == station_id)).first()
    return row.dgeg_id if row else None


def link_station(station_id, dgeg_id):
    db.session.execute(station_dgeg.delete().where(station_dgeg.c.station_id == station_id))
    db.session.execute(station_dgeg.insert().values(station_id=station_id, dgeg_id=dgeg_id))


def price_for(dgeg_id, fuel_type):
    row = db.session.execute(dgeg_price.select().where(
        dgeg_price.c.station_id == dgeg_id, dgeg_price.c.fuel_type == fuel_type)).first()
    return row._asdict() if row else None
