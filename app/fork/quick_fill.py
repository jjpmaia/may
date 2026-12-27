"""Quick fill-up: a four-step, phone-first fuel entry screen.

Replaces the GET side of upstream's ``fuel.quick`` (the "Quick Fuel Entry"
button), so every existing link to it opens the new screen without touching
upstream templates. The full form stays at ``fuel.new``.

Saving goes through a JSON endpoint so the page can queue fill-ups on the
phone while offline and send them later.
"""

import re
from datetime import date as date_cls, datetime, timedelta
from urllib.parse import urlparse

from flask import (Blueprint, abort, current_app, jsonify, render_template,
                   request, url_for)
from flask_login import current_user, login_required

from app import db
from app.fork.i18n import ft
from app.fork.models import ensure_tables, fill_up_location
from app.fork import dgeg, fill_summary
from app.fork.money import currency_of
from app.fork.osm import haversine_m, nearby_fuel_stations
from app.models import (FuelLog, FuelPriceHistory, FuelStation,
                        get_currency_symbol)
from app.utils import parse_decimal, utcnow

bp = Blueprint('fork', __name__, url_prefix='/fork')

SAVED_MATCH_RADIUS_M = 150   # auto-select a saved station this close
OSM_SEARCH_RADIUS_M = 250    # look for OSM stations this far
SAME_STATION_RADIUS_M = 40   # an OSM pick this close to a saved one is that one
MAX_ODOMETER = 9_999_999
MAX_VOLUME = 10_000
MAX_PRICE_PER_UNIT = 1_000
MAX_TOTAL = 100_000

VOLUME_LABELS = {'L': 'L', 'gal': 'gal (UK)', 'us_gal': 'gal (US)'}
UUID_RE = re.compile(r'^[0-9a-fA-F-]{36}$')


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------

def quick_fill_vehicles(user):
    """Vehicles offered on the quick screen: accessible, active, burn fuel."""
    return [v for v in user.get_all_vehicles()
            if v.is_active is not False and v.uses_fuel()]


def _same_origin():
    """Reject cross-site posts.

    The JSON endpoint is exempt from the CSRF token because a fill-up queued
    offline may be sent hours later, after the token has expired. A JSON body
    cannot be sent cross-site without a CORS preflight (which we never
    answer), and the Origin/Referer check below closes the remaining gap.
    """
    if not request.is_json:
        return False
    source = request.headers.get('Origin') or request.headers.get('Referer')
    if not source:
        return False
    return urlparse(source).netloc == request.host


def _number(value, maximum):
    if value is None or value == '':
        return None
    try:
        n = parse_decimal(str(value))
    except ValueError:
        raise ValueError
    if n <= 0 or n > maximum:
        raise ValueError
    return n


def _station_dict(s, lat=None, lon=None):
    d = {'id': s.id, 'name': s.name, 'brand': s.brand or '',
         'lat': s.latitude, 'lon': s.longitude, 'fav': bool(s.is_favorite)}
    if lat is not None and s.latitude is not None:
        d['distance_m'] = round(haversine_m(lat, lon, s.latitude, s.longitude))
    return d


def _saved_stations_near(lat, lon, radius):
    out = []
    for s in FuelStation.query.filter(FuelStation.latitude.isnot(None),
                                      FuelStation.longitude.isnot(None)).all():
        d = haversine_m(lat, lon, s.latitude, s.longitude)
        if d <= radius:
            out.append((d, s))
    out.sort(key=lambda t: t[0])
    return [s for _, s in out]


def _station_from_osm(osm):
    """Return an existing station matching an OSM pick, or create one."""
    lat, lon = float(osm['lat']), float(osm['lon'])
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise ValueError
    for s in _saved_stations_near(lat, lon, SAME_STATION_RADIUS_M):
        return s
    station = FuelStation(
        user_id=current_user.id,
        name=str(osm.get('name') or osm.get('brand') or ft('Fuel station'))[:100],
        brand=(str(osm.get('brand') or '')[:50] or None),
        address=(str(osm.get('address') or '')[:255] or None),
        city=(str(osm.get('city') or '')[:100] or None),
        postcode=(str(osm.get('postcode') or '')[:20] or None),
        latitude=round(lat, 7), longitude=round(lon, 7),
        notes=f"OpenStreetMap {osm.get('osm_id')}" if osm.get('osm_id') else None,
    )
    db.session.add(station)
    db.session.flush()
    return station


def _station_from_dgeg(pick):
    """Return the saved station for a DGEG pick (linking it), or create it."""
    dgeg_id = int(pick['dgeg_id'])
    lat, lon = float(pick['lat']), float(pick['lon'])
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise ValueError
    from app.fork.models import station_dgeg
    linked = db.session.execute(station_dgeg.select().where(
        station_dgeg.c.dgeg_id == dgeg_id)).first()
    station = db.session.get(FuelStation, linked.station_id) if linked else None
    if station is None:
        near = _saved_stations_near(lat, lon, SAME_STATION_RADIUS_M)
        station = near[0] if near else None
    if station is None:
        station = FuelStation(
            user_id=current_user.id,
            name=str(pick.get('name') or pick.get('brand') or ft('Fuel station'))[:100],
            brand=(str(pick.get('brand') or '')[:50] or None),
            address=(str(pick.get('address') or '')[:255] or None),
            city=(str(pick.get('city') or '')[:100] or None),
            postcode=(str(pick.get('postcode') or '')[:20] or None),
            latitude=round(lat, 7), longitude=round(lon, 7),
            notes=f'DGEG {dgeg_id}')
        db.session.add(station)
        db.session.flush()
    # Linking changes the station, which upstream (0.54.3) leaves to its
    # owner or an administrator; anyone else just uses it.
    if dgeg.station_link(station.id) != dgeg_id and station.can_be_managed_by(current_user):
        dgeg.link_station(station.id, dgeg_id)
    return station


def _station_from_name(name, lat, lon):
    name = name.strip()[:100]
    existing = FuelStation.query.filter(
        db.func.lower(FuelStation.name) == name.lower()).first()
    if existing:
        # A station saved before it had coordinates gets the fill-up's
        # position, so the next quick fill-up finds it by GPS. Only its owner
        # or an administrator may change it (upstream 0.54.3).
        if (existing.latitude is None and lat is not None
                and existing.can_be_managed_by(current_user)):
            existing.latitude, existing.longitude = lat, lon
        return existing
    station = FuelStation(user_id=current_user.id, name=name,
                          latitude=lat, longitude=lon)
    db.session.add(station)
    db.session.flush()
    return station


# --------------------------------------------------------------------------
# Views
# --------------------------------------------------------------------------

@login_required
def quick_fill():
    """The four-step screen (GET of /fuel/quick)."""
    vehicles = quick_fill_vehicles(current_user)
    if not vehicles:
        writable = current_user.get_writable_vehicles()
        if writable and all(v.is_unpowered() for v in writable):
            # Only trailers/caravans: same answer as upstream's fuel forms (#398)
            from app.routes.fuel import _no_fuel_vehicles_redirect
            return _no_fuel_vehicles_redirect(writable)
        return render_template('fork/quick_fill_empty.html')

    from app.routes.fuel import get_last_fuel_price

    preferred = request.args.get('vehicle_id', type=int) or current_user.default_vehicle_id
    if preferred not in [v.id for v in vehicles]:
        preferred = vehicles[0].id

    dgeg_on = dgeg.enabled_for(current_user)
    vehicle_data = []
    for v in vehicles:
        vehicle_data.append({
            'id': v.id,
            'name': v.name,
            'detail': ' '.join(x for x in [v.make, v.model] if x),
            'reg': v.registration or '',
            'last_odometer': v.get_last_odometer(),
            'odometer_unit': v.get_reading_unit(),
            'last_price': get_last_fuel_price(v, current_user.id),
            'currency_symbol': get_currency_symbol(currency_of(v)),
            'currency': currency_of(v),
            'dgeg_fuel': dgeg.fuel_for_vehicle(v) if dgeg_on else None,
        })

    stations = [_station_dict(s) for s in FuelStation.query.filter(
        FuelStation.latitude.isnot(None), FuelStation.longitude.isnot(None)).all()]

    volume_unit = current_user.volume_unit or 'L'
    boot = {
        'vehicles': vehicle_data,
        'preferredVehicleId': preferred,
        'stations': stations,
        'volumeUnit': volume_unit,
        'volumeLabel': VOLUME_LABELS.get(volume_unit, volume_unit),
        'currency': current_user.currency or 'EUR',
        'currencySymbol': get_currency_symbol(current_user.currency or 'EUR'),
        'savedMatchRadius': SAVED_MATCH_RADIUS_M,
        'urls': {
            'save': url_for('fork.api_fill_up'),
            'nearby': url_for('fork.api_nearby_stations'),
            'vehicle': url_for('vehicles.view', vehicle_id=0).replace('/0', '/__ID__'),
            'classic': url_for('fuel.new'),
            'dgeg': url_for('fork_pt.fuel_prices_api'),
        },
        'dgegEnabled': dgeg_on,
    }
    names = sorted({s.name for s in FuelStation.query.with_entities(FuelStation.name)
                    if s.name}, key=str.lower)
    return render_template('fork/quick_fill.html', boot=boot, station_names=names)


@bp.route('/api/stations/nearby')
@login_required
def api_nearby_stations():
    lat = request.args.get('lat', type=float)
    lon = request.args.get('lon', type=float)
    if lat is None or lon is None or not (-90 <= lat <= 90 and -180 <= lon <= 180):
        abort(400)

    saved = _saved_stations_near(lat, lon, OSM_SEARCH_RADIUS_M)
    result = {'saved': [_station_dict(s, lat, lon) for s in saved],
              'osm': [], 'osm_status': 'skipped', 'dgeg': []}

    # DGEG (opt-in): posted prices; saved stations get theirs attached, and
    # DGEG stations not saved yet are offered like OSM ones.
    vehicle = None
    vid = request.args.get('vehicle_id', type=int)
    if vid:
        vehicle = next((v for v in current_user.get_all_vehicles() if v.id == vid), None)
    fuel = dgeg.fuel_for_vehicle(vehicle) if vehicle is not None else None
    if fuel and dgeg.enabled_for(current_user) and currency_of(vehicle) == 'EUR':
        found = dgeg.nearby(lat, lon, fuel, OSM_SEARCH_RADIUS_M)
        for d in result['saved']:
            match = next((o for o in found if haversine_m(o['lat'], o['lon'], d['lat'], d['lon'])
                          <= SAME_STATION_RADIUS_M), None)
            if match:
                d['price'] = match['price']
                d['price_stale'] = match['stale']
        result['dgeg'] = [{
            'dgeg_id': o['station_id'], 'name': o['name'], 'brand': o['brand'],
            'address': o['address'], 'city': o['locality'], 'postcode': o['postcode'],
            'lat': o['lat'], 'lon': o['lon'], 'distance_m': o['distance_m'],
            'price': o['price'], 'price_stale': o['stale'],
        } for o in found if not any(
            haversine_m(o['lat'], o['lon'], s.latitude, s.longitude) <= SAME_STATION_RADIUS_M
            for s in saved)]

    # Only ask OSM when no saved or DGEG station is close enough to be the obvious one.
    if not any(d['distance_m'] <= SAVED_MATCH_RADIUS_M for d in result['saved']) \
            and not result['dgeg']:
        found = nearby_fuel_stations(lat, lon, OSM_SEARCH_RADIUS_M)
        if found is None:
            result['osm_status'] = 'unavailable'
        else:
            result['osm_status'] = 'ok'
            result['osm'] = [o for o in found if not any(
                haversine_m(o['lat'], o['lon'], s.latitude, s.longitude) <= SAME_STATION_RADIUS_M
                for s in saved)]
    return jsonify(result)


@bp.route('/api/fill-up', methods=['POST'])
@login_required
def api_fill_up():
    if not _same_origin():
        abort(403)
    ensure_tables()
    data = request.get_json(silent=True) or {}

    def fail(message, status=400):
        return jsonify({'ok': False, 'error': message}), status

    client_uuid = str(data.get('client_uuid') or '')
    if client_uuid and not UUID_RE.match(client_uuid):
        return fail(ft('Invalid request.'))
    if client_uuid:
        row = db.session.execute(
            fill_up_location.select().where(
                fill_up_location.c.client_uuid == client_uuid)).first()
        if row:
            log = db.session.get(FuelLog, row.fuel_log_id)
            if log:
                return jsonify({'ok': True, 'id': log.id, 'vehicle_id': log.vehicle_id,
                                'duplicate': True, 'station': log.station,
                                'edit_url': url_for('fuel.edit', log_id=log.id),
                                'summary_html': fill_summary.render(
                                    log, log.vehicle, row.latitude, row.longitude)})

    vehicles = {v.id: v for v in current_user.get_writable_vehicles()}
    vehicle = vehicles.get(data.get('vehicle_id') if isinstance(data.get('vehicle_id'), int)
                           else None)
    if vehicle is None:
        return fail(ft('Vehicle not found.'), 404)
    if vehicle.is_unpowered():
        # Upstream refuses fill-ups for trailers and caravans everywhere (#398)
        from app.routes.fuel import no_fuel_message
        return fail(no_fuel_message(vehicle))

    try:
        odometer = _number(data.get('odometer'), MAX_ODOMETER)
    except ValueError:
        return fail(ft('Enter a valid odometer reading.'))
    if odometer is None:
        return fail(ft('Enter a valid odometer reading.'))
    last = vehicle.get_last_odometer()
    if last and odometer < last:
        return fail(ft('The odometer (%(km)s) is lower than the last reading (%(last)s).',
                       km=f'{odometer:g}', last=f'{last:g}'))

    try:
        volume = _number(data.get('volume'), MAX_VOLUME)
        price = _number(data.get('price_per_unit'), MAX_PRICE_PER_UNIT)
        total = _number(data.get('total_cost'), MAX_TOTAL)
    except ValueError:
        return fail(ft('Check the volume and price.'))
    if volume is None:
        return fail(ft('Enter the volume.'))
    if price is None and total is None:
        return fail(ft('Enter the price per unit or the total.'))
    if price is None:
        price = round(total / volume, 3)
    if total is None:
        total = round(volume * price, 2)

    fill_date = date_cls.today()
    if data.get('date'):
        try:
            fill_date = datetime.strptime(str(data['date']), '%Y-%m-%d').date()
        except ValueError:
            return fail(ft('Invalid date.'))
        if fill_date > date_cls.today() + timedelta(days=1):
            return fail(ft('Invalid date.'))

    loc = data.get('location') or None
    lat = lon = accuracy = None
    if loc:
        try:
            lat, lon = float(loc['lat']), float(loc['lon'])
            accuracy = float(loc['accuracy']) if loc.get('accuracy') is not None else None
        except (KeyError, TypeError, ValueError):
            return fail(ft('Invalid location.'))
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            return fail(ft('Invalid location.'))

    # Station: picked saved station, an OpenStreetMap pick, a typed name,
    # or — for fill-ups sent from the offline queue without a choice — the
    # nearest saved station within range.
    station = None
    choice = data.get('station') or {}
    try:
        if choice.get('id'):
            station = db.session.get(FuelStation, int(choice['id']))
        elif choice.get('osm'):
            station = _station_from_osm(choice['osm'])
        elif choice.get('dgeg'):
            station = _station_from_dgeg(choice['dgeg'])
        elif (choice.get('name') or '').strip():
            station = _station_from_name(choice['name'], lat, lon)
        elif choice.get('auto') and lat is not None:
            near = _saved_stations_near(lat, lon, SAVED_MATCH_RADIUS_M)
            station = near[0] if near else None
    except (KeyError, TypeError, ValueError):
        db.session.rollback()
        return fail(ft('Invalid station.'))

    log = FuelLog(
        vehicle_id=vehicle.id,
        user_id=current_user.id,
        date=fill_date,
        odometer=odometer,
        odometer_confirmed=True,
        volume=volume,
        price_per_unit=price,
        total_cost=total,
        is_full_tank=bool(data.get('is_full_tank', True)),
        station=station.name if station else None,
    )
    db.session.add(log)
    db.session.flush()

    if station and log.price_per_unit is not None:
        db.session.add(FuelPriceHistory(
            station_id=station.id, user_id=current_user.id, fuel_log_id=log.id,
            date=log.date, fuel_type=log.price_fuel_type,
            price_per_unit=log.price_per_unit))
        station.increment_usage()

    if lat is not None or client_uuid:
        # A row without coordinates still keeps the offline idempotency key.
        db.session.execute(fill_up_location.insert().values(
            fuel_log_id=log.id,
            latitude=round(lat, 7) if lat is not None else None,
            longitude=round(lon, 7) if lon is not None else None,
            accuracy_m=accuracy, client_uuid=client_uuid or None,
            created_at=utcnow()))

    db.session.commit()
    return jsonify({'ok': True, 'id': log.id, 'vehicle_id': vehicle.id,
                    'station': station.name if station else None,
                    'edit_url': url_for('fuel.edit', log_id=log.id),
                    'summary_html': fill_summary.render(log, vehicle, lat, lon)})
