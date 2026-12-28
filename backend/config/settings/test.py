"""Test settings for pytest-django runs."""

import base64
import os

from .base import *  # noqa: F403
from .base import FIELD_ENCRYPTION_KEYS as _BASE_ENCRYPTION_KEYS

DEBUG = False
SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY") or "test-only-secret-key-not-for-prod"
JWT_SIGNING_KEY = os.environ.get("JWT_SIGNING_KEY") or SECRET_KEY
ALLOWED_HOSTS = ["*"]
COOKIE_SECURE = False
SESSION_COOKIE_SECURE = False
CSRF_COOKIE_SECURE = False
ENABLE_API_DOCS = True
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]

_TEST_KEY_V1 = base64.b64encode(b"test-only-metsie-maya-key-v1-001").decode("ascii")
_TEST_PEPPER = base64.b64encode(b"test-only-metsie-maya-pepper-001").decode("ascii")

FIELD_ENCRYPTION_KEYS = dict(_BASE_ENCRYPTION_KEYS)
_v1 = FIELD_ENCRYPTION_KEYS.get("v1", "")
if not _v1 or _v1.startswith("replace-with-"):
    FIELD_ENCRYPTION_KEYS["v1"] = _TEST_KEY_V1

_env_pepper = os.environ.get("BLIND_INDEX_PEPPER", "")
BLIND_INDEX_PEPPER = (
    _TEST_PEPPER if (not _env_pepper or _env_pepper.startswith("replace-with-")) else _env_pepper
)

SMS_PROVIDER = "memory"
PUSH_PROVIDER = "memory"
NOTIFICATION_MAX_RETRIES = 2
PUBLIC_APP_URL = "https://test.metsie-maya.cm"
