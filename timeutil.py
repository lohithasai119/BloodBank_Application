"""Date/time in the app's own timezone (APP_TIMEZONE), so hosting in UTC doesn't shift 'today'."""
from datetime import datetime
from zoneinfo import ZoneInfo

from flask import current_app


def now_local():
    """Naive datetime in the configured timezone."""
    return datetime.now(ZoneInfo(current_app.config["TIMEZONE"])).replace(tzinfo=None, microsecond=0)


def today_local():
    return now_local().date()
