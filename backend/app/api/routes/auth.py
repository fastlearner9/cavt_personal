from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, SecretStr
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import create_access_token, get_current_user
from app.database import get_db
from app.models import User
from app.security import verify_password


router = APIRouter(prefix="/auth", tags=["auth"])


class LoginRequest(BaseModel):
    username: str
    password: SecretStr


class AccessTokenResponse(BaseModel):
    access_token: str
    token_type: str
    username: str
    roles: list[str]


class CurrentUserResponse(BaseModel):
    username: str
    roles: list[str]


@router.get("/me", response_model=CurrentUserResponse)
def current_user_profile(
    user: User = Depends(get_current_user),
) -> CurrentUserResponse:
    return CurrentUserResponse(
        username=user.username,
        roles=sorted(role.name for role in user.roles),
    )


@router.post("/login", response_model=AccessTokenResponse)
def login(
    credentials: LoginRequest,
    db: Session = Depends(get_db),
) -> AccessTokenResponse:
    user = db.scalar(select(User).where(User.username == credentials.username))
    if (
        user is None
        or not user.is_active
        or not verify_password(
            credentials.password.get_secret_value(),
            user.password_hash,
        )
    ):
        raise HTTPException(
            status_code=401,
            detail="Invalid username or password",
            headers={"WWW-Authenticate": "Bearer"},
        )

    return AccessTokenResponse(
        access_token=create_access_token(user.id),
        token_type="bearer",
        username=user.username,
        roles=sorted(role.name for role in user.roles),
    )
