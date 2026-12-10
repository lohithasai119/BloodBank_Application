# BloodLink - Blood Bank and Donor Management System

Flask + SQLite project with donor, requester and admin roles.

## Run it (works from a fresh `git clone`)
```
python -m venv venv
venv\Scripts\activate            # macOS/Linux: source venv/bin/activate
pip install -r requirements.txt
python make_env.py               # creates .env with a random SECRET_KEY and admin password (printed once)
python app.py
```
Open http://127.0.0.1:5000. The SQLite file `bloodbank.db` is created automatically on first start
(tables, 8 blood-group stock rows, the admin account and synthetic demo records).

Start over with a clean database: delete `bloodbank.db`, or run `flask --app app init-db --reset`.

## Logins
- **Admin:** `admin@bloodbank.local` and the password printed by `make_env.py` (also stored in your local `.env`).
- **Synthetic demo accounts** (only when `SEED_DEMO_DATA=1`): `donor.demo@example.com` and
  `requester.demo@example.com`, password `Demo@12345` (change with `DEMO_PASSWORD`). All demo names, emails and
  phone numbers are made up.

## Settings (environment variables or `.env`)
| Variable | Meaning |
|---|---|
| `SECRET_KEY` | **Required.** Long random text. The app refuses to start without it. |
| `ADMIN_EMAIL`, `ADMIN_PASSWORD` | Admin account created when the database is first built. If the password is empty a random one is printed once. |
| `SEED_DEMO_DATA` | `1` adds synthetic demo donors/requests, `0` gives an empty database. Use `0` for real use. |
| `DEMO_PASSWORD` | Password of the synthetic demo accounts. |
| `APP_TIMEZONE` | Default `Asia/Kolkata`. Used for "today" and for rejecting time slots that have passed. |
| `SESSION_COOKIE_SECURE` | Set `1` when the site is served over HTTPS. |

Debug mode is off. Never commit `.env` or `bloodbank.db` (both are in `.gitignore`).

## Project structure
```
bloodbank/
├── app.py            # app factory, requires SECRET_KEY, debug off
├── config.py         # settings read from the environment, donation rules
├── database.py       # SQLite connection, schema setup, first-run data, write_transaction()
├── schema.sql        # users, donors, blood_stock, donations, requests, appointments
├── helpers.py        # login/role guards, eligibility rules, blood-group compatibility
├── security.py       # CSRF protection for all POST forms, security headers
├── timeutil.py       # "now/today" in APP_TIMEZONE
├── ai_helper.py      # rule-based FAQ answers + request summaries (no AI model)
├── make_env.py       # creates a local .env
├── routes/           # main, auth, donor, requester, admin
├── templates/        # base, macros, public pages, donor/, requester/, admin/
├── static/           # css/style.css, js/main.js
└── tests/test_app.py # python -m unittest discover -s tests -v
```

## Business rules
- Donor can book only if age 18-65, weight >= 50 kg, available, and 90 days since the last donation (`config.py`).
- A booking is rejected if its time slot has already passed today, the slot is full, or the donor already has a
  scheduled appointment. The capacity check and the save happen in one database transaction.
- Completing an appointment records one donation, adds units to stock and updates the donor's last donation date.
- Request flow: pending -> approved -> fulfilled (or rejected). Issuing blood deducts stock from a compatible group.
- Every status change re-checks the current status inside the same transaction, so a double click or two admins
  cannot process the same record twice. `donations.appointment_id` is also UNIQUE.
- Low-stock alert appears when units <= each group's alert level.

## What the "summaries" and "FAQ" are
Both are **rule-based** (keyword matching and text templates). No AI model is used.
The donor number in a request summary counts **available donor profiles** (compatible blood group, same city if a
city is given, marked available). It is not a medical eligibility check: staff must contact and screen every donor.

## Hosting checklist
1. Set environment variables on the host: `SECRET_KEY`, `ADMIN_PASSWORD`, `SESSION_COOKIE_SECURE=1`,
   and `SEED_DEMO_DATA=1` (demo) or `0` (real use).
2. Do not use `python app.py` in production; use the host's WSGI server (`app:app`).
3. Keep `bloodbank.db` out of Git. Back it up if the data matters.
