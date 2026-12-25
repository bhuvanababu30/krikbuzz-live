"""Create an administrator, or change an administrator's password.

Set ADMIN_EMAIL and ADMIN_PASSWORD in backend/.env, then run:

    python create_admin.py                   create the account
    python create_admin.py --reset-password  change an existing admin's password
"""
import sys

from app.auth import hash_password
from app.config import settings
from app.database import SessionLocal
from app.models import User
from app.schemas import SignupRequest

MIN_ADMIN_PASSWORD_LENGTH = 12


def main(reset_password: bool = False) -> int:
    if not settings.admin_email or not settings.admin_password:
        print("Set ADMIN_EMAIL and ADMIN_PASSWORD in backend/.env first.")
        return 1

    password = settings.admin_password.get_secret_value()
    if len(password) < MIN_ADMIN_PASSWORD_LENGTH:
        print(f"ADMIN_PASSWORD needs {MIN_ADMIN_PASSWORD_LENGTH}+ characters.")
        return 1

    try:
        # Reuse the signup rules for the email and password.
        details = SignupRequest(
            name="Krikbuzz Admin",
            email=settings.admin_email,
            password=password,
        )
    except ValueError:
        print("ADMIN_EMAIL or ADMIN_PASSWORD is not valid.")
        return 1

    with SessionLocal() as db:
        user = db.query(User).filter(User.email == details.email).first()

        if user is None:
            db.add(User(
                name=details.name,
                email=details.email,
                hashed_password=hash_password(password),
                role="admin",
            ))
            db.commit()
            print("Admin account created.")
            return 0

        if user.role != "admin":
            print("That email belongs to a fan account. Nothing was changed.")
            return 1

        if not reset_password:
            print("Admin already exists. Use --reset-password to change it.")
            return 0

        user.hashed_password = hash_password(password)
        db.commit()
        print("Admin password changed.")
        return 0


if __name__ == "__main__":
    sys.exit(main(reset_password="--reset-password" in sys.argv[1:]))
