from flask import Blueprint, current_app, render_template, request

from ai_helper import answer_faq, faq_list
from database import get_db

bp = Blueprint("main", __name__)


@bp.route("/")
def index():
    db = get_db()
    stock = db.execute("SELECT * FROM blood_stock ORDER BY id").fetchall()
    stats = {
        "donors": db.execute("SELECT COUNT(*) FROM donors").fetchone()[0],
        "donations": db.execute("SELECT COALESCE(SUM(units),0) FROM donations").fetchone()[0],
        "fulfilled": db.execute("SELECT COUNT(*) FROM requests WHERE status='fulfilled'").fetchone()[0],
    }
    return render_template("index.html", stock=stock, stats=stats)


@bp.route("/faq", methods=["GET", "POST"])
def faq():
    gap = current_app.config["DONATION_GAP_DAYS"]
    question = answer = None
    if request.method == "POST":
        question = request.form.get("question", "").strip()
        answer = answer_faq(question, gap) if question else None
    return render_template("faq.html", faqs=faq_list(gap), question=question, answer=answer)
