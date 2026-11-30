import hashlib
from datetime import UTC, datetime

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.entities import AuditEvent, User, WorkspaceInvitation, WorkspaceMember


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def accept_workspace_invitation(db: Session, user: User, token: str) -> WorkspaceMember:
    invitation = db.scalar(
        select(WorkspaceInvitation)
        .where(WorkspaceInvitation.token_hash == _token_hash(token))
        .with_for_update()
    )
    if invitation is None or invitation.revoked_at:
        raise HTTPException(status_code=404, detail="Invitation is invalid or no longer active")
    return _accept_invitation_record(db, user, invitation)


def accept_pending_workspace_invitations(db: Session, user: User) -> list[WorkspaceMember]:
    now = datetime.now(UTC)
    invitations = db.scalars(
        select(WorkspaceInvitation)
        .where(
            func.lower(WorkspaceInvitation.invited_email) == user.email.casefold(),
            WorkspaceInvitation.accepted_at.is_(None),
            WorkspaceInvitation.revoked_at.is_(None),
            WorkspaceInvitation.expires_at > now,
        )
        .order_by(WorkspaceInvitation.created_at.desc())
        .with_for_update()
    ).all()
    return [
        _accept_invitation_record(db, user, invitation, now)
        for invitation in invitations
    ]


def _accept_invitation_record(
    db: Session,
    user: User,
    invitation: WorkspaceInvitation,
    now: datetime | None = None,
) -> WorkspaceMember:
    now = now or datetime.now(UTC)
    expires_at = invitation.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=UTC)
    if expires_at <= now:
        raise HTTPException(status_code=404, detail="Invitation has expired")
    if invitation.accepted_at:
        if invitation.accepted_by == user.id:
            existing_member = db.get(WorkspaceMember, (invitation.workspace_id, user.id))
            if existing_member is not None:
                return existing_member
        raise HTTPException(status_code=404, detail="Invitation is invalid or no longer active")
    if user.email.casefold() != invitation.invited_email.casefold():
        raise HTTPException(
            status_code=403, detail="Sign in with the email address that was invited"
        )
    existing = db.get(WorkspaceMember, (invitation.workspace_id, user.id))
    if existing is not None:
        invitation.accepted_at = now
        invitation.accepted_by = user.id
        return existing
    member = WorkspaceMember(
        workspace_id=invitation.workspace_id,
        user_id=user.id,
        role=invitation.role,
    )
    db.add(member)
    invitation.accepted_at = now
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
