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
    app.jinja_env.globals['ft'] = ft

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
