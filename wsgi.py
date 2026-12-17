"""WSGI entry point for Waitress / PythonAnywhere / other WSGI hosts.

On a hosted platform, configure ADMIN_KEY, SECRET_KEY, PUBLIC_BASE_URL and
(optionally) COOKIE_SECURE as environment variables in the host's WSGI
configuration, then point the WSGI file at ``wsgi.application``.
"""

from app import create_app

application = create_app()
