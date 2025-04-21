"""Logic tests use no cache. The Redis test needs TEST_REDIS_URL or a local Redis."""
import csv
import io
import os
import threading
import uuid
from datetime import datetime, timedelta, timezone

import pytest

os.environ.setdefault("DATABASE_URL", "sqlite://")  # never touch a real file on import

from backend.app import create_app  # noqa: E402
from backend.models import db  # noqa: E402
from backend.models.appointment import Appointment  # noqa: E402
from backend.models.doctor import Doctor  # noqa: E402
from backend.models.user import User  # noqa: E402

ADMIN = "test-admin-password"
PASSWORD = "patient-pass-1"
IST = timezone(timedelta(hours=5, minutes=30))
DAY = (datetime.now(IST).date() + timedelta(days=2)).isoformat()


def make_app(tmp_path, **extra):
    return create_app({
        "TESTING": True,
        "SQLALCHEMY_DATABASE_URI": f"sqlite:///{tmp_path / 't.db'}",
        "CACHE_TYPE": "NullCache",
        "ADMIN_PASSWORD": ADMIN,
        "MAIL_SERVER": "",
        "GCHAT_WEBHOOK_URL": "",
        **extra,
    })


@pytest.fixture
def app(tmp_path, monkeypatch):
    application = make_app(tmp_path)
    monkeypatch.setattr("backend.tasks._make_flask_app", lambda: application)
    monkeypatch.setattr("backend.tasks.EXPORT_FOLDER", str(tmp_path / "exports"))
    return application


@pytest.fixture
def client(app):
    return app.test_client()


def login(client, username, password=PASSWORD):
    res = client.post("/auth/login", json={"username": username, "password": password})
    return res.status_code, {"Authorization": f"Bearer {(res.get_json() or {}).get('access_token')}"}


def patient(client, name, **extra):
    client.post("/auth/register", json={"username": name, "password": PASSWORD,
                                        "full_name": name, **extra})
    return login(client, name)[1]


def doctor(app, slots=("09:00-12:00",), name="drx"):
    with app.app_context():
        user = User(username=name, email=f"{name}@x.test", role="doctor")
        user.set_password(PASSWORD)
        db.session.add(user)
        db.session.commit()
        doc = Doctor(user_id=user.id, full_name=name)
        doc.set_availability([{"date": DAY, "slots": list(slots)}])
        db.session.add(doc)
        db.session.commit()
        return doc.id


def book(client, headers, doctor_id, time="09:00"):
    return client.post("/patient/appointments/book", headers=headers,
                       json={"doctor_id": doctor_id, "date": DAY, "time": time})


# ---- accounts and configuration ----------------------------------------------
def test_no_default_admin_password_and_admin_is_not_reset(tmp_path):
    app = make_app(tmp_path)
    client = app.test_client()
    assert login(client, "admin", "admin123")[0] == 401
    _, admin = login(client, "admin", ADMIN)
    client.post("/auth/change-password", headers=admin,
                json={"old_password": ADMIN, "new_password": "a-new-password"})
    again = make_app(tmp_path).test_client()
    assert login(again, "admin", "a-new-password")[0] == 200
    assert "change_this" not in app.config["JWT_SECRET_KEY"]


def test_registration_rules(client):
    short = {"username": "s", "password": "short"}
    assert client.post("/auth/register", json=short).status_code == 400
    # two accounts without an email must both work
    for name in ("noemail1", "noemail2"):
        assert client.post("/auth/register",
                           json={"username": name, "password": PASSWORD}).status_code == 201
    assert client.post("/auth/register",
                       json={"username": "noemail1", "password": PASSWORD}).status_code == 409


def test_counts_need_an_admin(client):
    assert client.get("/counts").status_code == 401
    assert client.get("/counts", headers=patient(client, "alice")).status_code == 403
    assert client.get("/counts", headers=login(client, "admin", ADMIN)[1]).status_code == 200


# ---- appointments ---------------------------------------------------------------
def test_cancelled_slot_can_be_booked_again(app, client):
    did = doctor(app)
    alice, bob = patient(client, "alice"), patient(client, "bob")
    aid = book(client, alice, did).get_json()["appointment"]["id"]
    assert book(client, bob, did).status_code == 409
    client.put(f"/patient/appointments/{aid}/cancel", headers=alice)
    assert book(client, bob, did).status_code == 201


def test_overlap_is_rejected(app, client):
    did = doctor(app)
    assert book(client, patient(client, "alice"), did, "09:00").status_code == 201
    assert book(client, patient(client, "bob"), did, "09:15").status_code == 409


@pytest.mark.parametrize("times", [("09:00", "09:15"), ("10:00", "10:00")])
def test_simultaneous_bookings_leave_one_winner(app, client, times):
    did = doctor(app)
    headers = [patient(client, f"p{i}") for i in range(2)]
    for _ in range(10):
        barrier, results = threading.Barrier(2), []

        def attempt(i):
            own = app.test_client()
            barrier.wait()
            results.append(book(own, headers[i], did, times[i]).status_code)

        threads = [threading.Thread(target=attempt, args=(i,)) for i in range(2)]
        [t.start() for t in threads]
        [t.join() for t in threads]
        assert sorted(results) == [201, 409]
        with app.app_context():
            Appointment.query.delete()
            db.session.commit()


def test_only_the_owner_can_cancel_or_pay(app, client):
    did = doctor(app)
    aid = book(client, patient(client, "alice"), did).get_json()["appointment"]["id"]
    mallory = patient(client, "mallory")
    assert client.put(f"/patient/appointments/{aid}/cancel", headers=mallory).status_code == 403
    assert client.post(f"/patient/appointments/{aid}/pay", headers=mallory,
                       json={}).status_code == 403


def test_server_decides_the_fee(app, client):
    did = doctor(app)
    alice = patient(client, "alice")
    aid = book(client, alice, did).get_json()["appointment"]["id"]
    for amount in (-5000, 1):
        res = client.post(f"/patient/appointments/{aid}/pay", headers=alice,
                          json={"amount": amount, "method": "upi"})
        assert res.get_json()["payment"]["amount"] == 500


def test_hard_delete_keeps_medical_records(app, client):
    did = doctor(app)
    book(client, patient(client, "alice"), did)
    admin = login(client, "admin", ADMIN)[1]
    assert client.delete(f"/admin/doctor/{did}?hard=true", headers=admin).status_code == 409
    assert client.delete(f"/admin/doctor/{did}", headers=admin).status_code == 200


def test_admin_cannot_revive_a_slot_that_was_rebooked(app, client):
    did = doctor(app)
    alice, bob = patient(client, "alice"), patient(client, "bob")
    aid = book(client, alice, did).get_json()["appointment"]["id"]
    client.put(f"/patient/appointments/{aid}/cancel", headers=alice)
    book(client, bob, did)
    admin = login(client, "admin", ADMIN)[1]
    res = client.post(f"/admin/appointment/{aid}/status", headers=admin, json={"status": "booked"})
    assert res.status_code == 409


# ---- exports and jobs --------------------------------------------------------------
def test_csv_export_cannot_carry_formulas(app, client):
    did = doctor(app)
    alice = patient(client, "alice")
    aid = book(client, alice, did).get_json()["appointment"]["id"]
    _, drx = login(client, "drx")
    client.post(f"/doctor/appointment/{aid}/treatment", headers=drx,
                json={"diagnosis": "=1+1", "prescription": "rest", "notes": "ok"})
    res = client.get("/patient/export/treatments/csv", headers=alice)
    row = list(csv.reader(io.StringIO(res.get_data(as_text=True))))[1]
    assert "'=1+1" in row and "=1+1" not in row


def test_reports_escape_input(app, client, tmp_path, monkeypatch):
    from backend import tasks

    did = doctor(app)
    evil = "<img src=x onerror=alert(1)>"
    client.post("/auth/register", json={"username": "evil", "password": PASSWORD,
                                        "full_name": evil, "email": "e@x.test"})
    book(client, login(client, "evil")[1], did)
    sent = []
    monkeypatch.setattr("backend.notify.send_html", lambda to, *a: sent.append(to) or True)
    year, month = map(int, DAY.split("-")[:2])
    result = tasks.monthly_report.apply(args=(year, month)).get()
    assert result["status"] == "SUCCESS", result
    html = "".join(p.read_text(encoding="utf-8") for p in (tmp_path / "exports").rglob("*.html"))
    assert "<img src=x" not in html and "&lt;img" in html
    assert "drx@x.test" in sent


def test_daily_reminder_runs_and_nothing_is_sent_unconfigured(app, client):
    from backend import tasks
    from backend.notify import post_chat, send_html

    assert tasks.daily_reminder.apply().get()["status"] == "SUCCESS"
    with app.app_context():
        assert not send_html("a@x.test", "s", "b") and not post_chat("x")


# ---- Redis ---------------------------------------------------------------------------
REDIS_URL = os.getenv("TEST_REDIS_URL", "redis://127.0.0.1:6379/15")


def redis_available():
    import redis

    try:
        return redis.from_url(REDIS_URL, socket_connect_timeout=0.5).ping()
    except Exception:
        return False


@pytest.mark.skipif(not redis_available(), reason="no Redis at " + REDIS_URL)
def test_cache_uses_the_configured_redis_and_is_invalidated(tmp_path):
    import redis

    client_ = redis.from_url(REDIS_URL)
    client_.flushdb()
    app = make_app(tmp_path, CACHE_TYPE="RedisCache", REDIS_URL=REDIS_URL,
                   CACHE_KEY_PREFIX=uuid.uuid4().hex)
    client = app.test_client()
    did = doctor(app, slots=("09:00-10:00",))
    alice = patient(client, "alice")
    before = client.get(f"/patient/doctors/{did}/availability", headers=alice).get_json()
    assert client_.dbsize() > 0  # it really used this Redis
    _, drx = login(client, "drx")
    client.post("/doctor/availability/update", headers=drx,
                json={"availability": [{"date": DAY, "slots": ["15:00-16:00"]}]})
    after = client.get(f"/patient/doctors/{did}/availability", headers=alice).get_json()
    assert before != after
    client_.flushdb()


def test_health(client):
    assert client.get("/health").get_json() == {"status": "ok"}
