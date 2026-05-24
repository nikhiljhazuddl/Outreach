"""WSGI entry point for gunicorn / production HTTP serving."""
import os

from django.core.wsgi import get_wsgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "linkedin.django_settings")

application = get_wsgi_application()
