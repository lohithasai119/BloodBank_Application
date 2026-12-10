from datetime import date, datetime, timedelta
from functools import wraps

from flask import current_app, flash, g, redirect, session, url_for

from database import BLOOD_GROUPS, get_db
from timeutil import today_local

# recipient group -> donor groups whose red cells are compatible
CAN_RECEIVE_FROM = {
    "A+": ["A+", "A-", "O+", "O-"],
    "A-": ["A-", "O-"],
    "B+": ["B+", "B-", "O+", "O-"],
    "B-": ["B-", "O-"],
    "AB+": ["A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-"],
    "AB-": ["A-", "B-", "AB-", "O-"],
    "O+": ["O+", "O-"],
    "O-": ["O-"],
}


def load_user():
    g.user = None
    uid = session.get("user_id")
    if uid:
        g.user = get_db().execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone()


def home_for(role):
    return url_for(f"{role}.dashboard")


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if g.user is None:
            flash("Please sign in to continue.", "warn")
            return redirect(url_for("auth.login"))
        return view(*args, **kwargs)

    return wrapped


def role_required(*roles):
    def decorator(view):
        @wraps(view)
        @login_required
        def wrapped(*args, **kwargs):
            if g.user["role"] not in roles:
                flash("You don't have access to that page.", "error")
                return redirect(home_for(g.user["role"]))
            return view(*args, **kwargs)

        return wrapped

    return decorator


def get_donor(user_id):
    return get_db().execute("SELECT * FROM donors WHERE user_id = ?", (user_id,)).fetchone()


def eligibility(donor, on=None):
    """Basic self-service screening. Returns (ok, [reasons]).
    This is NOT a medical decision - staff always screen donors in person."""
    cfg = current_app.config
    on = on or today_local()
    reasons = []
    if not (cfg["MIN_AGE"] <= donor["age"] <= cfg["MAX_AGE"]):
        reasons.append(f"Donors must be {cfg['MIN_AGE']}-{cfg['MAX_AGE']} years old.")
    if donor["weight"] < cfg["MIN_WEIGHT"]:
        reasons.append(f"Minimum weight to donate is {cfg['MIN_WEIGHT']} kg.")
    if not donor["available"]:
        reasons.append("Your profile is marked as unavailable.")
    if donor["last_donation_date"]:
        last = datetime.strptime(donor["last_donation_date"], "%Y-%m-%d").date()
        next_ok = last + timedelta(days=cfg["DONATION_GAP_DAYS"])
        if on < next_ok:
            reasons.append(f"You can donate again from {next_ok.strftime('%d %b %Y')}.")
    return (not reasons), reasons


def next_eligible_date(donor):
    if not donor["last_donation_date"]:
        return None
    last = datetime.strptime(donor["last_donation_date"], "%Y-%m-%d").date()
    return last + timedelta(days=current_app.config["DONATION_GAP_DAYS"])


def low_stock_rows():
    return get_db().execute(
        "SELECT * FROM blood_stock WHERE units <= low_threshold ORDER BY units ASC"
    ).fetchall()


def available_donor_profile_count(blood_group, city=None):
    """Donor PROFILES that match on blood-group compatibility, city (if given) and 'available' flag.
    This is not a medical eligibility check - staff must contact and screen every donor."""
    groups = CAN_RECEIVE_FROM[blood_group]
    marks = ",".join("?" * len(groups))
    sql = f"""SELECT COUNT(*) FROM donors d JOIN users u ON u.id = d.user_id
              WHERE d.blood_group IN ({marks}) AND d.available = 1"""
    params = list(groups)
    if city:
        sql += " AND LOWER(u.city) = LOWER(?)"
        params.append(city)
    return get_db().execute(sql, params).fetchone()[0]


def pretty_date(value):
    if not value:
        return "-"
    try:
        return datetime.strptime(str(value)[:10], "%Y-%m-%d").strftime("%d %b %Y")
    except ValueError:
        return value
