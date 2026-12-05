"""Fork (jjpmaia/may) test hooks, loaded by pytest before tests/conftest.py.

Upstream's tests for the old single-page "Quick Fuel Entry" screen request
GET /fuel/quick, which the fork now answers with its quick fill-up screen.
For those tests only, switch the fork screen off so they keep checking the
upstream screen, which is still served (POSTs, and GET with ?legacy=1).
"""

import pytest

UPSTREAM_QUICK_TESTS = (
    'tests/test_fuel.py::TestFuelQuick::',
    'tests/test_quick_fuel_prices.py::',
)


@pytest.fixture(autouse=True)
def _fork_legacy_quick_screen(request):
    if request.node.nodeid.startswith(UPSTREAM_QUICK_TESTS):
        app = request.getfixturevalue('app')
        app.config['FORK_QUICK_FILL'] = False
    yield
