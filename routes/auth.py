import re

from flask import Blueprint, flash, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from database import BLOOD_GROUPS, get_db
from helpers import home_for

bp = Blueprint("auth", __name__)
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


@bp.route("/register", methods=["GET", "POST"])
def register():
    role = request.values.get("role", "donor")
    if role not in ("donor", "requester"):
        role = "donor"
    if request.method == "POST":
        f = request.form
        name, email = f.get("name", "").strip(), f.get("email", "").strip().lower()
        password, confirm = f.get("password", ""), f.get("confirm", "")
        phone, city = f.get("phone", "").strip(), f.get("city", "").strip()
        errors = []

        if len(name) < 2:
            errors.append("Enter your full name.")
        if not EMAIL_RE.match(email):
            errors.append("Enter a valid email address.")
        if len(password) < 6:
            errors.append("Password must be at least 6 characters.")
        if password != confirm:
            errors.append("Passwords do not match.")

        blood_group = age = weight = None
        if role == "donor":
            blood_group = f.get("blood_group")
            try:
                age, weight = int(f.get("age", "")), float(f.get("weight", ""))
            except ValueError:
                errors.append("Enter your age and weight as numbers.")
            if blood_group not in BLOOD_GROUPS:
                errors.append("Select your blood group.")

        db = get_db()
        if not errors and db.execute("SELECT 1 FROM users WHERE email = ?", (email,)).fetchone():
            errors.append("An account with this email already exists. Sign in instead.")

        if errors:
            for e in errors:
                flash(e, "error")
            return render_template("register.html", role=role, groups=BLOOD_GROUPS, form=f)

        cur = db.execute(
            "INSERT INTO users (name, email, password_hash, role, phone, city) VALUES (?,?,?,?,?,?)",
            (name, email, generate_password_hash(password), role, phone, city),
        )
        if role == "donor":
            db.execute(
                "INSERT INTO donors (user_id, blood_group, age, weight, gender) VALUES (?,?,?,?,?)",
                (cur.lastrowid, blood_group, age, weight, f.get("gender")),
            )
        db.commit()
        session.clear()
        session["user_id"] = cur.lastrowid
        flash(f"Welcome to BloodLink, {name.split()[0]}!", "success")
        return redirect(home_for(role))

    return render_template("register.html", role=role, groups=BLOOD_GROUPS, form={})


@bp.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        user = get_db().execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
        if user and check_password_hash(user["password_hash"], password):
            session.clear()
            session["user_id"] = user["id"]
            flash(f"Signed in as {user['name']}.", "success")
            return redirect(home_for(user["role"]))
        flash("Email or password is incorrect.", "error")
    return render_template("login.html")


@bp.route("/logout", methods=["POST"])
def logout():
    session.clear()
    flash("You have been signed out.", "success")
    return redirect(url_for("main.index"))
