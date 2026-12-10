import sqlite3

from flask import Blueprint, current_app, flash, redirect, render_template, request, url_for

from ai_helper import summarize_request
from database import BLOOD_GROUPS, get_db, write_transaction
from helpers import CAN_RECEIVE_FROM, available_donor_profile_count, low_stock_rows, role_required
from timeutil import today_local

bp = Blueprint("admin", __name__, url_prefix="/admin")

class Rejected(Exception):
    """Raised inside a transaction to roll it back and show a message."""


URGENCY_ORDER = "CASE urgency WHEN 'critical' THEN 0 WHEN 'urgent' THEN 1 ELSE 2 END"


@bp.route("/")
@role_required("admin")
def dashboard():
    db = get_db()
    today = today_local().isoformat()
    month = today[:7]
    stats = {
        "units": db.execute("SELECT COALESCE(SUM(units),0) FROM blood_stock").fetchone()[0],
        "donors": db.execute("SELECT COUNT(*) FROM donors").fetchone()[0],
        "pending": db.execute("SELECT COUNT(*) FROM requests WHERE status='pending'").fetchone()[0],
        "appts": db.execute("SELECT COUNT(*) FROM appointments WHERE status='scheduled'").fetchone()[0],
        "month_units": db.execute("SELECT COALESCE(SUM(units),0) FROM donations WHERE donated_on LIKE ?",
                                  (month + "%",)).fetchone()[0],
    }
    stock = db.execute("SELECT * FROM blood_stock ORDER BY id").fetchall()
    pending = db.execute(
        f"SELECT * FROM requests WHERE status='pending' ORDER BY {URGENCY_ORDER}, needed_by LIMIT 5").fetchall()
    upcoming = db.execute(
        """SELECT a.*, u.name, d.blood_group FROM appointments a
           JOIN donors d ON d.id = a.donor_id JOIN users u ON u.id = d.user_id
           WHERE a.status='scheduled' AND a.appt_date >= ? ORDER BY a.appt_date, a.appt_time LIMIT 5""",
        (today,)).fetchall()
    return render_template("admin/dashboard.html", stats=stats, stock=stock, pending=pending,
                           upcoming=upcoming, low=low_stock_rows())


@bp.route("/stock", methods=["GET", "POST"])
@role_required("admin")
def stock():
    db = get_db()
    if request.method == "POST":
        group = request.form.get("blood_group")
        try:
            units = int(request.form["units"])
            threshold = int(request.form["low_threshold"])
            if group not in BLOOD_GROUPS or units < 0 or threshold < 0:
                raise ValueError
        except (KeyError, ValueError):
            flash("Enter valid numbers for units and alert level.", "error")
            return redirect(url_for("admin.stock"))
        db.execute("UPDATE blood_stock SET units=?, low_threshold=?, updated_at=CURRENT_TIMESTAMP WHERE blood_group=?",
                   (units, threshold, group))
        db.commit()
        flash(f"{group} stock updated.", "success")
        return redirect(url_for("admin.stock"))
    rows = db.execute("SELECT * FROM blood_stock ORDER BY id").fetchall()
    return render_template("admin/stock.html", stock=rows)


@bp.route("/requests")
@role_required("admin")
def requests_list():
    status = request.args.get("status", "pending")
    db = get_db()
    where, params = ("", ()) if status == "all" else ("WHERE r.status = ?", (status,))
    rows = db.execute(
        f"""SELECT r.*, u.name AS requester_name, u.phone AS requester_phone FROM requests r
            JOIN users u ON u.id = r.requester_id {where}
            ORDER BY {URGENCY_ORDER.replace('urgency', 'r.urgency')}, r.needed_by, r.id""", params).fetchall()

    stock_map = {s["blood_group"]: s["units"] for s in db.execute("SELECT * FROM blood_stock")}
    cards = []
    for r in rows:
        issuable = [(g, stock_map[g]) for g in CAN_RECEIVE_FROM[r["blood_group"]] if stock_map[g] >= r["units"]]
        donors = available_donor_profile_count(r["blood_group"], r["city"])
        cards.append({
            "r": r, "issuable": issuable,
            "summary": summarize_request(r, stock_map[r["blood_group"]], donors,
                                         [(g, u) for g, u in issuable if g != r["blood_group"]]),
            "donors": donors,
        })
    counts = {row["status"]: row["n"] for row in db.execute("SELECT status, COUNT(*) AS n FROM requests GROUP BY status")}
    return render_template("admin/requests.html", cards=cards, status=status, counts=counts)


@bp.route("/requests/<int:req_id>/<action>", methods=["POST"])
@role_required("admin")
def review_request(req_id, action):
    db = get_db()
    if action not in ("approve", "reject", "fulfill"):
        flash("Request not found.", "error")
        return redirect(url_for("admin.requests_list"))
    note = request.form.get("admin_note", "").strip()
    gone = "This request was already processed. Refresh the page to see its current status."

    try:
        with write_transaction(db):
            # Every UPDATE re-checks the status in its WHERE clause, inside the write lock, so a
            # double click or two admins submitting together can change a request only once.
            req = db.execute("SELECT * FROM requests WHERE id = ?", (req_id,)).fetchone()
            if req is None:
                raise Rejected("Request not found.")

            if action == "approve":
                cur = db.execute(
                    "UPDATE requests SET status='approved', admin_note=?, reviewed_at=CURRENT_TIMESTAMP "
                    "WHERE id=? AND status='pending'", (note, req_id))
                if cur.rowcount != 1:
                    raise Rejected(gone)
                message = "Request approved."

            elif action == "reject":
                cur = db.execute(
                    "UPDATE requests SET status='rejected', admin_note=?, reviewed_at=CURRENT_TIMESTAMP "
                    "WHERE id=? AND status IN ('pending','approved')", (note or "Rejected by blood bank.", req_id))
                if cur.rowcount != 1:
                    raise Rejected(gone)
                message = "Request rejected."

            else:  # fulfill: mark fulfilled AND deduct stock, or neither
                group = request.form.get("issue_group") or req["blood_group"]
                if group not in CAN_RECEIVE_FROM[req["blood_group"]]:
                    raise Rejected(f"{group} is not compatible with {req['blood_group']}.")
                cur = db.execute(
                    "UPDATE requests SET status='fulfilled', issued_group=?, reviewed_at=CURRENT_TIMESTAMP, "
                    "admin_note=COALESCE(NULLIF(?, ''), admin_note) WHERE id=? AND status='approved'",
                    (group, note, req_id))
                if cur.rowcount != 1:
                    raise Rejected(gone)
                cur = db.execute(
                    "UPDATE blood_stock SET units = units - ?, updated_at=CURRENT_TIMESTAMP "
                    "WHERE blood_group=? AND units >= ?", (req["units"], group, req["units"]))
                if cur.rowcount != 1:
                    raise Rejected(f"Not enough {group} stock to issue {req['units']} unit(s).")
                message = f"Issued {req['units']} unit(s) of {group}. Stock updated."
    except Rejected as e:
        flash(str(e), "error")
    else:
        flash(message, "success")
    return redirect(request.referrer or url_for("admin.requests_list"))


@bp.route("/appointments")
@role_required("admin")
def appointments():
    status = request.args.get("status", "scheduled")
    where, params = ("", ()) if status == "all" else ("WHERE a.status = ?", (status,))
    rows = get_db().execute(
        f"""SELECT a.*, u.name, u.phone, d.blood_group FROM appointments a
            JOIN donors d ON d.id = a.donor_id JOIN users u ON u.id = d.user_id {where}
            ORDER BY a.appt_date, a.appt_time""", params).fetchall()
    return render_template("admin/appointments.html", rows=rows, status=status)


@bp.route("/appointments/<int:appt_id>/<action>", methods=["POST"])
@role_required("admin")
def appointment_action(appt_id, action):
    db = get_db()
    if action not in ("complete", "missed", "cancel"):
        flash("That appointment can't be updated.", "error")
        return redirect(url_for("admin.appointments"))
    gone = "This appointment was already updated. Refresh the page to see its current status."

    try:
        with write_transaction(db):
            appt = db.execute(
                "SELECT a.*, d.blood_group FROM appointments a JOIN donors d ON d.id = a.donor_id WHERE a.id = ?",
                (appt_id,)).fetchone()
            if appt is None:
                raise Rejected("Appointment not found.")

            if action == "complete":
                try:
                    units = max(1, min(int(request.form.get("units", 1)), 2))
                except ValueError:
                    units = 1
                today = today_local().isoformat()
                # Status check + change in one statement: only the first submission can win.
                cur = db.execute("UPDATE appointments SET status='completed' WHERE id=? AND status='scheduled'",
                                 (appt_id,))
                if cur.rowcount != 1:
                    raise Rejected(gone)
                # donations.appointment_id is UNIQUE, so a duplicate insert fails and rolls everything back
                db.execute("INSERT INTO donations (donor_id, appointment_id, blood_group, units, donated_on) "
                           "VALUES (?,?,?,?,?)", (appt["donor_id"], appt_id, appt["blood_group"], units, today))
                db.execute("UPDATE blood_stock SET units = units + ?, updated_at=CURRENT_TIMESTAMP "
                           "WHERE blood_group=?", (units, appt["blood_group"]))
                db.execute("UPDATE donors SET last_donation_date=? WHERE id=?", (today, appt["donor_id"]))
                message = f"Donation recorded. {units} unit(s) of {appt['blood_group']} added to stock."
            else:
                new_status = "missed" if action == "missed" else "cancelled"
                cur = db.execute("UPDATE appointments SET status=? WHERE id=? AND status='scheduled'",
                                 (new_status, appt_id))
                if cur.rowcount != 1:
                    raise Rejected(gone)
                message = f"Appointment marked {new_status}."
    except Rejected as e:
        flash(str(e), "error")
    except sqlite3.IntegrityError:
        flash("A donation is already recorded for this appointment.", "error")
    else:
        flash(message, "success")
    return redirect(request.referrer or url_for("admin.appointments"))


@bp.route("/donors")
@role_required("admin")
def donors():
    group, q = request.args.get("group", ""), request.args.get("q", "").strip()
    sql = """SELECT d.*, u.name, u.email, u.phone, u.city,
                    (SELECT COUNT(*) FROM donations x WHERE x.donor_id = d.id) AS donation_count
             FROM donors d JOIN users u ON u.id = d.user_id WHERE 1=1"""
    params = []
    if group in BLOOD_GROUPS:
        sql += " AND d.blood_group = ?"
        params.append(group)
    if q:
        sql += " AND (u.name LIKE ? OR u.city LIKE ? OR u.email LIKE ?)"
        params += [f"%{q}%"] * 3
    rows = get_db().execute(sql + " ORDER BY u.name", params).fetchall()
    return render_template("admin/donors.html", rows=rows, groups=BLOOD_GROUPS, group=group, q=q)
