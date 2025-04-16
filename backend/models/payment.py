# backend/models/payment.py
from datetime import datetime
from backend.models import db


class Payment(db.Model):
    __tablename__ = "payments"

    id = db.Column(db.Integer, primary_key=True)
    appointment_id = db.Column(
        db.Integer,
        db.ForeignKey("appointments.id"),
        nullable=False,
        unique=True,  # one payment record per appointment
    )
    patient_id = db.Column(
        db.Integer,
        db.ForeignKey("patients.id"),
        nullable=False,
    )

    amount = db.Column(db.Integer, nullable=False, default=0)  # store in rupees
    status = db.Column(
        db.String(20),
        nullable=False,
        default="paid",  # for dummy flow we just mark 'paid'
    )  # 'paid', 'pending', 'failed'

    method = db.Column(
        db.String(50),
        nullable=False,
        default="dummy",
    )  # e.g. 'cash', 'upi', 'card', 'dummy'

    created_at = db.Column(
        db.DateTime,
        nullable=False,
        default=datetime.utcnow,
    )
    updated_at = db.Column(
        db.DateTime,
        nullable=False,
        default=datetime.utcnow,
        onupdate=datetime.utcnow,
    )

    # relationships (optional helpers)
    appointment = db.relationship(
        "Appointment",
        backref=db.backref("payment", uselist=False, lazy="joined"),
    )
    patient = db.relationship("Patient", backref="payments")

    def to_dict(self):
        return {
            "id": self.id,
            "appointment_id": self.appointment_id,
            "patient_id": self.patient_id,
            "amount": self.amount,
            "status": self.status,
            "method": self.method,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }
