from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from typing import Literal

import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt.exceptions import InvalidTokenError
from sqlalchemy import exists, or_, select
from sqlalchemy.orm import Session
from sqlalchemy.sql.elements import ColumnElement

from app.config import settings
from app.database import get_db
from app.models import Document, DocumentACL, DocumentRoleACL, User, user_roles


JWT_ALGORITHM = "HS256"
RoleName = Literal["staff", "reviewer"]
DocumentPermission = Literal["read", "write"]
DOCUMENTED_ROLE_NAMES = frozenset({"staff", "reviewer"})
bearer_scheme = HTTPBearer(auto_error=False)


def _get_jwt_secret() -> str:
    if settings.jwt_secret_key is None:
        raise RuntimeError("JWT_SECRET_KEY is not configured.")

    secret = settings.jwt_secret_key.get_secret_value()
    if not secret.strip():
        raise RuntimeError("JWT_SECRET_KEY is not configured.")
    return secret


def create_access_token(user_id: int) -> str:
    issued_at = datetime.now(timezone.utc)
    expires_at = issued_at + timedelta(
        minutes=settings.access_token_expire_minutes
    )
    claims = {
        "sub": str(user_id),
        "iat": issued_at,
        "exp": expires_at,
    }
    return jwt.encode(claims, _get_jwt_secret(), algorithm=JWT_ALGORITHM)


def _credentials_exception() -> HTTPException:
    return HTTPException(
        status_code=401,
        detail="Invalid or expired authentication credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    if credentials is None:
        raise _credentials_exception()

    try:
        claims = jwt.decode(
            credentials.credentials,
            _get_jwt_secret(),
            algorithms=[JWT_ALGORITHM],
        )
    except InvalidTokenError:
        raise _credentials_exception() from None

    subject = claims.get("sub")
    if not isinstance(subject, str) or not subject.isdecimal():
        raise _credentials_exception()

    try:
        user_id = int(subject)
    except ValueError:
        raise _credentials_exception() from None

    user = db.get(User, user_id)
    if user is None or not user.is_active:
        raise _credentials_exception()
    return user


def require_roles(*required_roles: RoleName) -> Callable[..., User]:
    if not required_roles:
        raise ValueError("At least one role must be required.")
    if not set(required_roles).issubset(DOCUMENTED_ROLE_NAMES):
        raise ValueError("Only the documented staff and reviewer roles are supported.")

    def role_checker(
        current_user: User = Depends(get_current_user),
    ) -> User:
        user_role_names = {role.name for role in current_user.roles}
        if user_role_names.isdisjoint(required_roles):
            raise HTTPException(status_code=403, detail="Insufficient permissions")
        return current_user

    return role_checker


def require_document_access(
    permission: DocumentPermission,
) -> Callable[..., Document]:
    if permission not in {"read", "write"}:
        raise ValueError("Document permission must be 'read' or 'write'.")

    def document_access_checker(
        document_id: int,
        current_user: User = Depends(get_current_user),
        db: Session = Depends(get_db),
    ) -> Document:
        document = db.scalar(
            select(Document).where(
                Document.id == document_id,
                document_access_condition(current_user.id, permission),
            )
        )
        if document is None:
            raise HTTPException(status_code=404, detail="Not Found")
        return document

    return document_access_checker


def document_access_condition(
    user_id: int,
    permission: DocumentPermission,
) -> ColumnElement[bool]:
    role_ids = select(user_roles.c.role_id).where(user_roles.c.user_id == user_id)
    direct_grant = exists(
        select(1)
        .select_from(DocumentACL)
        .where(
            DocumentACL.document_id == Document.id,
            DocumentACL.user_id == user_id,
            DocumentACL.permission == permission,
        )
    )
    role_grant = exists(
        select(1)
        .select_from(DocumentRoleACL)
        .where(
            DocumentRoleACL.document_id == Document.id,
            DocumentRoleACL.role_id.in_(role_ids),
            DocumentRoleACL.permission == permission,
        )
    )
    return or_(direct_grant, role_grant)
