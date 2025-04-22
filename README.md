<hr>

**Student:** Parth Jain &nbsp;|&nbsp; **IITM ID:** 23f2003877 &nbsp;|&nbsp; **VIT ID:** 23bce10156  
**Programme:** IIT Madras BS in Data Science & Applications  
**Course:** Application Development II (MAD-II)

---

# Hospital Management System — V2

*A full-stack healthcare operations platform built for the MAD-II Submission (IIT Madras BS Degree Programme).*

---

## 📌 Overview

This project is a complete end-to-end Hospital Management System (HMS) that enables **Admins**, **Doctors**, and **Patients** to interact with the system based on their roles.

**Key highlights:**
- JWT-based role authentication (Admin / Doctor / Patient)
- Doctor availability management (7-day rolling window, slot-based)
- Patient appointment booking with conflict prevention
- Treatment & diagnosis recording by doctors
- Celery background jobs: daily reminders, monthly HTML reports, CSV exports
- Redis caching for high-traffic endpoints
- Dummy payment portal (UPI/Card simulation)
- Fully responsive Vue 3 + Bootstrap 5 SPA

---

## 🚀 Tech Stack

| Layer | Technology |
|---|---|
| Backend | Python 3.12+, Flask 3.x, Flask-JWT-Extended |
| Database | SQLite (via SQLAlchemy ORM) |
| Cache | Redis + Flask-Caching |
| Background Jobs | Celery 5.x + Redis broker |
| Frontend | Vue 3 (CDN global build), Bootstrap 5.3, Axios, Chart.js |
| Auth | JWT (JSON Web Tokens) — stateless |

---

## 🗂️ Folder Structure

```
hospital-management/
├── run.py                        # Entry point
├── .env.example                  # Environment variable template
├── .gitignore
├── README.md
│
├── backend/
│   ├── app.py                    # Flask App Factory
│   ├── config.py                 # Config + Celery beat schedules
│   ├── auth.py                   # /auth/* blueprint (login, register, me)
│   ├── admin.py                  # /admin/* blueprint
│   ├── doctor.py                 # /doctor/* blueprint
│   ├── patient.py                # /patient/* blueprint
│   ├── cache.py                  # Redis cache helpers
│   ├── celery_app.py             # Celery instance + beat schedule
│   ├── tasks.py                  # Celery tasks (reminders, reports, CSV)
│   ├── utils.py                  # role_required(), csv_safe()
│   ├── utils_conflict.py         # Slot overlap detection utility
│   ├── init_db.py                # DB seed (admin user + departments)
│   ├── requirements.txt
│   ├── notify.py                 # optional email and Google Chat
│   │
│   ├── models/
│   │   ├── __init__.py           # SQLAlchemy db instance + model imports
│   │   ├── user.py               # User (all roles share this)
│   │   ├── doctor.py             # Doctor profile + availability JSON
│   │   ├── patient.py            # Patient profile
│   │   ├── department.py         # Department/Specialization
│   │   ├── appointment.py        # Appointment (date/time/status)
│   │   ├── treatment.py          # Treatment (diagnosis, prescription, notes)
│   │   └── payment.py            # Dummy payment record
│   │
│   ├── static/                   # Flask serves this as root
│   │   ├── index.html            # SPA entry point (landing + portal)
│   │   ├── app.js                # Vue 3 root app + auth helper
│   │   ├── main.css              # Custom dark/glass theme
│   │   ├── manifest.json         # PWA manifest
│   │   ├── sw.js                 # Service worker
│   │   └── components/
│   │       ├── admin.js          # Admin dashboard component
│   │       ├── doctor.js         # Doctor dashboard component
│   │       └── patient.js        # Patient dashboard component
│   │
│   └── exports/                  # Generated files (auto-created)
│       ├── reminders/            # Daily HTML reminder sheets
│       ├── reports/              # Monthly HTML reports (per-doctor)
│       └── *.csv                 # Patient treatment CSV exports
```

---

## 🗄️ ER Diagram

```
users (id, username, email, password_hash, role, is_active)
  │
  ├──< doctors (id, user_id→users, full_name, specialization, bio,
  │            department_id→departments, availability[JSON])
  │       │
  │       └──< appointments (id, doctor_id→doctors, patient_id→patients,
  │                          date, time, status, duration_minutes, created_at)
  │                 │
  │                 └── treatments (id, appointment_id→appointments,
  │                                 diagnosis, prescription, notes,
  │                                 next_visit_suggested, created_at)
  │
  ├──< patients (id, user_id→users, full_name, contact_number, address,
  │              date_of_birth, blood_group)
  │       │
  │       └──< payments (id, patient_id→patients, appointment_id→appointments,
  │                      amount, method, status, created_at)
  │
departments (id, name, description)
  │
  └──< doctors.department_id  (many doctors → one department)
```

**Key Constraints:**
- `appointments`: Unique constraint on `(doctor_id, date, time)` — prevents double-booking
- `doctors.user_id`: Unique — one doctor profile per user
- `patients.user_id`: Unique — one patient profile per user

---

## 🔐 Authentication & Roles

JWT-based authentication (`Flask-JWT-Extended`):

| Role | Registration | How to create |
|---|---|---|
| `admin` | No self-registration | Seeded via `init_db.py` |
| `doctor` | No self-registration | Created by admin via `POST /admin/doctor` |
| `patient` | Self-registration | `POST /auth/register` |

All protected endpoints use the `@role_required()` decorator which verifies the JWT and checks `user.is_active`.

**Token usage:**
```
Authorization: Bearer <access_token>
```

---

## 📡 API Endpoints

### Auth — `/auth`

| Method | Endpoint | Role | Description |
|---|---|---|---|
| POST | `/auth/register` | Public | Register a new patient |
| POST | `/auth/login` | Public | Login (username/email/phone) → JWT |
| GET | `/auth/me` | Any | Get current user info |
| POST | `/auth/change-password` | Any | Change own password |

---

### Admin — `/admin`

#### Doctor Management
| Method | Endpoint | Description |
|---|---|---|
| POST | `/admin/doctor` | Create doctor + linked user |
| GET | `/admin/doctors` | List/search doctors (filters: name, specialization, dept) |
| GET | `/admin/doctor/<id>` | Get single doctor profile |
| PUT | `/admin/doctor/<id>` | Update doctor profile |
| DELETE | `/admin/doctor/<id>` | Blacklist (soft) or hard-delete doctor |
| POST | `/admin/user/<id>/activate` | Re-activate a blacklisted user |

#### Department Management
| Method | Endpoint | Description |
|---|---|---|
| GET | `/admin/departments` | List all departments |

#### Patient Management
| Method | Endpoint | Description |
|---|---|---|
| GET | `/admin/search/patients` | Search patients (name, phone, ID) |
| DELETE | `/admin/patient/<id>` | Blacklist or hard-delete patient |
| GET | `/admin/patient/<id>/history` | Full appointment + treatment history |

#### Appointment Management
| Method | Endpoint | Description |
|---|---|---|
| GET | `/admin/appointments` | List all appointments (filters: status, date range) |
| POST | `/admin/appointment/<id>/status` | Override appointment status |
| GET | `/admin/doctor/<id>/history` | Full appointment history for a doctor |

#### Dashboard & Analytics
| Method | Endpoint | Description |
|---|---|---|
| GET | `/admin/dashboard` | Counts: doctors, patients, appointments today/week |

#### Background Jobs
| Method | Endpoint | Description |
|---|---|---|
| POST | `/admin/reports/monthly/trigger` | Trigger monthly report Celery task |
| GET | `/admin/reports/status/<task_id>` | Poll Celery task status |
| GET | `/admin/reports/monthly/download/<task_id>` | Download HTML report file |
| GET | `/admin/reports/download` | Download any report by path/name |
| POST | `/admin/reminders/daily/trigger` | Manually trigger daily reminder |

---

### Doctor — `/doctor`

| Method | Endpoint | Description |
|---|---|---|
| GET | `/doctor/profile` | Get own doctor profile |
| PUT | `/doctor/profile` | Update own profile |
| GET | `/doctor/availability` | Get own availability (7-day window) |
| PUT | `/doctor/availability` | Set own availability |
| GET | `/doctor/appointments` | List own appointments (filters: status, date) |
| POST | `/doctor/appointment/<id>/complete` | Mark appointment completed |
| POST | `/doctor/appointment/<id>/cancel` | Cancel appointment |
| GET | `/doctor/appointment/<id>/treatment` | Get treatment record |
| POST | `/doctor/appointment/<id>/treatment` | Create/update treatment |
| GET | `/doctor/patients` | List assigned patients |
| GET | `/doctor/patient/<id>/history` | Full history for a specific patient |

---

### Patient — `/patient`

| Method | Endpoint | Description |
|---|---|---|
| GET | `/patient/profile` | Get own profile |
| PUT | `/patient/profile` | Update own profile |
| GET | `/patient/departments` | List all departments |
| GET | `/patient/doctors` | Search doctors (filters: dept, specialization, name) |
| GET | `/patient/doctor/<id>` | Get doctor profile + availability |
| POST | `/patient/appointments/book` | Book an appointment |
| GET | `/patient/appointments` | List own appointments |
| POST | `/patient/appointment/<id>/cancel` | Cancel own appointment |
| GET | `/patient/appointment/<id>/treatment` | View treatment for own appointment |
| GET | `/patient/history` | Full appointment + treatment history |
| POST | `/patient/export/csv` | Trigger async CSV export (Celery) |
| GET | `/patient/export/status/<task_id>` | Poll CSV export status |
| GET | `/patient/export/download/<task_id>` | Download CSV export |
| POST | `/patient/payment` | Record dummy payment for appointment |

---

## ⚡ Redis Caching

| Key Pattern | TTL | Invalidated On |
|---|---|---|
| `admin:dashboard` | 30s | Doctor/patient created, deleted, activated |
| `doctors:list:*` | 30s | Doctor CRUD |
| `patient:doctors*` | 60s | Doctor CRUD, availability updates |
| `admin:search:patients:*` | 60s | Patient CRUD |
| `doctor:<id>:availability` | 60s | Doctor updates availability |

---

## ⏳ Background Jobs (Celery)

| Task | Schedule | Description |
|---|---|---|
| `backend.tasks.daily_reminder` | Daily 08:00 IST | Generates HTML reminder sheet for today's appointments |
| `backend.tasks.monthly_report` | 1st of month 04:00 IST | Per-doctor HTML report for the month |
| `backend.tasks.prune_doctor_availability` | Daily 03:00 IST | Removes past dates from doctor availability |
| `backend.tasks.export_patient_treatments` | User-triggered | CSV export of a patient's full treatment history |

---

## 🛠️ How to Run

Needs Python 3.12+. Redis is needed for caching and background jobs; the web app works without it.

```bash
pip install -r backend/requirements.txt
cp .env.example .env          # fill in secrets and ADMIN_PASSWORD
python run.py                 # http://127.0.0.1:5000
```

Demo accounts for a walkthrough:

```bash
DEMO_PASSWORD=<8+ characters> python seed_demo.py
```

Background jobs (Redis running):

```bash
celery -A backend.celery_app.celery worker --loglevel=info
celery -A backend.celery_app.celery beat --loglevel=info
```

On Windows add `--pool=solo` to the worker command.

Everything in containers: set `SECRET_KEY`, `JWT_SECRET_KEY` and `ADMIN_PASSWORD`, then `docker compose up --build`.

### Tests

```bash
pip install -r requirements-dev.txt
pytest -q -rs
```

## 🔒 Security and scope

- No default passwords or signing keys. The admin is created once and never overwritten.
- Debug mode is off and the server listens on localhost unless configured otherwise.
- This is a course project with a SQLite database. It has not been load tested or deployed, and must not hold real personal data.

**Payments are simulated** and the fee is set by the server. Appointment booking locks the doctor and patient records so simultaneous requests cannot double-book.

---

## 💡 Key Features

| Feature | Status |
|---|---|
| JWT Role-based Authentication | ✅ |
| Admin dashboard (counts + analytics) | ✅ |
| Doctor CRUD by admin | ✅ |
| Patient self-registration | ✅ |
| Doctor availability (7-day slots) | ✅ |
| Appointment booking with conflict check | ✅ |
| Appointment cancellation | ✅ |
| Treatment recording by doctor | ✅ |
| Patient history + treatment view | ✅ |
| Admin patient history view | ✅ |
| Blacklist/reactivate (doctor & patient) | ✅ |
| Redis caching with TTL | ✅ |
| Daily reminder (Celery) | ✅ |
| Monthly HTML report (Celery) | ✅ |
| Patient CSV export (Celery async) | ✅ |
| Dummy payment portal (UPI/Card) | ✅ |
| Chart.js analytics (admin + patient) | ✅ |
| Bootstrap 5 responsive UI | ✅ |
| PWA manifest + service worker | ✅ |
