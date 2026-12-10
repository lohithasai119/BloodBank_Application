import os

from dotenv import load_dotenv

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
# Values already set in the real environment always win over .env
load_dotenv(os.path.join(BASE_DIR, ".env"))


def _flag(name, default="0"):
    return os.environ.get(name, default).strip().lower() in ("1", "true", "yes", "on")


class Config:
    # --- Security / deployment (all come from the environment, never from code) ---
    SECRET_KEY = os.environ.get("SECRET_KEY", "").strip()          # REQUIRED
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = _flag("SESSION_COOKIE_SECURE")          # set to 1 when hosted on HTTPS

    DATABASE = os.environ.get("DATABASE_PATH") or os.path.join(BASE_DIR, "bloodbank.db")
    TIMEZONE = os.environ.get("APP_TIMEZONE", "Asia/Kolkata")       # used for "today" and slot times

    # --- First-run data ---
    ADMIN_EMAIL = os.environ.get("ADMIN_EMAIL", "admin@bloodbank.local")
    ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "").strip()   # random one is generated if empty
    SEED_DEMO_DATA = _flag("SEED_DEMO_DATA", "1")                   # synthetic donors/requests; set 0 in production
    DEMO_PASSWORD = os.environ.get("DEMO_PASSWORD", "Demo@12345")   # password of the synthetic demo accounts

    # --- Donation rules (final eligibility is always decided by medical staff) ---
    MIN_AGE = 18
    MAX_AGE = 65
    MIN_WEIGHT = 50            # kg
    DONATION_GAP_DAYS = 90     # minimum gap between whole-blood donations
    BOOKING_WINDOW_DAYS = 60   # how far ahead a donor can book

    # --- Appointment settings ---
    DONATION_CENTERS = [
        "City Blood Bank - Main Centre",
        "Government General Hospital Camp",
        "Red Cross Mobile Unit",
    ]
    TIME_SLOTS = ["09:00", "10:00", "11:00", "12:00", "14:00", "15:00", "16:00"]
    SLOT_CAPACITY = 5

    DEFAULT_LOW_STOCK = 10
