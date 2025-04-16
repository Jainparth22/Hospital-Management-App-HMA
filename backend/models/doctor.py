# backend/models/doctor.py
from . import db
from sqlalchemy.orm import relationship
from datetime import datetime
import json

class Doctor(db.Model):
    __tablename__ = "doctors"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, unique=True)
    full_name = db.Column(db.String(200), nullable=True)
    specialization = db.Column(db.String(120), nullable=True)
    bio = db.Column(db.Text, nullable=True)
    # department FK
    department_id = db.Column(db.Integer, db.ForeignKey("departments.id"), nullable=True)

    # Availability stored as JSON string: [{"date":"2025-09-20","slots":["08:00-09:00","09:00-10:00"]}, ...]
    availability = db.Column(db.Text, nullable=True, default="[]")

    user = relationship("User", back_populates="doctor")
    department = relationship("Department", back_populates="doctors")
    appointments = relationship("Appointment", back_populates="doctor", cascade="all, delete-orphan")

    # --- helpers --------------------------------------------------------
    @staticmethod
    def _slot_start_minutes(slot_str):
        """
        Return minutes-from-midnight for the slot's start (works for "HH:MM" and "HH:MM-HH:MM").
        Malformed values return a large number so they sort last.
        """
        try:
            s = slot_str.strip()
            if "-" in s:
                s = s.split("-", 1)[0].strip()
            t = datetime.strptime(s, "%H:%M")
            return t.hour * 60 + t.minute
        except Exception:
            return 24 * 60 + 1

    @staticmethod
    def _normalize_slot_string(raw):
        """
        Trust the incoming raw string but strip whitespace.
        Do not attempt to fully validate here — controllers already validate — but keep format consistent.
        """
        if not isinstance(raw, str):
            return None
        return raw.strip()

    # --- persistence / retrieval ---------------------------------------
    def set_availability(self, avail_list):
        """
        Accept a list like:
            [{"date":"YYYY-MM-DD", "slots":["HH:MM","HH:MM-HH:MM", ...]}, ...]
        Normalize by:
         - ensuring date is an ISO DATE string,
         - deduping slots while preserving first-seen order,
         - sorting slots by start time,
         - sorting date entries by real date.
        Stores JSON string into self.availability. On any failure, falls back to "[]".
        """
        try:
            normalized = []
            seen_dates = set()
            for item in avail_list or []:
                if not isinstance(item, dict):
                    continue
                raw_date = item.get("date")
                if not raw_date:
                    continue
                # normalize date to YYYY-MM-DD if possible
                try:
                    parsed_date = datetime.fromisoformat(raw_date).date()
                    date_iso = parsed_date.isoformat()
                except Exception:
                    # try to salvage if date has time portion
                    try:
                        date_iso = datetime.fromisoformat(raw_date.split("T")[0]).date().isoformat()
                    except Exception:
                        # skip malformed dates
                        continue

                if date_iso in seen_dates:
                    # merge slots if duplicate date entries appear
                    target = next((x for x in normalized if x["date"] == date_iso), None)
                else:
                    target = {"date": date_iso, "slots": []}
                    normalized.append(target)
                    seen_dates.add(date_iso)

                # process slots
                slots = item.get("slots", []) or []
                seen_slots = set(target["slots"])
                for raw_slot in slots:
                    s = self._normalize_slot_string(raw_slot)
                    if not s:
                        continue
                    if s in seen_slots:
                        continue
                    seen_slots.add(s)
                    target["slots"].append(s)

            # sort slots in each date by start time
            for entry in normalized:
                try:
                    entry["slots"].sort(key=self._slot_start_minutes)
                except Exception:
                    entry["slots"] = sorted(entry["slots"])

            # sort normalized list by date (real date ordering)
            try:
                normalized.sort(key=lambda x: datetime.fromisoformat(x["date"]).date())
            except Exception:
                normalized = sorted(normalized, key=lambda x: x.get("date", ""))

            self.availability = json.dumps(normalized)
        except Exception:
            # on error, don't crash the caller — store empty availability
            self.availability = "[]"

    def get_availability(self):
        """
        Return parsed availability as a Python list.
        This mirrors what set_availability wrote: list of {"date":"YYYY-MM-DD","slots":[...]}.
        Always returns a list (never None).
        """
        try:
            raw = self.availability or "[]"
            parsed = json.loads(raw)
            if not isinstance(parsed, list):
                return []
            # ensure items are dicts with date and slots
            clean = []
            for item in parsed:
                if not isinstance(item, dict):
                    continue
                date_val = item.get("date")
                slots = [s for s in (item.get("slots") or []) if isinstance(s, str)]
                # sort slots by start minute to be consistent
                try:
                    slots.sort(key=self._slot_start_minutes)
                except Exception:
                    slots = sorted(slots)
                clean.append({"date": date_val, "slots": slots})
            # sort by date
            try:
                clean.sort(key=lambda x: datetime.fromisoformat(x["date"]).date())
            except Exception:
                clean = sorted(clean, key=lambda x: x.get("date", ""))
            return clean
        except Exception:
            return []

    def __repr__(self):
        # defensive: user may not be loaded
        try:
            uname = self.user.username
        except Exception:
            uname = f"id={self.id}"
        return f"<Doctor {uname} ({self.specialization})>"
