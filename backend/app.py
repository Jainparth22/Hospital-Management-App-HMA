# backend/app.py
from flask import Flask, jsonify
from backend.models import db
from backend.utils import role_required


def create_app(config_overrides=None):
  """
  App factory for the Hospital Management System backend.
  Serves frontend from backend/static/index.html via app.send_static_file,
  initializes DB, cache, JWT/auth and registers blueprints.
  """
  app = Flask(
      __name__,
      instance_relative_config=False,
      static_folder="static",      # backend/static
      static_url_path="/static",   # served at /static/...
  )

  # Load configuration (must be import-string)
  app.config.from_object("backend.config.Config")
  app.config.update(config_overrides or {})

  # Initialize DB (SQLAlchemy)
  db.init_app(app)

  # ----------------------------------
  # Initialize cache BEFORE blueprints
  # ----------------------------------
  from backend.cache import init_cache
  init_cache(app)

  # ----------------------------------
  # Auth (JWT) - initialize and register blueprint
  # ----------------------------------
  from backend.auth import auth_bp, jwt as jwt_ext
  jwt_ext.init_app(app)
  app.register_blueprint(auth_bp)

  # ----------------------------------
  # Admin blueprint
  # ----------------------------------
  from backend.admin import admin_bp
  app.register_blueprint(admin_bp)

  # ----------------------------------
  # Doctor blueprint
  # ----------------------------------
  from backend.doctor import doctor_bp
  app.register_blueprint(doctor_bp)

  # ----------------------------------
  # Patient blueprint
  # ----------------------------------
  from backend.patient import patient_bp
  app.register_blueprint(patient_bp)

  # ----------------------------------
  # DB init / seeding (NEW)
  # ----------------------------------
  from backend.init_db import init_database
  # Creates the admin only if there is none; never overwrites one.
  init_database(
      app,
      admin_username=app.config["ADMIN_USERNAME"],
      admin_password=app.config["ADMIN_PASSWORD"],
  )

  # ----------------------------------
  # Health check endpoint
  # ----------------------------------
  @app.route("/health")
  def health():
      return jsonify({"status": "ok"})

  # ----------------------------------
  # Counts endpoint
  # ----------------------------------
  @app.route("/counts")
  @role_required("admin")
  def counts():
      from backend.models.user import User
      from backend.models.doctor import Doctor
      from backend.models.patient import Patient
      from backend.models.appointment import Appointment

      return jsonify({
          "users": User.query.count(),
          "doctors": Doctor.query.count(),
          "patients": Patient.query.count(),
          "appointments": Appointment.query.count(),
      })

  # ----------------------------------
  # Serve frontend Single Page App
  # ----------------------------------
  @app.route("/")
  def spa_index():
      # Serves backend/static/index.html
      return app.send_static_file("index.html")

  # ----------------------------------
  # Service Worker (PWA)
  # ----------------------------------
  @app.route("/sw.js")
  def service_worker():
      # File is backend/static/sw.js
      return app.send_static_file("sw.js")

  return app


if __name__ == "__main__":
  app = create_app()
  # For production, use gunicorn/uwsgi, this is dev only
  app.run(host="127.0.0.1", port=5000)
