"""Django settings for the Library System project."""
import os
import sys
from pathlib import Path
from urllib.parse import quote, urlparse, urlunparse

import dj_database_url
from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


def env(name, default=None, required=False):
    value = os.getenv(name, default)
    if required and not value:
        raise ImproperlyConfigured(
            f"Missing {name}. Copy .env.example to .env and set it."
        )
    return value


def database_url():
    """Return DATABASE_URL, using Supabase's direct host while tests run.

    The session pooler can create ``test_<dbname>`` but keeps a session open,
    so Django cannot drop it and ``manage.py test`` exits with an error after
    the tests themselves have passed.
    """
    url = env("DATABASE_URL", required=True)
    if "test" not in sys.argv:
        return url
    parts = urlparse(url)
    user = parts.username or ""
    host = parts.hostname or ""
    if user.startswith("postgres.") and host.endswith("pooler.supabase.com"):
        project_ref = user.split(".", 1)[1]
        query = parts.query or "sslmode=require"
        if "sslmode" not in query:
            query = f"{query}&sslmode=require" if query else "sslmode=require"
        netloc = f"postgres:{quote(parts.password or '', safe='')}@db.{project_ref}.supabase.co:5432"
        return urlunparse((parts.scheme, netloc, parts.path or "/postgres", "", query, ""))
    return url


SECRET_KEY = env("SECRET_KEY", required=True)
# Controlled only by DEBUG in the environment. False uses templates/404.html and templates/500.html.
DEBUG = env("DEBUG", "False").lower() == "true"
ALLOWED_HOSTS = [h.strip() for h in env("ALLOWED_HOSTS", "127.0.0.1,localhost").split(",") if h.strip()]
CSRF_TRUSTED_ORIGINS = [o.strip() for o in env("CSRF_TRUSTED_ORIGINS", "").split(",") if o.strip()]

# Render sets this to the public hostname. Trust it for HTTPS behind the proxy.
RENDER_EXTERNAL_HOSTNAME = os.environ.get("RENDER_EXTERNAL_HOSTNAME", "").strip()
if RENDER_EXTERNAL_HOSTNAME:
    if RENDER_EXTERNAL_HOSTNAME not in ALLOWED_HOSTS:
        ALLOWED_HOSTS.append(RENDER_EXTERNAL_HOSTNAME)
    render_origin = f"https://{RENDER_EXTERNAL_HOSTNAME}"
    if render_origin not in CSRF_TRUSTED_ORIGINS:
        CSRF_TRUSTED_ORIGINS.append(render_origin)
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_SSL_REDIRECT = True

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "accounts",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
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
        "DIRS": [BASE_DIR / "templates"],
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

# PostgreSQL only (local Postgres or Supabase). There is intentionally no SQLite fallback.
# dj_database_url reads DATABASE_URL from the environment and ignores its default,
# so the test-only direct host has to be written back before config() runs.
os.environ["DATABASE_URL"] = database_url()
if not os.environ["DATABASE_URL"].startswith(("postgres://", "postgresql://")):
    raise ImproperlyConfigured("DATABASE_URL must be a PostgreSQL URL (postgres://...).")
DATABASES = {
    "default": dj_database_url.config(
        # 0 so a finished request, and the test runner, release the PostgreSQL
        # session. A pooled Supabase connection left open kept test_postgres
        # locked and `manage.py test` could not drop it.
        conn_max_age=0,
        conn_health_checks=True,
    )
}
DATABASES["default"]["ENGINE"] = "config.postgresql"

AUTH_USER_MODEL = "accounts.User"
AUTHENTICATION_BACKENDS = ["accounts.backends.EmailOrUsernameBackend"]

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 8}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LOGIN_URL = "accounts:login"
LOGIN_REDIRECT_URL = "accounts:dashboard"
LOGOUT_REDIRECT_URL = "accounts:login"

LANGUAGE_CODE = "en-us"
TIME_ZONE = "Asia/Manila"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"
STATIC_ROOT.mkdir(exist_ok=True)
# Serve collected files in production, and app static files when collectstatic has not been run.
WHITENOISE_USE_FINDERS = True
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedStaticFilesStorage"},
}

MEDIA_URL = "media/"
MEDIA_ROOT = BASE_DIR / "media"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Login lockout (BR-03): lock after 5 consecutive failures for 15 minutes.
MAX_FAILED_LOGINS = 5
LOCKOUT_MINUTES = 15
