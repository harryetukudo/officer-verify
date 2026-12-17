"""Settings. Everything deployment-specific comes from environment variables."""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def env(name, default=None):
    return os.environ.get(name, default)


def env_bool(name, default=False):
    return env(name, str(default)).lower() in ("1", "true", "yes", "on")


DEBUG = env_bool("DEBUG", False)
SECRET_KEY = env("SECRET_KEY") or ("dev-only-insecure-key" if DEBUG else None)
if not SECRET_KEY:
    raise RuntimeError("Set SECRET_KEY (or DEBUG=1 for local development).")
ALLOWED_HOSTS = env("ALLOWED_HOSTS", "localhost,127.0.0.1").split(",")

INSTALLED_APPS = [
    "accounts.apps.SecureAdminConfig",  # django.contrib.admin, behind two-step login
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django_otp",
    "django_otp.plugins.otp_totp",
    "django_otp.plugins.otp_static",
    "accounts.apps.AccountsConfig",
    "audit",
    "registry",
    "public",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django_otp.middleware.OTPMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
TEMPLATES = [{
    "BACKEND": "django.template.backends.django.DjangoTemplates",
    "DIRS": [],
    "APP_DIRS": True,
    "OPTIONS": {"context_processors": [
        "django.template.context_processors.request",
        "django.contrib.auth.context_processors.auth",
        "django.contrib.messages.context_processors.messages",
        "public.context.site",
    ]},
}]
WSGI_APPLICATION = "config.wsgi.application"

if env("POSTGRES_DB"):
    DATABASES = {"default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": env("POSTGRES_DB"),
        "USER": env("POSTGRES_USER", "postgres"),
        "PASSWORD": env("POSTGRES_PASSWORD", ""),
        "HOST": env("POSTGRES_HOST", "localhost"),
        "PORT": env("POSTGRES_PORT", "5432"),
    }}
else:  # local development only
    DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": BASE_DIR / "db.sqlite3"}}

# Use Redis in production so rate limits are shared across servers.
if env("REDIS_URL"):
    CACHES = {"default": {"BACKEND": "django.core.cache.backends.redis.RedisCache", "LOCATION": env("REDIS_URL")}}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 12}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en"
TIME_ZONE = "Africa/Lagos"
USE_I18N = True
USE_TZ = True
STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Security
SESSION_COOKIE_AGE = 60 * 60 * 4          # admin sessions expire after 4 hours
SESSION_EXPIRE_AT_BROWSER_CLOSE = True
SESSION_COOKIE_HTTPONLY = True
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = "DENY"
if not DEBUG:
    SECURE_SSL_REDIRECT = env_bool("SECURE_SSL_REDIRECT", True)
    SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = True
    SECURE_HSTS_SECONDS = 60 * 60 * 24 * 365
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
TRUST_X_FORWARDED_FOR = env_bool("TRUST_X_FORWARDED_FOR", False)
ADMIN_URL = env("ADMIN_URL", "staff-admin/")

# ---- Platform settings ----
AUTHORITY_NAME = env("AUTHORITY_NAME", "State Police Command (pilot)")
CONTROL_ROOM_PHONE = env("CONTROL_ROOM_PHONE", "0700-000-0000")
USSD_CODE = env("USSD_CODE", "*000#")
SMS_NUMBER = env("SMS_NUMBER", "00000")
PUBLIC_BASE_URL = env("PUBLIC_BASE_URL", "http://localhost:8000")
IS_PROTOTYPE = env_bool("IS_PROTOTYPE", True)

# Open policy question for the police authority: off until they decide.
PUBLIC_SHOW_PHOTO = env_bool("PUBLIC_SHOW_PHOTO", False)

QR_TOKEN_MAX_DAYS = int(env("QR_TOKEN_MAX_DAYS", "730"))
GATEWAY_SHARED_SECRET = env("GATEWAY_SHARED_SECRET", "")
IDENTIFIER_HASH_SALT = env("IDENTIFIER_HASH_SALT", SECRET_KEY)
LOOKUP_LOG_RETENTION_DAYS = int(env("LOOKUP_LOG_RETENTION_DAYS", "90"))

# Two-step login for staff (authenticator app + one-time backup codes)
OTP_TOTP_ISSUER = f"{AUTHORITY_NAME} register"
TWO_FACTOR_PENDING_SECONDS = 300   # time allowed between password and code
TWO_FACTOR_BACKUP_CODES = 10

# (max requests, window in seconds) per requester (hashed IP or phone number)
RATE_LIMITS = {
    "lookup_web": (20, 600),
    "lookup_api": (20, 600),
    "lookup_qr": (30, 600),
    "lookup_sms": (10, 3600),
    "lookup_ussd": (10, 3600),
    "report_submit": (5, 3600),
    "report_status": (20, 600),
    "admin_login": (10, 900),
}
