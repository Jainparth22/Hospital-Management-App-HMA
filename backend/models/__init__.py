# backend/models/__init__.py
from flask_sqlalchemy import SQLAlchemy
db = SQLAlchemy()

# import backend.models so SQLAlchemy maps them
from backend.models.user import User  # noqa: F401
from backend.models.doctor import Doctor  # noqa: F401
from backend.models.patient import Patient  # noqa: F401
from backend.models.department import Department  # noqa: F401
from backend.models.appointment import Appointment  # noqa: F401
from backend.models.treatment import Treatment  # noqa: F401
from backend.models.payment import Payment  # noqa: F401