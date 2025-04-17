# backend/admin.py
import os
import json
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from flask import Blueprint, request, jsonify, send_file
from sqlalchemy.exc import IntegrityError
from celery.result import AsyncResult

from backend.models import db
from backend.models.user import User
from backend.models.doctor import Doctor
from backend.models.patient import Patient
from backend.models.department import Department
from backend.models.appointment import Appointment
from backend.models.payment import Payment

from backend.utils import role_required
from backend.utils_conflict import overlaps  

IST = ZoneInfo("Asia/Kolkata")

from backend.cache import (
    cache,
    invalidate_key,
    invalidate_pattern,
    cache_get,
    cache_set,
)

# Use the same EXPORT_FOLDER convention as backend.tasks
EXPORT_FOLDER = os.environ.get(
    "EXPORT_FOLDER", os.path.join(os.getcwd(), "backend", "exports")
)

DEFAULT_APPT_DURATION = 30

# Cache policy constants (seconds)
ADMIN_DOCTOR_LIST_TTL = 30
ADMIN_DASHBOARD_TTL = 30
ADMIN_SPECIALIZATIONS_TTL = 300
ADMIN_PATIENT_SEARCH_TTL = 60

admin_bp = Blueprint("admin", __name__, url_prefix="/admin")


# =====================================================================
# Helper serialization functions
# =====================================================================

def doctor_to_dict(doc: Doctor):
    """
    Serialize a Doctor model for admin responses.

    IMPORTANT:
        - Availability is intentionally NOT included.
        - Only doctors themselves manage their availability via doctor APIs.
    """
    return {
        "id": doc.id,
        "user_id": doc.user.id,          # useful for /admin/user/<id>/activate
        "username": doc.user.username,
        "email": doc.user.email,
        "full_name": doc.full_name,
        "specialization": doc.specialization,
        "department_id": doc.department_id,
        "bio": doc.bio,
        "is_active": bool(doc.user.is_active),
    }


# =====================================================================
# Doctor management (admin-only)
# =====================================================================

# Create doctor (admin only)
@admin_bp.route("/doctor", methods=["POST"])
@role_required("admin")
def create_doctor():
    """
    Create a doctor + linked user (role=doctor).

    Expected JSON body:
      {
        "username": "...",      # required
        "email": "...",         # optional but recommended
        "password": "...",      # required
        "full_name": "...",
        "specialization": "...",
        "department_id": 1,
        "bio": "..."
      }

    NOTE: Availability is not handled here.
          Doctors will manage their own availability via doctor APIs.
    """
    data = request.get_json() or {}
    username = data.get("username")
    email = data.get("email")
    password = data.get("password")
    full_name = data.get("full_name")
    specialization = data.get("specialization")
    department_id = data.get("department_id")
    bio = data.get("bio")

    if not username or not password:
        return jsonify({"msg": "username and password required"}), 400

    if User.query.filter((User.username == username) | (User.email == email)).first():
        return jsonify({"msg": "username or email already exists"}), 409

    # 1) Create user with doctor role
    user = User(username=username, email=email, role="doctor")
    user.set_password(password)
    db.session.add(user)
    db.session.commit()

    # 2) Create doctor profile linked to user
    doc = Doctor(
        user_id=user.id,
        full_name=full_name,
        specialization=specialization,
        department_id=department_id,
        bio=bio,
    )
    db.session.add(doc)
    db.session.commit()

    # 3) Invalidate caches that depend on doctor list / counts
    invalidate_pattern("doctors:list*")
    invalidate_pattern("patient:doctors*")
    invalidate_key("admin:dashboard")
    invalidate_pattern("admin:search:patients*")

    return jsonify({"msg": "doctor created", "doctor": doctor_to_dict(doc)}), 201


# Update doctor
@admin_bp.route("/doctor/<int:doctor_id>", methods=["PUT"])
@role_required("admin")
def update_doctor(doctor_id):
    """
    Update doctor user + doctor profile fields.

    NOTE:
        - No availability management here.
        - Only simple profile updates from admin side.
    """
    doc = Doctor.query.get_or_404(doctor_id)
    data = request.get_json() or {}

    # Update user fields
    username = data.get("username")
    email = data.get("email")
    if username:
        doc.user.username = username
    if email:
        doc.user.email = email

    # Update doctor fields
    if "full_name" in data:
        doc.full_name = data.get("full_name")
    if "specialization" in data:
        doc.specialization = data.get("specialization")
    if "bio" in data:
        doc.bio = data.get("bio")
    if "department_id" in data:
        doc.department_id = data.get("department_id")

    db.session.commit()

    # Invalidate lists and dashboard counts
    invalidate_pattern("doctors:list*")
    invalidate_pattern("patient:doctors*")
    invalidate_key("admin:dashboard")
    invalidate_pattern("admin:search:patients*")

    return jsonify({"msg": "doctor updated", "doctor": doctor_to_dict(doc)}), 200


# List all departments (for dropdowns etc.)
@admin_bp.route("/departments", methods=["GET"])
@role_required("admin")
def list_departments():
    """
    Simple department listing for admin UIs / dropdowns.
    """
    depts = Department.query.order_by(Department.name).all()
    out = []
    for d in depts:
        out.append({
            "id": d.id,
            "name": d.name,
            "description": d.description,
        })
    return jsonify({"departments": out}), 200


# Get a single doctor
@admin_bp.route("/doctor/<int:doctor_id>", methods=["GET"])
@role_required("admin")
def get_doctor(doctor_id):
    """
    Fetch a single doctor's profile (no availability).
    """
    doc = Doctor.query.get_or_404(doctor_id)
    return jsonify({"doctor": doctor_to_dict(doc)}), 200


# List & search doctors
@admin_bp.route("/doctors", methods=["GET"])
@role_required("admin")
def list_doctors():
    """
    Admin doctor list/search.

    Filters:
      - specialization (partial, case-insensitive, on Doctor.specialization)
      - name           (partial, case-insensitive, on User.username)
      - department_id  (exact match)

    Cached in Redis with key:
      doctors:list:spec=<spec>:name=<name>:dept=<dept_id>

    TTL:
      ADMIN_DOCTOR_LIST_TTL seconds.
    """
    specialization = request.args.get("specialization", "")
    name = request.args.get("name", "")
    department_id = request.args.get("department_id", "")
    cache_key = f"doctors:list:spec={specialization}:name={name}:dept={department_id}"

    cached = cache_get(cache_key, default=None)
    if cached is not None:
        return jsonify(cached), 200

    q = Doctor.query.join(User).filter(User.role == "doctor")
    if specialization:
        q = q.filter(Doctor.specialization.ilike(f"%{specialization}%"))
    if name:
        q = q.filter(User.username.ilike(f"%{name}%"))
    if department_id:
        q = q.filter(Doctor.department_id == int(department_id))

    docs = q.all()
    payload = {"doctors": [doctor_to_dict(d) for d in docs]}

    cache_set(cache_key, payload, timeout=ADMIN_DOCTOR_LIST_TTL)
    return jsonify(payload), 200


# Soft-delete / blacklist doctor or hard delete
@admin_bp.route("/doctor/<int:doctor_id>", methods=["DELETE"])
@role_required("admin")
def delete_doctor(doctor_id):
    """
    Soft blacklist or hard-delete a doctor.

    Query behaviour:
      /admin/doctor/<id>?hard=true  -> hard delete doctor + user
      /admin/doctor/<id>            -> soft delete (user.is_active = False)
    """
    hard = request.args.get("hard", "false").lower() == "true"
    doc = Doctor.query.get_or_404(doctor_id)
    user = doc.user

    if hard:
        if doc.appointments:
            return jsonify({"msg": "doctor has appointment records; blacklist instead"}), 409
        db.session.delete(doc)
        db.session.delete(user)
        db.session.commit()
    else:
        # Soft blacklist: disable login
        user.is_active = False
        db.session.commit()

    # Invalidate admin & patient doctor lists, plus dashboard
    invalidate_pattern("doctors:list*")
    invalidate_pattern("patient:doctors*")
    invalidate_key("admin:dashboard")
    invalidate_pattern("admin:search:patients*")

    msg = "doctor and user permanently deleted" if hard else "doctor blacklisted (is_active=false)"
    return jsonify({"msg": msg}), 200


# =====================================================================
# User activation (for doctors or others)
# =====================================================================

@admin_bp.route("/user/<int:user_id>/activate", methods=["POST"])
@role_required("admin")
def activate_user(user_id):
    """
    Reactivate a user (set is_active = True).

    If user is a doctor, related doctor lists and dashboard are also invalidated.
    """
    user = User.query.get_or_404(user_id)
    user.is_active = True
    db.session.commit()

    # If this user is a doctor, clear related caches
    doc = Doctor.query.filter_by(user_id=user.id).first()
    if doc:
        invalidate_pattern("doctors:list*")
        invalidate_pattern("patient:doctors*")
        invalidate_key("admin:dashboard")
        invalidate_pattern("admin:search:patients*")

    return jsonify({"msg": "user activated", "user": user.to_dict()}), 200


# =====================================================================
# Appointment listing and admin-side status override
# =====================================================================

# List all appointments with optional filters
@admin_bp.route("/appointments", methods=["GET"])
@role_required("admin")
def list_appointments():
    """
    List all appointments with optional filters:

    Query params:
      - status:   "booked" | "completed" | "cancelled"
      - date_from: ISO date "YYYY-MM-DD"
      - date_to:   ISO date "YYYY-MM-DD"
    """
    q = Appointment.query
    status = request.args.get("status")
    date_from = request.args.get("date_from")
    date_to = request.args.get("date_to")

    if status:
        q = q.filter(Appointment.status == status)
    if date_from:
        q = q.filter(Appointment.date >= datetime.fromisoformat(date_from).date())
    if date_to:
        q = q.filter(Appointment.date <= datetime.fromisoformat(date_to).date())

    appts = q.order_by(Appointment.date.desc(), Appointment.time).all()
    result = []
    for a in appts:
        result.append({
            "id": a.id,
            "doctor_id": a.doctor_id,
            "doctor_username": a.doctor.user.username,
            "doctor_full_name": getattr(a.doctor, "full_name", None),
            "patient_id": a.patient_id,
            "patient_username": a.patient.user.username,
            "patient_full_name": getattr(a.patient, "full_name", None),
            "date": a.date.isoformat(),
            "time": a.time.strftime("%H:%M:%S"),
            "status": a.status,
        })
    return jsonify({"appointments": result}), 200


@admin_bp.route("/appointment/<int:appointment_id>/status", methods=["POST"])
@role_required("admin")
def admin_update_appointment_status(appointment_id):
    """
    Admin override to change appointment status.

    Body JSON:
      { "status": "booked" | "completed" | "cancelled" }
    """
    appt = Appointment.query.get_or_404(appointment_id)
    data = request.get_json() or {}
    status = data.get("status")

    if status not in ("booked", "completed", "cancelled"):
        return jsonify({"msg": "invalid status value"}), 400

    appt.status = status
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return jsonify({"msg": "that slot has since been booked by someone else"}), 409

    return jsonify({
        "msg": "status updated",
        "appointment": {"id": appt.id, "status": appt.status}
    }), 200


# =====================================================================
# Patient search, blacklist, and history (admin)
# =====================================================================

# Search patients (admin)
@admin_bp.route("/search/patients", methods=["GET"])
@role_required("admin")
def search_patients():
    """
    Admin patient search endpoint.

    Query param:
      q = free-text string

    Behaviour:
      - If q is digits only -> search by Patient.id
      - Else partial match on:
          * Patient.full_name
          * Patient.contact_number
          * User.username

    Cached in Redis key:
      admin:search:patients:q=<q>

    TTL:
      ADMIN_PATIENT_SEARCH_TTL seconds.
    """
    qstr = (request.args.get("q") or "").strip()
    cache_key = f"admin:search:patients:q={qstr}"

    cached = cache_get(cache_key, default=None)
    if cached is not None:
        return jsonify({"patients": cached}), 200

    # Base query (join user so we can expose username/email/is_active)
    q = Patient.query.join(User)

    if qstr:
        if qstr.isdigit():
            # Search by patient id
            q = q.filter(Patient.id == int(qstr))
        else:
            likeq = f"%{qstr}%"
            q = q.filter(
                (Patient.full_name.ilike(likeq)) |
                (Patient.contact_number.ilike(likeq)) |
                (User.username.ilike(likeq))
            )

    patients = q.all()
    res = []
    for p in patients:
        res.append({
            "id": p.id,
            "user_id": p.user.id if p.user else None,
            "username": p.user.username if p.user else None,
            "full_name": p.full_name,
            "contact_number": p.contact_number,
            "email": p.user.email if p.user else None,
            "is_active": bool(p.user.is_active) if p.user else False,
        })

    cache_set(cache_key, res, timeout=ADMIN_PATIENT_SEARCH_TTL)
    return jsonify({"patients": res}), 200


@admin_bp.route("/patient/<int:patient_id>", methods=["DELETE"])
@role_required("admin")
def delete_patient(patient_id):
    """
    Soft blacklist or hard-delete a patient.

    Query behaviour:
      /admin/patient/<id>?hard=true  -> delete patient + linked user
      /admin/patient/<id>            -> soft blacklist (user.is_active = False)

    Also invalidates patient search caches.
    """
    hard = request.args.get("hard", "false").lower() == "true"

    p = Patient.query.get_or_404(patient_id)
    user = p.user

    if hard:
        if p.appointments:
            return jsonify({"msg": "patient has appointment records; blacklist instead"}), 409
        db.session.delete(p)
        if user:
            db.session.delete(user)
        db.session.commit()
        msg = "patient and user permanently deleted"
    else:
        if not user:
            return jsonify({"msg": "patient has no linked user"}), 400
        user.is_active = False
        db.session.commit()
        msg = "patient blacklisted (is_active=false)"

    # Invalidate admin-side patient search cache
    invalidate_pattern("admin:search:patients*")

    return jsonify({"msg": msg}), 200


@admin_bp.route("/patient/<int:patient_id>/history", methods=["GET"])
@role_required("admin")
def admin_patient_history(patient_id):
    """
    Full appointment + treatment history for a patient (admin view).
    """
    appts = (
        Appointment.query
        .filter_by(patient_id=patient_id)
        .order_by(Appointment.date.desc(), Appointment.time)
        .all()
    )
    out = []
    for a in appts:
        tr = a.treatment
        out.append({
            "id": a.id,
            "doctor_id": a.doctor_id,
            "doctor_username": a.doctor.user.username,
            "doctor_full_name": getattr(a.doctor, "full_name", None),
            "date": a.date.isoformat(),
            "time": a.time.strftime("%H:%M"),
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
        })
    return jsonify({"history": out}), 200


# =====================================================================
# Doctor history (admin)
# =====================================================================

@admin_bp.route("/doctor/<int:doctor_id>/history", methods=["GET"])
@role_required("admin")
def admin_doctor_history(doctor_id):
    """
    Full appointment + treatment history for a doctor (admin view).
    """
    appts = (
        Appointment.query
        .filter_by(doctor_id=doctor_id)
        .order_by(Appointment.date.desc(), Appointment.time)
        .all()
    )
    out = []
    for a in appts:
        tr = a.treatment
        out.append({
            "id": a.id,
            "patient_id": a.patient_id,
            "patient_username": a.patient.user.username,
            "patient_full_name": getattr(a.patient, "full_name", None),
            "date": a.date.isoformat(),
            "time": a.time.strftime("%H:%M"),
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
        })
    return jsonify({"history": out}), 200


# =====================================================================
# Monthly reports (trigger, status, download)
# =====================================================================

# Trigger monthly report
@admin_bp.route("/reports/monthly/trigger", methods=["POST"])
@role_required("admin")
def trigger_monthly_report():
    """
    Trigger the monthly report Celery task.

    Expected JSON body:
      { "year": 2025, "month": 11 }

    Response:
      { "msg": "...", "task_id": "<celery_task_id>" }
    """
    data = request.get_json() or {}
    year = data.get("year")
    month = data.get("month")

    # Import the task lazily (avoids circular imports)
    try:
        from backend.tasks import monthly_report
    except ImportError:
        try:
            from backend.tasks import monthly_report as monthly_report
        except Exception as e:
            return jsonify({"msg": "monthly_report task not available", "error": str(e)}), 500

    task = monthly_report.apply_async(args=(year, month))
    return jsonify({"msg": "monthly report started", "task_id": task.id}), 202


# Check monthly report status
@admin_bp.route("/reports/status/<task_id>", methods=["GET"])
@role_required("admin")
def monthly_report_status(task_id):
    """
    Check Celery task status for a given monthly report generation.

    Response always JSON-serializable result (or a string fallback).
    """
    # Import celery instance lazily to avoid circular imports
    try:
        from backend.celery_app import celery
    except Exception as e:
        return jsonify({"msg": "celery app not available", "error": str(e)}), 500

    res = AsyncResult(task_id, app=celery)
    state = res.state

    # Safe-get result
    raw = None
    try:
        raw = res.result
    except Exception:
        raw = None

    # Ensure result is JSON-serializable; if not, stringify it
    import json as _json
    safe_result = None
    try:
        _json.dumps(raw)
        safe_result = raw
    except Exception:
        try:
            safe_result = str(raw)
        except Exception:
            safe_result = {"status": "UNSERIALIZABLE", "repr": repr(raw)}

    return jsonify({"task_id": task_id, "state": state, "result": safe_result}), 200


# Download monthly report by task_id (HTML-only)
@admin_bp.route("/reports/monthly/download/<task_id>", methods=["GET"])
@role_required("admin")
def admin_download_monthly_report(task_id):
    """
    Download the main HTML monthly report using the Celery task result.

    - Expects the task result to contain "files": [list_of_paths].
    - Picks the first HTML file as the primary combined report.
    """
    # Import celery instance lazily to avoid circular imports
    try:
        from backend.celery_app import celery
    except Exception as e:
        return jsonify({"msg": "celery app not available", "error": str(e)}), 500

    res = AsyncResult(task_id, app=celery)

    if res.state != "SUCCESS":
        return jsonify({"msg": "report not ready", "state": res.state}), 400

    data = res.result or {}
    if not isinstance(data, dict):
        return jsonify({"msg": "unexpected task result format"}), 500

    html_files = data.get("files") or []
    if not html_files:
        return jsonify({"msg": "no report file found in task result"}), 404

    # Take the first HTML file (combined "all doctors" report is first)
    target = html_files[0]

    # Use the same base folder as Celery tasks
    exports_base = os.path.abspath(EXPORT_FOLDER)
    if not os.path.isdir(exports_base):
        return jsonify({"msg": "exports directory not found on server"}), 500

    # Resolve relative vs absolute path
    if not os.path.isabs(target):
        candidate = os.path.abspath(os.path.join(exports_base, target))
    else:
        candidate = os.path.abspath(target)

    # Security check: requested file must be inside exports_base
    try:
        common = os.path.commonpath([exports_base, candidate])
    except Exception:
        return jsonify({"msg": "invalid path from task result"}), 400

    if common != exports_base:
        return jsonify({"msg": "forbidden - file outside permitted directory"}), 403

    if not os.path.isfile(candidate):
        return jsonify({"msg": "report file not found"}), 404

    return send_file(candidate, as_attachment=True, download_name=os.path.basename(candidate))


# Download any report file given a relative or absolute path (admin-only)
@admin_bp.route("/reports/download", methods=["GET"])
@role_required("admin")
def download_report():
    """
    Download a report file.

    Query options:
      - ?path=/absolute/path/to/file
      - ?name=relative/path/inside/exports

    All downloads are restricted to the EXPORT_FOLDER root for safety.
    """
    # GET param ?path=/absolute/path/to/file OR ?name=reports/filename
    path = request.args.get("path")
    name = request.args.get("name")

    # Compute exports base dir (project/backend/exports) in sync with Celery
    exports_base = os.path.abspath(EXPORT_FOLDER)

    # Ensure exports folder exists (safety)
    if not os.path.isdir(exports_base):
        return jsonify({"msg": "exports directory not found on server"}), 500

    if not path and not name:
        return jsonify({"msg": "path or name query param required"}), 400

    if name:
        # Allow names relative to exports directory (e.g. "reports/index_202511.json")
        candidate = os.path.abspath(os.path.join(exports_base, name))
    else:
        candidate = os.path.abspath(path)

    # Security check: requested file must be inside exports_base
    try:
        common = os.path.commonpath([exports_base, candidate])
    except Exception:
        return jsonify({"msg": "invalid path"}), 400

    if common != exports_base:
        return jsonify({"msg": "forbidden - file outside permitted directory"}), 403

    if not os.path.isfile(candidate):
        return jsonify({"msg": "file not found"}), 404

    return send_file(candidate, as_attachment=True, download_name=os.path.basename(candidate))


# =====================================================================
# Daily reminder (manual trigger)
# =====================================================================

@admin_bp.route("/reminders/daily/trigger", methods=["POST"])
@role_required("admin")
def trigger_daily_reminder():
    """
    Manually trigger whatever "daily reminder" task is configured.

    Tries to import:
      - backend.tasks.daily_reminder
      - backend.tasks.daily_reminder_stub  (fallback)

    Returns a Celery task_id.
    """
    try:
        # Prefer 'daily_reminder' if it exists
        from backend.tasks import daily_reminder as dr
    except Exception:
        try:
            from backend.tasks import daily_reminder_stub as dr
        except Exception as e:
            return jsonify({"msg": "daily reminder task not available", "error": str(e)}), 500

    task = dr.apply_async()
    return jsonify({"msg": "daily reminder task started", "task_id": task.id}), 202


# =====================================================================
# Admin dashboard summary (high-level counts)
# =====================================================================

@admin_bp.route("/dashboard", methods=["GET"])
@role_required("admin")
def admin_dashboard():
    """
    Admin dashboard summary data:

    - totals:
        * users
        * doctors
        * patients
        * appointments
    - appointments:
        * today
        * upcoming_7_days
    - doctors_by_department:
        * list of { department_id, department_name, doctor_count }

    Cached briefly under key "admin:dashboard".
    """
    from backend.models.user import User
    from backend.models.doctor import Doctor
    from backend.models.patient import Patient
    from backend.models.appointment import Appointment
    from backend.models.department import Department
    from datetime import date, timedelta

    # Try short-term cache first
    cache_key = "admin:dashboard"
    cached = cache_get(cache_key, default=None)
    if cached is not None:
        return jsonify(cached), 200

    today = date.today()
    next_7 = today + timedelta(days=7)

    total_users = User.query.count()
    total_doctors = Doctor.query.count()
    total_patients = Patient.query.count()
    total_appointments = Appointment.query.count()

    # Appointments today and upcoming 7 days
    appts_today = Appointment.query.filter(Appointment.date == today).count()
    appts_upcoming = (
        Appointment.query
        .filter(Appointment.date > today, Appointment.date <= next_7)
        .count()
    )

    # Doctors per department (name -> count)
    depts = Department.query.all()
    doctors_by_department = []
    for d in depts:
        doctors_by_department.append({
            "department_id": d.id,
            "department_name": d.name,
            "doctor_count": Doctor.query.filter_by(department_id=d.id).count(),
        })

    payload = {
        "totals": {
            "users": total_users,
            "doctors": total_doctors,
            "patients": total_patients,
            "appointments": total_appointments,
        },
        "appointments": {
            "today": appts_today,
            "upcoming_7_days": appts_upcoming,
        },
        "doctors_by_department": doctors_by_department,
    }

    cache_set(cache_key, payload, timeout=ADMIN_DASHBOARD_TTL)
    return jsonify(payload), 200


# =====================================================================
# Specializations (for filters / dropdowns)
# =====================================================================

@admin_bp.route("/specializations", methods=["GET"])
@role_required("admin")
def list_specializations():
    """
    Return distinct non-null doctor specializations for filters / dropdowns.

    Cached under key "admin:specializations".
    """
    from backend.models.doctor import Doctor

    cache_key = "admin:specializations"
    cached = cache_get(cache_key, default=None)
    if cached is not None:
        return jsonify({"specializations": cached}), 200

    # Gather non-null specializations
    specs = (
        db.session.query(Doctor.specialization)
        .filter(Doctor.specialization.isnot(None))
        .distinct()
        .all()
    )

    # Convert list of tuples → list of strings
    specializations = [s[0] for s in specs if s[0]]

    cache_set(cache_key, specializations, timeout=ADMIN_SPECIALIZATIONS_TTL)
    return jsonify({"specializations": specializations}), 200


# =====================================================================
# Weekly analytics (upcoming, booked only)
# =====================================================================

@admin_bp.route("/analytics/weekly", methods=["GET"])
@role_required("admin")
def admin_analytics_weekly():
    """
    Upcoming analytics for admin (no historical data, only future window).

    Time window (IST):
      today .. today + 7 days  (8 days total)

    Returns JSON:
      {
        "range": {
          "start": "YYYY-MM-DD",
          "end":   "YYYY-MM-DD"
        },
        "by_day": {
          "YYYY-MM-DD": booked_appointment_count,
          ...
        },
        "by_department": {
          "Department Name": count,
          ...
        },
        "by_doctor": {
          "Doctor Full Name or ID": count,
          ...
        }
      }
    """
    from backend.models.doctor import Doctor
    from backend.models.department import Department  # noqa

    today = datetime.now(IST).date()
    end_date = today + timedelta(days=7)

    # Only upcoming, only booked
    appts = (
        Appointment.query
        .filter(
            Appointment.date >= today,
            Appointment.date <= end_date,
            Appointment.status == "booked",
        )
        .all()
    )

    # Pre-fill 8 days: today..today+7
    by_day = {}
    for i in range(8):
        d = today + timedelta(days=i)
        by_day[d.isoformat()] = 0

    by_department = {}
    by_doctor = {}

    for a in appts:
        if not a.date:
            continue

        d_str = a.date.isoformat()
        if d_str in by_day:
            by_day[d_str] += 1

        # Department
        doc = getattr(a, "doctor", None)
        dep = getattr(doc, "department", None) if doc else None
        dep_name = getattr(dep, "name", None)
        if dep_name:
            by_department[dep_name] = by_department.get(dep_name, 0) + 1

        # Doctor (full-name preferred)
        if doc:
            doc_name = (
                getattr(doc, "full_name", None)
                or f"Doctor #{getattr(doc, 'id', '')}"
            )
            by_doctor[doc_name] = by_doctor.get(doc_name, 0) + 1

    return jsonify(
        {
            "range": {
                "start": today.isoformat(),
                "end": end_date.isoformat(),
            },
            "by_day": by_day,
            "by_department": by_department,
            "by_doctor": by_doctor,
        }
    ), 200


# =====================================================================
# Payments listing (admin)
# =====================================================================

@admin_bp.route("/payments", methods=["GET"])
@role_required("admin")
def admin_list_payments():
    """
    Simple list of all payments for admin.

    Useful for:
      - tables in admin UI
      - CSV export
      - basic financial checks

    Each item includes:
      - payment data (via Payment.to_dict())
      - patient_name
      - doctor_name
      - appointment_status
      - appointment_date
      - appointment_time
    """
    pays = Payment.query.order_by(Payment.created_at.desc()).all()
    out = []
    for p in pays:
        appt = p.appointment
        patient = p.patient
        patient_name = getattr(patient, "full_name", None) or f"Patient #{p.patient_id}"
        doc = getattr(appt, "doctor", None) if appt else None
        doc_name = getattr(doc, "full_name", None) or (
            f"Doctor #{appt.doctor_id}" if appt else "Unknown doctor"
        )

        out.append(
            {
                **p.to_dict(),
                "patient_name": patient_name,
                "doctor_name": doc_name,
                "appointment_status": appt.status if appt else None,
                "appointment_date": appt.date.isoformat() if (appt and appt.date) else None,
                "appointment_time": appt.time.strftime("%H:%M") if (appt and appt.time) else None,
            }
        )
    return jsonify({"payments": out}), 200

