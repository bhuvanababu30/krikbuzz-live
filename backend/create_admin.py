from app.database import SessionLocal
from app.models import User
from app.auth import hash_password


def create_admin():
    db = SessionLocal()

    try:
        email = "admin@example.com"

        existing_admin = db.query(User).filter(
            User.email == email
        ).first()

        if existing_admin:
            print("Admin account already exists.")
            return

        admin = User(
            name="Krikbuzz Admin",
            email=email,
            hashed_password=hash_password("REMOVED-PASSWORD"),
            role="admin"
        )

        db.add(admin)
        db.commit()

        print("Admin account created successfully!")
        print("Email: admin@example.com")
        print("Password: REMOVED-PASSWORD")

    except Exception as error:
        db.rollback()
        print("Error creating admin:", error)

    finally:
        db.close()


if __name__ == "__main__":
    create_admin()
