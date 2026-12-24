"""Production settings enforcing strict secrets, HTTPS cookies, and disabled default docs."""

from django.core.exceptions import ImproperlyConfigured

from .base import *  # noqa: F403
from .base import SECRET_KEY, env_bool

DEBUG = False

if not SECRET_KEY or SECRET_KEY.startswith(("change-me", "dev-insecure")):
    raise ImproperlyConfigured("DJANGO_SECRET_KEY must be set to a strong secret in production.")

COOKIE_SECURE = True
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
EXPOSE_REPLICA_ID = False
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_HSTS_SECONDS = 31536000
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_HSTS_PRELOAD = True
SECURE_REFERRER_POLICY = "strict-origin-when-cross-origin"
ENABLE_API_DOCS = env_bool("ENABLE_API_DOCS", default=False)
