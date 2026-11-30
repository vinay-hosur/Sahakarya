import hashlib
import secrets
import unicodedata
from datetime import UTC, datetime, timedelta
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pwdlib import PasswordHash
from pydantic import BaseModel, EmailStr, Field, SecretStr, field_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.descope import validate_descope_session
from app.core.origin_policy import is_allowed_browser_origin
from app.db.session import get_db
from app.models.entities import (
    AuditEvent,
    AuthSession,
    User,
    Workspace,
    WorkspaceInvitation,
    WorkspaceMember,
)

router = APIRouter(prefix="/auth", tags=["authentication"])
password_hasher = PasswordHash.recommended()
DUMMY_PASSWORD_HASH = password_hasher.hash("not-a-real-user-password")


class RegisterRequest(BaseModel):
    email: EmailStr
    display_name: str = Field(min_length=2, max_length=160)
    password: str = Field(min_length=12, max_length=128)
    invitation_token: str | None = Field(default=None, min_length=32, max_length=200)

    @field_validator("display_name")
    @classmethod
    def display_name_must_not_be_blank(cls, value: str) -> str:
        value = value.strip()
        if len(value) < 2:
            raise ValueError("Display name must contain at least two characters")
        return value

    @field_validator("invitation_token")
    @classmethod
    def trim_invitation_token(cls, value: str | None) -> str | None:
        return value.strip() if value else None


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)
    invitation_token: str | None = Field(default=None, min_length=32, max_length=200)

    @field_validator("invitation_token")
    @classmethod
    def trim_invitation_token(cls, value: str | None) -> str | None:
        return value.strip() if value else None


class DescopeSessionRequest(BaseModel):
    session_jwt: SecretStr = Field(min_length=20, max_length=8192)


class UserResponse(BaseModel):
    id: UUID
    email: EmailStr
    display_name: str


class WorkspaceResponse(BaseModel):
    id: UUID
    name: str
    description: str
    slug: str
    role: str


class AuthResponse(BaseModel):
    user: UserResponse
    workspaces: list[WorkspaceResponse]
    joined_workspace_id: UUID | None = None


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _accept_workspace_invitation(db: Session, user: User, token: str) -> WorkspaceMember:
    invitation = db.scalar(
        select(WorkspaceInvitation)
        .where(WorkspaceInvitation.token_hash == _token_hash(token))
        .with_for_update()
    )
    if invitation is None or invitation.revoked_at or invitation.accepted_at:
        raise HTTPException(status_code=404, detail="Invitation is invalid or no longer active")

    expires_at = invitation.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=UTC)
    if expires_at <= datetime.now(UTC):
        raise HTTPException(status_code=404, detail="Invitation has expired")
    if user.email.casefold() != invitation.invited_email.casefold():
        raise HTTPException(
            status_code=403, detail="Sign in with the email address that was invited"
        )

    if db.get(WorkspaceMember, (invitation.workspace_id, user.id)) is not None:
        raise HTTPException(status_code=409, detail="You already belong to this workspace")
    member = WorkspaceMember(
        workspace_id=invitation.workspace_id,
        user_id=user.id,
        role=invitation.role,
    )
    db.add(member)
    invitation.accepted_at = datetime.now(UTC)
    invitation.accepted_by = user.id
    db.add(
        AuditEvent(
            workspace_id=invitation.workspace_id,
            actor_user_id=user.id,
            event_type="workspace.member_joined",
            object_type="workspace_member",
            object_id=user.id,
            details_json={"role": invitation.role},
        )
    )
    db.flush()
    return member


def _new_session(user: User, db: Session, response: Response) -> None:
    raw_token = secrets.token_urlsafe(32)
    expires_at = datetime.now(UTC) + timedelta(days=settings.session_ttl_days)
    db.add(AuthSession(user_id=user.id, token_hash=_token_hash(raw_token), expires_at=expires_at))
    db.commit()
    response.set_cookie(
        key=settings.session_cookie_name,
        value=raw_token,
        max_age=settings.session_ttl_days * 24 * 60 * 60,
        expires=expires_at,
        httponly=True,
        secure=settings.secure_session_cookie,
        samesite=settings.session_cookie_samesite,
        path="/",
    )


def _user_workspaces(db: Session, user_id: UUID) -> list[WorkspaceResponse]:
    rows = db.execute(
        select(Workspace, WorkspaceMember.role)
        .join(WorkspaceMember, WorkspaceMember.workspace_id == Workspace.id)
        .where(WorkspaceMember.user_id == user_id)
        .order_by(Workspace.created_at)
    ).all()
    return [
        WorkspaceResponse(
            id=workspace.id,
            name=workspace.name,
            description=workspace.description,
            slug=workspace.slug,
            role=role,
        )
        for workspace, role in rows
    ]


def current_user(request: Request, db: Session = Depends(get_db)) -> User:
    raw_token = request.cookies.get(settings.session_cookie_name)
    if not raw_token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Sign in to continue")

    if request.method not in {"GET", "HEAD", "OPTIONS"}:
        origin = request.headers.get("origin")
        if origin and not is_allowed_browser_origin(origin, settings):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN, detail="Origin is not allowed"
            )

    now = datetime.now(UTC)
    session_user = db.scalar(
        select(User)
        .join(AuthSession, AuthSession.user_id == User.id)
        .where(
            AuthSession.token_hash == _token_hash(raw_token),
            AuthSession.revoked_at.is_(None),
            AuthSession.expires_at > now,
        )
    )
    if session_user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Session expired")
    return session_user


def _slug_prefix(name: str) -> str:
    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    slug = "".join(character if character.isalnum() else "-" for character in plain)
    slug = "-".join(part for part in slug.split("-") if part)
    return slug[:62].strip("-") or "workspace"


def _create_default_workspace(db: Session, user: User) -> Workspace:
    slug = f"{_slug_prefix(user.display_name)}-{secrets.token_hex(3)}"
    workspace = Workspace(name=f"{user.display_name}'s workspace", slug=slug, owner_user_id=user.id)
    db.add(workspace)
    db.flush()
    db.add(WorkspaceMember(workspace_id=workspace.id, user_id=user.id, role="owner"))
    return workspace


@router.post("/register", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
def register(
    payload: RegisterRequest, response: Response, db: Session = Depends(get_db)
) -> AuthResponse:
    email = str(payload.email).strip().lower()
    user = db.scalar(select(User).where(User.email == email))
    if user is not None and (not payload.invitation_token or user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="An account already exists"
        )

    if user is None:
        user = User(
            email=email,
            display_name=payload.display_name.strip(),
            password_hash=password_hasher.hash(payload.password),
        )
        db.add(user)
    else:
        # The one-time invitation link proves access to the invited mailbox and
        # lets a passwordless Descope identity set a local password safely.
        user.display_name = payload.display_name.strip()
        user.password_hash = password_hasher.hash(payload.password)

    joined_workspace_id: UUID | None = None
    try:
        db.flush()
        if payload.invitation_token:
            member = _accept_workspace_invitation(db, user, payload.invitation_token)
            joined_workspace_id = member.workspace_id
        else:
            _create_default_workspace(db, user)
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="An account already exists"
        ) from exc
    except HTTPException:
        db.rollback()
        raise

    _new_session(user, db, response)
    return AuthResponse(
        user=UserResponse(id=user.id, email=user.email, display_name=user.display_name),
        workspaces=_user_workspaces(db, user.id),
        joined_workspace_id=joined_workspace_id,
    )


@router.post("/login", response_model=AuthResponse)
def login(payload: LoginRequest, response: Response, db: Session = Depends(get_db)) -> AuthResponse:
    email = str(payload.email).strip().lower()
    user = db.scalar(select(User).where(User.email == email))
    verified = False
    stored_hash = user.password_hash if user and user.password_hash else DUMMY_PASSWORD_HASH
    try:
        verified = password_hasher.verify(payload.password, stored_hash)
    except Exception:
        verified = False
    if not verified or user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Email or password is incorrect"
        )

    joined_workspace_id: UUID | None = None
    if payload.invitation_token:
        try:
            member = _accept_workspace_invitation(db, user, payload.invitation_token)
            joined_workspace_id = member.workspace_id
            db.commit()
        except HTTPException:
            db.rollback()
            raise
        except IntegrityError as exc:
            db.rollback()
            raise HTTPException(status_code=409, detail="Invitation could not be accepted") from exc

    _new_session(user, db, response)
    return AuthResponse(
        user=UserResponse(id=user.id, email=user.email, display_name=user.display_name),
        workspaces=_user_workspaces(db, user.id),
        joined_workspace_id=joined_workspace_id,
    )


@router.post("/descope", response_model=AuthResponse)
def descope_login(
    payload: DescopeSessionRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> AuthResponse:
    if not settings.descope_auth_configured:
        raise HTTPException(status_code=503, detail="Descope authentication is not configured")

    origin = request.headers.get("origin")
    if origin and not is_allowed_browser_origin(origin, settings):
        raise HTTPException(status_code=403, detail="Origin is not allowed")

    try:
        claims = validate_descope_session(payload.session_jwt.get_secret_value())
    except Exception as exc:
        raise HTTPException(
            status_code=401, detail="Descope session could not be verified"
        ) from exc

    descope_user_id = claims.get("sub")
    if not isinstance(descope_user_id, str) or not descope_user_id.strip():
        raise HTTPException(status_code=401, detail="Descope session has no user identity")

    user = db.scalar(select(User).where(User.descope_user_id == descope_user_id))
    if user is None:
        email_value = claims.get("email")
        email_verified = claims.get("email_verified") is True or claims.get("verifiedEmail") is True
        if not isinstance(email_value, str) or not email_value.strip() or not email_verified:
            raise HTTPException(
                status_code=403,
                detail="Verify your email with Descope before linking a SAHAKARYA account",
            )
        email = email_value.strip().lower()
        user = db.scalar(select(User).where(User.email == email))
        if user and user.descope_user_id and user.descope_user_id != descope_user_id:
            raise HTTPException(status_code=409, detail="This email is linked to another identity")
        if user is None:
            display_name = claims.get("name") or claims.get("given_name")
            if not isinstance(display_name, str) or not display_name.strip():
                display_name = email.split("@", 1)[0]
            user = User(
                email=email,
                display_name=display_name.strip()[:160],
                password_hash=None,
                descope_user_id=descope_user_id,
            )
            db.add(user)
            try:
                db.flush()
                _create_default_workspace(db, user)
            except IntegrityError as exc:
                db.rollback()
                raise HTTPException(
                    status_code=409, detail="This Descope identity is already linked"
                ) from exc
        else:
            user.descope_user_id = descope_user_id

    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=409, detail="This Descope identity is already linked"
        ) from exc

    _new_session(user, db, response)
    return AuthResponse(
        user=UserResponse(id=user.id, email=user.email, display_name=user.display_name),
        workspaces=_user_workspaces(db, user.id),
    )


@router.get("/me", response_model=AuthResponse)
def me(user: User = Depends(current_user), db: Session = Depends(get_db)) -> AuthResponse:
    return AuthResponse(
        user=UserResponse(id=user.id, email=user.email, display_name=user.display_name),
        workspaces=_user_workspaces(db, user.id),
    )


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    response: Response,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> Response:
    raw_token = request.cookies.get(settings.session_cookie_name)
    if raw_token:
        session = db.scalar(
            select(AuthSession).where(
                AuthSession.user_id == user.id,
                AuthSession.token_hash == _token_hash(raw_token),
                AuthSession.revoked_at.is_(None),
            )
        )
        if session:
            session.revoked_at = datetime.now(UTC)
            db.commit()
    response.delete_cookie(
        key=settings.session_cookie_name,
        path="/",
        httponly=True,
        secure=settings.secure_session_cookie,
        samesite=settings.session_cookie_samesite,
    )
    response.status_code = status.HTTP_204_NO_CONTENT
    return response
