"""Dashboard: active vehicles by default, totals in the account currency.

Two adjustments to upstream's dashboard, made without editing its view:

1. Scope. ``?vehicles=active`` (default) or ``?vehicles=all``, remembered in
   the session. For "active", the user object loaded for this one request is
   given a ``get_all_vehicles`` that leaves out archived vehicles, so every
   figure upstream computes covers the current fleet only.

2. Currency. Upstream adds amounts from all vehicles as if they were in one
   currency. Just before ``dashboard.html`` renders, amounts of vehicles kept
   in another currency are converted to the account currency at the ECB rate
   of each record's date, and the totals, cost per distance, the monthly
   chart and the category chart are corrected by the difference.
"""

from datetime import datetime

from flask import before_render_template, g, request, session
from flask_babel import gettext
from flask_login import current_user

from app import db
from app.fork import money
from app.models import (EXPENSE_CATEGORIES, ChargingSession, Expense, FuelLog,
                        MileageAllowance)

SESSION_KEY = 'fork_dashboard_vehicles'


def scope_dashboard():
    """before_request on main.dashboard: apply the vehicle scope."""
    if request.endpoint != 'main.dashboard' or not current_user.is_authenticated:
        return None
    choice = request.args.get('vehicles')
    if choice in ('active', 'all'):
        session[SESSION_KEY] = choice
    from flask import current_app
    scope = session.get(SESSION_KEY, current_app.config.get('FORK_DASHBOARD_DEFAULT', 'active'))
    g.fork_dashboard_scope = scope
    if scope == 'active':
        user = current_user._get_current_object()
        all_vehicles = user.get_all_vehicles
        user.get_all_vehicles = lambda: [v for v in all_vehicles() if v.is_active is not False]
        g.fork_scoped_user = user
    return None


def unscope_dashboard(exc=None):
    """teardown_request: drop the per-request override again.

    The user object normally dies with the request's session, but if it is
    reused (same session across requests) the override must not leak.
    """
    user = g.pop('fork_scoped_user', None)
    if user is not None:
        user.__dict__.pop('get_all_vehicles', None)


def _month_windows():
    """The six month windows of upstream's get_monthly_spending, oldest first."""
    now = datetime.now()
    windows = []
    for i in range(5, -1, -1):
        month, year = now.month - i, now.year
        while month <= 0:
            month += 12
            year -= 1
        start = now.replace(year=year, month=month, day=1, hour=0, minute=0,
                            second=0, microsecond=0).date()
        end = (start.replace(year=year + 1, month=1) if month == 12
               else start.replace(month=month + 1))
        windows.append((start, end))
    return windows


def _category_label(cat):
    return str(dict(EXPENSE_CATEGORIES).get(cat, (cat or '').capitalize()))


def convert_dashboard(sender, template, context, **extra):
    """before_render_template: put foreign-currency amounts in the account currency."""
    if template.name != 'dashboard.html':
        return
    home = money.user_currency()
    vehicles = context.get('vehicles') or []
    foreign = {v.id: money.currency_of(v) for v in vehicles}
    foreign = {vid: cur for vid, cur in foreign.items() if cur != home}

    info = {'scope': g.get('fork_dashboard_scope', 'all'), 'converted_from': [],
            'unconverted': 0, 'home': home}
    context['fork_dashboard'] = info
    if not foreign:
        return

    sources = (
        ('fuel', FuelLog, FuelLog.total_cost, None),
        ('expense', Expense, Expense.cost, Expense.category),
        ('charging', ChargingSession, ChargingSession.total_cost, None),
        ('allowance', MileageAllowance, MileageAllowance.amount, None),
    )
    rows = []  # (kind, currency, date, amount, category)
    for kind, model, amount_col, cat_col in sources:
        cols = [model.vehicle_id, model.date, amount_col] + ([cat_col] if cat_col is not None else [])
        for r in db.session.query(*cols).filter(model.vehicle_id.in_(list(foreign))).all():
            if r[2]:
                rows.append((kind, foreign[r[0]], r[1], r[2], r[3] if cat_col is not None else None))
    if not rows:
        return

    for cur in set(foreign.values()):
        money.prefetch_rates(cur, home, [r[2] for r in rows if r[1] == cur])

    delta = {'fuel': 0.0, 'expense': 0.0, 'charging': 0.0, 'allowance': 0.0}
    by_category = {}
    windows = _month_windows()
    monthly = {'fuel': [0.0] * 6, 'expense': [0.0] * 6}
    used = set()
    rate_cache = {}
    for kind, cur, day, amount, cat in rows:
        key = (cur, day)
        if key not in rate_cache:
            rate_cache[key] = money.get_rate(min(day, datetime.now().date()), cur, home)
        rate = rate_cache[key]
        if rate is None:
            info['unconverted'] += 1
            continue
        used.add(cur)
        d = amount * rate - amount
        delta[kind] += d
        if kind == 'expense':
            by_category[_category_label(cat)] = by_category.get(_category_label(cat), 0.0) + d
        if kind in monthly:
            # Same buckets as upstream's get_monthly_spending, which compares
            # a date column with a midnight datetime: in SQLite that puts a
            # record dated on the 1st into the previous month. Mirror it so
            # the correction lands in the bar the record is counted in.
            for i, (start, end) in enumerate(windows):
                if start < day <= end:
                    monthly[kind][i] += d
                    break
    info['converted_from'] = sorted(used)

    c = context
    c['total_fuel_cost'] = (c.get('total_fuel_cost') or 0) + delta['fuel']
    c['total_expense_cost'] = (c.get('total_expense_cost') or 0) + delta['expense']
    c['total_charging_cost'] = (c.get('total_charging_cost') or 0) + delta['charging']
    c['total_allowance'] = (c.get('total_allowance') or 0) + delta['allowance']
    c['total_cost'] = c['total_fuel_cost'] + c['total_expense_cost'] + c['total_charging_cost']
    c['net_cost'] = c['total_cost'] - c['total_allowance']
    distance = c.get('total_distance') or 0
    if c.get('cost_per_distance') is not None and distance > 0:
        c['cost_per_distance'] = c['total_cost'] / distance
    if c.get('net_cost_per_distance') is not None and distance > 0:
        c['net_cost_per_distance'] = c['net_cost'] / distance

    cats = dict(c.get('expenses_by_category') or {})
    for label, d in by_category.items():
        if label in cats:
            cats[label] = round(cats[label] + d, 2)
    for label, d in ((str(gettext('Fuel')), delta['fuel']),
                     (str(gettext('Charging')), delta['charging'])):
        if label in cats and d:
            cats[label] = round(cats[label] + d, 2)
    c['expenses_by_category'] = cats

    md = c.get('monthly_data')
    if md and len(md.get('fuel', [])) == 6 and len(md.get('expenses', [])) == 6:
        md = dict(md)
        md['fuel'] = [round(v + monthly['fuel'][i], 2) for i, v in enumerate(md['fuel'])]
        md['expenses'] = [round(v + monthly['expense'][i], 2) for i, v in enumerate(md['expenses'])]
        c['monthly_data'] = md


def init_app(app):
    app.before_request(scope_dashboard)
    app.teardown_request(unscope_dashboard)
    before_render_template.connect(convert_dashboard, app)
