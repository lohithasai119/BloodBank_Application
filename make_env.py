"""Creates a local .env with a random SECRET_KEY and admin password.  Run once:  python make_env.py"""
import os
import secrets

PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")

if os.path.exists(PATH):
    print(".env already exists - left unchanged.")
else:
    admin_password = secrets.token_urlsafe(10)
    with open(PATH, "w", encoding="utf-8") as f:
        f.write(f"SECRET_KEY={secrets.token_hex(32)}\n"
                "ADMIN_EMAIL=admin@bloodbank.local\n"
                f"ADMIN_PASSWORD={admin_password}\n"
                "SEED_DEMO_DATA=1\n"
                "APP_TIMEZONE=Asia/Kolkata\n")
    print(".env created.\n"
          f"Admin login:  admin@bloodbank.local  /  {admin_password}\n"
          "(The admin password is applied when the database is first created.)")
