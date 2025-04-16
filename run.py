"""
run.py — Entry point for the Hospital Management System

Usage:
    python run.py                          # dev server on port 5000
    flask --app run:app run --port 5000    # Flask CLI alternative
    gunicorn -w 4 "run:app"                # Production (gunicorn)

Celery (in separate terminals):
    celery -A backend.celery_app.celery worker --loglevel=info
    celery -A backend.celery_app.celery beat --loglevel=info
"""

import os
from backend.app import create_app

app = create_app()

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    # Debug mode lets a visitor run code through the debugger, so it is opt-in.
    debug = os.environ.get("FLASK_DEBUG", "false").lower() == "true"
    host = os.environ.get("HOST", "127.0.0.1")
    app.run(debug=debug, host=host, port=port)
