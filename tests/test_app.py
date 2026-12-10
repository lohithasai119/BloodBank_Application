"""Run from the project folder:  python -m unittest discover -s tests -v"""
import os
import sqlite3
import sys
import tempfile
import threading
import unittest
from datetime import datetime, time, timedelta
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
TMP = tempfile.mkdtemp()
os.environ.update(
    SECRET_KEY="unit-test-secret-key-long-enough-1234567890",
    ADMIN_PASSWORD="Admin#Test123", DATABASE_PATH=os.path.join(TMP, "test.db"),
    SEED_DEMO_DATA="1", DEMO_PASSWORD="Demo@12345", APP_TIMEZONE="Asia/Kolkata",
)

from app import app, create_app          # noqa: E402
from config import Config                # noqa: E402
from database import get_db              # noqa: E402
from timeutil import today_local         # noqa: E402

ADMIN = ("admin@bloodbank.local", "Admin#Test123")
DEMO_PW = "Demo@12345"


class Browser:
    """Test client that sends the CSRF token like a real browser form would."""

    def __init__(self):
        self.c = app.test_client()

    def token(self):
        with self.c.session_transaction() as s:
            tok = s.get("_csrf")
        if not tok:
            self.c.get("/login")
            with self.c.session_transaction() as s:
                tok = s.get("_csrf")
        return tok

    def get(self, url):
        r = self.c.get(url, follow_redirects=True)
        assert r.status_code == 200, (url, r.status_code)
        return r.get_data(as_text=True)

    def post(self, url, data=None, csrf=True):
        data = dict(data or {})
        if csrf:
            data["csrf_token"] = self.token()
        return self.c.post(url, data=data, follow_redirects=True).get_data(as_text=True)

    def login(self, email, password):
        return self.post("/login", {"email": email, "password": password})


def q(sql, *params):
    with app.app_context():
        return get_db().execute(sql, params).fetchall()


def stock(group):
    return q("SELECT units FROM blood_stock WHERE blood_group=?", group)[0][0]


def register_donor(email, group="O+"):
    b = Browser()
    t = b.post("/register", {"role": "donor", "name": "Test " + email, "email": email, "password": "secret12",
                             "confirm": "secret12", "city": "Sampletown", "blood_group": group,
                             "age": "30", "weight": "70", "gender": "Male"})
    assert "Welcome" in t, t[:300]
    return b


def future_day(n=3):
    with app.app_context():
        return (today_local() + timedelta(days=n)).isoformat()


class SetupAndLabels(unittest.TestCase):
    def test_fresh_database_boots_and_pages_load(self):
        b = Browser()
        for url in ("/", "/faq", "/login", "/register"):
            b.get(url)
        self.assertEqual(len(q("SELECT * FROM blood_stock")), 8)
        self.assertGreater(len(q("SELECT * FROM donors")), 0)             # synthetic demo records
        demo = q("SELECT email FROM users WHERE email LIKE '%.demo@example.com'")
        self.assertGreaterEqual(len(demo), 5)                             # fake names, reserved example.com domain

    def test_admin_password_comes_from_environment(self):
        b = Browser()
        self.assertIn("Signed in as", b.login(*ADMIN))
        self.assertNotIn("Admin@123", b.get("/login"))

    def test_secret_key_is_required(self):
        with mock.patch.object(Config, "SECRET_KEY", ""):
            with self.assertRaises(RuntimeError):
                create_app()
        with mock.patch.object(Config, "SECRET_KEY", "change-this-secret-key-in-production"):
            with self.assertRaises(RuntimeError):
                create_app()

    def test_labels_are_accurate(self):
        b = Browser(); b.login(*ADMIN)
        t = b.get("/admin/requests")
        self.assertIn("Rule-based summary", t)
        self.assertIn("available donor profiles", t.lower())
        self.assertIn("staff must contact and screen", t)
        self.assertNotIn("Auto-generated", t)
        self.assertIn("rule-based FAQ", Browser().get("/faq"))

    def test_debug_is_off_and_cookie_flags(self):
        self.assertFalse(app.debug)
        self.assertTrue(app.config["SESSION_COOKIE_HTTPONLY"])
        self.assertEqual(app.config["SESSION_COOKIE_SAMESITE"], "Lax")


class Csrf(unittest.TestCase):
    def test_post_without_token_is_rejected(self):
        b = Browser(); b.get("/login")
        t = b.post("/login", {"email": ADMIN[0], "password": ADMIN[1]}, csrf=False)
        self.assertIn("form expired or was invalid", t)
        self.assertNotIn("Signed in as", t)

    def test_post_with_wrong_token_is_rejected(self):
        b = Browser(); b.get("/login")
        r = b.c.post("/login", data={"email": ADMIN[0], "password": ADMIN[1], "csrf_token": "forged"},
                     follow_redirects=True).get_data(as_text=True)
        self.assertIn("form expired or was invalid", r)

    def test_every_rendered_post_form_has_a_token(self):
        b = Browser(); b.login(*ADMIN)
        for url in ("/admin/", "/admin/stock", "/admin/requests", "/admin/appointments"):
            html = b.get(url)
            self.assertEqual(html.count('method="post"'), html.count('name="csrf_token"'), url)


class StockSafety(unittest.TestCase):
    def test_completing_an_appointment_twice_adds_stock_once(self):
        d = register_donor("complete-twice@example.org", "AB+")
        d.post("/donor/book", {"center": "Red Cross Mobile Unit", "appt_date": future_day(5), "appt_time": "16:00"})
        aid = q("SELECT a.id FROM appointments a JOIN donors x ON x.id=a.donor_id JOIN users u ON u.id=x.user_id "
                "WHERE u.email='complete-twice@example.org'")[0][0]
        a = Browser(); a.login(*ADMIN)
        before = stock("AB+")
        self.assertIn("Donation recorded", a.post(f"/admin/appointments/{aid}/complete", {"units": "1"}))
        self.assertIn("already updated", a.post(f"/admin/appointments/{aid}/complete", {"units": "1"}))
        self.assertEqual(stock("AB+"), before + 1)
        self.assertEqual(len(q("SELECT * FROM donations WHERE appointment_id=?", aid)), 1)

    def test_duplicate_donation_row_is_blocked_by_unique_constraint(self):
        d = register_donor("unique-const@example.org", "A-")
        d.post("/donor/book", {"center": "Red Cross Mobile Unit", "appt_date": future_day(6), "appt_time": "15:00"})
        rows = q("SELECT a.id, a.donor_id FROM appointments a JOIN donors x ON x.id=a.donor_id "
                 "JOIN users u ON u.id=x.user_id WHERE u.email='unique-const@example.org'")
        aid, donor_id = rows[0]
        with app.app_context():
            db = get_db()
            db.execute("INSERT INTO donations (donor_id, appointment_id, blood_group, units, donated_on) "
                       "VALUES (?,?,?,?,?)", (donor_id, aid, "A-", 1, future_day(0)))
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute("INSERT INTO donations (donor_id, appointment_id, blood_group, units, donated_on) "
                           "VALUES (?,?,?,?,?)", (donor_id, aid, "A-", 1, future_day(0)))
            db.rollback()

    def test_fulfilling_twice_deducts_stock_once(self):
        r = Browser(); r.login("requester.demo@example.com", DEMO_PW)
        r.post("/requester/new", {"patient_name": "Twice Test", "hospital": "H", "city": "Sampletown",
                                  "needed_by": future_day(2), "blood_group": "O+", "units": "2", "urgency": "normal"})
        rid = q("SELECT id FROM requests WHERE patient_name='Twice Test'")[0][0]
        a = Browser(); a.login(*ADMIN)
        a.post(f"/admin/requests/{rid}/approve")
        before = stock("O+")
        self.assertIn("Issued 2 unit", a.post(f"/admin/requests/{rid}/fulfill", {"issue_group": "O+"}))
        self.assertIn("already processed", a.post(f"/admin/requests/{rid}/fulfill", {"issue_group": "O+"}))
        self.assertEqual(stock("O+"), before - 2)

    def test_failed_issue_rolls_back_status_change(self):
        r = Browser(); r.login("requester.demo@example.com", DEMO_PW)
        r.post("/requester/new", {"patient_name": "Rollback Test", "hospital": "H", "city": "Sampletown",
                                  "needed_by": future_day(2), "blood_group": "O-", "units": "10", "urgency": "critical"})
        rid = q("SELECT id FROM requests WHERE patient_name='Rollback Test'")[0][0]
        a = Browser(); a.login(*ADMIN)
        a.post(f"/admin/requests/{rid}/approve")
        before = stock("O-")                                  # 9 units < 10 requested
        self.assertIn("Not enough O- stock", a.post(f"/admin/requests/{rid}/fulfill", {"issue_group": "O-"}))
        self.assertEqual(q("SELECT status FROM requests WHERE id=?", rid)[0][0], "approved")
        self.assertEqual(stock("O-"), before)

    def test_concurrent_fulfil_submissions_process_once(self):
        r = Browser(); r.login("requester.demo@example.com", DEMO_PW)
        r.post("/requester/new", {"patient_name": "Race Test", "hospital": "H", "city": "Sampletown",
                                  "needed_by": future_day(2), "blood_group": "B+", "units": "1", "urgency": "urgent"})
        rid = q("SELECT id FROM requests WHERE patient_name='Race Test'")[0][0]
        admins = [Browser(), Browser()]
        for a in admins:
            a.login(*ADMIN)
        admins[0].post(f"/admin/requests/{rid}/approve")
        before, results, gate = stock("B+"), [], threading.Barrier(2)

        def go(a):
            tok = a.token(); gate.wait()
            results.append(a.c.post(f"/admin/requests/{rid}/fulfill", data={"issue_group": "B+", "csrf_token": tok},
                                    follow_redirects=True).get_data(as_text=True))
        ts = [threading.Thread(target=go, args=(a,)) for a in admins]
        [t.start() for t in ts]; [t.join() for t in ts]
        self.assertEqual(sum("Issued 1 unit" in t for t in results), 1)
        self.assertEqual(stock("B+"), before - 1)


class Booking(unittest.TestCase):
    def setUp(self):
        self.old_cap = app.config["SLOT_CAPACITY"]

    def tearDown(self):
        app.config["SLOT_CAPACITY"] = self.old_cap

    def test_past_slot_today_is_rejected_future_slot_accepted(self):
        with app.app_context():
            fake_now = datetime.combine(today_local(), time(13, 30))
        d = register_donor("past-slot@example.org")
        with mock.patch("routes.donor.now_local", return_value=fake_now):
            t = d.post("/donor/book", {"center": "Red Cross Mobile Unit", "appt_date": fake_now.date().isoformat(),
                                       "appt_time": "12:00"})
            self.assertIn("slot has already passed", t)
            self.assertEqual(len(q("SELECT a.id FROM appointments a JOIN donors x ON x.id=a.donor_id JOIN users u "
                                   "ON u.id=x.user_id WHERE u.email='past-slot@example.org'")), 0)
            t = d.post("/donor/book", {"center": "Red Cross Mobile Unit", "appt_date": fake_now.date().isoformat(),
                                       "appt_time": "15:00"})
            self.assertIn("Appointment booked", t)

    def test_full_slot_is_rejected(self):
        app.config["SLOT_CAPACITY"] = 1
        day = future_day(10)
        first, second = register_donor("cap-one@example.org"), register_donor("cap-two@example.org")
        slot = {"center": "Government General Hospital Camp", "appt_date": day, "appt_time": "09:00"}
        self.assertIn("Appointment booked", first.post("/donor/book", slot))
        self.assertIn("slot is full", second.post("/donor/book", slot))

    def test_simultaneous_bookings_cannot_take_the_last_spot_twice(self):
        app.config["SLOT_CAPACITY"] = 1
        slot = {"center": "City Blood Bank - Main Centre", "appt_date": future_day(12), "appt_time": "10:00"}
        donors = [register_donor(f"race-{i}@example.org") for i in range(3)]
        gate, outcomes = threading.Barrier(3), []

        def go(b):
            tok = b.token(); gate.wait()
            outcomes.append(b.c.post("/donor/book", data=dict(slot, csrf_token=tok),
                                     follow_redirects=True).get_data(as_text=True))
        ts = [threading.Thread(target=go, args=(b,)) for b in donors]
        [t.start() for t in ts]; [t.join() for t in ts]
        self.assertEqual(sum("Appointment booked" in o for o in outcomes), 1)
        self.assertEqual(len(q("SELECT * FROM appointments WHERE center=? AND appt_date=? AND appt_time=? "
                               "AND status='scheduled'", slot["center"], slot["appt_date"], slot["appt_time"])), 1)

    def test_second_active_booking_is_refused(self):
        d = register_donor("one-active@example.org")
        self.assertIn("Appointment booked", d.post("/donor/book", {"center": "Red Cross Mobile Unit",
                      "appt_date": future_day(4), "appt_time": "11:00"}))
        self.assertIn("already have a scheduled", d.post("/donor/book", {"center": "Red Cross Mobile Unit",
                      "appt_date": future_day(5), "appt_time": "11:00"}))


if __name__ == "__main__":
    unittest.main()
