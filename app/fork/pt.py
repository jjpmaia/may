"""Portugal-specific features, all opt-in (fork).

* Per vehicle: "Country of registration". With Portugal, extra fields (first
  registration, category, insurance renewal) drive the legal-deadline
  reminders in ``pt_rules``.
* Per user: "Fuel prices: DGEG (mainland Portugal)". When on, the fuel price
  map, price suggestions on the quick fill-up and current prices of saved
  stations are shown. Nothing changes for users who leave it off.
"""

from datetime import datetime

from flask import (Blueprint, abort, flash, g, jsonify, redirect,
                   render_template, request, url_for)
from flask_login import current_user, login_required
from sqlalchemy import event

from app import db
from app.fork import dgeg, pt_rules
from app.fork.i18n import ft
from app.models import Vehicle

bp = Blueprint('fork_pt', __name__, url_prefix='/fork')

VEHICLE_ENDPOINTS = {'vehicles.new', 'vehicles.edit'}


# --------------------------------------------------------------------------
# Settings page and fuel prices page
# --------------------------------------------------------------------------

@bp.route('/settings', methods=['GET', 'POST'])
@login_required
def settings():
    if request.method == 'POST':
        dgeg.set_enabled(current_user.id, request.form.get('dgeg_enabled') == 'on')
        flash(ft('Settings saved.'), 'success')
        return redirect(url_for('fork_pt.settings'))
    return render_template('fork/settings.html', dgeg_enabled=dgeg.enabled_for(current_user))


def _vehicle_fuels():
    out = []
    for v in current_user.get_all_vehicles():
        if v.is_active is False:
            continue
        f = dgeg.fuel_for_vehicle(v)
        if f:
            out.append({'id': v.id, 'name': v.name, 'fuel': f})
    return out


@bp.route('/fuel-prices')
@login_required
def fuel_prices():
    if not dgeg.enabled_for(current_user):
        flash(ft('Turn on DGEG fuel prices in the extra settings first.'), 'info')
        return redirect(url_for('fork_pt.settings'))
    vehicles = _vehicle_fuels()
    default = vehicles[0]['fuel'] if vehicles else 3201
    return render_template('fork/fuel_prices.html', fuels=dgeg.FUEL_TYPES, vehicles=vehicles,
                           default_fuel=default, attribution=dgeg.ATTRIBUTION)


@bp.route('/fuel-prices/api')
@login_required
def fuel_prices_api():
    if not dgeg.enabled_for(current_user):
        return jsonify({'ok': False, 'stations': []}), 403
    lat = request.args.get('lat', type=float)
    lon = request.args.get('lon', type=float)
    fuel = request.args.get('fuel', type=int)
    radius = min(max(request.args.get('radius', 5000, type=int), 50), 30000)
    if lat is None or lon is None or not (-90 <= lat <= 90 and -180 <= lon <= 180):
        abort(400)
    if fuel not in dgeg.FUEL_TYPES:
        abort(400)
    stations = dgeg.nearby(lat, lon, fuel, radius)
    return jsonify({'ok': True, 'fuel': fuel, 'fuel_name': dgeg.FUEL_TYPES[fuel],
                    'attribution': dgeg.ATTRIBUTION, 'stations': [{
                        'id': s['station_id'], 'name': s['name'], 'brand': s['brand'],
                        'address': s['address'], 'locality': s['locality'],
                        'municipality': s['municipality'], 'postcode': s['postcode'],
                        'lat': s['lat'], 'lon': s['lon'], 'price': s['price'],
                        'updated_at': s['updated_at'].strftime('%Y-%m-%d %H:%M') if s['updated_at'] else None,
                        'stale': s['stale'], 'distance_m': s['distance_m'],
                    } for s in stations]})


def station_price(station):
    """Current DGEG price at a saved station, for the stations map popup."""
    if station.latitude is None or not dgeg.enabled_for(current_user):
        return None
    vehicles = _vehicle_fuels()
    if not vehicles:
        return None
    fuel = vehicles[0]['fuel']
    linked = dgeg.station_link(station.id)
    row = dgeg.price_for(linked, fuel) if linked else None
    if row is None:
        near = dgeg.nearby(station.latitude, station.longitude, fuel, radius_m=40, limit=1)
        row = near[0] if near else None
    if row is None:
        return None
    return {'price': row['price'], 'fuel': dgeg.FUEL_TYPES[fuel],
            'updated_at': row['updated_at'].strftime('%Y-%m-%d') if row['updated_at'] else ''}


# --------------------------------------------------------------------------
# Vehicle form: country block
# --------------------------------------------------------------------------

def _date(value):
    try:
        return datetime.strptime(value or '', '%Y-%m-%d').date()
    except ValueError:
        return None


def capture_vehicle_country():
    if request.method != 'POST' or request.endpoint not in VEHICLE_ENDPOINTS:
        return None
    if 'fork_country' not in request.form:
        return None
    f = request.form
    country = (f.get('fork_country') or '').upper()[:2] or None
    category = f.get('fork_category') if f.get('fork_category') in pt_rules.CATEGORIES else 'M1'
    fuel = f.get('fork_dgeg_fuel', type=int)
    g._fork_vehicle_country = {
        'country': country,
        'first_registration': _date(f.get('fork_first_registration')) if country == 'PT' else None,
        'category': category if country == 'PT' else None,
        'insurance_renewal': _date(f.get('fork_insurance_renewal')) if country == 'PT' else None,
        'dgeg_fuel': fuel if fuel in dgeg.FUEL_TYPES else None,
    }
    return None


def save_vehicle_country(response):
    pending = g.get('_fork_vehicle_country')
    if not pending or request.endpoint not in VEHICLE_ENDPOINTS \
            or response.status_code not in (301, 302, 303):
        return response
    vehicle_id = (request.view_args or {}).get('vehicle_id') or g.get('_fork_new_vehicle_id')
    vehicle = db.session.get(Vehicle, vehicle_id) if vehicle_id else None
    if vehicle is None:
        return response
    pt_rules.save_country_info(vehicle.id, **pending)
    db.session.commit()
    pt_rules.sync_vehicle(vehicle)
    return response


def register_listeners():
    @event.listens_for(Vehicle, 'after_insert')
    def _remember_new_vehicle(mapper, connection, target):
        from flask import has_request_context
        if has_request_context() and g.get('_fork_vehicle_country') is not None:
            g._fork_new_vehicle_id = target.id


def sync_user_deadlines():
    """Keep the user's managed reminders current when they look at them."""
    if not current_user.is_authenticated:
        return None
    if request.method == 'GET' and request.endpoint in ('reminders.index', 'main.dashboard'):
        _sync_mine()
    return None


def sync_after_reminder_change(response):
    if (request.method == 'POST' and (request.endpoint or '').startswith('reminders.')
            and current_user.is_authenticated and response.status_code < 400):
        _sync_mine()
    return response


def _sync_mine():
    try:
        for v in current_user.get_all_vehicles():
            if v.owner_id == current_user.id and (
                    pt_rules.country_info(v.id) or _has_managed(v.id)):
                pt_rules.sync_vehicle(v)
    except Exception:
        db.session.rollback()
        raise


def _has_managed(vehicle_id):
    from app.fork.models import pt_deadline
    return db.session.execute(pt_deadline.select().where(
        pt_deadline.c.vehicle_id == vehicle_id).limit(1)).first() is not None


def vehicle_country_context(vehicle):
    info = pt_rules.country_info(vehicle.id) if vehicle is not None and vehicle.id else {}
    default_fuel = dgeg.fuel_for_vehicle(vehicle) if vehicle is not None and vehicle.id else None
    return {'info': info, 'categories': pt_rules.CATEGORIES, 'fuels': dgeg.FUEL_TYPES,
            'dgeg_enabled': dgeg.enabled_for(current_user), 'default_fuel': default_fuel}


def init_app(app):
    app.register_blueprint(bp)
    register_listeners()
    app.before_request(capture_vehicle_country)
    app.before_request(sync_user_deadlines)
    app.after_request(save_vehicle_country)
    app.after_request(sync_after_reminder_change)
    app.jinja_env.globals.update(
        fork_vehicle_country=vehicle_country_context,
        fork_dgeg_enabled=lambda: dgeg.enabled_for(current_user),
        fork_station_price=station_price,
    )
    pt_rules.init_app(app)
