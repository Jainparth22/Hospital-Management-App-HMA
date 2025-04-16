# backend/init_db.py

import secrets

from backend.models import db

# Import models so SQLAlchemy knows about all tables
from backend.models.user import User
from backend.models.department import Department
from backend.models.doctor import Doctor
from backend.models.patient import Patient
from backend.models.appointment import Appointment
from backend.models.treatment import Treatment


# -------------- Department Seeder --------------

def seed_departments():
    """
    Create/update default departments.
    - If a department exists -> update description
    - If it doesn't -> create it
    - Does NOT delete any existing departments
    """
    department_data = [
        ("Cardiology",  "Heart and vascular department"),
        ("Neurology",   "Brain and nervous system department"),
        ("Orthopedics", "Bones, joints and spine department"),
        ("Dermatology", "Skin, hair and nails department"),
        ("Psychiatry",  "Mental health and behavioral department"),
        ("Pediatrics",  "Child health department"),
    ]

    existing = {d.name: d for d in Department.query.all()}

    changed = False
    for name, description in department_data:
        if name in existing:
            dept = existing[name]
            if dept.description != description:
                dept.description = description
                changed = True
        else:
            dept = Department(name=name, description=description)
            db.session.add(dept)
            changed = True

    if changed:
        db.session.commit()
        print("[init_db] Departments synced.")
    else:
        print("[init_db] Departments already up-to-date.")


# -------------- Admin Sync (username + password only) --------------

def ensure_admin_user(admin_username: str, admin_password: str | None):
    """Create the admin once. An existing admin is never overwritten."""
    if User.query.filter_by(role="admin").first():
        return
    generated = not admin_password
    admin_password = admin_password or secrets.token_urlsafe(12)
    admin = User(username=admin_username, role="admin")
    admin.set_password(admin_password)
    db.session.add(admin)
    db.session.commit()
    print(f"[init_db] Admin created -> username: {admin_username}")
    if generated:
        print(f"[init_db] ADMIN_PASSWORD was not set. Generated password: {admin_password}")


# -------------- Public entrypoint --------------

def init_database(app, admin_username: str = "admin", admin_password: str | None = None):
    """
    Call this from create_app(app).
    - Creates tables if not present
    - Seeds departments (idempotent)
    - Syncs admin username + password (idempotent)
    """
    from flask import current_app

    # Use the provided app, not a new one
    with app.app_context():
        db.create_all()
        seed_departments()
        ensure_admin_user(admin_username, admin_password)
        print("[init_db] Database initialization complete.")
