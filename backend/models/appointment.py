# backend/models/appointment.py
from . import db
from sqlalchemy.orm import relationship
from datetime import datetime

class Appointment(db.Model):
    __tablename__ = "appointments"
    id = db.Column(db.Integer, primary_key=True)
    doctor_id = db.Column(db.Integer, db.ForeignKey("doctors.id"), nullable=False)
    patient_id = db.Column(db.Integer, db.ForeignKey("patients.id"), nullable=False)
    duration_minutes = db.Column(
        db.Integer, 
        nullable=False, 
        default=30, 
        server_default=db.text('30')
    )
    # store date and start_time as separate columns for easier queries
    date = db.Column(db.Date, nullable=False)
    time = db.Column(db.Time, nullable=False)  # start time of slot
    status = db.Column(db.String(20), nullable=False, default="booked")  # booked/completed/cancelled

    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    doctor = relationship("Doctor", back_populates="appointments")
    patient = relationship("Patient", back_populates="appointments")
    treatment = relationship("Treatment", back_populates="appointment", uselist=False, cascade="all, delete-orphan")

    __table_args__ = (
        # Only live appointments occupy a slot: a cancelled one can be booked again.
        db.Index('uq_doctor_date_time', 'doctor_id', 'date', 'time', unique=True,
                 sqlite_where=db.text("status != 'cancelled'"),
                 postgresql_where=db.text("status != 'cancelled'")),
    )

    def __repr__(self):
        return f"<Appointment Dr:{self.doctor_id} Pt:{self.patient_id} {self.date} {self.time} - {self.status}>"
