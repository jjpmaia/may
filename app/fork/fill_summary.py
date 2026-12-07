"""Fork (jjpmaia/may): summary shown after a quick fill-up is saved.

Consumption comes from upstream's own ``FuelLog.get_consumption`` and
``Vehicle.get_average_consumption``, so the figures match the rest of May.
"""

from datetime import date, timedelta

from flask import render_template
from flask_login import current_user

from app import db
from app.fork import dgeg
from app.fork.money import currency_of
from app.models import FuelLog, Reminder, _to_litres, get_currency_symbol

PRICE_RADIUS_M = 5000
DEADLINE_DAYS = 60
# Units where a lower figure is better (fuel per distance or per hour).
LOWER_IS_BETTER = {'L/100km', 'L / h'}


def _interval(log):
    """(distance, cost) from the previous full tank to ``log``, as upstream counts it."""
    same_fuel = FuelLog.effective_fuel_type_filter(
        log.effective_fuel_type, log.vehicle.fuel_type if log.vehicle else None)
    prev_full = FuelLog.query.filter(
        FuelLog.vehicle_id == log.vehicle_id,
        FuelLog.odometer < log.odometer,
        FuelLog.recorded_odometer_filter(),
        FuelLog.is_full_tank == True,  # noqa: E712
        same_fuel,
    ).order_by(FuelLog.odometer.desc()).first()
    if prev_full is None:
        return None, None
    between = FuelLog.query.filter(
        FuelLog.vehicle_id == log.vehicle_id,
        FuelLog.odometer > prev_full.odometer,
        FuelLog.odometer <= log.odometer,
        same_fuel,
    ).all()
    distance = log.odometer - prev_full.odometer
    cost = sum(x.total_cost for x in between if x.total_cost)
    return distance, cost


def _consumption(log, vehicle):
    unit = vehicle.get_consumption_unit() or current_user.consumption_unit or 'L/100km'
    out = {'unit': unit}
    if not log.is_full_tank:
        out['pending'] = 'partial'
        return out
    value = log.get_consumption(current_user.consumption_unit, current_user.volume_unit)
    if value is None:
        out['pending'] = 'no_interval'
        return out
    out['value'] = value
    distance, cost = _interval(log)
    out['distance'] = distance
    if distance and cost:
        out['cost_per_distance'] = cost / distance
    average = vehicle.get_average_consumption(current_user.consumption_unit,
                                              current_user.volume_unit)
    if average:
        diff = value - average
        better = diff < 0 if unit in LOWER_IS_BETTER else diff > 0
        out.update(average=average, diff=diff,
                   tone='same' if abs(diff) < 0.05 else ('good' if better else 'bad'))
    return out


def _price_check(log, vehicle, lat, lon):
    """Cheapest DGEG price within 5 km, in the user's volume unit."""
    if lat is None or not dgeg.enabled_for(current_user) or currency_of(vehicle) != 'EUR':
        return None
    fuel = dgeg.fuel_for_vehicle(vehicle)
    if not fuel or not log.price_per_unit:
        return None
    stations = [s for s in dgeg.nearby(lat, lon, fuel, PRICE_RADIUS_M, limit=500)
                if not s['stale']]
    if not stations:
        return None
    litres_per_unit = _to_litres(1, current_user.volume_unit or 'L')
    best = min(stations, key=lambda s: (s['price'], s['distance_m']))
    best_per_unit = best['price'] * litres_per_unit
    diff = log.price_per_unit - best_per_unit
    if diff < 0.0005:
        return {'cheapest': True, 'count': len(stations)}
    return {'cheapest': False, 'name': best['name'], 'distance_m': best['distance_m'],
            'price': best_per_unit, 'diff': diff, 'saving': diff * (log.volume or 0)}


def _month(log):
    start = log.date.replace(day=1)
    end = (start + timedelta(days=32)).replace(day=1)
    logs = FuelLog.query.filter(FuelLog.vehicle_id == log.vehicle_id,
                                FuelLog.date >= start, FuelLog.date < end).all()
    return {'total': sum(x.total_cost or 0 for x in logs), 'count': len(logs), 'date': start}


def _next_deadline(vehicle, today):
    from app.fork.models import pt_deadline
    ids = [r.reminder_id for r in db.session.execute(
        pt_deadline.select().where(pt_deadline.c.vehicle_id == vehicle.id)).all()]
    if not ids:
        return None
    upcoming = Reminder.query.filter(
        Reminder.id.in_(ids), Reminder.is_completed == False,  # noqa: E712
        Reminder.due_date <= today + timedelta(days=DEADLINE_DAYS),
    ).order_by(Reminder.due_date).first()
    if upcoming is None:
        return None
    return {'title': upcoming.title, 'due': upcoming.due_date,
            'days': (upcoming.due_date - today).days}


def build(log, vehicle, lat=None, lon=None, today=None):
    today = today or date.today()
    currency = currency_of(vehicle)
    return {
        'log': log,
        'vehicle': vehicle,
        'symbol': get_currency_symbol(currency),
        'volume_unit': current_user.volume_unit or 'L',
        'reading_unit': vehicle.get_reading_unit(),
        'consumption': _consumption(log, vehicle),
        'price': _price_check(log, vehicle, lat, lon),
        'month': _month(log),
        'deadline': _next_deadline(vehicle, today),
    }


def render(log, vehicle, lat=None, lon=None):
    """HTML fragment for the done step; never lets a summary error lose the save."""
    try:
        return render_template('fork/fill_summary.html', s=build(log, vehicle, lat, lon))
    except Exception:  # pragma: no cover - defensive: the fill-up is already saved
        import logging
        logging.getLogger(__name__).exception('quick fill-up summary failed')
        return ''
