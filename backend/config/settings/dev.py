"""Development settings for local Docker Compose and debugging."""

import os

from .base import *  # noqa: F403

DEBUG = True
SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY") or "dev-insecure-secret-key-change-me"
ALLOWED_HOSTS = _env_list("ALLOWED_HOSTS", default=["localhost", "127.0.0.1", "api"])  # noqa: F405
CORS_ALLOWED_ORIGINS = _env_list(  # noqa: F405
    "CORS_ALLOWED_ORIGINS",
    default=["http://localhost:5173", "http://localhost:8080"],
)
CSRF_TRUSTED_ORIGINS = _env_list(  # noqa: F405
    "CSRF_TRUSTED_ORIGINS",
    default=["http://localhost:5173", "http://localhost:8080"],
)
ENABLE_API_DOCS = _env_bool("ENABLE_API_DOCS", default=True)  # noqa: F405
COOKIE_SECURE = _env_bool("COOKIE_SECURE", default=False)  # noqa: F405
SESSION_COOKIE_SECURE = COOKIE_SECURE
CSRF_COOKIE_SECURE = COOKIE_SECURE
