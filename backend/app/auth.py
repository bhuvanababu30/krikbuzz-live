from datetime import datetime, timedelta, timezone

from jose import JWTError, jwt
from passlib.context import CryptContext

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models import User


# JWT CONFIGURATION
SECRET_KEY = settings.jwt_secret_key.get_secret_value()

ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = settings.access_token_expire_minutes


# PASSWORD HASHING
password_context = CryptContext(
    schemes=["bcrypt"],
    deprecated="auto"
)


# HTTP BEARER AUTHENTICATION
bearer_scheme = HTTPBearer()


# HASH PASSWORD
def hash_password(password: str) -> str:
    return password_context.hash(password)


# VERIFY PASSWORD
def verify_password(password: str, hashed_password: str) -> bool:
    try:
        return password_context.verify(password, hashed_password)
    except ValueError:
        # For example, a password containing a NUL character.
        return False


# CREATE JWT ACCESS TOKEN
def create_access_token(user_id: int) -> str:
    expires = datetime.now(timezone.utc) + timedelta(
        minutes=ACCESS_TOKEN_EXPIRE_MINUTES
    )

    payload = {
        "sub": str(user_id),
        "exp": expires
    }

    return jwt.encode(
        payload,
        SECRET_KEY,
        algorithm=ALGORITHM
    )


# GET CURRENT LOGGED-IN USER
def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
    db: Session = Depends(get_db)
):
    credentials_error = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid or expired authentication token",
        headers={"WWW-Authenticate": "Bearer"}
    )

    try:
        token = credentials.credentials

        payload = jwt.decode(
            token,
            SECRET_KEY,
            algorithms=[ALGORITHM]
        )

        user_id = payload.get("sub")

        if user_id is None:
            raise credentials_error

        user_id = int(user_id)

    except (JWTError, ValueError, TypeError):
        raise credentials_error

    user = db.query(User).filter(
        User.id == user_id
    ).first()

    if user is None:
        raise credentials_error

    return user


# GET CURRENT ADMIN
def get_current_admin(
    current_user: User = Depends(get_current_user)
):
    if current_user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin access required"
        )

    return current_user


# GET CURRENT FAN (ADMINS CONTROL THE SCORE, SO THEY CANNOT COMPETE)
def get_current_fan(
    current_user: User = Depends(get_current_user)
):
    if current_user.role != "fan":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only fans can do this"
        )

    return current_user
