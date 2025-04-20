**`README_frontend.md`**

---

# HMS V2 – Frontend Architecture & Implementation Guide

**Modern Application Development II — Project Documentation (Frontend)**

This document explains the **complete frontend architecture** of the Hospital Management System V2.
It covers **how the UI works**, **how it integrates with backend APIs**, **how routing/state/auth works**, and **how PWA + caching + service workers** are implemented.

This is the file you show during viva to prove you understand the structure.

---

# 1. Tech Stack (Frontend)

| Layer             | Technology                         | Reason                                                        |
| ----------------- | ---------------------------------- | ------------------------------------------------------------- |
| Framework         | **Vue 3 (CDN Version)**            | Lightweight, no build tools needed, extremely fast to iterate |
| Styling           | **Bootstrap 5**                    | Clean UI, responsive layouts                                  |
| Authentication    | **JWT (stored in localStorage)**   | Works with backend Flask JWT                                  |
| App Bootstrapping | **Single-Page App via index.html** | Lightweight SPA without Vue router                            |
| PWA               | **Service Worker + manifest.json** | “Add to Home Screen”, offline caching                         |
| API Calls         | **Fetch()**                        | Simple + native                                               |

---

# 2. Folder Structure (Frontend)

```
static/
│── app.js                 → Global Vue app, auth handling, router-like navigation
│── main.css               → Minimal custom CSS
│── manifest.json          → PWA manifest
│── sw.js                  → Service worker (top-level scope)
│
└── components/
      │── admin.js         → Admin dashboard SPA module
      │── doctor.js        → Doctor dashboard SPA module
      │── patient.js       → Patient dashboard SPA module
```

Everything frontend lives inside `/static/`.
Index.html is the only HTML file used — the rest is fully driven by JS components.

---

# 3. How the SPA Works (No Vue Router, No Build Tools)

You run **a lightweight router** implemented inside `app.js`:

* Vue creates a global reactive state.
* After login, user role is detected (`admin/doctor/patient`).
* The app dynamically loads specific dashboard components:

  * `/static/components/admin.js`
  * `/static/components/doctor.js`
  * `/static/components/patient.js`

No complicated router.
No webpack.
No bundler.

Just **pure, clean, fast CDN-based Vue 3.**

---

# 4. Authentication Flow (Frontend)

### ✔ Login form sends credentials → backend `/auth/login`

### ✔ Backend returns JWT → stored in localStorage

### ✔ All future API requests include:

```js
headers: { Authorization: "Bearer " + auth.token }
```

### ✔ Navbar updates dynamically:

| State         | Buttons shown                                                             |
| ------------- | ------------------------------------------------------------------------- |
| Not logged in | Login                                                                     |
| Logged in     | Logout only (role-specific pages have their own UI, no navbar duplicates) |

This fixes the old bug where logout appeared inside dashboard components.

---

# 5. Role-Based Component Loading

Once the JWT is validated, the app calls:

```
GET /auth/me
```

Backend tells the role.
Then:

| Role    | Component Loaded                |
| ------- | ------------------------------- |
| admin   | `Admin` component (admin.js)    |
| doctor  | `DoctorDashboard` (doctor.js)   |
| patient | `PatientDashboard` (patient.js) |

This design avoids hardcoding role checks in the frontend.

---

# 6. Admin Dashboard Features (Frontend Perspective)

Admin UI (`admin.js`) contains:

* Doctor list table
* Search (name, specialization, dept)
* Create doctor
* Edit doctor (patched, working)
* Toggle active/inactive
* Doctor history viewer
* Patient search
* Appointment history browser
* Monthly report (Celery trigger + status polling)

Admin only sees **full names**, never usernames.

---

# 7. Doctor Dashboard Features

Doctor UI (`doctor.js`) supports:

* See upcoming appointments (day/week)
* View patients who had appointments with them
* Update appointment status (complete/cancel)
* Create/update treatment
* View full patient history
* Update profile
* Manage availability (7-day window)

  * Fixed the destructive overwrite bug
  * Availability is **merged** and validated
* Handles IST everywhere

---

# 8. Patient Dashboard Features

Patient UI (`patient.js`) allows:

* Search doctors (cached!)
* Book appointments
* View upcoming appointments
* View past appointments + treatment summary
* Export treatment history (Celery CSV job)

Everything is rendered through Vue reactivity.

---

# 9. PWA Support (Frontend)

Required by college.

### ✔ manifest.json (icon, metadata, color theme)

### ✔ Service worker `/sw.js` at root scope

### ✔ Assets cached:

```
/
app.js
main.css
manifest.json
components/*.js
```

### ➜ “Add to Home Screen” works because:

* Served over **HTTP on localhost** or **HTTPS online**
* SW scope includes `/` (correct)
* Manifest is linked properly:

  ```html
  <link rel="manifest" href="/static/manifest.json">
  ```

---

# 10. Service Worker / Caching Strategy

Your `sw.js` implements:

| Type         | Strategy      |
| ------------ | ------------- |
| Static files | Cache-first   |
| API calls    | Network-first |

Version bump in

```js
const CACHE_NAME = "hms-shell-v5"
```

forces browser to reload assets.

Manual clearing:

Chrome:
→ DevTools → Application → Service Workers → Unregister → Clear Storage.

---

# 11. Performance Optimizations (Frontend + Backend)

### ✔ Redis caching (backend)

### ✔ Cached doctor availability (frontend reused)

### ✔ Cached patient/doctor search results (backend side)

### ✔ Lightweight SPA reduces network calls

### ✔ Lazy loading JS components

---

# 12. How to Run the Frontend Locally

1. Run Flask backend:

```
python -m backend.app
```

2. Open browser:

```
http://127.0.0.1:5000/
```

3. Login (admin/patient/doctor)

4. Dashboard loads automatically.

---

# 13. How to Test End-to-End

### 1. Admin

* Create doctor
* Edit doctor
* Update availability
* Check doctor in list
* Search patients
* Trigger monthly report (Celery worker must be running!)

### 2. Doctor

* Update profile
* Add availability
* See upcoming appointments
* Write treatment
* See patient history
* Complete appointment

### 3. Patient

* Search doctor
* Book appointment
* View doctor availability
* Export CSV
* Cancel appointment

---
