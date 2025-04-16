# backend/models/treatment.py
from . import db
from sqlalchemy.orm import relationship
from datetime import datetime

class Treatment(db.Model):
    __tablename__ = "treatments"
    id = db.Column(db.Integer, primary_key=True)
    appointment_id = db.Column(db.Integer, db.ForeignKey("appointments.id"), nullable=False, unique=True)
    diagnosis = db.Column(db.Text, nullable=True)
    prescription = db.Column(db.Text, nullable=True)  # can store as text or JSON
    notes = db.Column(db.Text, nullable=True)
    next_visit_suggested = db.Column(db.Date, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    appointment = relationship("Appointment", back_populates="treatment")

    def __repr__(self):
        return f"<Treatment Appt:{self.appointment_id}>"
