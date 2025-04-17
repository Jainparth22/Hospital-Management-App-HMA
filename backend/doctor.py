# backend/doctor.py

from flask import Blueprint, request, jsonify
from flask_jwt_extended import get_jwt_identity
from datetime import date, timedelta, datetime
import json
from zoneinfo import ZoneInfo

from backend.models import db
from backend.models.user import User
from backend.models.doctor import Doctor
from backend.models.appointment import Appointment
from backend.models.treatment import Treatment
from backend.models.department import Department
from backend.utils import role_required
from backend.cache import cache, invalidate_key, invalidate_pattern

IST = ZoneInfo("Asia/Kolkata")

# Cache policy for doctor availability (seconds)
AVAILABILITY_CACHE_TIMEOUT = 60

# Blueprint for all doctor-facing routes
doctor_bp = Blueprint("doctor", __name__, url_prefix="/doctor")


# -------------------------------------------------------------------
# Helper: doctor availability (callable from other modules)
# -------------------------------------------------------------------
def get_availability(doctor_id, use_cache=True, cache_timeout=AVAILABILITY_CACHE_TIMEOUT):
    """
    Return availability for a doctor as a Python list or None if doctor not found.

    Behavior:
    - Normalizes to only include dates from today..(today+7), where "today" is IST.
    - Uses cache key `doctor:{id}:availability` when use_cache is True.
    - Sorts slots by start time (handles ranges like "09:00-11:00").
    """
    key = f"doctor:{doctor_id}:availability"

    # Compute "today" in IST explicitly
    today = datetime.now(IST).date()
    max_date = today + timedelta(days=7)

    # 1) Try cache first (already normalized)
    if use_cache:
        try:
            cached = cache.get(key)
            if cached is not None:
                return cached
        except Exception:
            pass

    # 2) Fallback to DB
    try:
        d = Doctor.query.get(doctor_id)
    except Exception:
        return None

    if not d:
        return None

    # 3) Read availability either via model helper or JSON field
    try:
        av_raw = (
            d.get_availability()
            if hasattr(d, "get_availability")
            else (json.loads(d.availability) if d.availability else [])
        )
    except Exception:
        av_raw = []

    # Helper: extract starting minutes from a slot string
    def _start_minutes(slot_str):
        try:
            s = slot_str.strip()
            if "-" in s:
                start_part = s.split("-", 1)[0].strip()
            else:
                start_part = s
            t = datetime.strptime(start_part, "%H:%M")
            return t.hour * 60 + t.minute
        except Exception:
            # Place malformed/unknown at end
            return 24 * 60 + 1

    # 4) Filter to next 7 days (IST), normalize slots, sort by time
    filtered = []
    for item in av_raw:
        try:
            raw_date = item.get("date")
            if not raw_date:
                continue

            # Accept both date-only and datetime ISO strings
            try:
                item_date = datetime.fromisoformat(raw_date).date()
            except Exception:
                try:
                    item_date = datetime.fromisoformat(raw_date.split("T")[0]).date()
                except Exception:
                    continue
        except Exception:
            continue

        if item_date is None:
            continue
        if not (today <= item_date <= max_date):
            continue

        slots = [s for s in (item.get("slots") or []) if isinstance(s, str)]

        # Dedupe while preserving order
        seen = set()
        deduped = []
        for s in slots:
            if s not in seen:
                seen.add(s)
                deduped.append(s)

        # Sort by start time, fall back to lexicographic if needed
        try:
            deduped.sort(key=_start_minutes)
        except Exception:
            deduped = sorted(deduped)

        filtered.append({"date": item_date.isoformat(), "slots": deduped})

    # 5) Store normalized result in cache
    if use_cache:
        try:
            cache.set(key, filtered, timeout=cache_timeout)
        except Exception:
            pass

    return filtered


# -------------------------------------------------------------------
# Helper: map JWT token → Doctor object
# -------------------------------------------------------------------
def get_doctor_from_token():
    """
    Resolve the logged-in doctor from the JWT identity.
    Returns:
        Doctor instance or None if mapping fails.
    """
    ident = get_jwt_identity()
    try:
        user_id = int(ident)
    except Exception:
        return None
    return Doctor.query.filter_by(user_id=user_id).first()


# -------------------------------------------------------------------
# Doctor Dashboard (upcoming appointments)
# -------------------------------------------------------------------
@doctor_bp.route("/dashboard", methods=["GET"])
@role_required("doctor")
def dashboard():
    doc = get_doctor_from_token()
    if not doc:
        return jsonify({"msg": "doctor profile not found"}), 404

    window = request.args.get("window", "week")
    # Use IST-based "today"
    today = datetime.now(IST).date()

    if window == "week":
        end_date = today + timedelta(days=7)
    else:
        end_date = today

    # Load upcoming appointments for this doctor
    appts = (
        Appointment.query.filter(
            Appointment.doctor_id == doc.id,
            Appointment.date >= today,
            Appointment.date <= end_date,
        )
        .order_by(Appointment.date, Appointment.time)
        .all()
    )

    results = []
    for a in appts:
        pobj = getattr(a, "patient", None)
        puser = getattr(pobj, "user", None)

        patient_username = getattr(puser, "username", None) if puser else None
        patient_full_name = getattr(pobj, "full_name", None) if pobj else None

        results.append(
            {
                "id": a.id,
                "patient_id": a.patient_id,
                "patient_username": patient_username,
                "patient_full_name": patient_full_name,
                "date": a.date.isoformat() if a.date else None,
                "time": a.time.strftime("%H:%M") if a.time else None,
                "status": a.status,
            }
        )

    return jsonify({"appointments": results}), 200


# -------------------------------------------------------------------
# Doctor profile (self-view and self-update)
# -------------------------------------------------------------------
@doctor_bp.route("/profile", methods=["GET", "PUT"])
@role_required("doctor")
def doctor_profile():
    """
    GET:
      Return current doctor's profile (resolved from token).
    PUT:
      Allow doctor to update their own basic profile fields.
      - Doctor fields: full_name, specialization, department_id, bio
      - Optional user fields: username, email
    """
    doc = get_doctor_from_token()
    if not doc:
        return jsonify({"msg": "doctor profile not found"}), 404

    user = doc.user

    # ------------------------ GET PROFILE ------------------------
    if request.method == "GET":
        return jsonify(
            {
                "id": doc.id,
                "user_id": doc.user_id,
                "username": user.username if user else None,
                "email": user.email if user else None,
                "full_name": doc.full_name,
                "specialization": doc.specialization,
                "department_id": doc.department_id,
                "bio": doc.bio,
            }
        ), 200

    # ------------------------ UPDATE PROFILE (PUT) ------------------------
    data = request.get_json() or {}

    if "bio" in data:
        doc.bio = data.get("bio")
    if "full_name" in data:
        doc.full_name = data.get("full_name")
    if "department_id" in data:
        dept_id = data.get("department_id")
        try:
            doc.department_id = int(dept_id) if dept_id is not None else None
        except Exception:
            return jsonify({"msg": "invalid department_id"}), 400
    if "specialization" in data:
        doc.specialization = data.get("specialization") or None

    # Allow doctor to change own username/email if you want
    if user:
        if "username" in data and data["username"]:
            user.username = data["username"]
        if "email" in data:
            user.email = data["email"] or None

    db.session.commit()
    return jsonify({"msg": "profile updated"}), 200


# -------------------------------------------------------------------
# Department list (for doctor UI dropdowns)
# -------------------------------------------------------------------
@doctor_bp.route("/departments", methods=["GET"])
@role_required("doctor")
def doctor_departments():
    """
    Return list of departments so doctor UI can show a dropdown.
    """
    depts = Department.query.all()
    out = []
    for d in depts:
        out.append(
            {
                "id": d.id,
                "name": d.name,
                "description": d.description,
            }
        )
    return jsonify({"departments": out}), 200


# -------------------------------------------------------------------
# Patients list (unique patients the doctor has seen)
# -------------------------------------------------------------------
@doctor_bp.route("/patients", methods=["GET"])
@role_required("doctor")
def patients():
    """
    Return unique patients who have appointments with the logged-in doctor.
    Includes basic identity/contact info.
    """
    doc = get_doctor_from_token()
    if not doc:
        return jsonify({"msg": "doctor profile not found"}), 404

    appts = Appointment.query.filter_by(doctor_id=doc.id).all()
    unique = {}

    for a in appts:
        p = getattr(a, "patient", None)
        if not p:
            continue

        p_user = getattr(p, "user", None)

        unique[p.id] = {
            "id": p.id,
            "username": getattr(p_user, "username", None),
            "full_name": getattr(p, "full_name", None),
            "contact_number": getattr(p, "contact_number", None),
            "email": getattr(p_user, "email", None),
        }

    return jsonify({"patients": list(unique.values())}), 200


# -------------------------------------------------------------------
# Update appointment status (booked/completed/cancelled)
# -------------------------------------------------------------------
@doctor_bp.route("/appointment/<int:appointment_id>/status", methods=["POST"])
@role_required("doctor")
def update_status(appointment_id):
    """
    Allow doctor to update status of their own appointment.
    - Only the doctor assigned to the appointment can modify it.
    - When moved to 'completed', date/time are set to "now" (IST).
    """
    doc = get_doctor_from_token()
    if not doc:
        return jsonify({"msg": "doctor profile not found"}), 404

    appt = Appointment.query.get_or_404(appointment_id)
    if appt.doctor_id != doc.id:
        return jsonify({"msg": "forbidden - appointment not assigned to this doctor"}), 403

    data = request.get_json() or {}
    status = data.get("status")

    if status not in ("booked", "completed", "cancelled"):
        return jsonify({"msg": "invalid status value"}), 400

    # If completed -> set appointment timestamp to "now"
    if status == "completed":
        now = datetime.now(IST)
        appt.date = now.date()
        appt.time = now.time().replace(second=0, microsecond=0)

    appt.status = status
    db.session.commit()

    return jsonify(
        {
            "msg": "status updated",
            "appointment": {
                "id": appt.id,
                "status": appt.status,
                "date": appt.date.isoformat() if appt.date else None,
                "time": appt.time.strftime("%H:%M") if appt.time else None,
            },
        }
    ), 200


# -------------------------------------------------------------------
# Add / Update treatment for a given appointment
# -------------------------------------------------------------------
@doctor_bp.route("/appointment/<int:appointment_id>/treatment", methods=["POST"])
@role_required("doctor")
def treatment(appointment_id):
    """
    Create or update treatment details for an appointment belonging to this doctor.

    - Upserts Treatment for the given appointment_id.
    - Optional: mark_completed flag to flip appointment to 'completed'
      and set date/time to "now" (IST).
    """
    doc = get_doctor_from_token()
    if not doc:
        return jsonify({"msg": "doctor profile not found"}), 404

    appt = Appointment.query.get_or_404(appointment_id)
    if appt.doctor_id != doc.id:
        return jsonify({"msg": "forbidden - appointment not assigned to this doctor"}), 403

    data = request.get_json() or {}
    diagnosis = data.get("diagnosis")
    prescription = data.get("prescription")
    notes = data.get("notes")
    next_visit = data.get("next_visit_suggested")

    tr = Treatment.query.filter_by(appointment_id=appt.id).first()

    # ------------------------ CREATE TREATMENT ------------------------
    if not tr:
        tr = Treatment(
            appointment_id=appt.id,
            diagnosis=diagnosis,
            prescription=prescription,
            notes=notes,
        )
        if next_visit:
            try:
                tr.next_visit_suggested = datetime.fromisoformat(next_visit).date()
            except Exception:
                return jsonify({"msg": "invalid next_visit_suggested format"}), 400
        db.session.add(tr)

    # ------------------------ UPDATE EXISTING TREATMENT ------------------------
    else:
        if diagnosis is not None:
            tr.diagnosis = diagnosis
        if prescription is not None:
            tr.prescription = prescription
        if notes is not None:
            tr.notes = notes
        if next_visit:
            try:
                tr.next_visit_suggested = datetime.fromisoformat(next_visit).date()
            except Exception:
                return jsonify({"msg": "invalid next_visit_suggested format"}), 400

    # Optional: mark appointment completed from this endpoint
    if data.get("mark_completed"):
        now = datetime.now(IST)
        appt.status = "completed"
        appt.date = now.date()
        appt.time = now.time().replace(second=0, microsecond=0)

    db.session.commit()

    return jsonify(
        {
            "msg": "treatment saved",
            "treatment": {
                "id": tr.id,
                "appointment_id": tr.appointment_id,
                "diagnosis": tr.diagnosis,
                "prescription": tr.prescription,
                "notes": tr.notes,
                "next_visit_suggested": (
                    tr.next_visit_suggested.isoformat()
                    if tr.next_visit_suggested
                    else None
                ),
            },
        }
    ), 200


# -------------------------------------------------------------------
# Get treatment for an appointment (read-only)
# -------------------------------------------------------------------
@doctor_bp.route("/appointment/<int:appointment_id>/treatment", methods=["GET"])
@role_required("doctor")
def get_treatment(appointment_id):
    """
    Return treatment details for an appointment,
    but only if it belongs to the logged-in doctor.

    Response contains:
    - appointment: minimal header data (id/date/time/status/patient info)
    - treatment: diagnosis/prescription/notes/next_visit_suggested or None
    """
    doc = get_doctor_from_token()
    if not doc:
        return jsonify({"msg": "doctor profile not found"}), 404

    appt = Appointment.query.get_or_404(appointment_id)
    if appt.doctor_id != doc.id:
        return jsonify({"msg": "forbidden - appointment not assigned to this doctor"}), 403

    tr = Treatment.query.filter_by(appointment_id=appt.id).first()

    treatment_payload = None
    if tr:
        treatment_payload = {
            "id": tr.id,
            "appointment_id": tr.appointment_id,
            "diagnosis": tr.diagnosis,
            "prescription": tr.prescription,
            "notes": tr.notes,
            "next_visit_suggested": (
                tr.next_visit_suggested.isoformat()
                if tr.next_visit_suggested
                else None
            ),
        }

    # Safe patient.username access + guarded date/time
    appt_payload = {
        "id": appt.id,
        "date": appt.date.isoformat() if appt.date else None,
        "time": appt.time.strftime("%H:%M") if appt.time else None,
        "status": appt.status,
        "patient_id": appt.patient_id,
        "patient_username": getattr(
            getattr(getattr(appt, "patient", None), "user", None), "username", None
        ),
    }

    return jsonify({"appointment": appt_payload, "treatment": treatment_payload}), 200


# -------------------------------------------------------------------
# Patient full history (doctor-facing, with relationship check)
# -------------------------------------------------------------------
@doctor_bp.route("/patient/<int:patient_id>/history", methods=["GET"])
@role_required("doctor")
def doctor_patient_history(patient_id):
    """
    Return full medical history for a given patient, visible to a logged-in doctor.

    Security:
    - Only allow if this doctor has at least one appointment with the patient.
    Structure:
    - List of appointments, each with doctor identity and treatment summary.
    """
    doc = get_doctor_from_token()
    if not doc:
        return jsonify({"msg": "doctor profile not found"}), 404

    # Get all appointments for this patient, newest first
    appts = (
        Appointment.query.filter_by(patient_id=patient_id)
        .order_by(Appointment.date.desc(), Appointment.time)
        .all()
    )

    if not appts:
        return jsonify({"history": []}), 200

    # Enforce relationship: doctor must have at least one appointment with this patient
    if not any(a.doctor_id == doc.id for a in appts):
        return jsonify({"msg": "forbidden - no relationship with this patient"}), 403

    out = []
    for a in appts:
        tr = getattr(a, "treatment", None)

        # Safe nested doctor → user access
        doc_obj = getattr(a, "doctor", None)
        doc_user = getattr(doc_obj, "user", None)
        doctor_username = getattr(doc_user, "username", None)

        out.append(
            {
                "id": a.id,
                "doctor_id": a.doctor_id,
                "doctor_username": doctor_username,
                "doctor_full_name": getattr(doc_obj, "full_name", None),
                "date": a.date.isoformat() if a.date else None,
                "time": a.time.strftime("%H:%M") if a.time else None,
                "status": a.status,
                "treatment": {
                    "diagnosis": tr.diagnosis if tr else None,
                    "prescription": tr.prescription if tr else None,
                    "notes": tr.notes if tr else None,
                    "next_visit_suggested": (
                        tr.next_visit_suggested.isoformat()
                        if (tr and tr.next_visit_suggested)
                        else None
                    ),
                },
            }
        )

    return jsonify({"history": out}), 200


# -------------------------------------------------------------------
# Update availability (doctor-facing POST)
# -------------------------------------------------------------------
# -------------------------------------------------------------------
# Update availability (doctor-facing POST)
# -------------------------------------------------------------------
@doctor_bp.route("/availability/update", methods=["POST"])
@role_required("doctor")
def update_availability():
    """
    Update the logged-in doctor's availability for the next 7 days (IST).

    Expected payload:
    {
      "availability": [
        {"date":"YYYY-MM-DD", "slots":["09:00","09:30","10:00-11:00", ...]},
        ...
      ]
    }

    Behaviour:
    - Validates all incoming dates & slots.
    - Normalizes slots (deduped, sorted, no overlaps per day).
    - **Merges** with existing availability:
        * For dates present in payload → that date is replaced with new slots.
        * For other dates in the 7-day window → existing slots are kept.
    - Stores merged list back to the Doctor model.
    - Invalidates all related caches.
    """
    doc = get_doctor_from_token()
    if not doc:
        return jsonify({"msg": "doctor profile not found"}), 404

    data = request.get_json() or {}
    availability = data.get("availability")
    if not isinstance(availability, list):
        return jsonify({"msg": "availability must be a list"}), 400

    # Use IST-based window for "today..today+7"
    today = datetime.now(IST).date()
    max_date = today + timedelta(days=7)

    normalized_by_date = {}  # date_str -> {"date": date_str, "slots": [...]}

    # Helper: convert "HH:MM" -> minutes from midnight
    def _to_minutes(timestr):
        try:
            t = datetime.strptime(timestr, "%H:%M")
            return t.hour * 60 + t.minute
        except Exception:
            raise

    # ------------------------ VALIDATE & NORMALIZE INPUT ------------------------
    for idx, item in enumerate(availability):
        if not isinstance(item, dict):
            return jsonify(
                {"msg": f"invalid item at index {idx}, must be object with date and slots"}
            ), 400

        d = item.get("date")
        slots = item.get("slots", [])
        if not d:
            return jsonify({"msg": f"missing date at index {idx}"}), 400

        # Validate date
        try:
            parsed_date = datetime.fromisoformat(d).date()
        except Exception:
            return jsonify(
                {"msg": f"invalid date format at index {idx}, expected YYYY-MM-DD"}
            ), 400

        if not (today <= parsed_date <= max_date):
            return jsonify({"msg": f"date {d} must be within next 7 days"}), 400

        if not isinstance(slots, list):
            return jsonify({"msg": f"slots must be a list at index {idx}"}), 400

        seen_intervals = []  # list of (start_min, end_min, raw_slot_str)
        seen_slot_strings = set()

        for sidx, s in enumerate(slots):
            if not isinstance(s, str):
                return jsonify(
                    {"msg": f"slot must be string at index {idx}.{sidx}"}
                ), 400
            raw = s.strip()
            if not raw:
                continue

            # Parse either "HH:MM" or "HH:MM-HH:MM"
            if "-" in raw:
                parts = raw.split("-")
                if len(parts) != 2:
                    return jsonify(
                        {"msg": f"invalid slot format '{raw}' at index {idx}.{sidx}"}
                    ), 400
                start_s, end_s = parts[0].strip(), parts[1].strip()
                try:
                    start_min = _to_minutes(start_s)
                    end_min = _to_minutes(end_s)
                except Exception:
                    return jsonify(
                        {
                            "msg": f"invalid time in slot '{raw}' at index {idx}.{sidx}, expected HH:MM"
                        }
                    ), 400
                if end_min <= start_min:
                    return jsonify(
                        {
                            "msg": f"slot end must be after start in '{raw}' at index {idx}.{sidx}"
                        }
                    ), 400
            else:
                # Simple slot => default 30 minutes
                try:
                    start_min = _to_minutes(raw)
                except Exception:
                    return jsonify(
                        {
                            "msg": f"invalid time '{raw}' at index {idx}.{sidx}, expected HH:MM"
                        }
                    ), 400
                end_min = start_min + 30
                start_s = raw
                end_s = (datetime.strptime(raw, "%H:%M") + timedelta(minutes=30)).strftime(
                    "%H:%M"
                )

            # Overlap check against previously accepted intervals for this date
            overlapped = False
            for (a_start, a_end, _) in seen_intervals:
                if (start_min < a_end) and (a_start < end_min):
                    overlapped = True
                    break
            if overlapped:
                return jsonify(
                    {
                        "msg": f"slot '{raw}' at index {idx}.{sidx} overlaps with another slot for date {d}"
                    }
                ), 400

            # Normalize simple to "HH:MM" and ranges to "HH:MM-HH:MM"
            if "-" in raw:
                normalized_str = f"{start_s}-{end_s}"
            else:
                normalized_str = raw

            if normalized_str in seen_slot_strings:
                # Ignore duplicates (silent dedupe)
                continue

            seen_slot_strings.add(normalized_str)
            seen_intervals.append((start_min, end_min, normalized_str))

        # Sort intervals by start time and keep normalized strings in that order
        seen_intervals.sort(key=lambda x: x[0])
        normalized_slots = [tup[2] for tup in seen_intervals]
        normalized_by_date[parsed_date.isoformat()] = {
            "date": parsed_date.isoformat(),
            "slots": normalized_slots,
        }

    # ------------------------ MERGE WITH EXISTING AVAILABILITY ------------------------
    try:
        existing_raw = (
            doc.get_availability()
            if hasattr(doc, "get_availability")
            else (json.loads(doc.availability) if doc.availability else [])
        )
    except Exception:
        existing_raw = []

    existing_by_date = {}

    # Keep only existing dates in the same 7-day IST window, normalize shape
    for item in existing_raw:
        try:
            raw_date = item.get("date")
            if not raw_date:
                continue

            try:
                item_date = datetime.fromisoformat(raw_date).date()
            except Exception:
                try:
                    item_date = datetime.fromisoformat(raw_date.split("T")[0]).date()
                except Exception:
                    continue

            if not (today <= item_date <= max_date):
                continue

            slots = [s for s in (item.get("slots") or []) if isinstance(s, str)]
            existing_by_date[item_date.isoformat()] = {
                "date": item_date.isoformat(),
                "slots": slots,
            }
        except Exception:
            continue

    # Overlay / replace dates from the new payload
    for d_str, payload in normalized_by_date.items():
        existing_by_date[d_str] = payload

    # Build final list sorted by date
    final_ordered = [
        existing_by_date[d_str] for d_str in sorted(existing_by_date.keys())
    ]

    # ------------------------ PERSIST TO MODEL ------------------------
    try:
        doc.set_availability(final_ordered)
    except Exception:
        doc.availability = json.dumps(final_ordered)
    db.session.commit()

    # Invalidate any caches related to this doctor's availability
    try:
        invalidate_pattern("doctors:list*")
        invalidate_pattern("patient:doctors*")
        invalidate_key(f"doctor:{doc.id}:availability")
        invalidate_key(f"patient:doctor:{doc.id}:availability")
        invalidate_key("admin:dashboard")
    except Exception:
        pass

    return jsonify({"msg": "availability updated", "availability": final_ordered}), 200

# -------------------------------------------------------------------
# Doctor-facing availability GET
# -------------------------------------------------------------------
@doctor_bp.route("/<int:doctor_id>/availability", methods=["GET"])
@role_required("doctor")
def get_doctor_availability(doctor_id):
    """
    Return availability for the given doctor_id.

    Notes:
    - Requires doctor role in current auth scheme.
    - Uses cache key `doctor:{doctor_id}:availability` (via get_availability()).
    - Normalized to IST 'today..today+7' window.
    """
    # Single source of truth: helper handles cache get+set and normalization.
    try:
        av = get_availability(
            doctor_id,
            use_cache=True,
            cache_timeout=AVAILABILITY_CACHE_TIMEOUT,
        ) or []
    except Exception:
        # Fallback to raw model field if something goes wrong
        try:
            doc = Doctor.query.get_or_404(doctor_id)
            av = (
                doc.get_availability()
                if hasattr(doc, "get_availability")
                else (json.loads(doc.availability) if doc.availability else [])
            )
        except Exception:
            av = []

    return jsonify({"doctor_id": doctor_id, "availability": av}), 200
