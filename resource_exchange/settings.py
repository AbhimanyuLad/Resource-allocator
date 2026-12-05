"""
Django settings for the Resource Exchange project.

All environment-specific values live in `.env`. The checked-in
`.env.example` documents every key.
"""

import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent

load_dotenv(BASE_DIR / ".env")


def env_bool(name: str, default: bool = False) -> bool:
    return os.getenv(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


def env_int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, str(default)))
    except (TypeError, ValueError):
        return default


# ---------------------------------------------------------------------------
# Core
# ---------------------------------------------------------------------------
SECRET_KEY = os.getenv("DJANGO_SECRET_KEY")
if not SECRET_KEY:
    raise RuntimeError(
        "DJANGO_SECRET_KEY is not set. Copy .env.example to .env and fill it in."
    )

DEBUG = env_bool("DJANGO_DEBUG", False)

ALLOWED_HOSTS = [
    host.strip()
    for host in os.getenv("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",")
    if host.strip()
]

# ---------------------------------------------------------------------------
# Applications
# ---------------------------------------------------------------------------
INSTALLED_APPS = [
    "daphne",
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.humanize",
    "channels",
    "exchange.apps.ExchangeConfig",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "resource_exchange.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.template.context_processors.csrf",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "resource_exchange.context_processors.asset_version",
            ],
        },
    },
]

WSGI_APPLICATION = "resource_exchange.wsgi.application"

# ---------------------------------------------------------------------------
# Database
# ---------------------------------------------------------------------------
DATABASES = {
    "default": {
        "ENGINE": os.getenv("DB_ENGINE", "django.db.backends.mysql"),
        "NAME": os.getenv("DB_NAME", "resource_exchange"),
        "USER": os.getenv("DB_USER", "root"),
        "PASSWORD": os.getenv("DB_PASSWORD", ""),
        "HOST": os.getenv("DB_HOST", "localhost"),
        "PORT": os.getenv("DB_PORT", "3306"),
    }
}

# ---------------------------------------------------------------------------
# Authentication
# ---------------------------------------------------------------------------
AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.CommonPasswordValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.NumericPasswordValidator",
    },
]

# ---------------------------------------------------------------------------
# Internationalisation
# ---------------------------------------------------------------------------
LANGUAGE_CODE = "en-us"
TIME_ZONE = os.getenv("DJANGO_TIME_ZONE", "UTC")
USE_I18N = True
USE_TZ = True

# ---------------------------------------------------------------------------
# Static files
# ---------------------------------------------------------------------------
STATIC_URL = "static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"

# Cache-busting token for the frontend modules. Bump this after editing JS or
# CSS so an open browser does not keep using an older player.
ASSET_VERSION = os.getenv("ASSET_VERSION", "20261205-2")

# ---------------------------------------------------------------------------
# ASGI / Channels
# ---------------------------------------------------------------------------
ASGI_APPLICATION = "resource_exchange.asgi.application"

# One Daphne process for the demo. The session progress socket does not need
# cross-process fan-out; a shared channel layer would be the next step if the
# app were scaled out.
CHANNEL_LAYERS = {
    "default": {
        "BACKEND": "channels.layers.InMemoryChannelLayer",
    },
}

# ---------------------------------------------------------------------------
# Media (uploaded and generated session workbooks, timeline files, analysis)
# ---------------------------------------------------------------------------
MEDIA_URL = "media/"
MEDIA_ROOT = BASE_DIR / "media"

# ---------------------------------------------------------------------------
# Sessions
# ---------------------------------------------------------------------------
# Each session owns a directory under media/sessions/<id>/ containing the
# source workbook, timeline.jsonl, and analysis.json.
EXCHANGE_SESSION_DIR = Path(
    os.getenv("EXCHANGE_SESSION_DIR", str(MEDIA_ROOT / "sessions"))
)
EXCHANGE_SESSION_MAX_ORDERS = env_int("EXCHANGE_SESSION_MAX_ORDERS", 250000)
EXCHANGE_SESSION_MAX_UPLOAD_MB = env_int("EXCHANGE_SESSION_MAX_UPLOAD_MB", 50)
EXCHANGE_SESSION_BATCH_SIZE = env_int("EXCHANGE_SESSION_BATCH_SIZE", 1000)

# Test-only switch: process the session inline instead of in a worker thread.
EXCHANGE_SESSION_SYNC = env_bool("EXCHANGE_SESSION_SYNC", False)
EXCHANGE_ENABLE_TRACEMALLOC = env_bool("EXCHANGE_ENABLE_TRACEMALLOC", True)

# ---------------------------------------------------------------------------
# Order generator (/tool)
# ---------------------------------------------------------------------------
EXCHANGE_LAB_MAX_ORDERS = env_int("EXCHANGE_LAB_MAX_ORDERS", 250000)
EXCHANGE_LAB_JOB_TTL_MINUTES = env_int("EXCHANGE_LAB_JOB_TTL_MINUTES", 60)
EXCHANGE_LAB_MAX_JOBS = env_int("EXCHANGE_LAB_MAX_JOBS", 5)

# Market Map aggregation
EXCHANGE_MARKET_BUCKETS = env_int("EXCHANGE_MARKET_BUCKETS", 120)
EXCHANGE_MARKET_PRICE_BINS = env_int("EXCHANGE_MARKET_PRICE_BINS", 28)

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
        },
    },
    "root": {
        "handlers": ["console"],
        "level": "INFO",
    },
    "loggers": {
        "exchange": {
            "handlers": ["console"],
            "level": "INFO",
            "propagate": False,
        },
    },
}
