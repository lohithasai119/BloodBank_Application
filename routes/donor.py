import sqlite3
from datetime import datetime, timedelta

from flask import Blueprint, current_app, flash, g, redirect, render_template, request, url_for

from database import BLOOD_GROUPS, get_db, write_transaction
from helpers import eligibility, get_donor, next_eligible_date, role_required
from timeutil import now_local, today_local

bp = Blueprint("donor", __name__, url_prefix="/donor")


class BookingRejected(Exception):
    """Raised inside the booking transaction to roll it back with a friendly message."""


@bp.route("/")
@role_required("donor")
def dashboard():
    db = get_db()
    donor = get_donor(g.user["id"])
    ok, reasons = eligibility(donor)
    upcoming = db.execute(
        """SELECT * FROM appointments WHERE donor_id = ? AND status = 'scheduled'
           ORDER BY appt_date, appt_time""", (donor["id"],)).fetchall()
    totals = db.execute(
        "SELECT COUNT(*) AS n, COALESCE(SUM(units),0) AS units FROM donations WHERE donor_id = ?",
        (donor["id"],)).fetchone()
    recent = db.execute(
        "SELECT * FROM donations WHERE donor_id = ? ORDER BY donated_on DESC LIMIT 3", (donor["id"],)).fetchall()
    return render_template("donor/dashboard.html", donor=donor, eligible=ok, reasons=reasons,
                           upcoming=upcoming, totals=totals, recent=recent,
                           next_date=next_eligible_date(donor))


@bp.route("/profile", methods=["GET", "POST"])
@role_required("donor")
def profile():
    db = get_db()
    donor = get_donor(g.user["id"])
    if request.method == "POST":
        f = request.form
        try:
            age, weight = int(f["age"]), float(f["weight"])
        except (KeyError, ValueError):
            flash("Age and weight must be numbers.", "error")
            return redirect(url_for("donor.profile"))
        if f.get("blood_group") not in BLOOD_GROUPS or not f.get("name", "").strip():
            flash("Name and blood group are required.", "error")
            return redirect(url_for("donor.profile"))
        db.execute("UPDATE users SET name=?, phone=?, city=? WHERE id=?",
                   (f["name"].strip(), f.get("phone", "").strip(), f.get("city", "").strip(), g.user["id"]))
        db.execute(
            """UPDATE donors SET blood_group=?, age=?, weight=?, gender=?, available=?, health_notes=?
               WHERE id=?""",
            (f["blood_group"], age, weight, f.get("gender"), 1 if f.get("available") else 0,
             f.get("health_notes", "").strip(), donor["id"]))
        db.commit()
        flash("Profile saved.", "success")
        return redirect(url_for("donor.profile"))
    return render_template("donor/profile.html", donor=donor, groups=BLOOD_GROUPS)


@bp.route("/book", methods=["GET", "POST"])
@role_required("donor")
def book():
    cfg = current_app.config
    db = get_db()
    donor = get_donor(g.user["id"])
    now = now_local()
    today = now.date()
    max_day = today + timedelta(days=cfg["BOOKING_WINDOW_DAYS"])

    if request.method == "POST":
        center, appt_time = request.form.get("center"), request.form.get("appt_time")
        try:
            appt_date = datetime.strptime(request.form.get("appt_date", ""), "%Y-%m-%d").date()
        except ValueError:
            flash("Choose a valid date.", "error")
            return redirect(url_for("donor.book"))

        ok, reasons = eligibility(donor, on=appt_date)
        slot_start = None
        if appt_time in cfg["TIME_SLOTS"]:
            slot_start = datetime.combine(appt_date, datetime.strptime(appt_time, "%H:%M").time())

        if not (today <= appt_date <= max_day):
            flash(f"Choose a date between today and {max_day.strftime('%d %b %Y')}.", "error")
        elif center not in cfg["DONATION_CENTERS"] or slot_start is None:
            flash("Choose a centre and a time slot.", "error")
        elif slot_start <= now:
            flash(f"The {appt_time} slot has already passed. Choose a later time or another date.", "error")
        elif not ok:
            for r in reasons:
                flash(r, "error")
        else:
            try:
                # Capacity check and insert happen under one write lock, so two people
                # booking at the same moment cannot both take the last spot.
                with write_transaction(db):
                    if db.execute("SELECT 1 FROM appointments WHERE donor_id=? AND status='scheduled'",
                                  (donor["id"],)).fetchone():
                        raise BookingRejected("You already have a scheduled appointment. "
                                              "Cancel it before booking another.")
                    taken = db.execute(
                        "SELECT COUNT(*) FROM appointments WHERE center=? AND appt_date=? AND appt_time=? "
                        "AND status='scheduled'", (center, appt_date.isoformat(), appt_time)).fetchone()[0]
                    if taken >= cfg["SLOT_CAPACITY"]:
                        raise BookingRejected("That slot is full. Pick another time.")
                    db.execute("INSERT INTO appointments (donor_id, center, appt_date, appt_time) VALUES (?,?,?,?)",
                               (donor["id"], center, appt_date.isoformat(), appt_time))
            except BookingRejected as e:
                flash(str(e), "warn")
            except sqlite3.IntegrityError:
                flash("You already have a scheduled appointment.", "warn")
            else:
                flash("Appointment booked. Thank you for donating!", "success")
                return redirect(url_for("donor.dashboard"))
        return redirect(url_for("donor.book"))

    ok, reasons = eligibility(donor)
    history = db.execute("SELECT * FROM appointments WHERE donor_id=? ORDER BY appt_date DESC LIMIT 5",
                         (donor["id"],)).fetchall()
    return render_template("donor/book.html", donor=donor, eligible=ok, reasons=reasons, history=history,
                           min_date=today.isoformat(), max_date=max_day.isoformat(),
                           today=today.isoformat(), now_hhmm=now.strftime("%H:%M"),
                           centers=cfg["DONATION_CENTERS"], slots=cfg["TIME_SLOTS"])


@bp.route("/appointments/<int:appt_id>/cancel", methods=["POST"])
@role_required("donor")
def cancel(appt_id):
    db = get_db()
    donor = get_donor(g.user["id"])
    cur = db.execute(
        "UPDATE appointments SET status='cancelled' WHERE id=? AND donor_id=? AND status='scheduled'",
        (appt_id, donor["id"]))
    db.commit()
    flash("Appointment cancelled." if cur.rowcount else "That appointment can't be cancelled.",
          "success" if cur.rowcount else "error")
    return redirect(request.referrer or url_for("donor.dashboard"))


@bp.route("/history")
@role_required("donor")
def history():
    db = get_db()
    donor = get_donor(g.user["id"])
    donations = db.execute(
        """SELECT d.*, a.center FROM donations d LEFT JOIN appointments a ON a.id = d.appointment_id
           WHERE d.donor_id = ? ORDER BY d.donated_on DESC""", (donor["id"],)).fetchall()
    appts = db.execute("SELECT * FROM appointments WHERE donor_id=? ORDER BY appt_date DESC",
                       (donor["id"],)).fetchall()
    total_units = sum(d["units"] for d in donations)
    return render_template("donor/history.html", donor=donor, donations=donations, appts=appts,
                           total_units=total_units)
