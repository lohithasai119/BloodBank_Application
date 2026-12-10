import os

from flask import Flask, g

import database
import helpers
import security
from config import Config
from routes import admin, auth, donor, main, requester


def create_app():
    app = Flask(__name__)
    app.config.from_object(Config)

    secret = app.config["SECRET_KEY"]
    if len(secret) < 16 or secret.lower().startswith("change"):
        raise RuntimeError(
            "SECRET_KEY is missing or too weak. Locally run `python make_env.py` to create a .env file; "
            "on a host, set a long random SECRET_KEY environment variable."
        )

    database.init_app(app)
    security.init_security(app)
    app.before_request(helpers.load_user)
    app.jinja_env.filters["pretty_date"] = helpers.pretty_date

    for module in (main, auth, donor, requester, admin):
        app.register_blueprint(module.bp)

    @app.context_processor
    def inject_alerts():
        """Counts shown in the admin sidebar badges."""
        info = {"low_count": 0, "pending_count": 0}
        user = getattr(g, "user", None)
        if user is not None and user["role"] == "admin":
            db = database.get_db()
            info["low_count"] = len(helpers.low_stock_rows())
            info["pending_count"] = db.execute("SELECT COUNT(*) FROM requests WHERE status='pending'").fetchone()[0]
        return info

    return app


app = create_app()

if __name__ == "__main__":
    # Debug mode is deliberately off. For production use a WSGI server (gunicorn / PythonAnywhere).
    app.run(host="127.0.0.1", port=int(os.environ.get("PORT", 5000)), debug=False)
