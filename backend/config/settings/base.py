"""Base Django settings shared across development, test, and production."""

from __future__ import annotations

import os
from pathlib import Path
from urllib.parse import unquote, urlparse

BASE_DIR = Path(__file__).resolve().parent.parent.parent


def env_bool(name: str, default: bool = False) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def env_list(name: str, default: list[str] | None = None) -> list[str]:
    raw = os.environ.get(name, "")
    if not raw.strip():
        return list(default or [])
    return [item.strip() for item in raw.split(",") if item.strip()]


def parse_database_url(url: str) -> dict[str, object]:
    parsed = urlparse(url)
    engine_map = {
        "postgis": "django.contrib.gis.db.backends.postgis",
        "postgres": "django.contrib.gis.db.backends.postgis",
        "postgresql": "django.contrib.gis.db.backends.postgis",
    }
    engine = engine_map.get(parsed.scheme)
    if engine is None:
        raise ValueError(f"Unsupported DATABASE_URL scheme: {parsed.scheme!r}")

    connect_timeout = int(os.environ.get("DB_CONNECT_TIMEOUT", "5"))
    statement_timeout_ms = int(os.environ.get("DB_STATEMENT_TIMEOUT_MS", "10000"))
    lock_timeout_ms = int(os.environ.get("DB_LOCK_TIMEOUT_MS", "5000"))
    idle_tx_timeout_ms = int(os.environ.get("DB_IDLE_TX_TIMEOUT_MS", "15000"))
    pgbouncer_mode = env_bool("DB_PGBOUNCER_MODE", default=False)

    db_options = {
        "connect_timeout": connect_timeout,
        "options": (
            f"-c statement_timeout={statement_timeout_ms} "
            f"-c lock_timeout={lock_timeout_ms} "
            f"-c idle_in_transaction_session_timeout={idle_tx_timeout_ms}"
        ),
    }

    return {
        "ENGINE": engine,
        "NAME": unquote(parsed.path.lstrip("/")),
        "USER": unquote(parsed.username or ""),
        "PASSWORD": unquote(parsed.password or ""),
        "HOST": parsed.hostname or "localhost",
        "PORT": str(parsed.port or 5432),
        # When running behind PgBouncer transaction pooling, keep CONN_MAX_AGE=0
        # and disable server-side cursors so connections recycle safely.
        "CONN_MAX_AGE": 0 if pgbouncer_mode else int(os.environ.get("DB_CONN_MAX_AGE", "60")),
        "CONN_HEALTH_CHECKS": True,
        "DISABLE_SERVER_SIDE_CURSORS": pgbouncer_mode,
        "OPTIONS": db_options,
    }


SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "")
DEBUG = env_bool("DEBUG", default=False)
ALLOWED_HOSTS = env_list("ALLOWED_HOSTS", default=["localhost", "127.0.0.1"])

DEFAULT_PILOT_CITY = os.environ.get("DEFAULT_PILOT_CITY", "yaounde")
APP_VERSION = "0.1.0"
ENABLE_API_DOCS = env_bool("ENABLE_API_DOCS", default=False)
COOKIE_SECURE = env_bool("COOKIE_SECURE", default=True)
EXPOSE_REPLICA_ID = env_bool("EXPOSE_REPLICA_ID", default=False)
METRICS_TOKEN = os.environ.get("METRICS_TOKEN", "")

# Explicit request body ceiling aligned with reverse proxy (1 MB).
DATA_UPLOAD_MAX_MEMORY_SIZE = 1024 * 1024
FILE_UPLOAD_MAX_MEMORY_SIZE = 1024 * 1024

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.gis",
    # Third-party
    "rest_framework",
    "drf_spectacular",
    "corsheaders",
    "procrastinate.contrib.django",
    # Domain apps (see docs/ARCHITECTURE.md)
    "apps.core",
    "apps.cities",
    "apps.accounts",
    "apps.donors",
    "apps.requests",
    "apps.matching",
    "apps.notifications",
]

MIDDLEWARE = [
    "apps.core.middleware.CorrelationIdMiddleware",
    "apps.core.middleware.RequestMetricsMiddleware",
    "apps.core.middleware.MaxBodySizeMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.locale.LocaleMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

DATABASE_URL = os.environ.get(
    "DATABASE_URL",
    "postgis://metsie_maya:metsie_maya@db:5432/metsie_maya",
)
DATABASES = {
    "default": parse_database_url(DATABASE_URL),
}

PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.Argon2PasswordHasher",
    "django.contrib.auth.hashers.PBKDF2PasswordHasher",
]

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
        "OPTIONS": {"min_length": 12},
    },
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "fr"
LANGUAGES = [
    ("fr", "Français"),
    ("en", "English"),
]
TIME_ZONE = os.environ.get("APP_TIMEZONE", "Africa/Douala")
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

CORS_ALLOWED_ORIGINS = env_list("CORS_ALLOWED_ORIGINS")
CORS_ALLOW_CREDENTIALS = True
CSRF_TRUSTED_ORIGINS = env_list("CSRF_TRUSTED_ORIGINS")

SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_SECURE = COOKIE_SECURE
CSRF_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SECURE = COOKIE_SECURE
X_FRAME_OPTIONS = "DENY"
SECURE_CONTENT_TYPE_NOSNIFF = True


def parse_encryption_keys() -> dict[str, str]:
    """Parse versioned AES-256-GCM keys from FIELD_ENCRYPTION_KEY_<VER> env vars."""
    keys: dict[str, str] = {}
    prefix = "FIELD_ENCRYPTION_KEY_"
    for name, value in os.environ.items():
        if not name.startswith(prefix) or name == "FIELD_ENCRYPTION_KEY_VERSION":
            continue
        version = name[len(prefix) :].lower()
        if version and value.strip():
            keys[version] = value.strip()
    return keys


AUTH_USER_MODEL = "accounts.User"

REST_FRAMEWORK = {
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "DEFAULT_RENDERER_CLASSES": [
        "rest_framework.renderers.JSONRenderer",
    ],
    "DEFAULT_PARSER_CLASSES": [
        "rest_framework.parsers.JSONParser",
    ],
    "DEFAULT_PAGINATION_CLASS": "apps.core.pagination.DefaultCursorPagination",
    "PAGE_SIZE": 25,
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "apps.accounts.authentication.JWTAuthentication",
    ],
    "EXCEPTION_HANDLER": "apps.core.exceptions.api_exception_handler",
}

SPECTACULAR_SETTINGS = {
    "TITLE": "Metsié-Maya API",
    "DESCRIPTION": (
        "Bilingual (FR/EN) blood donor network API connecting verified hospitals in Cameroon "
        "with compatible nearby donors."
    ),
    "VERSION": APP_VERSION,
    "SERVE_INCLUDE_SCHEMA": False,
    "OAS_VERSION": "3.1.0",
    "ENUM_NAME_OVERRIDES": {
        "LocaleEnum": "apps.accounts.models.LocaleChoice",
        "HospitalStatusEnum": "apps.cities.models.HospitalStatus",
        "RequestStatusEnum": "apps.requests.models.RequestStatus",
        "PledgeStatusEnum": "apps.requests.models.PledgeStatus",
        "RequiredBloodGroupEnum": "apps.requests.models.RequiredBloodGroup",
        "WaveStatusEnum": "apps.matching.models.WaveStatus",
        "MatchModeEnum": "apps.matching.models.MatchMode",
        "AlertChannelEnum": "apps.matching.models.AlertChannel",
        "DeliveryStatusEnum": "apps.matching.models.DeliveryStatus",
        "AlertResponseEnum": "apps.matching.models.AlertResponse",
    },
}

# Auth, JWT, OTP, MFA, and rotating refresh token settings.
JWT_SIGNING_KEY = os.environ.get("JWT_SIGNING_KEY") or SECRET_KEY
JWT_ACCESS_TTL_SECONDS = int(os.environ.get("JWT_ACCESS_TTL_SECONDS", "900"))
MFA_CHALLENGE_TTL_SECONDS = int(os.environ.get("MFA_CHALLENGE_TTL_SECONDS", "300"))
FAMILY_SUBMIT_TTL_SECONDS = int(os.environ.get("FAMILY_SUBMIT_TTL_SECONDS", "900"))
REFRESH_TOKEN_TTL_DAYS = int(os.environ.get("REFRESH_TOKEN_TTL_DAYS", "14"))
REFRESH_GRACE_WINDOW_SECONDS = int(os.environ.get("REFRESH_GRACE_WINDOW_SECONDS", "15"))
REFRESH_COOKIE_NAME = os.environ.get("REFRESH_COOKIE_NAME", "mm_refresh")
OTP_TTL_SECONDS = int(os.environ.get("OTP_TTL_SECONDS", "300"))
OTP_MAX_ATTEMPTS = int(os.environ.get("OTP_MAX_ATTEMPTS", "5"))

# Field-level AES-256-GCM encryption & HMAC blind indexing.
FIELD_ENCRYPTION_KEY_VERSION = os.environ.get("FIELD_ENCRYPTION_KEY_VERSION", "v1").lower()
FIELD_ENCRYPTION_KEYS = parse_encryption_keys()
BLIND_INDEX_PEPPER = os.environ.get("BLIND_INDEX_PEPPER", "")

# Notification provider settings.
PUBLIC_APP_URL = os.environ.get("PUBLIC_APP_URL", "https://metsie-maya.cm").rstrip("/")
SMS_PROVIDER = os.environ.get("SMS_PROVIDER", "console")
PUSH_PROVIDER = os.environ.get("PUSH_PROVIDER", "console")
NOTIFICATION_CONNECT_TIMEOUT_SECONDS = float(
    os.environ.get("NOTIFICATION_CONNECT_TIMEOUT_SECONDS", "3.0")
)
NOTIFICATION_READ_TIMEOUT_SECONDS = float(
    os.environ.get("NOTIFICATION_READ_TIMEOUT_SECONDS", "8.0")
)
NOTIFICATION_MAX_RETRIES = int(os.environ.get("NOTIFICATION_MAX_RETRIES", "3"))

# Production SMS gateway seams (configured strictly via environment variables).
AFRICASTALKING_USERNAME = os.environ.get("AFRICASTALKING_USERNAME", "")
AFRICASTALKING_API_KEY = os.environ.get("AFRICASTALKING_API_KEY", "")
AFRICASTALKING_SENDER_ID = os.environ.get("AFRICASTALKING_SENDER_ID", "")
AFRICASTALKING_SANDBOX = env_bool("AFRICASTALKING_SANDBOX", default=False)

TWILIO_ACCOUNT_SID = os.environ.get("TWILIO_ACCOUNT_SID", "")
TWILIO_AUTH_TOKEN = os.environ.get("TWILIO_AUTH_TOKEN", "")
TWILIO_FROM_NUMBER = os.environ.get("TWILIO_FROM_NUMBER", "")

ORANGE_CM_CLIENT_ID = os.environ.get("ORANGE_CM_CLIENT_ID", "")
ORANGE_CM_CLIENT_SECRET = os.environ.get("ORANGE_CM_CLIENT_SECRET", "")
ORANGE_CM_SENDER_ADDRESS = os.environ.get("ORANGE_CM_SENDER_ADDRESS", "")
ORANGE_CM_SENDER_NAME = os.environ.get("ORANGE_CM_SENDER_NAME", "Metsie-Maya")

VAPID_PUBLIC_KEY = os.environ.get("VAPID_PUBLIC_KEY", "")
VAPID_PRIVATE_KEY = os.environ.get("VAPID_PRIVATE_KEY", "")
VAPID_ADMIN_EMAIL = os.environ.get("VAPID_ADMIN_EMAIL", "")

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "filters": {
        "correlation_id": {
            "()": "apps.core.logging.CorrelationIdFilter",
        },
    },
    "formatters": {
        "json": {
            "()": "pythonjsonlogger.json.JsonFormatter",
            "format": "%(asctime)s %(levelname)s %(name)s %(correlation_id)s %(message)s",
        },
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "formatter": "json",
            "filters": ["correlation_id"],
        },
    },
    "root": {
        "handlers": ["console"],
        "level": os.environ.get("LOG_LEVEL", "INFO"),
    },
}
