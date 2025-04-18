# backend/celery_app.py

import os
from celery import Celery
from celery.schedules import crontab

# sensible defaults (can be overridden by env vars or Flask config)
DEFAULT_BROKER = os.environ.get(
    "CELERY_BROKER_URL",
    os.environ.get("REDIS_URL", "redis://localhost:6379/0")
)
DEFAULT_BACKEND = os.environ.get("CELERY_RESULT_BACKEND", DEFAULT_BROKER)

# tasks module(s) to ensure are imported by workers at startup
DEFAULT_INCLUDES = ["backend.tasks"]


def make_celery(flask_app):
    """
    Create and return a Celery object tied to the provided Flask app.

    This will:
      - use CELERY_BROKER_URL / CELERY_RESULT_BACKEND from Flask config if present,
      - include backend.tasks so the worker registers your tasks,
      - wrap tasks so they run inside Flask app context.
    """
    broker = flask_app.config.get("CELERY_BROKER_URL", DEFAULT_BROKER)
    backend = flask_app.config.get("CELERY_RESULT_BACKEND", DEFAULT_BACKEND)

    celery = Celery(
        flask_app.import_name,
        broker=broker,
        backend=backend,
        include=DEFAULT_INCLUDES,
    )

    # copy over any Celery-related config from Flask app (pick only simple keys)
    # If you prefer to manage Celery config inside a single dict in Flask config,
    # put it under app.config["CELERY"] as a dict and it will be merged below.
    conf_from_app = {}

    # support older-style single dict
    if isinstance(flask_app.config.get("CELERY"), dict):
        conf_from_app.update(flask_app.config["CELERY"])

    # copy top-level known keys (common pattern)
    for key in (
        "task_serializer",
        "accept_content",
        "result_serializer",
        "timezone",
        "enable_utc",
    ):
        if key in flask_app.config:
            conf_from_app[key] = flask_app.config[key]

    # default Celery config (IST)
    default_conf = {
        "task_serializer": "json",
        "accept_content": ["json"],
        "result_serializer": "json",
        # Use Indian Standard Time everywhere
        "timezone": "Asia/Kolkata",
        # We want local-time based scheduling semantics
        "enable_utc": False,
    }

    # merge flask config (conf_from_app overrides defaults)
    merged = {**default_conf, **conf_from_app}
    celery.conf.update(merged)

    # ensure tasks defined in DEFAULT_INCLUDES are imported when the worker starts
    celery.conf.setdefault("imports", DEFAULT_INCLUDES)

    # Wrap Celery tasks so they run within Flask app context
    class ContextTask(celery.Task):
        def __call__(self, *args, **kwargs):
            with flask_app.app_context():
                return self.run(*args, **kwargs)

    celery.Task = ContextTask
    return celery


# -------------------------------------------------------------------
# Module-level celery: plain instance that CLI can import without
# a Flask app. This lets:
#   celery -A backend.celery_app:celery worker
#   celery -A backend.celery_app:celery beat
# work properly.
# -------------------------------------------------------------------
celery = Celery(
    "hms",
    broker=DEFAULT_BROKER,
    backend=DEFAULT_BACKEND,
    include=DEFAULT_INCLUDES,
)

# sensible defaults for standalone celery instance (MUST MATCH ABOVE)
celery.conf.update({
    "task_serializer": "json",
    "accept_content": ["json"],
    "result_serializer": "json",
    # Global timezone for workers & beat (IST)
    "timezone": "Asia/Kolkata",
    "enable_utc": False,
    # ensure imports for task registration
    "imports": DEFAULT_INCLUDES,
})

# --- add scheduled jobs (Celery Beat) ---
# keep existing beat_schedule if present
celery.conf.beat_schedule = getattr(celery.conf, "beat_schedule", {})

# NOTE: With timezone="Asia/Kolkata" and enable_utc=False,
# these crontabs are interpreted in IST.

# prune availability once daily at 03:00 IST (keep 7 days)
celery.conf.beat_schedule.update({
    "prune-doctor-availability-daily": {
        "task": "backend.tasks.prune_doctor_availability",
        "schedule": crontab(hour=3, minute=0),
        "args": (7,),
    },
    # Daily reminder at 08:00 IST — sends appointment reminders for today
    "daily-reminder-morning": {
        "task": "backend.tasks.daily_reminder",
        "schedule": crontab(hour=8, minute=0),
        "args": (),
    },
    # Monthly report on 1st of every month at 04:00 IST
    "monthly-report-monthly": {
        "task": "backend.tasks.monthly_report",
        "schedule": crontab(minute=0, hour=4, day_of_month="1"),
        "args": (None, None),
    },
})


# Wrap Celery tasks so they run within Flask app context for the module-level celery
class _ContextTask(celery.Task):
    def __call__(self, *args, **kwargs):
        # lazy import of create_app to avoid circular import at module import time
        try:
            from backend.app import create_app
            app = create_app()
            with app.app_context():
                return self.run(*args, **kwargs)
        except Exception:
            # fallback: run without app context if creating app fails
            return self.run(*args, **kwargs)


celery.Task = _ContextTask

# Ensure backend.tasks module is imported into this process so the module-level
# celery instance has the task definitions available for interactive use.
# Worker processes will still import via the 'include' parameter when they start.
try:
    import importlib
    importlib.import_module("backend.tasks")
except Exception:
    # avoid breaking app import if tasks can't be imported for some reason
    # (e.g., missing DB or circular import during startup)
    pass
