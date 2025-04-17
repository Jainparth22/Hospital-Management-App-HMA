# backend/patient.py
from flask import Blueprint, request, jsonify, send_file, current_app
from flask_jwt_extended import get_jwt_identity
from backend.cache import (
    cache,
    invalidate_key,
    invalidate_pattern,
    cache_get,
    cache_set,
)
from backend.models.department import Department
from datetime import datetime, timedelta, timezone
from sqlalchemy import update
from sqlalchemy.exc import IntegrityError
import csv
import io
import json
import os
import re
# Celery instance used by Flask routes (pick the single canonical celery module)
from backend.celery_app import celery
from backend.models import db
from backend.models.user import User
from backend.models.patient import Patient
from backend.models.doctor import Doctor
from backend.models.appointment import Appointment
from backend.models.treatment import Treatment
from backend.models.payment import Payment

from backend.utils import csv_safe, role_required
from backend.utils_conflict import overlaps

DEFAULT_APPT_DURATION = 30  # minutes


def live_appointments(**filters):
    """Appointments that still occupy their time."""
    return Appointment.query.filter_by(**filters).filter(Appointment.status != "cancelled")


def lock_for_booking(doctor_id, patient_id):
    """Serialise bookings for this doctor and patient until commit or rollback.

    A no-op UPDATE takes SQLite's write lock (a row lock on PostgreSQL), so the
    conflict checks and the insert that follow cannot interleave with another
    booking. Always doctor first, then patient.
    """
    db.session.execute(update(Doctor).where(Doctor.id == doctor_id).values(user_id=Doctor.user_id))
    db.session.execute(update(Patient).where(Patient.id == patient_id).values(user_id=Patient.user_id))


def commit_slot():
    """Commit a booking; False if the database says the slot is already taken."""
    try:
        db.session.commit()
        return True
    except IntegrityError:
        db.session.rollback()
        return False

# IST timezone (UTC+5:30)
IST = timezone(timedelta(hours=5, minutes=30))


def now_ist():
    """Return current datetime in IST."""
    return datetime.now(IST)


# Cache policy constants (seconds)
DOCTOR_LIST_CACHE_TTL = 30          # patient /doctors list – can be short-lived
DOCTOR_AVAILABILITY_CACHE_TTL = 60  # availability – slightly longer but still fresh

patient_bp = Blueprint("patient", __name__, url_prefix="/patient")


# Helper: map JWT subject -> Patient model
def get_patient_from_token():
    ident = get_jwt_identity()
    try:
        user_id = int(ident)
    except (TypeError, ValueError):
        return None
    return Patient.query.filter_by(user_id=user_id).first()


# Helper: parse "HH:MM" -> time object, strict
def parse_time_hm(timestr):
    try:
        return datetime.strptime(timestr, "%H:%M").time()
    except Exception:
        return None


# Helper: validate date "YYYY-MM-DD"
def parse_date_iso(datestr):
    try:
        return datetime.fromisoformat(datestr).date()
    except Exception:
        return None


# ----------------------------
# 1) Patient profile endpoints
# ----------------------------
@patient_bp.route("/profile", methods=["GET"])
@role_required("patient")
def profile_get():
    p = get_patient_from_token()
    if not p:
        return jsonify({"msg": "patient profile not found"}), 404
    return jsonify({
        "id": p.id,
        "username": p.user.username,
        "email": p.user.email,
        "full_name": p.full_name,
        "contact_number": p.contact_number,
        "is_active": bool(p.user.is_active)
    }), 200


@patient_bp.route("/profile", methods=["PUT"])
@role_required("patient")
def profile_update():
    p = get_patient_from_token()
    if not p:
        return jsonify({"msg": "patient profile not found"}), 404

    data = request.get_json() or {}
    user = p.user
    if not user:
        return jsonify({"msg": "user record not found"}), 404

    # --- Username update with uniqueness check ---
    if "username" in data:
        new_username = (data.get("username") or "").strip()
        if new_username:
            if new_username != user.username:
                exists = User.query.filter(
                    User.username == new_username,
                    User.id != user.id
                ).first()
                if exists:
                    return jsonify({"msg": "username already taken"}), 400
                user.username = new_username

    # --- Email update with uniqueness check (optional email allowed) ---
    if "email" in data:
        new_email_raw = data.get("email")
        new_email = (new_email_raw or "").strip() or None
        if new_email != user.email:
            if new_email:
                exists = User.query.filter(
                    User.email == new_email,
                    User.id != user.id
                ).first()
                if exists:
                    return jsonify({"msg": "email already in use"}), 400
            user.email = new_email

    # --- Password update ---
    if "password" in data:
        pwd = data.get("password")
        if pwd:
            # use existing method on User model
            try:
                user.set_password(pwd)
            except Exception:
                return jsonify({"msg": "failed to set password"}), 500

    # --- Patient profile fields ---
    if "full_name" in data:
        p.full_name = data.get("full_name")
    if "contact_number" in data:
        p.contact_number = data.get("contact_number")

    db.session.commit()
    return jsonify({"msg": "profile updated"}), 200


# ----------------------------
# 2) Doctor search & availability
# ----------------------------
@patient_bp.route("/doctors", methods=["GET"])
@role_required("patient")
def list_doctors():
    """
    Patient-facing doctor search endpoint.

    Cached in Redis with key:
      patient:doctors:q=<q>:spec=<spec>:name=<name>:date=<date>
    TTL:
      DOCTOR_LIST_CACHE_TTL seconds.
    """
    # filters: q, specialization, name, date
    q = request.args.get("q")
    specialization = request.args.get("specialization")
    name = request.args.get("name")
    date_filter = request.args.get("date")  # optional YYYY-MM-DD to show availability on that date

    # cache key tuned to query params
    cache_key = (
        f"patient:doctors:"
        f"q={q or ''}:spec={specialization or ''}:name={name or ''}:date={date_filter or ''}"
    )

    # Safe get from Redis (or any configured backend)
    cached = cache_get(cache_key, default=None)
    if cached is not None:
        return jsonify(cached), 200

    base = Doctor.query.join(User).filter(
        User.role == "doctor",
        User.is_active.is_(True),
    )

    if q:
        likeq = f"%{q}%"
        base = base.filter(
            (Doctor.specialization.ilike(likeq)) |
            (User.username.ilike(likeq))
        )
    if specialization:
        base = base.filter(Doctor.specialization.ilike(f"%{specialization}%"))
    if name:
        base = base.filter(User.username.ilike(f"%{name}%"))

    docs = base.all()
    results = []

    # use centralized helper so patients see the same filtered/normalized availability as the doctor helper
    from backend.doctor import get_availability as _get_availability

    for d in docs:
        # _get_availability returns list filtered to IST today..today+7 and normalized slot strings
        av = _get_availability(
            d.id,
            use_cache=True,
            cache_timeout=DOCTOR_AVAILABILITY_CACHE_TTL,
        ) or []

        avail_on_date = None
        if date_filter:
            try:
                _ = datetime.fromisoformat(date_filter).date()
                avail_on_date = [x for x in av if x.get("date") == date_filter]
            except Exception:
                return jsonify({"msg": "invalid date filter, use YYYY-MM-DD"}), 400

        results.append({
            "id": d.id,
            "username": d.user.username,
            "email": d.user.email,
            "full_name": getattr(d, "full_name", None),
            "specialization": d.specialization,
            "department_id": d.department_id,
            "department_name": getattr(getattr(d, "department", None), "name", None),
            "bio": d.bio,
            "availability": av,
            "availability_on_date": avail_on_date
        })

    payload = {"doctors": results}
    # cache for short duration so availability updates propagate quickly
    cache_set(cache_key, payload, timeout=DOCTOR_LIST_CACHE_TTL)

    return jsonify(payload), 200


@patient_bp.route("/doctors/<int:doctor_id>/availability", methods=["GET"])
@role_required("patient")
def doctor_availability(doctor_id):
    """
    Return availability array (dates + slots) for the doctor.

    Cached in Redis with key:
      patient:doctor:<doctor_id>:availability
    TTL:
      DOCTOR_AVAILABILITY_CACHE_TTL seconds.
    """
    cache_key = f"patient:doctor:{doctor_id}:availability"

    cached = cache_get(cache_key, default=None)
    if cached is not None:
        return jsonify({"doctor_id": doctor_id, "availability": cached}), 200

    # return the same filtered/normalized availability helper uses
    from backend.doctor import get_availability as _get_availability
    # ensure we return an empty list rather than None if doctor missing availability
    av = _get_availability(
        doctor_id,
        use_cache=True,
        cache_timeout=DOCTOR_AVAILABILITY_CACHE_TTL,
    ) or []

    cache_set(cache_key, av, timeout=DOCTOR_AVAILABILITY_CACHE_TTL)

    return jsonify({"doctor_id": doctor_id, "availability": av}), 200


def _slot_duration(start: str, end: str) -> int:
    """Return duration in minutes from 'HH:MM'–'HH:MM'."""
    try:
        t1 = datetime.strptime(start.strip(), "%H:%M")
        t2 = datetime.strptime(end.strip(), "%H:%M")
        return int((t2 - t1).total_seconds() // 60)
    except Exception:
        return 30
# ----------------------------
# 3) Validate appointment (pre-check before booking)
# ----------------------------
@patient_bp.route("/appointments/validate", methods=["POST"])
@role_required("patient")
def validate_appointment():
    """
    Lightweight pre-check for an appointment slot.

    Same validations as /appointments/book, but does NOT create an appointment.
    Used by the frontend before showing the payment gateway.
    """
    p = get_patient_from_token()
    if not p:
        return jsonify({"msg": "patient profile not found"}), 404

    data = request.get_json() or {}
    doctor_id = data.get("doctor_id")
    date_str = data.get("date")  # YYYY-MM-DD
    time_str = data.get("time")  # HH:MM

    # optional duration in minutes (int)
    try:
        duration = data.get("duration")
        if duration is None:
            duration = DEFAULT_APPT_DURATION
        else:
            duration = int(duration)
            if duration <= 0:
                raise ValueError()
    except Exception:
        return jsonify({"msg": "invalid duration (minutes)"}), 400

    if not doctor_id or not date_str or not time_str:
        return jsonify({"msg": "doctor_id, date and time required"}), 400

    appt_date = parse_date_iso(date_str)
    if not appt_date:
        return jsonify({"msg": "invalid date format, use YYYY-MM-DD"}), 400

    appt_time = parse_time_hm(time_str)
    if not appt_time:
        return jsonify({"msg": "invalid time format, use HH:MM"}), 400

    # Date-only past check using IST
    today_ist = now_ist().date()
    if appt_date < today_ist:
        return jsonify({"msg": "cannot book in the past"}), 400

    # Same-day but time already passed (IST)
    now = now_ist()
    if appt_date == now.date() and appt_time <= now.time():
        return jsonify({"msg": "cannot book in the past"}), 400

    doctor = Doctor.query.get(doctor_id)
    if not doctor or not doctor.user.is_active:
        return jsonify({"msg": "doctor not found or inactive"}), 404

    # Use module helper (it handles caching + windowed dates)
    try:
        from backend.doctor import get_availability as _get_av
    except Exception:
        _get_av = None

    if _get_av:
        av = _get_av(doctor.id, use_cache=True, cache_timeout=DOCTOR_AVAILABILITY_CACHE_TTL)
    else:
        av = doctor.get_availability() if hasattr(doctor, "get_availability") else (
            json.loads(doctor.availability) if doctor.availability else []
        )

    # Determine requested start and end in minutes
    req_start = appt_time.hour * 60 + appt_time.minute
    req_end = req_start + duration

    # Validate requested slot against doctor's availability.
    valid_slot = False
    for item in av:
        if item.get("date") != date_str:
            continue
        for s in item.get("slots", []):
            s = s.strip()
            if "-" in s:
                # range slot "HH:MM-HH:MM"
                try:
                    start_s, end_s = [x.strip() for x in s.split("-", 1)]
                    start_min = datetime.strptime(start_s, "%H:%M").hour * 60 + datetime.strptime(start_s, "%H:%M").minute
                    end_min = datetime.strptime(end_s, "%H:%M").hour * 60 + datetime.strptime(end_s, "%H:%M").minute
                except Exception:
                    continue
                # requested appointment must fit entirely inside the range
                if req_start >= start_min and req_end <= end_min:
                    valid_slot = True
                    break
            else:
                # discrete start slot must match the requested start exactly
                try:
                    start_min = datetime.strptime(s, "%H:%M").hour * 60 + datetime.strptime(s, "%H:%M").minute
                except Exception:
                    continue
                if req_start == start_min:
                    valid_slot = True
                    break
        if valid_slot:
            break

    if not valid_slot:
        return jsonify({"msg": "requested slot not available for this doctor"}), 400

    # Check double booking for doctor at this date using overlap logic (consider durations)
    existing = live_appointments(doctor_id=doctor.id, date=appt_date).all()
    for ex in existing:
        ex_dur = getattr(ex, "duration_minutes", DEFAULT_APPT_DURATION) or DEFAULT_APPT_DURATION
        if overlaps(appt_date, appt_time, ex.date, ex.time, duration, ex_dur):
            return jsonify({"msg": "slot conflicts with existing appointment for doctor"}), 409

    # prevent patient double-booking (overlap)
    patient_existing = live_appointments(patient_id=p.id, date=appt_date).all()
    for ex in patient_existing:
        ex_dur = getattr(ex, "duration_minutes", DEFAULT_APPT_DURATION) or DEFAULT_APPT_DURATION
        if overlaps(appt_date, appt_time, ex.date, ex.time, duration, ex_dur):
            return jsonify({"msg": "you have an overlapping appointment"}), 409

    # final exact-slot check (still useful)
    conflict = live_appointments(doctor_id=doctor.id, date=appt_date, time=appt_time).first()
    if conflict:
        return jsonify({"msg": "slot already booked"}), 409

    # if we reached here, server thinks slot is OK
    return jsonify({"ok": True, "msg": "slot available"}), 200

# ----------------------------
# 4) Book appointment
# ----------------------------
@patient_bp.route("/appointments/book", methods=["POST"])
@role_required("patient")
def book_appointment():
    p = get_patient_from_token()
    if not p:
        return jsonify({"msg": "patient profile not found"}), 404

    data = request.get_json() or {}
    doctor_id = data.get("doctor_id")
    date_str = data.get("date")  # YYYY-MM-DD
    time_str = data.get("time")  # HH:MM

    # optional duration in minutes (int)
    try:
        duration = data.get("duration")
        if duration is None:
            duration = DEFAULT_APPT_DURATION
        else:
            duration = int(duration)
            if duration <= 0:
                raise ValueError()
    except Exception:
        return jsonify({"msg": "invalid duration (minutes)"}), 400

    if not doctor_id or not date_str or not time_str:
        return jsonify({"msg": "doctor_id, date and time required"}), 400

    appt_date = parse_date_iso(date_str)
    if not appt_date:
        return jsonify({"msg": "invalid date format, use YYYY-MM-DD"}), 400

    appt_time = parse_time_hm(time_str)
    if not appt_time:
        return jsonify({"msg": "invalid time format, use HH:MM"}), 400

    # Date-only past check using IST
    today_ist = now_ist().date()
    if appt_date < today_ist:
        return jsonify({"msg": "cannot book in the past"}), 400

    # Same-day but time already passed (IST)
    now = now_ist()
    if appt_date == now.date() and appt_time <= now.time():
        return jsonify({"msg": "cannot book in the past"}), 400

    doctor = Doctor.query.get(doctor_id)
    if not doctor or not doctor.user.is_active:
        return jsonify({"msg": "doctor not found or inactive"}), 404

    # Use module helper (it handles caching + windowed dates)
    try:
        from backend.doctor import get_availability as _get_av
    except Exception:
        _get_av = None

    if _get_av:
        av = _get_av(doctor.id, use_cache=True, cache_timeout=DOCTOR_AVAILABILITY_CACHE_TTL)
    else:
        av = doctor.get_availability() if hasattr(doctor, "get_availability") else (
            json.loads(doctor.availability) if doctor.availability else []
        )

    # Determine requested start and end in minutes
    req_start = appt_time.hour * 60 + appt_time.minute
    req_end = req_start + duration

    # Validate requested slot against doctor's availability.
    valid_slot = False
    for item in av:
        if item.get("date") != date_str:
            continue
        for s in item.get("slots", []):
            s = s.strip()
            if "-" in s:
                # range slot "HH:MM-HH:MM"
                try:
                    start_s, end_s = [x.strip() for x in s.split("-", 1)]
                    start_min = datetime.strptime(start_s, "%H:%M").hour * 60 + datetime.strptime(start_s, "%H:%M").minute
                    end_min = datetime.strptime(end_s, "%H:%M").hour * 60 + datetime.strptime(end_s, "%H:%M").minute
                except Exception:
                    continue
                # requested appointment must fit entirely inside the range
                if req_start >= start_min and req_end <= end_min:
                    valid_slot = True
                    break
            else:
                # discrete start slot must match the requested start exactly
                try:
                    start_min = datetime.strptime(s, "%H:%M").hour * 60 + datetime.strptime(s, "%H:%M").minute
                except Exception:
                    continue
                if req_start == start_min:
                    valid_slot = True
                    break
        if valid_slot:
            break

    if not valid_slot:
        return jsonify({"msg": "requested slot not available for this doctor"}), 400

    lock_for_booking(doctor.id, p.id)

    # Check double booking for doctor at this date using overlap logic (consider durations)
    existing = live_appointments(doctor_id=doctor.id, date=appt_date).all()
    for ex in existing:
        ex_dur = getattr(ex, "duration_minutes", DEFAULT_APPT_DURATION) or DEFAULT_APPT_DURATION
        if overlaps(appt_date, appt_time, ex.date, ex.time, duration, ex_dur):
            return jsonify({"msg": "slot conflicts with existing appointment for doctor"}), 409

    # prevent patient double-booking (overlap)
    patient_existing = live_appointments(patient_id=p.id, date=appt_date).all()
    for ex in patient_existing:
        ex_dur = getattr(ex, "duration_minutes", DEFAULT_APPT_DURATION) or DEFAULT_APPT_DURATION
        if overlaps(appt_date, appt_time, ex.date, ex.time, duration, ex_dur):
            return jsonify({"msg": "you have an overlapping appointment"}), 409

    # final exact-slot check (still useful)
    conflict = live_appointments(doctor_id=doctor.id, date=appt_date, time=appt_time).first()
    if conflict:
        return jsonify({"msg": "slot already booked"}), 409

    appt = Appointment(
        doctor_id=doctor.id,
        patient_id=p.id,
        date=appt_date,
        time=appt_time,
        status="booked",
        duration_minutes=duration
    )
    db.session.add(appt)
    if not commit_slot():
        return jsonify({"msg": "slot already booked"}), 409

    return jsonify({
        "msg": "appointment booked",
        "appointment": {
            "id": appt.id,
            "doctor_id": appt.doctor_id,
            "patient_id": appt.patient_id,
            "date": appt.date.isoformat(),
            "time": appt.time.strftime("%H:%M"),
            "duration": appt.duration_minutes,
            "status": appt.status
        }
    }), 201

# ----------------------------
# 5) List appointments & history
# ----------------------------
@patient_bp.route("/appointments", methods=["GET"])
@role_required("patient")
def list_appointments():
    p = get_patient_from_token()
    if not p:
        return jsonify({"msg": "patient profile not found"}), 404

    appts = (
        Appointment.query
        .filter_by(patient_id=p.id)
        .order_by(Appointment.date.desc(), Appointment.time)
        .all()
    )

    out = []
    for a in appts:
        doc_obj = getattr(a, "doctor", None)
        doc_user = getattr(doc_obj, "user", None)

        doctor_username = getattr(doc_user, "username", None)
        doctor_full_name = getattr(doc_obj, "full_name", None)

        # find payment (simple version: one payment per appointment)
        pay = (
            Payment.query
            .filter_by(appointment_id=a.id)
            .order_by(Payment.created_at.desc())
            .first()
        )
        payment_status = pay.status if pay else "unpaid"
        payment_amount = pay.amount if pay else None

        out.append({
            "id": a.id,
            "doctor_id": a.doctor_id,
            "doctor_username": doctor_username,
            "doctor_full_name": doctor_full_name,
            "date": a.date.isoformat() if getattr(a, "date", None) else None,
            "time": a.time.strftime("%H:%M") if getattr(a, "time", None) else None,
            "status": a.status,
            "payment_status": payment_status,
            "payment_amount": payment_amount,
        })

    return jsonify({"appointments": out}), 200
@patient_bp.route("/appointments/history", methods=["GET"])
@role_required("patient")
def appointment_history():
    p = get_patient_from_token()
    if not p:
        return jsonify({"msg": "patient profile not found"}), 404

    appts = Appointment.query.filter_by(patient_id=p.id).order_by(
        Appointment.date.desc(), Appointment.time
    ).all()
    out = []
    for a in appts:
        tr = a.treatment

        doc_obj = getattr(a, "doctor", None)
        doc_user = getattr(doc_obj, "user", None)

        doctor_username = getattr(doc_user, "username", None)
        doctor_full_name = getattr(doc_obj, "full_name", None)

        out.append({
            "id": a.id,
            "doctor_id": a.doctor_id,
            "doctor_username": doctor_username,
            "doctor_full_name": doctor_full_name,
            "date": a.date.isoformat() if getattr(a, "date", None) else None,
            "time": a.time.strftime("%H:%M") if getattr(a, "time", None) else None,
            "status": a.status,
            "treatment": {
                "diagnosis": tr.diagnosis if tr else None,
                "prescription": tr.prescription if tr else None,
                "notes": tr.notes if tr else None,
                "next_visit_suggested": (
                    tr.next_visit_suggested.isoformat()
                    if (tr and getattr(tr, "next_visit_suggested", None))
                    else None
                ),
            },
        })
    return jsonify({"history": out}), 200


# ----------------------------
# 6) Reschedule & Cancel
# ----------------------------
@patient_bp.route("/appointments/<int:appointment_id>/reschedule", methods=["PUT"])
@role_required("patient")
def reschedule(appointment_id):
    p = get_patient_from_token()
    if not p:
        return jsonify({"msg": "patient profile not found"}), 404

    appt = Appointment.query.get_or_404(appointment_id)
    if appt.patient_id != p.id:
        return jsonify({"msg": "forbidden - not your appointment"}), 403
    if appt.status != "booked":
        return jsonify({"msg": "only booked appointments can be rescheduled"}), 400

    data = request.get_json() or {}
    new_date = data.get("date")
    new_time = data.get("time")
    # optional duration (minutes). If not provided, keep existing appointment duration
    try:
        new_duration = data.get("duration")
        if new_duration is None:
            new_duration = appt.duration_minutes or DEFAULT_APPT_DURATION
        else:
            new_duration = int(new_duration)
            if new_duration <= 0:
                raise ValueError()
    except Exception:
        return jsonify({"msg": "invalid duration (minutes)"}), 400

    if not new_date or not new_time:
        return jsonify({"msg": "date and time required"}), 400

    nd = parse_date_iso(new_date)
    nt = parse_time_hm(new_time)
    if not nd or not nt:
        return jsonify({"msg": "invalid date/time format"}), 400

    # Past-date check using IST
    today_ist = now_ist().date()
    if nd < today_ist:
        return jsonify({"msg": "cannot reschedule into the past"}), 400

    # Same-day but time already passed (IST)
    now = now_ist()
    if nd == now.date() and nt <= now.time():
        return jsonify({"msg": "cannot reschedule into the past"}), 400

    doctor = appt.doctor

    # Use module helper (ensures normalized, cached, 7-day window)
    try:
        from backend.doctor import get_availability as _get_av
    except Exception:
        _get_av = None

    if _get_av:
        av = _get_av(doctor.id, use_cache=True, cache_timeout=DOCTOR_AVAILABILITY_CACHE_TTL) or []
    else:
        # fallback: doctor's instance helper or raw availability JSON (best-effort)
        av = doctor.get_availability() if hasattr(doctor, "get_availability") else (
            json.loads(doctor.availability) if doctor.availability else []
        )

    # helper to get minutes from time object
    def _to_minutes_obj(t):
        return t.hour * 60 + t.minute

    req_start = _to_minutes_obj(nt)
    req_end = req_start + new_duration

    ok = False
    for item in av:
        # av items from normalized helper use ISO date strings — compare strings to keep parity
        if item.get("date") != new_date:
            continue
        for s in item.get("slots", []):
            s = s.strip()
            if "-" in s:
                try:
                    start_s, end_s = [x.strip() for x in s.split("-", 1)]
                    start_min = int(datetime.strptime(start_s, "%H:%M").hour) * 60 + int(
                        datetime.strptime(start_s, "%H:%M").minute
                    )
                    end_min = int(datetime.strptime(end_s, "%H:%M").hour) * 60 + int(
                        datetime.strptime(end_s, "%H:%M").minute
                    )
                except Exception:
                    continue
                # requested appointment must fit entirely inside range
                if req_start >= start_min and req_end <= end_min:
                    ok = True
                    break
            else:
                # discrete start slot: must match start exactly
                try:
                    start_min = int(datetime.strptime(s, "%H:%M").hour) * 60 + int(
                        datetime.strptime(s, "%H:%M").minute
                    )
                except Exception:
                    continue
                if req_start == start_min:
                    ok = True
                    break
        if ok:
            break

    if not ok:
        return jsonify({"msg": "doctor not available at requested new slot"}), 400

    lock_for_booking(doctor.id, p.id)

    # Check conflicts using overlap logic (exclude the appointment being rescheduled)
    existing = live_appointments(doctor_id=doctor.id, date=nd).all()
    for ex in existing:
        if ex.id == appt.id:
            continue
        ex_dur = getattr(ex, "duration_minutes", DEFAULT_APPT_DURATION) or DEFAULT_APPT_DURATION
        if overlaps(nd, nt, ex.date, ex.time, new_duration, ex_dur):
            return jsonify({"msg": "requested new slot conflicts with doctor's existing appointment"}), 409

    # prevent patient double-booking (exclude current appointment)
    pc = live_appointments(patient_id=p.id, date=nd).all()
    for ex in pc:
        if ex.id == appt.id:
            continue
        ex_dur = getattr(ex, "duration_minutes", DEFAULT_APPT_DURATION) or DEFAULT_APPT_DURATION
        if overlaps(nd, nt, ex.date, ex.time, new_duration, ex_dur):
            return jsonify({"msg": "you have an overlapping appointment at that time"}), 409

    # final exact-slot check (optional)
    conflict = live_appointments(doctor_id=doctor.id, date=nd, time=nt).first()
    if conflict and conflict.id != appt.id:
        return jsonify({"msg": "requested new slot already booked"}), 409

    # Apply changes
    appt.date = nd
    appt.time = nt
    appt.duration_minutes = new_duration
    if not commit_slot():
        return jsonify({"msg": "requested new slot already booked"}), 409
    return jsonify({
        "msg": "rescheduled",
        "appointment": {
            "id": appt.id,
            "date": appt.date.isoformat(),
            "time": appt.time.strftime("%H:%M"),
            "duration": appt.duration_minutes
        }
    }), 200


@patient_bp.route("/appointments/<int:appointment_id>/cancel", methods=["PUT"])
@role_required("patient")
def cancel_appointment(appointment_id):
    """
    Cancel a booked appointment.

    NOTE: Bug fix – compare against current IST time correctly
    instead of using an undefined 'now' variable.
    """
    p = get_patient_from_token()
    if not p:
        return jsonify({"msg": "patient profile not found"}), 404

    appt = Appointment.query.get_or_404(appointment_id)

    if appt.patient_id != p.id:
        return jsonify({"msg": "forbidden - not your appointment"}), 403

    if appt.status != "booked":
        return jsonify({"msg": "only booked appointments can be cancelled"}), 400

    # don't allow cancel in the past or for already-started slot (IST)
    current = now_ist()
    today = current.date()
    current_time = current.time()

    if appt.date < today or (appt.date == today and appt.time <= current_time):
        return jsonify({"msg": "cannot cancel past or ongoing appointment"}), 400

    appt.status = "cancelled"
    db.session.commit()
    return jsonify({"msg": "cancelled", "appointment": {"id": appt.id, "status": appt.status}}), 200


# ----------------------------
# 7) CSV Export (synchronous + async hooks)
# ----------------------------
@patient_bp.route("/export/treatments/csv", methods=["GET"])
@role_required("patient")
def export_treatments_csv():
    """Synchronous CSV export."""
    p = get_patient_from_token()
    if not p:
        return jsonify({"msg": "patient profile not found"}), 404

    appts = Appointment.query.filter_by(patient_id=p.id).order_by(
        Appointment.date.desc(), Appointment.time
    ).all()

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow([
        "appointment_id",
        "date",
        "time",
        "doctor_id",
        "doctor_username",
        "diagnosis",
        "prescription",
        "notes",
        "next_visit_suggested"
    ])
    for a in appts:
        tr = a.treatment
        writer.writerow([csv_safe(v) for v in [
            a.id,
            a.date.isoformat() if getattr(a, "date", None) else "",
            a.time.strftime("%H:%M") if getattr(a, "time", None) else "",
            a.doctor_id,
            a.doctor.user.username if (getattr(a, "doctor", None) and getattr(a.doctor, "user", None)) else "",
            tr.diagnosis if tr else "",
            tr.prescription if tr else "",
            tr.notes if tr else "",
            tr.next_visit_suggested.isoformat()
            if (tr and getattr(tr, "next_visit_suggested", None)) else ""
        ]])
    output.seek(0)
    return send_file(
        io.BytesIO(output.getvalue().encode("utf-8")),
        mimetype="text/csv",
        as_attachment=True,
        download_name=f"treatments_patient_{p.id}.csv"
    )


# Trigger async CSV export (returns task id)
@patient_bp.route("/export/treatments/csv/async", methods=["POST"])
@role_required("patient")
def export_treatments_csv_async():
    p = get_patient_from_token()
    if not p:
        return jsonify({"msg": "patient profile not found"}), 404

    # Enqueue task
    from backend.tasks import export_patient_treatments
    task = export_patient_treatments.apply_async(args=(p.id,))
    return jsonify({"msg": "export started", "task_id": task.id}), 202


# Check task status
@patient_bp.route("/export/treatments/status/<task_id>", methods=["GET"])
@role_required("patient")
def export_status(task_id):
    # AsyncResult using the celery instance
    res = celery.AsyncResult(task_id)
    state = res.state

    # Prepare a JSON-safe "result" field
    data = None
    try:
        raw = res.result  # may be dict, exception instance, None, etc.
    except Exception as e:
        data = {"status": "ERROR", "error": str(e)}
    else:
        if raw is None:
            data = None
        elif isinstance(raw, dict):
            data = raw
        elif isinstance(raw, (str, int, float, list)):
            data = raw
        else:
            try:
                data = {
                    "status": "EXCEPTION",
                    "type": type(raw).__name__,
                    "message": str(raw)
                }
            except Exception:
                data = {
                    "status": "EXCEPTION",
                    "message": "unserializable result (see server logs)"
                }

    return jsonify({"task_id": task_id, "state": state, "result": data}), 200


# Download generated CSV (when ready)
@patient_bp.route("/export/treatments/download/<task_id>", methods=["GET"])
@role_required("patient")
def export_download(task_id):
    # use stable worker entrypoint that builds Celery with your Flask app
    from celery.result import AsyncResult

    # check task state
    res = AsyncResult(task_id, app=celery)
    if res.state != "SUCCESS":
        return jsonify({"msg": "export not ready", "state": res.state}), 400

    data = res.result
    if not isinstance(data, dict) or data.get("status") != "SUCCESS" or not data.get("file"):
        return jsonify({"msg": "export failed or invalid result", "result": data}), 500

    filepath = data.get("file")
    if not isinstance(filepath, str) or not filepath:
        return jsonify({"msg": "invalid file path"}, 400)

    # EXPORT_FOLDER must match what tasks.py used (default backend/exports)
    EXPORT_FOLDER = os.environ.get(
        "EXPORT_FOLDER",
        os.path.join(os.getcwd(), "backend", "exports")
    )
    abs_export_root = os.path.abspath(EXPORT_FOLDER)

    # If task returned a relative path, treat it as relative to EXPORT_FOLDER (allow "reports/..." or similar)
    if not os.path.isabs(filepath):
        abs_fp = os.path.abspath(os.path.join(abs_export_root, filepath))
    else:
        abs_fp = os.path.abspath(filepath)

    # ensure filepath is inside EXPORT_FOLDER
    try:
        common = os.path.commonpath([abs_export_root, abs_fp])
    except Exception:
        return jsonify({"msg": "invalid file path"}, 400)

    if common != abs_export_root:
        return jsonify({"msg": "forbidden - invalid file path"}), 403

    if not os.path.exists(abs_fp):
        return jsonify({"msg": "file not found on server"}), 404

    # Simple ownership check: parse filename pattern treatments_patient_{patient_id}_*.csv
    basename = os.path.basename(abs_fp)
    m = re.search(r"treatments_patient_(\d+)_", basename)
    owner_id = int(m.group(1)) if m else None

    try:
        token_ident = get_jwt_identity()
        requester_user_id = int(token_ident)
    except Exception:
        return jsonify({"msg": "invalid token identity"}), 401

    # map requester_user_id -> patient id in DB
    patient = Patient.query.filter_by(user_id=requester_user_id).first()
    if not patient:
        return jsonify({"msg": "patient profile not found"}), 404

    if owner_id is not None and owner_id != patient.id:
        return jsonify({"msg": "forbidden - you are not the owner of this export"}), 403

    # everything ok — stream file
    try:
        return send_file(
            abs_fp,
            mimetype="text/csv",
            as_attachment=True,
            download_name=basename
        )
    except Exception as e:
        current_app.logger.exception("Failed to send export file")
        return jsonify({"msg": "failed to read file", "error": str(e)}), 500
# ----------------------------
# 8) Payments
# ----------------------------
@patient_bp.route("/appointments/<int:appointment_id>/pay", methods=["POST"])
@role_required("patient")
def pay_for_appointment(appointment_id):
    """
    Dummy payment endpoint.

    Rules:
    - Appointment must belong to current patient.
    - Status must be 'completed' or 'booked' (you decide your rule; I’ll allow both).
    - If payment already exists and status == 'paid' -> just return it.
    - Otherwise create / update a Payment row with status 'paid'.
    """
    pat = get_patient_from_token()
    if not pat:
        return jsonify({"msg": "patient profile not found"}), 404

    appt = Appointment.query.get_or_404(appointment_id)
    if appt.patient_id != pat.id:
        return jsonify({"msg": "forbidden - appointment not owned by this patient"}), 403

    if appt.status not in ("booked", "completed"):
        return jsonify(
            {
                "msg": f"payment not allowed for appointment in status '{appt.status}'"
            }
        ), 400

    data = request.get_json() or {}
    method = str(data.get("method") or "dummy").strip()[:50] or "dummy"

    pay = Payment.query.filter_by(appointment_id=appt.id).first()
    if not pay or pay.status != "paid":
        if not pay:
            pay = Payment(appointment_id=appt.id, patient_id=pat.id)
            db.session.add(pay)
        # Any amount sent by the client is ignored.
        pay.amount = current_app.config["CONSULTATION_FEE"]
        pay.method = method
        pay.status = "paid"
        db.session.commit()

    return jsonify(
        {
            "msg": "payment recorded (dummy)",
            "payment": pay.to_dict(),
        }
    ), 200
@patient_bp.route("/payments", methods=["GET"])
@role_required("patient")
def list_my_payments():
    pat = get_patient_from_token()
    if not pat:
        return jsonify({"msg": "patient profile not found"}), 404

    pays = (
        Payment.query.filter_by(patient_id=pat.id)
        .order_by(Payment.created_at.desc())
        .all()
    )
    return jsonify({"payments": [p.to_dict() for p in pays]}), 200
