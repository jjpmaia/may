"""Quick trips: start and end a trip in two taps, cost it, map it (fork).

* ``/fork/trips/quick``: pick a vehicle (active ones), then Start (odometer
  prefilled) or End (for the vehicle's open trip). Time and GPS position are
  recorded; the place name comes from OpenStreetMap's reverse geocoder. The
  trip stays open, with upstream's ``end_odometer`` empty, until it is ended.
* ``/fork/trips/<id>``: trip page with fuel used and cost (see trip_fuel),
  times, and the route from Dawarich with its GPS distance.
* ``/fork/trips/settings``: Dawarich URL and API key.

Purpose is not asked: quick trips are saved as ``personal``.
"""

import json
import logging
from datetime import date as date_cls, datetime

import requests
from flask import (Blueprint, abort, flash, jsonify, redirect,
                   render_template, request, url_for)
from flask_login import current_user, login_required

from app import db
from app.fork.dawarich import DawarichError, check_connection, fetch_points, route_summary
from app.fork.i18n import ft
from app.fork.models import trip_meta, trip_route, user_settings
from app.fork.money import currency_of
from app.fork.quick_fill import _same_origin
from app.fork.trip_fuel import trip_fuel
from app.models import Trip, get_currency_symbol
from app.utils import parse_decimal, utcnow

log = logging.getLogger(__name__)
bp = Blueprint('fork_trips', __name__, url_prefix='/fork/trips')

NOMINATIM_URL = 'https://nominatim.openstreetmap.org/reverse'
USER_AGENT = 'May vehicle tracker (self-hosted; github.com/jjpmaia/may)'
ROUTE_SETTLE_MINUTES = 60   # Dawarich apps can upload points late


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------

def open_trips(user=None):
    """Open (not yet ended) trips of the user's vehicles, newest first."""
    user = user or current_user
    if not getattr(user, 'is_authenticated', False):
        return []
    ids = [v.id for v in user.get_all_vehicles()]
    if not ids:
        return []
    return Trip.query.filter(Trip.vehicle_id.in_(ids), Trip.end_odometer.is_(None)) \
        .order_by(Trip.date.desc(), Trip.id.desc()).all()


def meta_for(trip_id):
    return db.session.execute(trip_meta.select().where(trip_meta.c.trip_id == trip_id)).first()


def _settings(user_id):
    return db.session.execute(user_settings.select().where(
        user_settings.c.user_id == user_id)).first()


def place_name(lat, lon):
    """Short place name ('Taveiro, Coimbra') or None. Never raises."""
    try:
        resp = requests.get(NOMINATIM_URL, timeout=5, headers={'User-Agent': USER_AGENT},
                            params={'format': 'jsonv2', 'lat': f'{lat:.6f}', 'lon': f'{lon:.6f}',
                                    'zoom': 14, 'addressdetails': 1})
        resp.raise_for_status()
        addr = resp.json().get('address') or {}
    except (requests.RequestException, ValueError) as e:
        log.info('Reverse geocoding failed: %s', e)
        return None
    local = next((addr[k] for k in ('village', 'town', 'city', 'hamlet', 'suburb',
                                    'neighbourhood') if addr.get(k)), None)
    area = next((addr[k] for k in ('municipality', 'city', 'county', 'state')
                 if addr.get(k) and addr.get(k) != local), None)
    name = ', '.join(x for x in (local, area) if x)
    return name[:200] or None


def _location(data):
    loc = data.get('location') or None
    if not loc:
        return None
    try:
        lat, lon = float(loc['lat']), float(loc['lon'])
    except (KeyError, TypeError, ValueError):
        raise ValueError
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise ValueError
    return lat, lon


def _odometer(value):
    try:
        n = parse_decimal(str(value))
    except (ValueError, TypeError):
        return None
    return n if 0 <= n <= 9_999_999 else None


def _fail(message, status=400, **extra):
    return jsonify(dict({'ok': False, 'error': message}, **extra)), status


def _accessible_trip(trip_id):
    trip = db.session.get(Trip, trip_id)
    if trip is None or trip.vehicle_id not in {v.id for v in current_user.get_all_vehicles()}:
        abort(404)
    return trip


# --------------------------------------------------------------------------
# Quick screen and its API
# --------------------------------------------------------------------------

@bp.route('/quick')
@login_required
def quick():
    vehicles = [v for v in current_user.get_all_vehicles() if v.is_active is not False]
    if not vehicles:
        return render_template('fork/quick_fill_empty.html')
    open_by_vehicle = {t.vehicle_id: t for t in open_trips()}
    data = []
    for v in vehicles:
        t = open_by_vehicle.get(v.id)
        m = meta_for(t.id) if t else None
        data.append({
            'id': v.id, 'name': v.name, 'reg': v.registration or '',
            'odometer_unit': v.get_reading_unit(),
            'last_odometer': v.get_last_odometer(),
            'open_trip': {
                'id': t.id, 'start_odometer': t.start_odometer,
                'start_location': t.start_location or '',
                'started_at': (m.started_at.isoformat() + 'Z') if m and m.started_at else None,
                'date': t.date.isoformat(),
            } if t else None,
        })
    preferred = request.args.get('vehicle_id', type=int)
    boot = {
        'vehicles': data,
        'preferredVehicleId': preferred,
        'urls': {'start': url_for('fork_trips.api_start'), 'end': url_for('fork_trips.api_end'),
                 'trip': url_for('fork_trips.view', trip_id=0).replace('/0', '/__ID__')},
    }
    return render_template('fork/trip_quick.html', boot=boot)


@bp.route('/api/start', methods=['POST'])
@login_required
def api_start():
    if not _same_origin():
        abort(403)
    data = request.get_json(silent=True) or {}
    vehicles = {v.id: v for v in current_user.get_writable_vehicles()}
    vehicle = vehicles.get(data.get('vehicle_id')) if isinstance(data.get('vehicle_id'), int) else None
    if vehicle is None:
        return _fail(ft('Vehicle not found.'), 404)
    odometer = _odometer(data.get('odometer'))
    if odometer is None:
        return _fail(ft('Enter a valid odometer reading.'))
    existing = Trip.query.filter_by(vehicle_id=vehicle.id, end_odometer=None).first()
    if existing:
        return _fail(ft('This vehicle already has a trip in progress. End it first.'), 409,
                     trip_id=existing.id)
    try:
        loc = _location(data)
    except ValueError:
        return _fail(ft('Invalid location.'))
    try:
        day = datetime.strptime(str(data.get('date') or ''), '%Y-%m-%d').date()
    except ValueError:
        day = date_cls.today()

    trip = Trip(vehicle_id=vehicle.id, user_id=current_user.id, date=day,
                start_odometer=odometer, purpose='personal',
                start_location=place_name(*loc) if loc else None)
    db.session.add(trip)
    db.session.flush()
    db.session.execute(trip_meta.insert().values(
        trip_id=trip.id, started_at=utcnow().replace(microsecond=0),
        start_lat=loc[0] if loc else None, start_lon=loc[1] if loc else None))
    db.session.commit()
    return jsonify({'ok': True, 'trip_id': trip.id, 'start_location': trip.start_location})


@bp.route('/api/end', methods=['POST'])
@login_required
def api_end():
    if not _same_origin():
        abort(403)
    data = request.get_json(silent=True) or {}
    trip_id = data.get('trip_id')
    if not isinstance(trip_id, int):
        return _fail(ft('Trip not found.'), 404)
    trip = db.session.get(Trip, trip_id)
    if trip is None or trip.vehicle_id not in {v.id for v in current_user.get_writable_vehicles()}:
        return _fail(ft('Trip not found.'), 404)
    if trip.end_odometer is not None:
        return _fail(ft('This trip has already ended.'), 409)
    odometer = _odometer(data.get('odometer'))
    if odometer is None:
        return _fail(ft('Enter a valid odometer reading.'))
    if odometer < trip.start_odometer:
        return _fail(ft('The end reading (%(end)s) is lower than the start (%(start)s).',
                        end=f'{odometer:g}', start=f'{trip.start_odometer:g}'))
    try:
        loc = _location(data)
    except ValueError:
        return _fail(ft('Invalid location.'))

    trip.end_odometer = odometer
    if loc:
        trip.end_location = place_name(*loc)
    values = {'ended_at': utcnow().replace(microsecond=0),
              'end_lat': loc[0] if loc else None, 'end_lon': loc[1] if loc else None}
    if meta_for(trip.id):
        db.session.execute(trip_meta.update().where(trip_meta.c.trip_id == trip.id).values(**values))
    else:
        db.session.execute(trip_meta.insert().values(trip_id=trip.id, **values))
    db.session.commit()
    return jsonify({'ok': True, 'trip_id': trip.id, 'distance': trip.distance,
                    'end_location': trip.end_location})


# --------------------------------------------------------------------------
# Trip page
# --------------------------------------------------------------------------

def _cached_route(trip_id):
    return db.session.execute(trip_route.select().where(trip_route.c.trip_id == trip_id)).first()


def _load_route(trip, meta, refresh=False):
    """(route row or dict, error message or None)."""
    if not meta or not meta.started_at:
        return None, ft('This trip has no start time, so its route cannot be looked up.')
    cfg = _settings(current_user.id)
    if not cfg or not cfg.dawarich_url or not cfg.dawarich_api_key:
        return None, None  # not configured: no route section message
    cached = _cached_route(trip.id)
    cached = cached._asdict() if cached is not None else None
    if cached and not refresh:
        return cached, None
    end = meta.ended_at or utcnow()
    try:
        points = fetch_points(cfg.dawarich_url, cfg.dawarich_api_key, meta.started_at, end)
    except DawarichError as e:
        return cached, ft('Could not read the route from Dawarich (%(error)s).', error=str(e))
    distance, thinned = route_summary(points)
    row = {'trip_id': trip.id, 'fetched_at': utcnow(), 'point_count': len(points),
           'distance_m': distance, 'points': thinned}
    settled = meta.ended_at and (utcnow() - meta.ended_at).total_seconds() > ROUTE_SETTLE_MINUTES * 60
    if settled and points:
        db.session.execute(trip_route.delete().where(trip_route.c.trip_id == trip.id))
        db.session.execute(trip_route.insert().values(**row))
        db.session.commit()
    return row, None


@bp.route('/<int:trip_id>')
@login_required
def view(trip_id):
    trip = _accessible_trip(trip_id)
    meta = meta_for(trip.id)
    route, route_error = _load_route(trip, meta)
    fuel = trip_fuel(trip, current_user)
    vehicle = trip.vehicle
    cfg = _settings(current_user.id)
    points = json.loads(route['points']) if route and route['points'] else []
    return render_template(
        'fork/trip_view.html', trip=trip, meta=meta, fuel=fuel, route=route,
        route_points=points, route_error=route_error,
        dawarich_configured=bool(cfg and cfg.dawarich_url and cfg.dawarich_api_key),
        currency=currency_of(vehicle), currency_symbol=get_currency_symbol(currency_of(vehicle)),
        unit=vehicle.get_reading_unit())


@bp.route('/<int:trip_id>/route/refresh', methods=['POST'])
@login_required
def refresh_route(trip_id):
    trip = _accessible_trip(trip_id)
    _, error = _load_route(trip, meta_for(trip.id), refresh=True)
    if error:
        flash(error, 'error')
    return redirect(url_for('fork_trips.view', trip_id=trip.id))


@bp.route('/<int:trip_id>/times', methods=['POST'])
@login_required
def set_times(trip_id):
    """Correct start/end times (sent as UTC ISO strings by the page script)."""
    trip = _accessible_trip(trip_id)

    def parse(name):
        raw = (request.form.get(name) or '').strip()
        if not raw:
            return None
        try:
            return datetime.strptime(raw.rstrip('Z')[:19], '%Y-%m-%dT%H:%M:%S')
        except ValueError:
            raise ValueError
    try:
        start, end = parse('started_at_utc'), parse('ended_at_utc')
    except ValueError:
        flash(ft('Invalid date or time.'), 'error')
        return redirect(url_for('fork_trips.view', trip_id=trip.id))
    if start and end and end < start:
        flash(ft('The end time is before the start time.'), 'error')
        return redirect(url_for('fork_trips.view', trip_id=trip.id))
    if meta_for(trip.id):
        db.session.execute(trip_meta.update().where(trip_meta.c.trip_id == trip.id)
                           .values(started_at=start, ended_at=end))
    else:
        db.session.execute(trip_meta.insert().values(trip_id=trip.id, started_at=start, ended_at=end))
    db.session.execute(trip_route.delete().where(trip_route.c.trip_id == trip.id))
    db.session.commit()
    flash(ft('Times saved.'), 'success')
    return redirect(url_for('fork_trips.view', trip_id=trip.id))


# --------------------------------------------------------------------------
# Settings
# --------------------------------------------------------------------------

@bp.route('/settings', methods=['GET', 'POST'])
@login_required
def settings():
    cfg = _settings(current_user.id)
    if request.method == 'POST':
        url = (request.form.get('dawarich_url') or '').strip().rstrip('/')
        key = (request.form.get('dawarich_api_key') or '').strip()
        if url and not url.startswith(('http://', 'https://')):
            flash(ft('The Dawarich address must start with http:// or https://.'), 'error')
            return redirect(url_for('fork_trips.settings'))
        if not key and cfg:
            key = cfg.dawarich_api_key or ''   # empty box keeps the saved key
        db.session.execute(user_settings.delete().where(user_settings.c.user_id == current_user.id))
        if url or key:
            db.session.execute(user_settings.insert().values(
                user_id=current_user.id, dawarich_url=url[:255] or None,
                dawarich_api_key=key[:255] or None))
        db.session.commit()
        if request.form.get('action') == 'test' and url and key:
            try:
                check_connection(url, key)
                flash(ft('Connected to Dawarich.'), 'success')
            except DawarichError as e:
                flash(ft('Could not connect to Dawarich (%(error)s).', error=str(e)), 'error')
        else:
            flash(ft('Settings saved.'), 'success')
        return redirect(url_for('fork_trips.settings'))
    return render_template('fork/trip_settings.html', cfg=cfg)


def init_app(app):
    from app import csrf
    from app.permissions import ENDPOINT_SCOPES

    app.register_blueprint(bp)
    # Same reasoning as the quick fill-up API: JSON only, Origin checked.
    csrf.exempt(api_start)
    csrf.exempt(api_end)
    for endpoint in ('fork_trips.api_start', 'fork_trips.api_end',
                     'fork_trips.refresh_route', 'fork_trips.set_times'):
        ENDPOINT_SCOPES[endpoint] = 'trips'
    app.jinja_env.globals['fork_open_trips'] = open_trips
