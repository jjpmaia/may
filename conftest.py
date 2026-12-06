"""Fork (jjpmaia/may) test hooks, loaded by pytest before tests/conftest.py.

Dashboard: the fork shows active vehicles by default. Upstream tests that
check dashboard totals for a vehicle they archive along the way (a vehicle
form posted without ``is_active``) get the upstream "all vehicles" view.

Upstream's tests for the old single-page "Quick Fuel Entry" screen request
GET /fuel/quick, which the fork now answers with its quick fill-up screen.
For those tests only, switch the fork screen off so they keep checking the
upstream screen, which is still served (POSTs, and GET with ?legacy=1).
"""

import pytest

UPSTREAM_ALL_VEHICLES_DASHBOARD_TESTS = (
    'tests/test_starting_odometer.py::test_saved_baseline_updates_vehicle_and_dashboard',
)

UPSTREAM_QUICK_TESTS = (
    'tests/test_fuel.py::TestFuelQuick::',
    'tests/test_quick_fuel_prices.py::',
)


@pytest.fixture(autouse=True)
def _fork_upstream_test_compat(request):
    if request.node.nodeid.startswith(UPSTREAM_QUICK_TESTS):
        app = request.getfixturevalue('app')
        app.config['FORK_QUICK_FILL'] = False
    if request.node.nodeid.startswith(UPSTREAM_ALL_VEHICLES_DASHBOARD_TESTS):
        app = request.getfixturevalue('app')
        app.config['FORK_DASHBOARD_DEFAULT'] = 'all'
    yield
