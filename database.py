"""SQLite connection, schema setup, first-run data and the transaction helper.

Run from a fresh clone: just start the app - the database file is created automatically.
"""
import os
import secrets
import sqlite3
import sys
from contextlib import contextmanager
from datetime import timedelta

import click
from flask import current_app, g
from werkzeug.security import generate_password_hash

from timeutil import today_local

BLOOD_GROUPS = ["A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-"]


# ---------------------------------------------------------------- connection
def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(current_app.config["DATABASE"], timeout=15)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


def close_db(_exc=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


@contextmanager
def write_transaction(db):
    """All-or-nothing write block.

    BEGIN IMMEDIATE takes SQLite's write lock up front, so a second admin/donor request
    that arrives at the same moment waits, then re-checks status/capacity on fresh data.
    Raise any exception inside the block to roll everything back.
    """
    if db.in_transaction:
        db.commit()
    db.execute("BEGIN IMMEDIATE")
    try:
        yield db
    except BaseException:
        db.rollback()
        raise
    else:
        db.commit()


# ---------------------------------------------------------------- setup
def init_db():
    """Create tables, the 8 stock rows, the admin account and (optionally) synthetic demo data."""
    db = get_db()
    with open(os.path.join(current_app.root_path, "schema.sql"), encoding="utf-8") as f:
        db.executescript(f.read())
    ensure_stock_rows(db)
    ensure_admin(db)
    if current_app.config["SEED_DEMO_DATA"]:
        seed_demo_data(db)
    db.commit()


def ensure_stock_rows(db):
    low = current_app.config["DEFAULT_LOW_STOCK"]
    for group in BLOOD_GROUPS:
        db.execute("INSERT OR IGNORE INTO blood_stock (blood_group, units, low_threshold) VALUES (?, 0, ?)",
                   (group, low))


def ensure_admin(db):
    if db.execute("SELECT 1 FROM users WHERE role = 'admin' LIMIT 1").fetchone():
        return
    cfg = current_app.config
    password = cfg["ADMIN_PASSWORD"]
    generated = not password
    if generated:
        password = secrets.token_urlsafe(9)
    db.execute(
        "INSERT INTO users (name, email, password_hash, role, phone, city) VALUES (?,?,?,?,?,?)",
        ("Blood Bank Admin", cfg["ADMIN_EMAIL"].lower(), generate_password_hash(password), "admin", "", ""),
    )
    if generated:
        print(f"\n*** Admin account created ***\n  email:    {cfg['ADMIN_EMAIL']}\n  password: {password}\n"
              "  (shown once - save it, or set ADMIN_PASSWORD in .env before the first run)\n",
              file=sys.stderr, flush=True)


def seed_demo_data(db):
    """Synthetic records only: made-up names, example.com emails, placeholder phone numbers."""
    if db.execute("SELECT 1 FROM users WHERE role != 'admin' LIMIT 1").fetchone():
        return  # never mix demo rows into a database that already has real users

    password_hash = generate_password_hash(current_app.config["DEMO_PASSWORD"])
    today = today_local()
    demo_units = {"A+": 24, "A-": 6, "B+": 31, "B-": 4, "AB+": 12, "AB-": 3, "O+": 40, "O-": 9}
    for group, units in demo_units.items():
        db.execute("UPDATE blood_stock SET units = ? WHERE blood_group = ?", (units, group))

    def add_user(name, email, role, phone):
        return db.execute(
            "INSERT INTO users (name, email, password_hash, role, phone, city) VALUES (?,?,?,?,?,?)",
            (name, email, password_hash, role, phone, "Sampletown"),
        ).lastrowid

    requester = add_user("Demo Requester", "requester.demo@example.com", "requester", "+91 90000 00001")
    donors = [
        ("Demo Donor One", "donor.demo@example.com", "O+", 27, 58, "Female", 120),
        ("Demo Donor Two", "donor2.demo@example.com", "B-", 31, 74, "Male", 20),
        ("Demo Donor Three", "donor3.demo@example.com", "A+", 24, 55, "Female", None),
        ("Demo Donor Four", "donor4.demo@example.com", "AB-", 35, 80, "Male", 200),
    ]
    for i, (name, email, grp, age, wt, gender, days_ago) in enumerate(donors, start=2):
        uid = add_user(name, email, "donor", f"+91 90000 0000{i}")
        last = (today - timedelta(days=days_ago)).isoformat() if days_ago else None
        db.execute(
            "INSERT INTO donors (user_id, blood_group, age, weight, gender, last_donation_date) VALUES (?,?,?,?,?,?)",
            (uid, grp, age, wt, gender, last),
        )

    sample_requests = [
        ("Sample Patient A", "B-", 3, "Sample General Hospital", "critical", 1, "Emergency surgery (sample data)"),
        ("Sample Patient B", "O+", 2, "Sample Care Hospital", "normal", 6, "Planned surgery (sample data)"),
    ]
    for patient, grp, units, hospital, urgency, days, reason in sample_requests:
        db.execute(
            """INSERT INTO requests (requester_id, patient_name, blood_group, units, hospital, city,
                                     urgency, needed_by, reason) VALUES (?,?,?,?,?,?,?,?,?)""",
            (requester, patient, grp, units, hospital, "Sampletown", urgency,
             (today + timedelta(days=days)).isoformat(), reason),
        )


def init_app(app):
    app.teardown_appcontext(close_db)

    @app.cli.command("init-db")
    @click.option("--reset", is_flag=True, help="Delete the existing database file first.")
    def init_db_command(reset):
        """Create tables (and demo data if SEED_DEMO_DATA=1). Use --reset for a fresh database."""
        if reset:
            close_db()
            path = app.config["DATABASE"]
            if os.path.exists(path):
                os.remove(path)
        init_db()
        click.echo("Database ready.")

    with app.app_context():
        init_db()  # safe on every start: tables use IF NOT EXISTS and seeding only runs on an empty database
