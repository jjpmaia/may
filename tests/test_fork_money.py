"""Fork (jjpmaia/may): per-entry currency / volume unit and vehicle currency."""

from datetime import date

import pytest

from app import db
from app.fork import money
from app.fork.models import entry_money, fx_rate, vehicle_currency
from app.models import Expense, FuelLog, User, Vehicle

US_GAL = 3.785411784


@pytest.fixture
def eur_user(app, test_user):
    test_user.currency = 'EUR'
    test_user.volume_unit = 'L'
    test_user.distance_unit = 'km'
    db.session.commit()
    return test_user


@pytest.fixture
def sienna(app, eur_user):
    v = Vehicle(owner_id=eur_user.id, name='Toyota Sienna', vehicle_type='car',
                fuel_type='petrol', is_active=False)
    db.session.add(v)
    db.session.commit()
    money.ensure_tables()
    db.session.execute(vehicle_currency.insert().values(vehicle_id=v.id, currency='CAD'))
    db.session.commit()
    return v


@pytest.fixture
def peugeot(app, eur_user):
    v = Vehicle(owner_id=eur_user.id, name='Peugeot 406 SW', vehicle_type='car',
                fuel_type='diesel', is_active=True)
    db.session.add(v)
    db.session.commit()
    return v


@pytest.fixture
def fx(monkeypatch):
    """Fixed ECB rates; records the lookups."""
    rates = {('USD', 'CAD'): 1.3069, ('USD', 'EUR'): 0.89, ('CAD', 'EUR'): 0.68}
    calls = []

    def fake(day, base, quote):
        calls.append((day, base, quote))
        return 1.0 if base == quote else rates.get((base, quote))
    monkeypatch.setattr(money, 'get_rate', fake)
    return calls


def fuel_form(vehicle, **kw):
    data = {'vehicle_id': vehicle.id, 'date': '2023-07-15', 'odometer': '154320',
            'volume': '12.4', 'price_per_unit': '3.59', 'total_cost': '44.52',
            'is_full_tank': 'on', 'fork_currency': 'USD', 'fork_volume_unit': 'us_gal'}
    data.update(kw)
    return {k: v for k, v in data.items() if v is not None}


def entry(kind, record_id):
    return db.session.execute(entry_money.select().where(
        entry_money.c.kind == kind, entry_money.c.record_id == record_id)).first()


class TestFuelConversion:
    def test_usd_gallons_saved_in_cad_litres(self, auth_client, sienna, fx):
        resp = auth_client.post('/fuel/new', data=fuel_form(sienna), follow_redirects=True)
        assert resp.status_code == 200
        log = FuelLog.query.filter_by(vehicle_id=sienna.id).one()
        assert log.volume == pytest.approx(12.4 * US_GAL, abs=0.001)
        assert log.price_per_unit == pytest.approx(3.59 * 1.3069 / US_GAL, abs=0.0001)
        assert log.total_cost == pytest.approx(44.52 * 1.3069, abs=0.01)
        row = entry('fuel', log.id)
        assert (row.currency, row.base_currency, row.volume_unit) == ('USD', 'CAD', 'us_gal')
        assert (row.volume, row.price_per_unit, row.total) == (12.4, 3.59, 44.52)
        assert row.rate == 1.3069 and row.rate_source == 'ecb'
        assert row.rate_date == date(2023, 7, 15)
        assert fx == [(date(2023, 7, 15), 'USD', 'CAD')]

    def test_consumption_still_in_litres(self, auth_client, sienna, fx):
        auth_client.post('/fuel/new', data=fuel_form(sienna, odometer='1000', volume='10'))
        auth_client.post('/fuel/new', data=fuel_form(sienna, odometer='1400', volume='10',
                                                     date='2023-07-20'))
        logs = FuelLog.query.filter_by(vehicle_id=sienna.id).order_by(FuelLog.odometer).all()
        assert logs[1].volume == pytest.approx(37.854, abs=0.001)

    def test_manual_rate_overrides_ecb(self, auth_client, sienna, fx):
        auth_client.post('/fuel/new', data=fuel_form(sienna, fork_rate='1,40'))
        log = FuelLog.query.filter_by(vehicle_id=sienna.id).one()
        assert log.total_cost == pytest.approx(44.52 * 1.4, abs=0.01)
        assert entry('fuel', log.id).rate_source == 'manual'
        assert fx == []

    def test_rejects_bad_manual_rate(self, auth_client, sienna, fx):
        auth_client.post('/fuel/new', data=fuel_form(sienna, fork_rate='-2'))
        assert FuelLog.query.filter_by(vehicle_id=sienna.id).count() == 0

    def test_missing_rate_blocks_save(self, auth_client, sienna, monkeypatch):
        monkeypatch.setattr(money, 'get_rate', lambda *a: None)
        resp = auth_client.post('/fuel/new', data=fuel_form(sienna), follow_redirects=True)
        assert FuelLog.query.filter_by(vehicle_id=sienna.id).count() == 0
        assert 'exchange rate' in resp.get_data(as_text=True)

    def test_same_currency_and_unit_untouched(self, auth_client, peugeot, fx):
        auth_client.post('/fuel/new', data=fuel_form(peugeot, fork_currency='EUR',
                                                     fork_volume_unit='L'))
        log = FuelLog.query.filter_by(vehicle_id=peugeot.id).one()
        assert (log.volume, log.price_per_unit, log.total_cost) == (12.4, 3.59, 44.52)
        assert entry('fuel', log.id) is None

    def test_unit_only_conversion(self, auth_client, peugeot, fx):
        auth_client.post('/fuel/new', data=fuel_form(peugeot, fork_currency='EUR',
                                                     fork_volume_unit='gal', volume='10',
                                                     price_per_unit='6.80', total_cost='68'))
        log = FuelLog.query.filter_by(vehicle_id=peugeot.id).one()
        assert log.volume == pytest.approx(45.461, abs=0.001)
        assert log.price_per_unit == pytest.approx(6.80 / 4.54609, abs=0.0001)
        assert log.total_cost == 68
        row = entry('fuel', log.id)
        assert row.rate == 1.0 and row.rate_source == 'same' and row.volume_unit == 'gal'

    def test_requests_without_currency_field_untouched(self, auth_client, sienna, fx):
        data = fuel_form(sienna)
        del data['fork_currency'], data['fork_volume_unit']
        auth_client.post('/fuel/new', data=data)
        log = FuelLog.query.filter_by(vehicle_id=sienna.id).one()
        assert log.total_cost == 44.52 and entry('fuel', log.id) is None

    def test_edit_with_original_values_is_stable(self, auth_client, sienna, fx):
        auth_client.post('/fuel/new', data=fuel_form(sienna))
        log = FuelLog.query.filter_by(vehicle_id=sienna.id).one()
        before = (log.volume, log.price_per_unit, log.total_cost)
        auth_client.post(f'/fuel/{log.id}/edit', data=fuel_form(sienna))
        db.session.refresh(log)
        assert (log.volume, log.price_per_unit, log.total_cost) == before
        assert entry('fuel', log.id).total == 44.52

    def test_edit_posting_stored_values_never_converts_twice(self, auth_client, sienna, fx):
        auth_client.post('/fuel/new', data=fuel_form(sienna))
        log = FuelLog.query.filter_by(vehicle_id=sienna.id).one()
        stored = (log.volume, log.price_per_unit, log.total_cost)
        # A form whose script failed: converted numbers, original currency.
        auth_client.post(f'/fuel/{log.id}/edit', data=fuel_form(
            sienna, volume=str(stored[0]), price_per_unit=str(stored[1]),
            total_cost=str(stored[2])))
        db.session.refresh(log)
        assert log.total_cost == pytest.approx(stored[2], abs=0.001)
        assert entry('fuel', log.id).total == 44.52

    def test_edit_back_to_vehicle_currency_drops_original(self, auth_client, sienna, fx):
        auth_client.post('/fuel/new', data=fuel_form(sienna))
        log = FuelLog.query.filter_by(vehicle_id=sienna.id).one()
        auth_client.post(f'/fuel/{log.id}/edit', data=fuel_form(
            sienna, fork_currency='CAD', fork_volume_unit='L', volume='40',
            price_per_unit='1.50', total_cost='60'))
        db.session.refresh(log)
        assert (log.volume, log.total_cost) == (40, 60)
        assert entry('fuel', log.id) is None

    def test_list_shows_vehicle_currency_and_original(self, auth_client, sienna, peugeot, fx):
        auth_client.post('/fuel/new', data=fuel_form(sienna))
        auth_client.post('/fuel/new', data=fuel_form(peugeot, fork_currency='EUR',
                                                     fork_volume_unit='L', odometer='5000'))
        html = auth_client.get('/fuel/').get_data(as_text=True)
        assert '58.18 CAD' in html
        assert '44.52 USD · 0.948 USD/L' in html
        assert '44.52 EUR' in html

    def test_delete_removes_original(self, auth_client, sienna, fx):
        auth_client.post('/fuel/new', data=fuel_form(sienna))
        log = FuelLog.query.filter_by(vehicle_id=sienna.id).one()
        log_id = log.id
        db.session.delete(log)
        db.session.commit()
        assert entry('fuel', log_id) is None


class TestExpenseConversion:
    def form(self, vehicle, **kw):
        data = {'vehicle_id': vehicle.id, 'date': '2023-08-02', 'category': 'maintenance',
                'description': 'Oil change', 'cost': '89.99', 'fork_currency': 'USD'}
        data.update(kw)
        return data

    def test_usd_expense_saved_in_cad(self, auth_client, sienna, fx):
        auth_client.post('/expenses/new', data=self.form(sienna))
        exp = Expense.query.filter_by(vehicle_id=sienna.id).one()
        assert exp.cost == pytest.approx(89.99 * 1.3069, abs=0.01)
        row = entry('expense', exp.id)
        assert (row.currency, row.total, row.base_currency) == ('USD', 89.99, 'CAD')

    def test_vehicle_currency_expense_untouched(self, auth_client, sienna, fx):
        auth_client.post('/expenses/new', data=self.form(sienna, fork_currency='CAD',
                                                         description='Insurance'))
        exp = Expense.query.filter_by(vehicle_id=sienna.id).one()
        assert exp.cost == 89.99 and entry('expense', exp.id) is None

    def test_edit_is_stable_and_listed(self, auth_client, sienna, fx):
        auth_client.post('/expenses/new', data=self.form(sienna))
        exp = Expense.query.filter_by(vehicle_id=sienna.id).one()
        auth_client.post(f'/expenses/{exp.id}/edit', data=self.form(sienna))
        db.session.refresh(exp)
        assert exp.cost == pytest.approx(117.61, abs=0.01)
        html = auth_client.get('/expenses/').get_data(as_text=True)
        assert '117.61 CAD' in html and '89.99 USD' in html


class TestVehicleCurrency:
    def test_set_on_edit(self, auth_client, peugeot):
        auth_client.post(f'/vehicles/{peugeot.id}/edit', data={
            'name': peugeot.name, 'vehicle_type': 'car', 'fuel_type': 'diesel',
            'is_active': 'on', 'fork_currency': 'GBP'})
        assert money.currency_of(db.session.get(Vehicle, peugeot.id)) == 'GBP'

    def test_back_to_account_currency_removes_row(self, auth_client, sienna):
        auth_client.post(f'/vehicles/{sienna.id}/edit', data={
            'name': sienna.name, 'vehicle_type': 'car', 'fuel_type': 'petrol',
            'fork_currency': 'EUR'})
        rows = db.session.execute(vehicle_currency.select()).all()
        assert rows == []

    def test_set_on_create(self, auth_client, eur_user):
        auth_client.post('/vehicles/new', data={
            'name': 'Nissan X-Trail', 'vehicle_type': 'car', 'fuel_type': 'diesel',
            'fork_currency': 'AUD'})
        v = Vehicle.query.filter_by(name='Nissan X-Trail').one()
        assert money.currency_of(v) == 'AUD'

    def test_default_is_owner_currency(self, app, peugeot):
        with app.test_request_context():
            assert money.currency_of(peugeot) == 'EUR'

    def test_vehicle_page_labelled_in_its_currency(self, auth_client, sienna, eur_user):
        html = auth_client.get(f'/vehicles/{sienna.id}').get_data(as_text=True)
        assert 'CAD' in html
        db.session.expire_all()
        assert db.session.get(User, eur_user.id).currency == 'EUR'  # never persisted

    def test_statistics_page_labelled_in_its_currency(self, auth_client, sienna, eur_user):
        db.session.add(Expense(vehicle_id=sienna.id, user_id=eur_user.id, date=date.today(),
                               category='other', description='Wash', cost=20))
        db.session.commit()
        html =auth_client.get(f'/vehicles/{sienna.id}/statistics').get_data(as_text=True)
        assert 'CAD' in html
        db.session.expire_all()
        assert db.session.get(User, eur_user.id).currency == 'EUR'  # never persisted

    def test_form_shows_currency(self, auth_client, sienna):
        html = auth_client.get(f'/vehicles/{sienna.id}/edit').get_data(as_text=True)
        assert 'name="fork_currency"' in html
        assert '<option value="CAD" selected>' in html


class TestRates:
    def test_api_fetches_and_caches_past_days(self, auth_client, app, monkeypatch):
        calls = []

        class Resp:
            def raise_for_status(self):
                pass

            def json(self):
                return {'amount': 1.0, 'base': 'USD', 'date': '2023-07-14',
                        'rates': {'CAD': 1.3069}}

        def fake_get(url, params=None, timeout=None):
            calls.append((url, params))
            return Resp()
        monkeypatch.setattr(money.requests, 'get', fake_get)
        for _ in range(2):
            data = auth_client.get('/fork/money/api/fx?date=2023-07-15&from=usd&to=CAD').get_json()
            assert data == {'ok': True, 'rate': 1.3069, 'date': '2023-07-15',
                            'from': 'USD', 'to': 'CAD'}
        assert len(calls) == 1
        assert calls[0][0].endswith('/2023-07-15')
        row = db.session.execute(fx_rate.select()).one()
        assert row.rate_day == date(2023, 7, 14)

    def test_same_currency_and_unsupported(self, app):
        with app.test_request_context():
            assert money.get_rate(date(2023, 1, 1), 'CAD', 'CAD') == 1.0
            assert money.get_rate(date(2023, 1, 1), 'ARS', 'EUR') is None

    def test_network_failure(self, app, monkeypatch):
        import requests

        def boom(*a, **k):
            raise requests.ConnectionError('offline')
        monkeypatch.setattr(money.requests, 'get', boom)
        with app.test_request_context():
            assert money.get_rate(date(2023, 1, 2), 'USD', 'CAD') is None

    def test_bad_request(self, auth_client):
        assert auth_client.get('/fork/money/api/fx?from=US&to=CAD').status_code == 400
        assert auth_client.get('/fork/money/api/fx?date=x&from=USD&to=CAD').status_code == 400


class TestQuickFillCurrency:
    def test_quick_fill_uses_vehicle_currency(self, auth_client, peugeot, app):
        money.ensure_tables()
        db.session.execute(vehicle_currency.insert().values(vehicle_id=peugeot.id, currency='GBP'))
        db.session.commit()
        html = auth_client.get('/fuel/quick').get_data(as_text=True)
        assert '"currency_symbol": "\\u00a3"' in html or '"currency_symbol": "£"' in html
