"""Fork-only additions for jjpmaia/may.

Everything the fork adds hangs off ``init_app`` so that upstream files only
need a single call site (in ``app/__init__.py``). Keeping the fork's code in
its own package is what keeps upstream merges clean; see FORK.md.
"""

from app.fork.i18n import ft


def init_app(app):
    """Wire the fork's additions into the Flask app.

    Must be called *before* upstream registers ``add_security_headers``:
    Flask runs ``after_request`` hooks in reverse registration order, so a
    hook registered earlier runs later and has the final say on a header.
    """
    import os
    from app.fork.osm import DEFAULT_OVERPASS_URL

    app.jinja_env.globals['ft'] = ft

    # Create the fork tables at the start of a request, while the session
    # holds no pending changes, rather than in the middle of one.
    from app.fork.models import ensure_tables

    @app.before_request
    def _fork_tables():
        try:
            ensure_tables()
        except Exception:  # never block a request over this; retried next time
            app.logger.exception('Could not create fork tables')
    # Overpass server for the nearby-station lookup; override with the
    # FORK_OVERPASS_URL environment variable to use another mirror.
    app.config.setdefault('FORK_OVERPASS_URL',
                          os.environ.get('FORK_OVERPASS_URL') or DEFAULT_OVERPASS_URL)
    # Exchange-rate API (Frankfurter, ECB rates); FORK_FX_URL overrides it.
    if os.environ.get('FORK_DGEG_URL'):
        app.config.setdefault('FORK_DGEG_URL', os.environ['FORK_DGEG_URL'])
    if os.environ.get('FORK_FX_URL'):
        app.config.setdefault('FORK_FX_URL', os.environ['FORK_FX_URL'])

    _init_quick_fill(app)
    _init_manifest_shortcuts(app)
    _init_money(app)

    from app.fork import dashboard
    dashboard.init_app(app)

    from app.fork import trips
    trips.init_app(app)

    from app.fork import pt
    pt.init_app(app)

    @app.after_request
    def allow_same_origin_geolocation(response):
        # Upstream sends ``geolocation=()``, which disables the browser's
        # Geolocation API outright. The station map ("use my location") and
        # the quick fill-up screen need it on our own origin only.
        policy = response.headers.get('Permissions-Policy')
        if policy:
            response.headers['Permissions-Policy'] = policy.replace(
                'geolocation=()', 'geolocation=(self)'
            )
        return response


def _init_quick_fill(app):
    """Quick fill-up screen: blueprint, permissions and the /fuel/quick swap."""
    from flask import current_app, request

    from app import csrf
    from app.fork import quick_fill
    from app.fork.models import register_cleanup
    from app.permissions import ENDPOINT_SCOPES

    app.register_blueprint(quick_fill.bp)
    # Offline-queued fill-ups outlive the CSRF token; the endpoint checks
    # Origin and requires a JSON body instead (see quick_fill._same_origin).
    csrf.exempt(quick_fill.api_fill_up)
    # Writes under the fork blueprint count as fuel writes for role checks;
    # unmapped endpoints would otherwise be refused for restricted roles.
    ENDPOINT_SCOPES['fork.api_fill_up'] = 'fuel'

    register_cleanup()

    # Every "Quick Fuel Entry" link upstream points at fuel.quick. Serve the
    # new screen for GET; POSTs (and ?legacy=1) still reach upstream's view.
    upstream_quick = app.view_functions.get('fuel.quick')
    if upstream_quick is None:
        return

    def quick_entry(*args, **kwargs):
        if (request.method == 'GET' and not request.args.get('legacy')
                and current_app.config.get('FORK_QUICK_FILL', True)):
            return quick_fill.quick_fill()
        return upstream_quick(*args, **kwargs)

    quick_entry.__name__ = upstream_quick.__name__
    app.view_functions['fuel.quick'] = quick_entry


def _init_manifest_shortcuts(app):
    """Add app-icon shortcuts to the PWA manifest, in the user's language.

    Serves upstream's static manifest with a ``shortcuts`` list appended,
    instead of editing the static file (which would conflict on merges).
    """
    import json
    import os

    from flask import Response, request, url_for

    path = os.path.join(app.static_folder, 'manifest.json')

    @app.before_request
    def manifest_with_shortcuts():
        if request.path != '/static/manifest.json':
            return None
        try:
            with open(path, encoding='utf-8') as fh:
                manifest = json.load(fh)
        except (OSError, ValueError):
            return None  # fall back to the plain static file
        icon = [{'src': '/static/icons/icon-96x96.png', 'sizes': '96x96', 'type': 'image/png'}]
        manifest['shortcuts'] = [
            {'name': ft('Quick fill-up'), 'short_name': ft('Quick fill-up'),
             'url': url_for('fuel.quick'), 'icons': icon},
            {'name': ft('Classic fill-up'), 'short_name': ft('Classic fill-up'),
             'url': url_for('fuel.new'), 'icons': icon},
            {'name': ft('Start/End trip'), 'short_name': ft('Trip'),
             'url': url_for('fork_trips.quick'), 'icons': icon},
        ]
        resp = Response(json.dumps(manifest, ensure_ascii=False, indent=2),
                        mimetype='application/manifest+json')
        resp.headers['Cache-Control'] = 'no-cache'
        return resp


def _init_money(app):
    """Per-entry currency / volume unit and per-vehicle currency."""
    from app.fork import money

    app.register_blueprint(money.bp)
    money.register_entry_listeners()
    app.before_request(money.convert_entry_form)
    app.before_request(money.capture_vehicle_currency)
    app.before_request(money.label_vehicle_page)
    app.after_request(money.save_vehicle_currency)
    app.jinja_env.globals.update(
        fork_currency_of=money.currency_of,
        fork_entry_note=money.entry_note,
        fork_money_form=money.form_context,
        fork_currency_choices=money.currency_choices,
    )
