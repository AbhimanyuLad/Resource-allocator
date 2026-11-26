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

# ---------------------------------------------------------------------------
# ASGI / Channels
# ---------------------------------------------------------------------------
ASGI_APPLICATION = "resource_exchange.asgi.application"

# The demo runs in a single process. Swap this for channels-redis if the
# project is ever scaled to multiple workers.
CHANNEL_LAYERS = {
    "default": {
        "BACKEND": "channels.layers.InMemoryChannelLayer",
    },
}

# ---------------------------------------------------------------------------
# Resource Exchange simulation
# ---------------------------------------------------------------------------
EXCHANGE_TELEMETRY_INTERVAL_MS = env_int("EXCHANGE_TELEMETRY_INTERVAL_MS", 500)
EXCHANGE_TELEMETRY_SAMPLE_SECONDS = env_int("EXCHANGE_TELEMETRY_SAMPLE_SECONDS", 1)
EXCHANGE_ENABLE_TRACEMALLOC = env_bool("EXCHANGE_ENABLE_TRACEMALLOC", True)
EXCHANGE_BOOK_DEPTH = env_int("EXCHANGE_BOOK_DEPTH", 12)
EXCHANGE_HEAP_VIEW_LIMIT = env_int("EXCHANGE_HEAP_VIEW_LIMIT", 15)

# Live-vs-lab routing. Files above either threshold are sent to the Data Lab.
EXCHANGE_LIVE_ROW_LIMIT = env_int("EXCHANGE_LIVE_ROW_LIMIT", 5000)
EXCHANGE_LIVE_FILE_SIZE_MB = env_int("EXCHANGE_LIVE_FILE_SIZE_MB", 2)

# Data Lab
EXCHANGE_LAB_MAX_ORDERS = env_int("EXCHANGE_LAB_MAX_ORDERS", 250000)
EXCHANGE_LAB_MAX_UPLOAD_MB = env_int("EXCHANGE_LAB_MAX_UPLOAD_MB", 50)
EXCHANGE_LAB_JOB_TTL_MINUTES = env_int("EXCHANGE_LAB_JOB_TTL_MINUTES", 60)
EXCHANGE_LAB_MAX_JOBS = env_int("EXCHANGE_LAB_MAX_JOBS", 5)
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
