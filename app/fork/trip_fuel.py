"""Fuel used and cost of a trip, from the fill-ups around it (fork).

Full-tank to full-tank: the fill-ups between two consecutive full tanks
(partials included) give the consumption and the average price for that
stretch of odometer. A trip is costed by the stretches it overlaps:

    litres = overlap km × stretch litres / stretch km
    cost   = litres × stretch cost / stretch litres

A stretch is skipped, as upstream's own average does, when it contains a
missed fill-up or an unrecorded odometer reading. The part of a trip not
covered by a usable stretch (typically: the tank has not been filled since)
is estimated from the vehicle's overall figures, and the result is marked
as an estimate until the next full tank makes it final.

Volumes are in the user's volume unit and distances in the vehicle's
odometer unit, as stored; money is in the vehicle's currency.
"""

from app.models import (FuelLog, _distance_in, _to_litres, _to_uk_gallons,
                        _to_us_gallons, resolve_price_fuel_type)


def _stretches(vehicle):
    """[(start_odo, end_odo, volume, cost)] for usable full-to-full stretches."""
    same_fuel = FuelLog.effective_fuel_type_filter(
        resolve_price_fuel_type(None, vehicle.fuel_type), vehicle.fuel_type)
    full = vehicle.fuel_logs.filter(
        FuelLog.is_full_tank == True, same_fuel,  # noqa: E712
        FuelLog.recorded_odometer_filter()).order_by(FuelLog.odometer).all()
    if len(full) < 2:
        return []
    logs = vehicle.fuel_logs.filter(
        FuelLog.odometer > full[0].odometer, FuelLog.odometer <= full[-1].odometer,
        same_fuel).order_by(FuelLog.odometer).all()
    other_fuel = vehicle._other_fuel_odometers()
    unknown = vehicle._unknown_fuel_reading_dates()

    out = []
    for start, end in zip(full, full[1:]):
        span = [log for log in logs if start.odometer < log.odometer <= end.odometer]
        if any(log.is_missed for log in span):
            continue
        if vehicle._has_unknown_reading_between(start, end, unknown):
            continue
        if any(start.odometer < odo <= end.odometer for odo in other_fuel):
            continue  # bi-fuel stretch: distance per fuel is not known
        volume = sum(log.volume or 0 for log in span)
        cost = sum(log.total_cost or 0 for log in span)
        if end.odometer > start.odometer and volume > 0:
            out.append((start.odometer, end.odometer, volume, cost))
    return out


def consumption_value(distance, volume, vehicle, user):
    """Express a (distance, volume) pair in the user's consumption unit."""
    if not distance or not volume:
        return None, None
    unit = getattr(user, 'consumption_unit', None) or 'L/100km'
    volume_unit = getattr(user, 'volume_unit', None) or 'L'
    odo_unit = vehicle.get_effective_odometer_unit()
    if unit == 'mpg':
        return _distance_in(distance, odo_unit, 'mi') / _to_uk_gallons(volume, volume_unit), 'mpg'
    if unit == 'mpg_us':
        return _distance_in(distance, odo_unit, 'mi') / _to_us_gallons(volume, volume_unit), 'mpg (US)'
    km = _distance_in(distance, odo_unit, 'km')
    litres = _to_litres(volume, volume_unit)
    if unit == 'km/L':
        return km / litres, 'km/L'
    return litres / km * 100, 'L/100 km'


def trip_fuel(trip, user):
    """Fuel and cost of a closed trip, or None when it cannot be worked out.

    Returns a dict: volume, cost, consumption, consumption_unit,
    price_per_unit, final (bool), covered_distance, estimated_distance.
    """
    if trip.end_odometer is None or trip.end_odometer <= trip.start_odometer:
        return None
    vehicle = trip.vehicle
    if vehicle is None or vehicle.tracks_hours() or not vehicle.uses_fuel():
        return None
    a, b = trip.start_odometer, trip.end_odometer
    stretches = _stretches(vehicle)

    volume = cost = covered = 0.0
    for s_start, s_end, s_volume, s_cost in stretches:
        overlap = min(b, s_end) - max(a, s_start)
        if overlap <= 0:
            continue
        rate = s_volume / (s_end - s_start)
        price = s_cost / s_volume if s_volume else 0
        v = overlap * rate
        volume += v
        cost += v * price
        covered += overlap

    missing = (b - a) - covered
    if missing > 0.05:
        total_d = sum(e - s for s, e, _, _ in stretches)
        total_v = sum(v for _, _, v, _ in stretches)
        total_c = sum(c for _, _, _, c in stretches)
        if total_d <= 0 or total_v <= 0:
            if covered == 0:
                return None
        else:
            v = missing * total_v / total_d
            last = vehicle.fuel_logs.filter(FuelLog.price_per_unit.isnot(None)).order_by(
                FuelLog.date.desc(), FuelLog.odometer.desc()).first()
            price = last.price_per_unit if last else total_c / total_v
            volume += v
            cost += v * price

    consumption, unit = consumption_value(b - a, volume, vehicle, user)
    return {
        'volume': volume,
        'cost': cost,
        'consumption': consumption,
        'consumption_unit': unit,
        'price_per_unit': cost / volume if volume else None,
        'final': missing <= 0.05,
        'covered_distance': covered,
        'estimated_distance': max(missing, 0.0),
    }
