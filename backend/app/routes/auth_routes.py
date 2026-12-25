from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import User
from app.schemas import SignupRequest, LoginRequest, AuthResponse

from app.auth import (
    hash_password,
    verify_password,
    create_access_token,
    get_current_user
)

router = APIRouter(
    prefix="/api/auth",
    tags=["Authentication"]
)


# USER SIGNUP
@router.post("/signup", response_model=AuthResponse)
def signup(
    data: SignupRequest,
    db: Session = Depends(get_db)
):
    email = data.email

    # Check whether email already exists
    existing_user = db.query(User).filter(
        User.email == email
    ).first()

    if existing_user:
        raise HTTPException(
            status_code=409,
            detail="Email already registered"
        )

    # Create new fan account
    user = User(
        name=data.name,
        email=email,
        hashed_password=hash_password(data.password),
        role="fan"
    )

    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        # Someone registered the same email a moment earlier.
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Email already registered"
        )
    db.refresh(user)

    # Generate JWT token
    token = create_access_token(user.id)

    return {
        "token": token,
        "user": user
    }


# USER LOGIN
@router.post("/login", response_model=AuthResponse)
def login(
    data: LoginRequest,
    db: Session = Depends(get_db)
):
    email = data.email.strip().lower()

    user = db.query(User).filter(
        User.email == email
    ).first()

    # Verify email and password
    if not user or not verify_password(
        data.password,
        user.hashed_password
    ):
        raise HTTPException(
            status_code=401,
            detail="Incorrect email or password"
        )

    token = create_access_token(user.id)

    return {
        "token": token,
        "user": user
    }


# GET LOGGED-IN USER PROFILE
@router.get("/me")
def get_profile(
    current_user: User = Depends(get_current_user)
):
    return {
        "id": current_user.id,
        "name": current_user.name,
        "email": current_user.email,
        "role": current_user.role
    }
