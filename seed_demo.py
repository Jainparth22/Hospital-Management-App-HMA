"""Demo accounts for a local walkthrough:  DEMO_PASSWORD=... python seed_demo.py"""
import os
import sys
from datetime import datetime, timedelta, timezone

from dotenv import load_dotenv

load_dotenv()

from backend.app import create_app  # noqa: E402
from backend.cache import invalidate_pattern  # noqa: E402
from backend.models import db  # noqa: E402
from backend.models.department import Department  # noqa: E402
from backend.models.doctor import Doctor  # noqa: E402
from backend.models.patient import Patient  # noqa: E402
from backend.models.user import User  # noqa: E402

password = os.getenv("DEMO_PASSWORD", "")
if len(password) < 8:
    sys.exit("Set DEMO_PASSWORD (8+ characters) first.")


def user(username, role):
    if User.query.filter_by(username=username).first():
        return None
    account = User(username=username, email=f"{username}@demo.test", role=role)
    account.set_password(password)
    db.session.add(account)
    db.session.flush()
    return account


with create_app().app_context():
    today = datetime.now(timezone(timedelta(hours=5, minutes=30))).date()
    account = user("demo_doctor", "doctor")
    if account:
        department = Department.query.filter_by(name="Cardiology").first()
        doctor = Doctor(user_id=account.id, full_name="Demo Doctor", specialization="Cardiology",
                        department_id=department.id if department else None)
        db.session.add(doctor)
    doctor = Doctor.query.join(User).filter(User.username == "demo_doctor").first() or doctor
    doctor.set_availability([{"date": (today + timedelta(days=n)).isoformat(),
                              "slots": ["09:00-12:00", "14:00-17:00"]} for n in range(1, 8)])
    account = user("demo_patient", "patient")
    if account:
        db.session.add(Patient(user_id=account.id, full_name="Demo Patient",
                               contact_number="9000000000"))
    db.session.commit()
    invalidate_pattern("*")
    print("Demo accounts ready: demo_doctor, demo_patient")
