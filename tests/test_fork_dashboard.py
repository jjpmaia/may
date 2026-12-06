"""Fork (jjpmaia/may): dashboard vehicle scope and currency conversion."""

import re
from datetime import date, timedelta

import pytest

from app import db
from app.fork import money
from app.fork.models import fx_rate, vehicle_currency
from app.models import Expense, FuelLog, Vehicle

TODAY = date.today()
RECENT = TODAY.replace(day=1)  # inside the dashboard's six-month window


@pytest.fixture
def fleet(app, test_user):
    test_user.currency = 'EUR'
    db.session.commit()
    peugeot = Vehicle(owner_id=test_user.id, name='Peugeot 406 SW', vehicle_type='car',
                      fuel_type='diesel', is_active=True)
    sienna = Vehicle(owner_id=test_user.id, name='Toyota Sienna', vehicle_type='car',
                     fuel_type='petrol', is_active=False)
    db.session.add_all([peugeot, sienna])
    db.session.commit()
    money.ensure_tables()
    db.session.execute(vehicle_currency.insert().values(vehicle_id=sienna.id, currency='CAD'))
    db.session.add_all([
        FuelLog(vehicle_id=peugeot.id, user_id=test_user.id, date=RECENT, odometer=1000,
                volume=50, price_per_unit=1.6, total_cost=80.0, is_full_tank=True),
        FuelLog(vehicle_id=sienna.id, user_id=test_user.id, date=RECENT, odometer=5000,
                volume=40, price_per_unit=1.5, total_cost=60.0, is_full_tank=True),
        Expense(vehicle_id=sienna.id, user_id=test_user.id, date=RECENT,
                category='maintenance', description='Oil change', cost=100.0),
        Expense(vehicle_id=peugeot.id, user_id=test_user.id, date=RECENT,
                category='maintenance', description='Filters', cost=20.0),
    ])
    db.session.commit()
    return peugeot, sienna


@pytest.fixture
def rates(monkeypatch):
    monkeypatch.setattr(money, 'prefetch_rates', lambda *a, **k: None)
    monkeypatch.setattr(money, 'get_rate',
                        lambda day, base, quote: 1.0 if base == quote else
                        {('CAD', 'EUR'): 0.5}.get((base, quote)))


def amounts(html):
    return re.findall(r'(\d+\.\d{2}) EUR', html)


def dashboard(client, **params):
    return client.get('/dashboard', query_string=params).get_data(as_text=True)


class TestScope:
    def test_active_by_default(self, auth_client, fleet, rates):
        html = dashboard(auth_client)
        assert 'aria-current="page">Active vehicles' in html
        assert '80.00 EUR' in html          # Peugeot fuel only
        assert 'Includes amounts converted' not in html

    def test_all_includes_archived_converted(self, auth_client, fleet, rates):
        html = dashboard(auth_client, vehicles='all')
        assert 'aria-current="page">All vehicles' in html
        assert '110.00 EUR' in html         # fuel: 80 + 60 CAD × 0.5
        assert '70.00 EUR' in html          # expenses: 20 + 100 CAD × 0.5
        assert '180.00 EUR' in html         # total
        assert 'converted from CAD to EUR' in html

    def test_choice_is_remembered(self, auth_client, fleet, rates):
        dashboard(auth_client, vehicles='all')
        assert 'aria-current="page">All vehicles' in dashboard(auth_client)
        dashboard(auth_client, vehicles='active')
        assert 'aria-current="page">Active vehicles' in dashboard(auth_client)

    def test_scope_only_affects_dashboard(self, auth_client, fleet, rates):
        dashboard(auth_client)  # active
        html = auth_client.get('/fuel/').get_data(as_text=True)
        assert 'Toyota Sienna' in html

    def test_recent_activity_labels(self, auth_client, fleet, rates):
        html = dashboard(auth_client, vehicles='all')
        assert '60.00 CAD' in html and '100.00 CAD' in html


class TestConversion:
    def test_charts_corrected(self, auth_client, fleet, rates):
        html = dashboard(auth_client, vehicles='all')
        # Category chart: maintenance 20 + 50, fuel 80 + 30
        assert re.search(r'"Maintenance":\s*70\.0', html)
        assert re.search(r'"Fuel":\s*110\.0', html)
        # Monthly chart: the bucket holding the records carries the converted
        # amounts (fuel 80 + 30, expenses 20 + 50) and no negative bar.
        assert re.search(r'data: \[[^\]]*\b110\.0', html)
        assert re.search(r'data: \[[^\]]*\b70\.0', html)
        assert not re.search(r'data: \[[^\]]*-\d', html)

    def test_missing_rate_reported(self, auth_client, fleet, monkeypatch):
        monkeypatch.setattr(money, 'prefetch_rates', lambda *a, **k: None)
        monkeypatch.setattr(money, 'get_rate', lambda *a: None)
        html = dashboard(auth_client, vehicles='all')
        assert '140.00 EUR' in html         # added unconverted
        assert 'could not be converted' in html

    def test_single_currency_untouched(self, auth_client, fleet, rates):
        peugeot, sienna = fleet
        db.session.execute(vehicle_currency.delete())
        db.session.commit()
        html = dashboard(auth_client, vehicles='all')
        assert '140.00 EUR' in html
        assert 'converted' not in html


class TestPrefetch:
    def test_series_fills_cache_with_previous_fixing(self, app, monkeypatch):
        calls = []

        class Resp:
            def raise_for_status(self):
                pass

            def json(self):
                return {'rates': {'2023-07-14': {'EUR': 0.68}, '2023-07-17': {'EUR': 0.69}}}

        def fake_get(url, params=None, timeout=None):
            calls.append(url)
            return Resp()
        monkeypatch.setattr(money.requests, 'get', fake_get)
        with app.test_request_context():
            sat, mon = date(2023, 7, 15), date(2023, 7, 17)
            money.prefetch_rates('CAD', 'EUR', [sat, mon, mon])
            money.prefetch_rates('CAD', 'EUR', [sat, mon])   # cached: no call
            rows = {r.day: (r.rate, r.rate_day) for r in db.session.execute(fx_rate.select())}
        assert len(calls) == 1 and '2023-07-08..2023-07-17' in calls[0]
        assert rows[sat] == (0.68, date(2023, 7, 14))
        assert rows[mon] == (0.69, mon)

    def test_skips_today_and_same_currency(self, app, monkeypatch):
        monkeypatch.setattr(money.requests, 'get', lambda *a, **k: pytest.fail('no call'))
        with app.test_request_context():
            money.prefetch_rates('CAD', 'EUR', [TODAY, TODAY + timedelta(days=1)])
            money.prefetch_rates('EUR', 'EUR', [date(2020, 1, 1)])
