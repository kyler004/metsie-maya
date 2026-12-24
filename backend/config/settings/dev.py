"""Development settings for local Docker Compose and debugging."""

import base64
import os

from .base import *  # noqa: F403
from .base import FIELD_ENCRYPTION_KEYS as _BASE_ENCRYPTION_KEYS
from .base import env_bool, env_list

DEBUG = True
SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY") or "dev-insecure-secret-key-change-me"
JWT_SIGNING_KEY = os.environ.get("JWT_SIGNING_KEY") or SECRET_KEY
ALLOWED_HOSTS = env_list("ALLOWED_HOSTS", default=["localhost", "127.0.0.1", "api"])
CORS_ALLOWED_ORIGINS = env_list(
    "CORS_ALLOWED_ORIGINS",
    default=["http://localhost:5173", "http://localhost:8080"],
)
CSRF_TRUSTED_ORIGINS = env_list(
    "CSRF_TRUSTED_ORIGINS",
    default=["http://localhost:5173", "http://localhost:8080"],
)
ENABLE_API_DOCS = env_bool("ENABLE_API_DOCS", default=True)
COOKIE_SECURE = env_bool("COOKIE_SECURE", default=False)
SESSION_COOKIE_SECURE = COOKIE_SECURE
CSRF_COOKIE_SECURE = COOKIE_SECURE

# Dev-only deterministic 32-byte base64 fallbacks when env vars are unset or placeholders.
_DEV_KEY_V1 = base64.b64encode(b"dev-only-metsie-maya-key-v1-0001").decode("ascii")
_DEV_PEPPER = base64.b64encode(b"dev-only-metsie-maya-pepper-0001").decode("ascii")

FIELD_ENCRYPTION_KEYS = dict(_BASE_ENCRYPTION_KEYS)
_v1 = FIELD_ENCRYPTION_KEYS.get("v1", "")
if not _v1 or _v1.startswith("replace-with-"):
    FIELD_ENCRYPTION_KEYS["v1"] = _DEV_KEY_V1

_env_pepper = os.environ.get("BLIND_INDEX_PEPPER", "")
BLIND_INDEX_PEPPER = (
    _DEV_PEPPER if (not _env_pepper or _env_pepper.startswith("replace-with-")) else _env_pepper
)

SMS_PROVIDER = os.environ.get("SMS_PROVIDER", "console")
