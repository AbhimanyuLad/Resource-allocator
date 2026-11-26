"""
WSGI config for the Resource Exchange project.
"""

import os

from django.core.wsgi import get_wsgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "resource_exchange.settings")

application = get_wsgi_application()
