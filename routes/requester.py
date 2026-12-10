from datetime import datetime

from flask import Blueprint, flash, g, redirect, render_template, request, url_for

from database import BLOOD_GROUPS, get_db
from helpers import role_required
from timeutil import today_local

bp = Blueprint("requester", __name__, url_prefix="/requester")


@bp.route("/")
@role_required("requester")
def dashboard():
    db = get_db()
    reqs = db.execute("SELECT * FROM requests WHERE requester_id = ? ORDER BY created_at DESC, id DESC",
                      (g.user["id"],)).fetchall()
    counts = {s: sum(1 for r in reqs if r["status"] == s) for s in ("pending", "approved", "fulfilled", "rejected")}
    stock = db.execute("SELECT * FROM blood_stock ORDER BY id").fetchall()
    return render_template("requester/dashboard.html", reqs=reqs, counts=counts, stock=stock)


@bp.route("/new", methods=["GET", "POST"])
@role_required("requester")
def new_request():
    if request.method == "POST":
        f = request.form
        errors = []
        patient, hospital = f.get("patient_name", "").strip(), f.get("hospital", "").strip()
        try:
            units = int(f.get("units", ""))
        except ValueError:
            units = 0
        if not patient:
            errors.append("Enter the patient's name.")
        if not hospital:
            errors.append("Enter the hospital name.")
        if f.get("blood_group") not in BLOOD_GROUPS:
            errors.append("Select the blood group needed.")
        if not 1 <= units <= 10:
            errors.append("Units must be between 1 and 10.")
        if f.get("urgency") not in ("normal", "urgent", "critical"):
            errors.append("Select how urgent the request is.")
        needed_by = f.get("needed_by", "")
        try:
            if datetime.strptime(needed_by, "%Y-%m-%d").date() < today_local():
                errors.append("Needed-by date can't be in the past.")
        except ValueError:
            errors.append("Choose the date blood is needed by.")

        if errors:
            for e in errors:
                flash(e, "error")
            return render_template("requester/new_request.html", groups=BLOOD_GROUPS, form=f,
                                   today=today_local().isoformat())
        db = get_db()
        db.execute(
            """INSERT INTO requests (requester_id, patient_name, blood_group, units, hospital, city,
                                     urgency, needed_by, reason) VALUES (?,?,?,?,?,?,?,?,?)""",
            (g.user["id"], patient, f["blood_group"], units, hospital, f.get("city", "").strip(),
             f["urgency"], needed_by, f.get("reason", "").strip()))
        db.commit()
        flash("Request submitted. The blood bank team will review it shortly.", "success")
        return redirect(url_for("requester.dashboard"))

    return render_template("requester/new_request.html", groups=BLOOD_GROUPS,
                           form={"city": g.user["city"] or "", "urgency": "normal"},
                           today=today_local().isoformat())


@bp.route("/<int:req_id>/cancel", methods=["POST"])
@role_required("requester")
def cancel(req_id):
    db = get_db()
    cur = db.execute("UPDATE requests SET status='cancelled' WHERE id=? AND requester_id=? AND status='pending'",
                     (req_id, g.user["id"]))
    db.commit()
    flash("Request cancelled." if cur.rowcount else "Only pending requests can be cancelled.",
          "success" if cur.rowcount else "error")
    return redirect(url_for("requester.dashboard"))
