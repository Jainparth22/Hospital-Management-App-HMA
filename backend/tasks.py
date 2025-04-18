# backend/tasks.py
# ---------------------------------------------------------------------
# Celery tasks for Demo General Hospital
#
# Includes:
#   - export_patient_treatments   (CSV export per patient)
#   - daily_reminder_stub         (same-day appointment HTML sheet)
#   - prune_doctor_availability   (availability window maintenance)
#   - monthly_report              (HTML monthly doctor reports)
#
# All tasks are named under the namespace: backend.tasks.*
# ---------------------------------------------------------------------

import os
import csv
import json
import traceback
from datetime import datetime, date, timedelta, timezone

from html import escape

from celery import shared_task

from backend.utils import csv_safe

# IST timezone
IST = timezone(timedelta(hours=5, minutes=30))

# Base export folder (shared with Flask admin)
EXPORT_FOLDER = os.environ.get(
    "EXPORT_FOLDER", os.path.join(os.getcwd(), "backend", "exports")
)
os.makedirs(EXPORT_FOLDER, exist_ok=True)


def _make_flask_app():
    """Import Flask app lazily so Celery workers can create an app context."""
    from backend.app import create_app
    return create_app()


# ----------------------------------------------------------------------
# 1. PATIENT EXPORT (CSV)
# ----------------------------------------------------------------------
@shared_task(bind=True, name="backend.tasks.export_patient_treatments")
def export_patient_treatments(self, patient_id):
    """
    Export treatments CSV for a patient.

    Returns dict:
      {"status":"SUCCESS","file": absolute_filepath}
    or:
      {"status":"FAIL","error":..., "trace":...}

    - All dates/times treated as IST-local (no UTC labels).
    - No usernames in output, only full names or "Doctor #id" / "Patient #id".
    """
    try:
        app = _make_flask_app()
        with app.app_context():
            from backend.models.appointment import Appointment

            appts = (
                Appointment.query
                .filter_by(patient_id=patient_id)
                .order_by(Appointment.date.desc(), Appointment.time)
                .all()
            )

            ts_ist = datetime.now(IST).strftime("%Y%m%d%H%M%S")
            filename = f"treatments_patient_{patient_id}_{ts_ist}.csv"
            filepath = os.path.join(EXPORT_FOLDER, filename)

            with open(filepath, "w", newline="", encoding="utf-8") as csvfile:
                writer = csv.writer(csvfile)
                writer.writerow([
                    "Appointment_id",
                    "Date",
                    "Time",
                    "Status",
                    "Doctor_id",
                    "Doctor_name",
                    "Patient_id",
                    "Patient_name",
                    "Diagnosis",
                    "Prescription",
                    "Notes",
                    "Next_Visit_Suggested",
                ])

                for a in appts:
                    try:
                        tr = getattr(a, "treatment", None)

                        # Doctor full name
                        try:
                            doc_obj = getattr(a, "doctor", None)
                            doc_user = getattr(doc_obj, "user", None)
                            doctor_name = (
                                getattr(doc_obj, "full_name", None)
                                or getattr(doc_user, "full_name", None)
                                or f"Doctor #{getattr(a, 'doctor_id', '')}"
                            )
                        except Exception:
                            doctor_name = f"Doctor #{getattr(a, 'doctor_id', '')}"

                        # Patient full name
                        try:
                            pat_obj = getattr(a, "patient", None)
                            pat_user = getattr(pat_obj, "user", None)
                            patient_name = (
                                getattr(pat_obj, "full_name", None)
                                or getattr(pat_user, "full_name", None)
                                or f"Patient #{getattr(a, 'patient_id', '')}"
                            )
                        except Exception:
                            patient_name = f"Patient #{getattr(a, 'patient_id', '')}"

                        date_str = a.date.isoformat() if getattr(a, "date", None) else ""
                        time_str = a.time.strftime("%H:%M") if getattr(a, "time", None) else ""

                        next_visit_str = ""
                        if tr and getattr(tr, "next_visit_suggested", None):
                            try:
                                next_visit_str = tr.next_visit_suggested.isoformat()
                            except Exception:
                                next_visit_str = ""

                        row = [
                            getattr(a, "id", ""),
                            date_str,
                            time_str,
                            getattr(a, "status", "") or "",
                            getattr(a, "doctor_id", "") or "",
                            doctor_name,
                            getattr(a, "patient_id", "") or "",
                            patient_name,
                            tr.diagnosis if tr and getattr(tr, "diagnosis", None) else "",
                            tr.prescription if tr and getattr(tr, "prescription", None) else "",
                            tr.notes if tr and getattr(tr, "notes", None) else "",
                            next_visit_str,
                        ]
                        writer.writerow([csv_safe(v) for v in row])

                    except Exception:
                        trace = traceback.format_exc()
                        app.logger.exception(
                            "Failed to write appointment %s",
                            getattr(a, "id", "(unknown)")
                        )
                        writer.writerow([
                            getattr(a, "id", ""),
                            "ERROR",
                            "",
                            "",
                            "",
                            "",
                            "",
                            "",
                            str(trace)[:180],
                            "",
                            "",
                            "",
                        ])

            abs_fp = os.path.abspath(filepath)
            return {"status": "SUCCESS", "file": abs_fp}

    except Exception as e:
        tb = traceback.format_exc()
        try:
            os.makedirs(EXPORT_FOLDER, exist_ok=True)
            logpath = os.path.join(EXPORT_FOLDER, "export_task_errors.log")
            with open(logpath, "a", encoding="utf-8") as lf:
                lf.write(f"\n\n--- {datetime.now(IST).isoformat()} ---\n")
                lf.write(f"patient_id={patient_id}\n")
                lf.write(tb)
        except Exception:
            pass
        return {"status": "FAIL", "error": type(e).__name__}


# ----------------------------------------------------------------------
# 2. DAILY REMINDER (IST)
# Runs daily at 08:00 IST via Celery Beat.
# Fetches all booked appointments for today, generates an HTML reminder
# sheet, and logs the results. Email/webhook hooks can be added here.
# ----------------------------------------------------------------------
@shared_task(bind=True, name="backend.tasks.daily_reminder")
def daily_reminder(self):
    """
    Build a same-day appointment summary (IST) AND write a simple HTML
    "reminder sheet" to backend/exports/reminders/.

    Returns JSON summary including the reminder file path, e.g.:

    {
      "status": "SUCCESS",
      "date": "YYYY-MM-DD",
      "count": N,
      "appointments": [...],
      "reminder_file": "/abs/path/to/backend/exports/reminders/reminders_YYYYMMDD.html"
    }
    """
    try:
        app = _make_flask_app()
        with app.app_context():
            from backend.models.appointment import Appointment

            now_ist = datetime.now(IST)
            today = now_ist.date()

            appts_today = (
                Appointment.query
                .filter_by(date=today, status="booked")
                .order_by(Appointment.time)
                .all()
            )

            summary_list = []
            for a in appts_today:
                # patient
                try:
                    patient_obj = getattr(a, "patient", None)
                    patient_user = getattr(patient_obj, "user", None)
                    patient_name = (
                        getattr(patient_obj, "full_name", None)
                        or getattr(patient_user, "full_name", None)
                        or getattr(patient_user, "username", None)
                        or f"Patient #{getattr(a, 'patient_id', '')}"
                    )
                    patient_contact = getattr(patient_obj, "contact_number", None) or ""
                except Exception:
                    patient_name = f"Patient #{getattr(a, 'patient_id', '')}"
                    patient_contact = ""

                # doctor
                try:
                    doctor_obj = getattr(a, "doctor", None)
                    doctor_user = getattr(doctor_obj, "user", None)
                    doctor_name = (
                        getattr(doctor_obj, "full_name", None)
                        or getattr(doctor_user, "full_name", None)
                        or getattr(doctor_user, "username", None)
                        or f"Doctor #{getattr(a, 'doctor_id', '')}"
                    )
                except Exception:
                    doctor_name = f"Doctor #{getattr(a, 'doctor_id', '')}"

                time_str = a.time.strftime("%H:%M") if getattr(a, "time", None) else ""

                summary_list.append({
                    "id": a.id,
                    "date": today.isoformat(),
                    "time": time_str,
                    "doctor_name": doctor_name,
                    "patient_name": patient_name,
                    "patient_contact": patient_contact,
                    "status": a.status,
                })

            reminders_dir = os.path.join(EXPORT_FOLDER, "reminders")
            os.makedirs(reminders_dir, exist_ok=True)

            fname_date = today.strftime("%Y%m%d")
            filename = f"reminders_{fname_date}.html"
            filepath = os.path.join(reminders_dir, filename)

            rows_html = ""
            for item in summary_list:
                rows_html += (
                    "<tr>"
                    f"<td>{escape(str(item['id']))}</td>"
                    f"<td>{escape(str(item['time']))}</td>"
                    f"<td>{escape(str(item['doctor_name']))}</td>"
                    f"<td>{escape(str(item['patient_name']))}</td>"
                    f"<td>{escape(str(item['patient_contact']))}</td>"
                    f"<td>{escape(str(item['status']))}</td>"
                    "</tr>\n"
                )

            with open(filepath, "w", encoding="utf-8") as fh:
                fh.write(
                    "<html><head><meta charset='utf-8'>"
                    "<title>Daily Reminders</title>"
                    "<style>"
                    "body { font-family: system-ui, -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif; background:#0e1116; color:#e6e9ef; }"
                    "table { border-collapse: collapse; width: 100%; }"
                    "th, td { border: 1px solid #333; padding: 6px 8px; font-size: 13px; }"
                    "th { background: #111827; text-align: left; }"
                    "h1 { font-size: 18px; margin-bottom: 4px; }"
                    "p.meta { font-size: 12px; color: #a6adbb; }"
                    "</style>"
                    "</head><body>"
                )
                fh.write(f"<h1>Daily Appointment Reminders — {today.isoformat()}</h1>\n")
                fh.write(
                    f"<p class='meta'>Generated at {now_ist.isoformat()} (IST). "
                    f"Total booked appointments: {len(summary_list)}</p>\n"
                )

                if summary_list:
                    fh.write(
                        "<table>"
                        "<thead><tr>"
                        "<th>Appt ID</th><th>Time</th><th>Doctor</th>"
                        "<th>Patient</th><th>Contact</th><th>Status</th>"
                        "</tr></thead><tbody>"
                    )
                    fh.write(rows_html)
                    fh.write("</tbody></table>")
                else:
                    fh.write("<p>No booked appointments for today.</p>")

                fh.write("</body></html>")

            from backend.models.appointment import Appointment as Visit
            from backend.notify import post_chat, send_html
            emailed = 0
            for visit in Visit.query.filter_by(date=today, status="booked").all():
                user = visit.patient.user if visit.patient else None
                if user and send_html(user.email, "Your appointment today",
                                      f"<p>You have an appointment today at "
                                      f"{visit.time.strftime('%H:%M')}.</p>"):
                    emailed += 1
            post_chat(f"{len(summary_list)} appointment(s) booked for {today.isoformat()}")

            return {
                "status": "SUCCESS",
                "emailed": emailed,
                "date": today.isoformat(),
                "count": len(summary_list),
                "appointments": summary_list,
                "reminder_file": os.path.abspath(filepath),
            }

    except Exception as e:
        tb = traceback.format_exc()
        try:
            os.makedirs(EXPORT_FOLDER, exist_ok=True)
            logpath = os.path.join(EXPORT_FOLDER, "export_task_errors.log")
            with open(logpath, "a", encoding="utf-8") as lf:
                lf.write(f"\n\n--- {datetime.utcnow().isoformat()} --- daily_reminder_stub error ---\n")
                lf.write(tb)
        except Exception:
            pass
        return {"status": "FAIL", "error": type(e).__name__}


# Backward-compatible alias so old beat_schedule entries still work
daily_reminder_stub = daily_reminder


# ----------------------------------------------------------------------
# 3. AVAILABILITY PRUNER (IST TODAY)
# ----------------------------------------------------------------------
@shared_task(bind=True, name="backend.tasks.prune_doctor_availability")
def prune_doctor_availability(self, keep_days: int = 7):
    """
    Keep only availability entries in [today_IST, today_IST + keep_days].

    Also ensures any appointment times within that window are present
    in the slots, and invalidates doctor:{id}:availability cache keys.
    """
    try:
        app = _make_flask_app()
        with app.app_context():
            from backend.models.doctor import Doctor
            try:
                from backend.models import db as _db
            except Exception:
                from backend.models import db
                _db = db

            try:
                from backend.cache import invalidate_key
            except Exception:
                def invalidate_key(k):
                    return None

            from backend.models.appointment import Appointment

            today = datetime.now(IST).date()
            max_date = today + timedelta(days=int(keep_days))

            total_doctors = 0
            changed = 0
            details = []

            doctors = Doctor.query.all()
            for d in doctors:
                total_doctors += 1
                try:
                    try:
                        from backend.doctor import get_availability as _get_av
                    except Exception:
                        _get_av = None

                    if _get_av:
                        raw = _get_av(d.id, use_cache=False) or []
                    else:
                        raw = (
                            d.get_availability()
                            if hasattr(d, "get_availability")
                            else (json.loads(d.availability) if d.availability else [])
                        )
                except Exception:
                    raw = []

                try:
                    appts_in_window = (
                        Appointment.query
                        .filter(
                            Appointment.doctor_id == d.id,
                            Appointment.date >= today,
                            Appointment.date <= max_date,
                        )
                        .all()
                    )
                except Exception:
                    appts_in_window = []

                appt_map = {}
                for a in appts_in_window:
                    try:
                        dt = a.date.isoformat()
                        t = a.time.strftime("%H:%M") if getattr(a, "time", None) else None
                        if t:
                            appt_map.setdefault(dt, set()).add(t)
                    except Exception:
                        continue

                new_list = []
                for item in raw:
                    try:
                        item_date_str = item.get("date")
                        if not item_date_str:
                            continue
                        try:
                            item_date = datetime.fromisoformat(item_date_str).date()
                        except Exception:
                            try:
                                item_date = datetime.fromisoformat(
                                    item_date_str.split("T")[0]
                                ).date()
                            except Exception:
                                continue

                        if today <= item_date <= max_date:
                            slots = item.get("slots") or []
                            cleaned_slots = [s for s in slots if isinstance(s, str)]
                            seen = set()
                            deduped = []
                            for s in cleaned_slots:
                                if s not in seen:
                                    seen.add(s)
                                    deduped.append(s)

                            appt_times = appt_map.get(item_date.isoformat(), set())
                            for at in sorted(appt_times):
                                if at not in seen:
                                    deduped.append(at)
                                    seen.add(at)

                            new_list.append({
                                "date": item_date.isoformat(),
                                "slots": deduped,
                            })
                    except Exception:
                        continue

                for adate, timeset in appt_map.items():
                    if not any(n.get("date") == adate for n in new_list):
                        new_list.append({
                            "date": adate,
                            "slots": sorted(timeset),
                        })

                try:
                    old_json = json.dumps(raw, sort_keys=True)
                except Exception:
                    old_json = repr(raw)
                try:
                    new_json = json.dumps(new_list, sort_keys=True)
                except Exception:
                    new_json = repr(new_list)

                if old_json != new_json:
                    try:
                        if hasattr(d, "set_availability"):
                            d.set_availability(new_list)
                        else:
                            d.availability = json.dumps(new_list)
                        _db.session.add(d)
                        invalidate_key(f"doctor:{d.id}:availability")
                        changed += 1
                        details.append({
                            "doctor_id": d.id,
                            "old_count": len(raw) if raw else 0,
                            "new_count": len(new_list),
                        })
                    except Exception:
                        app.logger.exception(
                            "Failed to update availability for doctor %s",
                            getattr(d, "id", "(unknown)"),
                        )

            try:
                if changed:
                    _db.session.commit()
            except Exception:
                app.logger.exception("Failed to commit prune changes")

            return {
                "status": "SUCCESS",
                "total_doctors_scanned": total_doctors,
                "doctors_changed": changed,
                "details_sample": details[:50],
            }
    except Exception as e:
        tb = traceback.format_exc()
        try:
            os.makedirs(EXPORT_FOLDER, exist_ok=True)
            logpath = os.path.join(EXPORT_FOLDER, "prune_task_errors.log")
            with open(logpath, "a", encoding="utf-8") as lf:
                lf.write(f"\n\n--- {datetime.now(IST).isoformat()} ---\n")
                lf.write(str(e) + "\n")
                lf.write(tb)
        except Exception:
            pass
        return {"status": "FAIL", "error": type(e).__name__}


# ----------------------------------------------------------------------
# 4. MONTHLY REPORT (HTML ONLY, DARK, IST)
# ----------------------------------------------------------------------
@shared_task(bind=True, name="backend.tasks.monthly_report")
def monthly_report(self, year=None, month=None):
    """
    Generate monthly HTML reports:
      - One combined "all doctors" report
      - One per-doctor report

    Returns:
      {
        "status": "SUCCESS",
        "files": [abs_all_doctors_html, abs_doc1_html, ...],
        "relative_names": [...],
        "count": N
      }
    """
    try:
        now = datetime.now(IST)
        # On the 1st (the scheduled run) report the month that just ended.
        covered = now - timedelta(days=1) if now.day == 1 else now
        try:
            y = int(year) if year is not None else covered.year
            m = int(month) if month is not None else covered.month
        except Exception:
            y, m = covered.year, covered.month

        if not (1 <= m <= 12):
            return {"status": "FAIL", "error": "invalid month value"}

        generated_str = now.isoformat(timespec="seconds")

        # Dark HTML CSS, browser-only
        REPORT_CSS = """
<style>
:root {
  --bg: #0e1116;
  --surface: #141922;
  --text: #e6e9ef;
  --muted: #a6adbb;
  --primary: #4aa8ff;
  --primary-2: #67d0ff;
  --card-border: rgba(255,255,255,0.12);
  --radius: 16px;
  --radius-sm: 12px;
  --shadow: 0 8px 28px rgba(0,0,0,0.35);
}
html, body {
  margin: 0;
  padding: 0;
  background: radial-gradient(900px 600px at 70% -10%, rgba(74,168,255,0.12), transparent 55%),
              radial-gradient(800px 500px at -10% 20%, rgba(46,230,166,0.10), transparent 50%),
              var(--bg);
  color: var(--text);
  font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", system-ui, sans-serif;
  font-size: 12px;
}
.report-root {
  padding: 24px 20px 32px;
}
.container {
  max-width: 1000px;
  margin: 0 auto;
}
.report-header {
  margin: 0 auto 24px auto;
  padding: 16px 20px;
  border-radius: var(--radius);
  background: linear-gradient(135deg, rgba(74,168,255,0.20), rgba(46,230,166,0.15));
  box-shadow: var(--shadow);
  border: 1px solid var(--card-border);
  display: flex;
  justify-content: space-between;
  gap: 12px;
}
.report-title {
  margin: 0;
  font-size: 20px;
  letter-spacing: 0.6px;
}
.report-subtitle {
  margin: 4px 0 0 0;
  font-size: 12px;
  color: var(--muted);
}
.report-header-meta {
  display: flex;
  flex-direction: column;
  align-items: flex-end;
  gap: 4px;
  font-size: 11px;
}
.report-meta-chip {
  padding: 4px 8px;
  border-radius: 999px;
  background: rgba(0,0,0,0.35);
  border: 1px solid rgba(255,255,255,0.18);
}
.report-section {
  background: linear-gradient(180deg, rgba(255,255,255,0.06), rgba(255,255,255,0.02));
  border-radius: var(--radius);
  border: 1px solid var(--card-border);
  box-shadow: var(--shadow);
  padding: 14px 16px 16px;
  margin-bottom: 18px;
}
.report-doctor {
  margin: 0 0 4px 0;
  font-size: 15px;
}
.report-spec {
  font-size: 11px;
  color: var(--muted);
}
.report-meta {
  margin: 0 0 10px 0;
  font-size: 11px;
  color: var(--muted);
}
.report-table-wrapper {
  overflow: hidden;
  border-radius: var(--radius-sm);
  border: 1px solid rgba(255,255,255,0.12);
  background: rgba(0,0,0,0.25);
}
.report-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 11px;
}
.report-table thead {
  background: rgba(15, 23, 42, 0.95);
}
.report-table th,
.report-table td {
  padding: 6px 8px;
  border-bottom: 1px solid rgba(148,163,184,0.35);
}
.report-table th {
  text-align: left;
  font-weight: 600;
  color: #e5e7eb;
}
.report-table tbody tr:nth-child(even) {
  background: rgba(15,23,42,0.75);
}
.report-table tbody tr:nth-child(odd) {
  background: rgba(15,23,42,0.55);
}
.report-table tbody tr:hover {
  background: rgba(74,168,255,0.18);
}
.report-footer {
  max-width: 1000px;
  margin: 18px auto 0 auto;
  font-size: 10px;
  color: var(--muted);
  border-top: 1px solid rgba(255,255,255,0.16);
  padding-top: 8px;
}
</style>
"""

        app = _make_flask_app()
        with app.app_context():
            from backend.models.doctor import Doctor
            from backend.models.appointment import Appointment
            from backend.models.user import User
            import calendar

            start_date = datetime(y, m, 1).date()
            last_day = calendar.monthrange(y, m)[1]
            end_date = datetime(y, m, last_day).date()

            reports_dir = os.path.join(EXPORT_FOLDER, "reports")
            os.makedirs(reports_dir, exist_ok=True)

            html_files = []
            all_sections_html = ""

            doctors = Doctor.query.join(User).filter(User.role == "doctor").all()

            def _wrap_html(body_html: str, page_title: str) -> str:
                return f"""<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8" />
<title>{page_title}</title>
{REPORT_CSS}
</head>
<body>
<div class="report-root">
  <header class="report-header">
    <div>
      <h1 class="report-title">Demo General Hospital — Monthly Clinical Report</h1>
      <p class="report-subtitle">Month: {y}-{m:02d}</p>
    </div>
    <div class="report-header-meta">
      <div class="report-meta-chip">Generated: {generated_str}</div>
      <div class="report-meta-chip">Timezone: IST (UTC+05:30)</div>
    </div>
  </header>
  <main class="container">
    {body_html}
  </main>
  <footer class="report-footer">
    Internal report. Auto-generated by backend.tasks.monthly_report.
  </footer>
</div>
</body>
</html>
"""

            def _write_html(section_html: str, base_filename: str, page_title: str):
                html_path = os.path.join(reports_dir, base_filename + ".html")
                full_html = _wrap_html(section_html, page_title)
                with open(html_path, "w", encoding="utf-8") as fh:
                    fh.write(full_html)
                return os.path.abspath(html_path)

            # Per-doctor sections
            for doc in doctors:
                appts = (
                    Appointment.query
                    .filter(
                        Appointment.doctor_id == doc.id,
                        Appointment.date >= start_date,
                        Appointment.date <= end_date,
                    )
                    .order_by(Appointment.date, Appointment.time)
                    .all()
                )

                rows_html = ""
                for a in appts:
                    tr = a.treatment
                    try:
                        patient_obj = getattr(a, "patient", None)
                        patient_user = getattr(patient_obj, "user", None)
                        patient_name = (
                            getattr(patient_obj, "full_name", None)
                            or getattr(patient_user, "full_name", None)
                            or getattr(patient_user, "username", None)
                            or f"Patient #{getattr(a, 'patient_id', '')}"
                        )
                    except Exception:
                        patient_name = f"Patient #{getattr(a, 'patient_id', '')}"

                    diagnosis = tr.diagnosis if tr else ""
                    prescription = tr.prescription if tr else ""
                    notes = tr.notes if tr else ""
                    next_visit = (
                        tr.next_visit_suggested.isoformat()
                        if tr and getattr(tr, "next_visit_suggested", None)
                        else ""
                    )

                    date_str = a.date.isoformat() if getattr(a, "date", None) else ""
                    time_str = a.time.strftime("%H:%M") if getattr(a, "time", None) else ""
                    status_str = getattr(a, "status", "") or ""

                    rows_html += (
                        "<tr>"
                        f"<td>{a.id}</td>"
                        f"<td>{date_str}</td>"
                        f"<td>{time_str}</td>"
                        f"<td>{escape(str(patient_name or ''))}</td>"
                        f"<td>{escape(str(status_str or ''))}</td>"
                        f"<td>{escape(str(diagnosis or ''))}</td>"
                        f"<td>{escape(str(prescription or ''))}</td>"
                        f"<td>{escape(str(notes or ''))}</td>"
                        f"<td>{next_visit}</td>"
                        "</tr>\n"
                    )

                try:
                    doc_user = getattr(doc, "user", None)
                    doc_name = (
                        getattr(doc, "full_name", None)
                        or getattr(doc_user, "full_name", None)
                        or getattr(doc_user, "username", None)
                        or f"Doctor #{doc.id}"
                    )
                except Exception:
                    doc_name = f"Doctor #{doc.id}"

                spec_label = doc.specialization or "N/A"

                if not rows_html:
                    rows_html = '<tr><td colspan="9">No appointments for this doctor in this month.</td></tr>'

                section_html = (
                    "<section class='report-section'>"
                    f"<h2 class='report-doctor'>{escape(str(doc_name))} "
                    f"<span class='report-spec'>({escape(str(spec_label))})</span></h2>"
                    f"<p class='report-meta'>Total appointments this month: {len(appts)}</p>"
                    "<div class='report-table-wrapper'>"
                    "<table class='report-table'>"
                    "<thead><tr>"
                    "<th>Appt ID</th><th>Date</th><th>Time</th><th>Patient</th>"
                    "<th>Status</th><th>Diagnosis</th><th>Prescription</th>"
                    "<th>Notes</th><th>Next Visit</th>"
                    "</tr></thead>"
                    f"<tbody>{rows_html}</tbody></table></div></section>"
                )

                base_name = f"monthly_report_{y:04d}_{m:02d}_doctor_{doc.id}"
                page_title = f"Monthly Report — {doc_name} ({y}-{m:02d})"
                html_path = _write_html(section_html, base_name, page_title)

                html_files.append(html_path)
                all_sections_html += section_html + "\n"

                from backend.notify import send_html
                if doc.user:
                    send_html(doc.user.email, page_title, section_html)

            # Combined "all doctors"
            combined_file = None
            if doctors:
                combined_base = f"monthly_report_{y:04d}_{m:02d}_all_doctors"
                combined_body = all_sections_html or "<p>No appointments this month.</p>"
                page_title = f"Monthly Report — All Doctors ({y}-{m:02d})"
                combined_file = _write_html(combined_body, combined_base, page_title)

            files_out = []
            if combined_file:
                files_out.append(combined_file)
            files_out.extend(html_files)

            rel_names = [os.path.relpath(f, reports_dir) for f in files_out]

            return {
                "status": "SUCCESS",
                "files": files_out,
                "relative_names": rel_names,
                "count": len(files_out),
            }

    except Exception as e:
        tb = traceback.format_exc()
        try:
            os.makedirs(EXPORT_FOLDER, exist_ok=True)
            logpath = os.path.join(EXPORT_FOLDER, "export_task_errors.log")
            with open(logpath, "a", encoding="utf-8") as lf:
                lf.write(
                    f"\n\n--- {datetime.utcnow().isoformat()} --- monthly_report error ---\n"
                )
                lf.write(f"year={year} month={month}\n")
                lf.write(tb)
        except Exception:
            pass
        return {"status": "FAIL", "error": type(e).__name__}
