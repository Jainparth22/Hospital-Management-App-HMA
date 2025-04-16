# backend/config.py
import os
import secrets
from datetime import timedelta
from celery.schedules import crontab

basedir = os.path.abspath(os.path.dirname(__file__))

# Load .env if present (for local development)
try:
    from dotenv import load_dotenv
    load_dotenv(os.path.join(os.path.dirname(basedir), ".env"))
except ImportError:
    pass

# Fallbacks for broker/backends so both Flask app and Celery worker share the same defaults
DEFAULT_REDIS_URL = os.environ.get("REDIS_URL", "redis://localhost:6379/0")
DEFAULT_CELERY_BROKER = os.environ.get("CELERY_BROKER_URL", DEFAULT_REDIS_URL)
DEFAULT_CELERY_RESULT = os.environ.get("CELERY_RESULT_BACKEND", DEFAULT_CELERY_BROKER)


def _secret(name):
    """A secret written in public code is not a secret: generate one if unset."""
    value = os.environ.get(name)
    if value:
        return value
    print(f"[config] {name} is not set; using a random value (sessions end on restart)")
    return secrets.token_hex(32)


class Config:
    # Flask / SQLAlchemy
    SECRET_KEY = _secret("SECRET_KEY")
    SQLALCHEMY_DATABASE_URI = os.environ.get(
        "DATABASE_URL",
        f"sqlite:///{os.path.join(basedir, 'hms.db')}"
    )
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    # Redis / Celery
    REDIS_URL = DEFAULT_REDIS_URL
    CACHE_TYPE = os.environ.get("CACHE_TYPE", "RedisCache")

    # Admin account: used only when no admin exists yet.
    ADMIN_USERNAME = os.environ.get("ADMIN_USERNAME", "admin")
    ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD")

    # The server decides the price. Payment is simulated.
    CONSULTATION_FEE = int(os.environ.get("CONSULTATION_FEE", 500))

    # Notifications are sent only when configured; otherwise reports are just files.
    MAIL_SERVER = os.environ.get("MAIL_SERVER", "")
    MAIL_PORT = int(os.environ.get("MAIL_PORT", 587))
    MAIL_USE_TLS = os.environ.get("MAIL_USE_TLS", "true").lower() == "true"
    MAIL_USERNAME = os.environ.get("MAIL_USERNAME", "")
    MAIL_PASSWORD = os.environ.get("MAIL_PASSWORD", "")
    MAIL_DEFAULT_SENDER = os.environ.get("MAIL_DEFAULT_SENDER", "")
    GCHAT_WEBHOOK_URL = os.environ.get("GCHAT_WEBHOOK_URL", "")
    CELERY_BROKER_URL = DEFAULT_CELERY_BROKER
    CELERY_RESULT_BACKEND = DEFAULT_CELERY_RESULT

    # JWT
    JWT_SECRET_KEY = _secret("JWT_SECRET_KEY")
    JWT_ACCESS_TOKEN_EXPIRES = timedelta(
        seconds=int(os.environ.get("JWT_EXPIRES_SECONDS", 3600))
    )

    # Celery Beat Schedule (using crontab for accurate scheduling)
    CELERY_BEAT_SCHEDULE = {
        # Daily reminder at 08:00 IST — check who has appointments today
        "daily-reminder": {
            "task": "backend.tasks.daily_reminder",
            "schedule": crontab(hour=8, minute=0),
            "args": ()
        },
        # Prune stale doctor availability every night at 03:00 IST
        "prune-doctor-availability": {
            "task": "backend.tasks.prune_doctor_availability",
            "schedule": crontab(hour=3, minute=0),
            "args": (7,)
        },
        # Monthly activity report on the 1st of every month at 04:00 IST
        "monthly-report-scheduled": {
            "task": "backend.tasks.monthly_report",
            "schedule": crontab(day_of_month=1, hour=4, minute=0),
            "args": (None, None)
        },
    }


# Legacy compat: module-level CELERY dict for any code that reads it directly
CELERY = {
    "broker_url": Config.CELERY_BROKER_URL,
    "result_backend": Config.CELERY_RESULT_BACKEND,
    "beat_schedule": Config.CELERY_BEAT_SCHEDULE,
}
