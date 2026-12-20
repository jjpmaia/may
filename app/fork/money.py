"""Per-entry currency and volume unit (fork, jjpmaia/may).

Model
-----
* Every vehicle has a currency (``fork_vehicle_currency``; default: the
  owner's currency). A Canadian car is kept in CAD.
* A fuel log or expense may be *entered* in another currency (USD at a US
  pump) and, for fuel, another volume unit (US gallons). On save the form is
  converted before upstream's view sees it, so the upstream row holds the
  value in the vehicle's currency and the user's volume unit, and every
  upstream statistic stays correct. The original entry and the exchange rate
  are kept in ``fork_entry_money`` for display and editing.
* Rates are ECB reference rates from Frankfurter (free, keyless, daily since
  1999), cached in ``fork_fx_rate``. A rate can always be typed by hand.
"""

import logging
from datetime import date as date_cls, datetime

import requests
from flask import (Blueprint, current_app, flash, g, has_request_context,
                   jsonify, redirect, request)
from flask_login import current_user, login_required
from markupsafe import Markup
from sqlalchemy import event
from werkzeug.datastructures import ImmutableMultiDict

from app import db
from app.fork.i18n import ft
from app.fork.models import ensure_tables, entry_money, fx_rate, vehicle_currency
from app.models import CURRENCY_SYMBOLS, Expense, FuelLog, Vehicle
from app.utils import parse_decimal

log = logging.getLogger(__name__)
bp = Blueprint('fork_money', __name__, url_prefix='/fork/money')

FRANKFURTER_URL = 'https://api.frankfurter.dev/v1'
# Currencies with ECB reference rates (Frankfurter). Others need a manual rate.
ECB_CURRENCIES = {
    'AUD', 'BGN', 'BRL', 'CAD', 'CHF', 'CNY', 'CZK', 'DKK', 'EUR', 'GBP', 'HKD',
    'HUF', 'IDR', 'ILS', 'INR', 'ISK', 'JPY', 'KRW', 'MXN', 'MYR', 'NOK', 'NZD',
    'PHP', 'PLN', 'RON', 'SEK', 'SGD', 'THB', 'TRY', 'USD', 'ZAR',
}
LITRES_PER_UNIT = {'L': 1.0, 'gal': 4.54609, 'us_gal': 3.785411784}
VOLUME_UNIT_LABELS = {'L': 'L', 'gal': 'gal (UK)', 'us_gal': 'gal (US)'}

FUEL_ENDPOINTS = {'fuel.new', 'fuel.edit'}
EXPENSE_ENDPOINTS = {'expenses.new', 'expenses.edit'}
VEHICLE_ENDPOINTS = {'vehicles.new', 'vehicles.edit'}
# GET pages about one vehicle: amounts there are labelled in its currency.
VEHICLE_PAGES = {'vehicles.view', 'vehicles.report', 'vehicles.statistics'}


# --------------------------------------------------------------------------
# Lookups
# --------------------------------------------------------------------------

def currency_choices(*extra):
    codes = set(CURRENCY_SYMBOLS) | {'EUR', 'USD', 'CAD', 'GBP', 'AUD'}
    codes |= {c for c in extra if c}
    return sorted(codes)


def user_currency(user=None):
    user = user or current_user
    return (getattr(user, 'currency', None) or 'EUR').upper()


def vehicle_currencies():
    """{vehicle_id: currency} for every vehicle with its own currency."""
    ensure_tables()
    cache = g.get('_fork_vehicle_currencies') if has_request_context() else None
    if cache is None:
        rows = db.session.execute(vehicle_currency.select()).all()
        cache = {r.vehicle_id: r.currency for r in rows}
        if has_request_context():
            g._fork_vehicle_currencies = cache
    return cache


def currency_of(vehicle):
    """The currency a vehicle's costs are kept in."""
    if vehicle is None:
        return user_currency()
    own = vehicle_currencies().get(vehicle.id)
    if own:
        return own
    owner = getattr(vehicle, 'owner', None)
    return user_currency(owner) if owner is not None else user_currency()


def original_entry(kind, record_id):
    ensure_tables()
    cache = g.get('_fork_entries') if has_request_context() else None
    if cache is None:
        cache = {(r.kind, r.record_id): r for r in db.session.execute(entry_money.select()).all()}
        if has_request_context():
            g._fork_entries = cache
    return cache.get((kind, record_id))


# --------------------------------------------------------------------------
# Exchange rates
# --------------------------------------------------------------------------

def get_rate(day, base, quote):
    """Units of ``quote`` per 1 ``base`` on ``day`` (ECB), or None.

    Weekends and holidays get the previous ECB business day's rate.
    """
    base, quote = base.upper(), quote.upper()
    if base == quote:
        return 1.0
    if base not in ECB_CURRENCIES or quote not in ECB_CURRENCIES:
        return None
    ensure_tables()
    row = db.session.execute(fx_rate.select().where(
        fx_rate.c.day == day, fx_rate.c.base == base, fx_rate.c.quote == quote)).first()
    if row:
        return row.rate

    url = current_app.config.get('FORK_FX_URL', FRANKFURTER_URL)
    try:
        resp = requests.get(f'{url}/{day.isoformat()}',
                            params={'base': base, 'symbols': quote}, timeout=8)
        resp.raise_for_status()
        data = resp.json()
        rate = float(data['rates'][quote])
        rate_day = datetime.strptime(data.get('date', day.isoformat()), '%Y-%m-%d').date()
    except (requests.RequestException, ValueError, KeyError, TypeError) as e:
        log.warning('Exchange rate %s→%s on %s unavailable: %s', base, quote, day, e)
        return None

    # Only cache days that are over: today's rate is published mid-afternoon.
    if day < date_cls.today():
        db.session.execute(fx_rate.insert().values(
            day=day, base=base, quote=quote, rate=rate, rate_day=rate_day))
        db.session.commit()
    return rate


def prefetch_rates(base, quote, days):
    """Fill the rate cache for many days with one Frankfurter time-series call.

    ``days`` is an iterable of dates. Days already cached are skipped; days
    without an ECB fixing (weekends, holidays) take the latest earlier one.
    Today and later are not cached (see ``get_rate``). Returns nothing; on
    failure the cache is simply left as it was.
    """
    base, quote = base.upper(), quote.upper()
    if base == quote or base not in ECB_CURRENCIES or quote not in ECB_CURRENCIES:
        return
    today = date_cls.today()
    wanted = sorted({d for d in days if d and d < today})
    if not wanted:
        return
    ensure_tables()
    have = {r.day for r in db.session.execute(fx_rate.select().where(
        fx_rate.c.base == base, fx_rate.c.quote == quote,
        fx_rate.c.day >= wanted[0], fx_rate.c.day <= wanted[-1])).all()}
    missing = [d for d in wanted if d not in have]
    if not missing:
        return

    from datetime import timedelta
    start = missing[0] - timedelta(days=7)  # so a Monday finds the Friday
    url = current_app.config.get('FORK_FX_URL', FRANKFURTER_URL)
    try:
        resp = requests.get(f'{url}/{start.isoformat()}..{missing[-1].isoformat()}',
                            params={'base': base, 'symbols': quote}, timeout=15)
        resp.raise_for_status()
        series = {datetime.strptime(k, '%Y-%m-%d').date(): float(v[quote])
                  for k, v in resp.json().get('rates', {}).items()}
    except (requests.RequestException, ValueError, KeyError, TypeError) as e:
        log.warning('Rate series %s→%s unavailable: %s', base, quote, e)
        return
    fixings = sorted(series)
    rows = []
    for d in missing:
        earlier = [f for f in fixings if f <= d]
        if earlier:
            rows.append({'day': d, 'base': base, 'quote': quote,
                         'rate': series[earlier[-1]], 'rate_day': earlier[-1]})
    if rows:
        db.session.execute(fx_rate.insert(), rows)
        db.session.commit()


@bp.route('/api/fx')
@login_required
def api_fx():
    try:
        day = datetime.strptime(request.args.get('date') or date_cls.today().isoformat(),
                                '%Y-%m-%d').date()
    except ValueError:
        return jsonify({'ok': False}), 400
    base = (request.args.get('from') or '').upper()[:3]
    quote = (request.args.get('to') or '').upper()[:3]
    if len(base) != 3 or len(quote) != 3:
        return jsonify({'ok': False}), 400
    day = min(day, date_cls.today())
    rate = get_rate(day, base, quote)
    return jsonify({'ok': rate is not None, 'rate': rate, 'date': day.isoformat(),
                    'from': base, 'to': quote})


# --------------------------------------------------------------------------
# Form conversion (before upstream's view runs)
# --------------------------------------------------------------------------

def _num(form, field):
    raw = (form.get(field) or '').strip()
    if not raw:
        return None
    try:
        return parse_decimal(raw)
    except ValueError:
        return 'invalid'


def _fmt(n, places):
    return f'{round(n, places):.{places}f}'


def _form_date(form):
    try:
        return datetime.strptime(form.get('date') or '', '%Y-%m-%d').date()
    except ValueError:
        return date_cls.today()


def _replace_form(updates):
    form = request.form.to_dict(flat=False)
    for key, value in updates.items():
        form[key] = [value]
    request.__dict__['form'] = ImmutableMultiDict(
        [(k, v) for k, values in form.items() for v in values])


def _back():
    return redirect(request.referrer or request.url)


def _resolve_rate(form, entered, base, day):
    """(rate, source) or (None, error message)."""
    if entered == base:
        return 1.0, 'same'
    manual = _num(form, 'fork_rate')
    if manual == 'invalid' or (manual is not None and manual <= 0):
        return None, ft('The exchange rate must be a positive number.')
    if manual:
        return manual, 'manual'
    rate = get_rate(min(day, date_cls.today()), entered, base)
    if rate is None:
        return None, ft('Could not get the %(base)s→%(quote)s exchange rate. Enter it by hand.',
                        base=entered, quote=base)
    return rate, 'ecb'


def _posted_base_values(kind, form):
    """True when an edit posts the stored (already converted) numbers.

    The form script swaps the converted numbers for the original ones before
    it switches the currency select. Should it ever fail half-way, the form
    would post converted numbers labelled with the original currency; this
    guard notices that the amounts equal what is stored and leaves the record
    as it is rather than converting it a second time.
    """
    view_args = request.view_args or {}
    record = None
    if kind == 'fuel' and view_args.get('log_id'):
        record = db.session.get(FuelLog, view_args['log_id'])
        stored, posted = record and record.total_cost, _num(form, 'total_cost')
    elif kind == 'expense' and view_args.get('expense_id'):
        record = db.session.get(Expense, view_args['expense_id'])
        stored, posted = record and record.cost, _num(form, 'cost')
    if record is None or original_entry(kind, record.id) is None:
        return False
    return (isinstance(posted, float) and stored is not None
            and abs(posted - stored) < 0.005)


def convert_entry_form():
    """before_request: convert fuel/expense forms entered in another currency/unit."""
    endpoint = request.endpoint
    if request.method != 'POST' or endpoint not in FUEL_ENDPOINTS | EXPENSE_ENDPOINTS:
        return None
    form = request.form
    if 'fork_currency' not in form:
        return None  # not our form (API, imports, upstream screens)

    vehicle = db.session.get(Vehicle, form.get('vehicle_id', type=int) or 0)
    if vehicle is None:
        return None  # let upstream report it
    base = currency_of(vehicle)
    entered = (form.get('fork_currency') or base).upper()[:3]
    kind = 'fuel' if endpoint in FUEL_ENDPOINTS else 'expense'

    user_unit = getattr(current_user, 'volume_unit', None) or 'L'
    unit = form.get('fork_volume_unit') or user_unit
    if unit not in LITRES_PER_UNIT:
        unit = user_unit

    if entered == base and (kind == 'expense' or unit == user_unit):
        g._fork_entry = {'kind': kind, 'clear': True}
        return None

    if _posted_base_values(kind, form):
        return None  # see _posted_base_values

    day = _form_date(form)
    rate, source = _resolve_rate(form, entered, base, day)
    if rate is None:
        flash(source, 'error')
        return _back()

    if kind == 'expense':
        cost = _num(form, 'cost')
        if cost == 'invalid':
            return None  # upstream rejects it
        row = {'currency': entered, 'base_currency': base, 'rate': rate,
               'rate_date': day, 'rate_source': source, 'total': cost}
        if cost is not None:
            _replace_form({'cost': _fmt(cost * rate, 2)})
        g._fork_entry = {'kind': kind, 'row': row}
        return None

    values = {f: _num(form, f) for f in
              ('volume', 'price_per_unit', 'discount_per_unit', 'total_cost', 'sales_tax')}
    if 'invalid' in values.values():
        return None  # upstream rejects it with its own message

    unit_factor = LITRES_PER_UNIT[unit] / LITRES_PER_UNIT[user_unit]  # entered unit → user unit
    updates = {}
    if values['volume'] is not None:
        updates['volume'] = _fmt(values['volume'] * unit_factor, 3)
    for f in ('price_per_unit', 'discount_per_unit'):
        if values[f] is not None:
            updates[f] = _fmt(values[f] * rate / unit_factor, 4)
    for f in ('total_cost', 'sales_tax'):
        if values[f] is not None:
            updates[f] = _fmt(values[f] * rate, 2)
    _replace_form(updates)

    g._fork_entry = {'kind': kind, 'row': {
        'currency': entered, 'base_currency': base, 'rate': rate, 'rate_date': day,
        'rate_source': source, 'volume_unit': unit, 'volume': values['volume'],
        'price_per_unit': values['price_per_unit'],
        'discount_per_unit': values['discount_per_unit'],
        'total': values['total_cost'], 'sales_tax': values['sales_tax']}}
    return None


def _write_entry(connection, kind, record_id):
    pending = g.get('_fork_entry') if has_request_context() else None
    if not pending or pending['kind'] != kind or pending.get('done'):
        return
    pending['done'] = True
    connection.execute(entry_money.delete().where(
        entry_money.c.kind == kind, entry_money.c.record_id == record_id))
    if not pending.get('clear'):
        connection.execute(entry_money.insert().values(
            kind=kind, record_id=record_id, **pending['row']))


def register_entry_listeners():
    @event.listens_for(FuelLog, 'after_insert')
    @event.listens_for(FuelLog, 'after_update')
    def _fuel_saved(mapper, connection, target):
        _write_entry(connection, 'fuel', target.id)

    @event.listens_for(Expense, 'after_insert')
    @event.listens_for(Expense, 'after_update')
    def _expense_saved(mapper, connection, target):
        _write_entry(connection, 'expense', target.id)

    @event.listens_for(Vehicle, 'after_insert')
    def _vehicle_created(mapper, connection, target):
        pending = g.get('_fork_vehicle_currency') if has_request_context() else None
        if pending and not pending.get('done'):
            pending['done'] = True
            connection.execute(vehicle_currency.insert().values(
                vehicle_id=target.id, currency=pending['currency']))


def capture_vehicle_currency():
    """before_request: remember the currency chosen on the vehicle form."""
    if request.method != 'POST' or request.endpoint not in VEHICLE_ENDPOINTS:
        return None
    code = (request.form.get('fork_currency') or '').upper()[:3]
    if len(code) != 3:
        return None
    ensure_tables()
    g._fork_vehicle_currency = {'currency': code}
    return None


def save_vehicle_currency(response):
    """after_request: store the currency chosen when editing a vehicle.

    New vehicles are handled by the after_insert listener. Edits are written
    here because changing only the currency changes no upstream column, so no
    ORM event fires. Upstream redirects after a successful save.
    """
    pending = g.get('_fork_vehicle_currency')
    if (not pending or pending.get('done') or request.endpoint != 'vehicles.edit'
            or response.status_code not in (301, 302, 303)):
        return response
    vehicle_id = (request.view_args or {}).get('vehicle_id')
    vehicle = db.session.get(Vehicle, vehicle_id) if vehicle_id else None
    if vehicle is None:
        return response
    owner_currency = user_currency(vehicle.owner)
    db.session.execute(vehicle_currency.delete().where(
        vehicle_currency.c.vehicle_id == vehicle.id))
    if pending['currency'] != owner_currency:
        db.session.execute(vehicle_currency.insert().values(
            vehicle_id=vehicle.id, currency=pending['currency']))
    db.session.commit()
    pending['done'] = True
    return response


def label_vehicle_page():
    """before_request: on a single vehicle's pages, label amounts in its currency.

    Upstream prints ``current_user.currency`` next to every amount. The value
    is swapped on the loaded user object with ``set_committed_value``, which
    does not mark it as changed, so it can never be written to the database.
    """
    if request.method != 'GET' or request.endpoint not in VEHICLE_PAGES:
        return None
    if not current_user.is_authenticated:
        return None
    vehicle = db.session.get(Vehicle, (request.view_args or {}).get('vehicle_id') or 0)
    if vehicle is None:
        return None
    code = currency_of(vehicle)
    if code != user_currency():
        from sqlalchemy.orm.attributes import set_committed_value
        set_committed_value(current_user._get_current_object(), 'currency', code)
    return None


# --------------------------------------------------------------------------
# Template helpers
# --------------------------------------------------------------------------

def _money(n):
    from flask import current_app as app
    return app.jinja_env.filters['money'](n)


def entry_note(kind, record):
    """Small grey line with the amount as entered, e.g. '44.52 USD · 0.948 USD/L'."""
    if record is None or getattr(record, 'id', None) is None:
        return ''
    row = original_entry(kind, record.id)
    if row is None or row.currency == row.base_currency or row.total is None:
        return ''
    parts = [f'{_money(row.total)} {row.currency}']
    if kind == 'fuel' and row.volume:
        per_litre = row.total / (row.volume * LITRES_PER_UNIT.get(row.volume_unit or 'L', 1.0))
        user_unit = getattr(current_user, 'volume_unit', None) or 'L'
        per_user_unit = per_litre * LITRES_PER_UNIT.get(user_unit, 1.0)
        parts.append(f'{per_user_unit:.3f} {row.currency}/{VOLUME_UNIT_LABELS.get(user_unit, user_unit)}')
    title = ft('Entered as %(amount)s; rate %(rate)s', amount=parts[0], rate=f'{row.rate:.4f}')
    return Markup(' <span class="block text-xs text-gray-500 dark:text-gray-400" title="{}">{}</span>').format(
        title, ' · '.join(parts))


def form_context(kind, record, vehicles, selected_vehicle_id=None):
    """Data for the currency/unit block on the fuel and expense forms.

    The selects are rendered on the vehicle's currency and the user's unit.
    Only the script switches them to the original entry, at the same time as
    it puts the original numbers in the fields; without the script the form
    therefore posts plain base-currency values and nothing is converted twice.
    """
    row = original_entry(kind, record.id) if record is not None and record.id else None
    user_unit = getattr(current_user, 'volume_unit', None) or 'L'
    bases = {v.id: currency_of(v) for v in (vehicles or [])}
    vehicle_id = getattr(record, 'vehicle_id', None) or selected_vehicle_id
    original = None
    if row is not None:
        original = {
            'currency': row.currency, 'unit': row.volume_unit or user_unit,
            'rate': row.rate if row.rate_source == 'manual' else None,
            'volume': row.volume, 'price_per_unit': row.price_per_unit,
            'discount_per_unit': row.discount_per_unit, 'total': row.total,
            'sales_tax': row.sales_tax,
        }
    return {
        'kind': kind,
        'currencies': currency_choices(user_currency(), *bases.values()),
        'vehicle_currencies': {str(k): v for k, v in bases.items()},
        'default_currency': bases.get(vehicle_id) or user_currency(),
        'user_unit': user_unit,
        'unit_labels': VOLUME_UNIT_LABELS,
        'original': original,
    }
