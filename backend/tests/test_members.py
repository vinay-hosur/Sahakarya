import asyncio
from collections.abc import Awaitable, Callable
from email.message import EmailMessage
from uuid import UUID

import httpx
from pydantic import SecretStr
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.v1 import members
from app.core.config import Settings
from app.db.base import Base
from app.db.session import get_db
from app.main import app
from app.models.entities import AuditEvent, WorkspaceInvitation, WorkspaceMember


async def _exercise_api(
    action: Callable[[httpx.AsyncClient, sessionmaker], Awaitable[None]],
) -> None:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    test_sessions = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

    def override_get_db():
        with test_sessions() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    try:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            await action(client, test_sessions)
    finally:
        app.dependency_overrides.clear()
        Base.metadata.drop_all(engine)
        engine.dispose()


async def _register(
    client: httpx.AsyncClient, email: str, display_name: str = "Workspace Owner"
) -> dict:
    response = await client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "display_name": display_name,
            "password": "correct-horse-battery-staple",
        },
    )
    assert response.status_code == 201
    return response.json()


def test_owner_invites_matching_user_and_invitation_is_one_time() -> None:
    async def scenario(client: httpx.AsyncClient, sessions: sessionmaker) -> None:
        owner = await _register(client, "member-owner@example.com")
        workspace_id = owner["workspaces"][0]["id"]
        created = await client.post(
            f"/api/v1/workspaces/{workspace_id}/invitations",
            json={"email": "NEW.MEMBER@example.com", "role": "viewer"},
        )
        assert created.status_code == 201, created.text
        invite = created.json()
        assert invite["email"] == "new.member@example.com"
        assert len(invite["token"]) >= 32
        with sessions() as db:
            stored = db.get(WorkspaceInvitation, UUID(invite["id"]))
            assert stored is not None
            assert stored.token_hash != invite["token"]
            assert stored.token_hash

        invitations = await client.get(f"/api/v1/workspaces/{workspace_id}/invitations")
        assert invitations.status_code == 200
        assert len(invitations.json()) == 1
        assert "token" not in invitations.json()[0]
        assert (
            await client.post(
                f"/api/v1/workspaces/{workspace_id}/invitations",
                json={"email": "new.member@example.com", "role": "member"},
            )
        ).status_code == 409

        await client.post("/api/v1/auth/logout")
        invitee = await _register(client, "new.member@example.com", "New Member")
        accepted = await client.post(
            "/api/v1/workspaces/invitations/accept", json={"token": invite["token"]}
        )
        assert accepted.status_code == 200, accepted.text
        assert accepted.json()["role"] == "viewer"
        assert accepted.json()["email"] == "new.member@example.com"
        assert any(
            row["id"] == workspace_id
            for row in (await client.get("/api/v1/auth/me")).json()["workspaces"]
        )
        accepted_again = await client.post(
            "/api/v1/workspaces/invitations/accept", json={"token": invite["token"]}
        )
        assert accepted_again.status_code == 200, accepted_again.text
        assert accepted_again.json()["workspace_id"] == accepted.json()["workspace_id"]
        with sessions() as db:
            member = db.get(WorkspaceMember, (UUID(workspace_id), UUID(invitee["user"]["id"])))
            assert member is not None and member.role == "viewer"
            event_types = db.scalars(select(AuditEvent.event_type)).all()
            assert "workspace.member_invited" in event_types
            assert "workspace.member_joined" in event_types

    asyncio.run(_exercise_api(scenario))


def test_smtp_invitation_email_uses_the_invited_address(monkeypatch) -> None:
    sent_messages: list[EmailMessage] = []
    calls: list[tuple[str, int, str, str]] = []

    class FakeSMTP:
        def __init__(self, host: str, port: int, timeout: int) -> None:
            calls.append((host, port, "", ""))

        def __enter__(self):
            return self

        def __exit__(self, *_args) -> None:
            return None

        def ehlo(self) -> None:
            return None

        def starttls(self, context) -> None:
            return None

        def login(self, username: str, password: str) -> None:
            calls.append(("", 0, username, password))

        def send_message(self, message: EmailMessage) -> dict:
            sent_messages.append(message)
            return {}

    monkeypatch.setattr(members, "settings", Settings(
        invitation_from_email="SAHAKARYA <owner@example.test>",
        invitation_smtp_host="smtp.example.test",
        invitation_smtp_port=587,
        invitation_smtp_username="owner@example.test",
        invitation_smtp_password=SecretStr("app-password"),
        _env_file=None,
    ))
    monkeypatch.setattr(members.smtplib, "SMTP", FakeSMTP)

    status = asyncio.run(members._send_invitation_email(
        "teammate@example.test",
        "Limitless",
        "member",
        "https://sahakarya.pages.dev/#team?invite=secure-token",
    ))

    assert status == "sent"
    assert calls == [
        ("smtp.example.test", 587, "", ""),
        ("", 0, "owner@example.test", "app-password"),
    ]
    assert len(sent_messages) == 1
    message = sent_messages[0]
    assert message["To"] == "teammate@example.test"
    assert message["From"] == "SAHAKARYA <owner@example.test>"
    assert "Limitless" in str(message["Subject"])
    assert "https://sahakarya.pages.dev/#team?invite=secure-token" in message.get_content()


def test_brevo_invitation_email_uses_https_api_and_verified_sender(monkeypatch) -> None:
    calls: list[dict] = []

    class FakeResponse:
        def raise_for_status(self) -> None:
            return None

    class FakeClient:
        def __init__(self, **_kwargs) -> None:
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args) -> None:
            return None

        async def post(self, url: str, *, headers: dict, json: dict):
            calls.append({"url": url, "headers": headers, "json": json})
            return FakeResponse()

    monkeypatch.setattr(members, "settings", Settings(
        brevo_api_key=SecretStr("brevo-test-key"),
        invitation_from_email="SAHAKARYA <owner@example.test>",
        invitation_smtp_host="smtp.example.test",
        invitation_smtp_username="owner@example.test",
        invitation_smtp_password=SecretStr("unused-smtp-password"),
        _env_file=None,
    ))
    monkeypatch.setattr(members.httpx2, "AsyncClient", FakeClient)

    status = asyncio.run(members._send_invitation_email(
        "teammate@example.test",
        "Limitless",
        "member",
        "https://sahakarya.pages.dev/#team?invite=secure-token",
    ))

    assert status == "sent"
    assert calls == [{
        "url": "https://api.brevo.com/v3/smtp/email",
        "headers": {"api-key": "brevo-test-key", "accept": "application/json"},
        "json": {
            "sender": {"name": "SAHAKARYA", "email": "owner@example.test"},
            "to": [{"email": "teammate@example.test"}],
            "subject": "Join Limitless on SAHAKARYA",
            "textContent": (
                "You have been invited to join Limitless as a member.\n\n"
                "Accept the invitation: https://sahakarya.pages.dev/#team?invite=secure-token\n\n"
                "This link expires in seven days and can only be used by the invited email address."
            ),
        },
    }]


def test_descope_invitation_email_uses_workspace_link_and_configured_sender(monkeypatch) -> None:
    calls: list[dict] = []

    class FakeUserManagement:
        def invite(self, **kwargs) -> None:
            calls.append(kwargs)

    class FakeManagement:
        user = FakeUserManagement()

    class FakeDescopeClient:
        def __init__(self, *, project_id: str, management_key: str) -> None:
            calls.append({"project_id": project_id, "management_key": management_key})
            self.mgmt = FakeManagement()

    monkeypatch.setattr(members, "settings", Settings(
        descope_project_id="project-id",
        descope_management_key=SecretStr("management-key"),
        public_app_url="https://sahakarya.example.test",
        _env_file=None,
    ))
    monkeypatch.setattr(members, "DescopeClient", FakeDescopeClient)

    status = asyncio.run(members._send_invitation_email(
        "teammate@example.test",
        "Limitless",
        "member",
        "https://sahakarya.example.test/#team?invite=secure-token",
    ))

    assert status == "sent"
    assert calls == [
        {"project_id": "project-id", "management_key": "management-key"},
        {
            "login_id": "teammate@example.test",
            "email": "teammate@example.test",
            "invite_url": "https://sahakarya.example.test/#team?invite=secure-token",
            "send_mail": True,
            "send_sms": False,
            "verified_email": False,
        },
    ]


def test_owner_can_change_roles_and_remove_members_but_not_owner() -> None:
    async def scenario(client: httpx.AsyncClient, _: sessionmaker) -> None:
        owner = await _register(client, "member-role-owner@example.com")
        workspace_id = owner["workspaces"][0]["id"]
        member = await client.post(
            f"/api/v1/workspaces/{workspace_id}/invitations",
            json={"email": "role-change@example.com", "role": "viewer"},
        )
        await client.post("/api/v1/auth/logout")
        invitee = await _register(client, "role-change@example.com", "Role Change")
        member_id = invitee["user"]["id"]
        await client.post(
            "/api/v1/workspaces/invitations/accept", json={"token": member.json()["token"]}
        )
        await client.post("/api/v1/auth/logout")
        await client.post(
            "/api/v1/auth/login",
            json={
                "email": "member-role-owner@example.com",
                "password": "correct-horse-battery-staple",
            },
        )
        member_base = f"/api/v1/workspaces/{workspace_id}/members"
        rows = await client.get(member_base)
        assert rows.status_code == 200
        assert {row["role"] for row in rows.json()} == {"owner", "viewer"}
        changed = await client.patch(f"{member_base}/{member_id}", json={"role": "member"})
        assert changed.status_code == 200
        assert changed.json()["role"] == "member"
        assert (
            await client.patch(f"{member_base}/{owner['user']['id']}", json={"role": "viewer"})
        ).status_code == 409
        assert (await client.delete(f"{member_base}/{owner['user']['id']}")).status_code == 409
        assert (await client.delete(f"{member_base}/{member_id}")).status_code == 204
        assert all(row["user_id"] != member_id for row in (await client.get(member_base)).json())

    asyncio.run(_exercise_api(scenario))


def test_non_owner_cannot_invite_change_roles_or_remove_members() -> None:
    async def scenario(client: httpx.AsyncClient, sessions: sessionmaker) -> None:
        owner = await _register(client, "member-auth-owner@example.com")
        workspace_id = owner["workspaces"][0]["id"]
        await client.post("/api/v1/auth/logout")
        member = await _register(client, "member-authorized@example.com", "Regular Member")
        member_id = UUID(member["user"]["id"])
        with sessions() as db:
            db.add(
                WorkspaceMember(workspace_id=UUID(workspace_id), user_id=member_id, role="member")
            )
            db.commit()
        await client.post("/api/v1/auth/logout")
        await client.post(
            "/api/v1/auth/login",
            json={
                "email": "member-authorized@example.com",
                "password": "correct-horse-battery-staple",
            },
        )
        members_url = f"/api/v1/workspaces/{workspace_id}/members"
        invitations_url = f"/api/v1/workspaces/{workspace_id}/invitations"
        assert (await client.get(members_url)).status_code == 200
        assert (
            await client.post(invitations_url, json={"email": "x@example.com"})
        ).status_code == 403
        assert (await client.get(invitations_url)).status_code == 403
        assert (
            await client.patch(f"{members_url}/{owner['user']['id']}", json={"role": "viewer"})
        ).status_code == 403
        assert (await client.delete(f"{members_url}/{owner['user']['id']}")).status_code == 403
        assert (
            await client.get("/api/v1/workspaces/00000000-0000-0000-0000-000000000000/members")
        ).status_code == 404

    asyncio.run(_exercise_api(scenario))


def test_invitation_requires_matching_email_and_owner_role_is_not_invitable() -> None:
    async def scenario(client: httpx.AsyncClient, _: sessionmaker) -> None:
        owner = await _register(client, "invite-owner@example.com")
        workspace_id = owner["workspaces"][0]["id"]
        invitation = await client.post(
            f"/api/v1/workspaces/{workspace_id}/invitations", json={"email": "expected@example.com"}
        )
        assert invitation.status_code == 201
        assert (
            await client.post(
                f"/api/v1/workspaces/{workspace_id}/invitations",
                json={"email": "owner-role@example.com", "role": "owner"},
            )
        ).status_code == 422
        await client.post("/api/v1/auth/logout")
        await _register(client, "other@example.com", "Wrong Email")
        assert (
            await client.post(
                "/api/v1/workspaces/invitations/accept", json={"token": invitation.json()["token"]}
            )
        ).status_code == 403

    asyncio.run(_exercise_api(scenario))


def test_resend_rotates_secure_link_and_invitation_status_is_retained() -> None:
    async def scenario(client: httpx.AsyncClient, _: sessionmaker) -> None:
        owner = await _register(client, "invite-resend-owner@example.com")
        workspace_id = owner["workspaces"][0]["id"]
        base = f"/api/v1/workspaces/{workspace_id}/invitations"
        created = await client.post(base, json={"email": "resend-target@example.com"})
        assert created.status_code == 201, created.text
        first = created.json()
        assert first["email_status"] == "not_configured"
        assert "#team?invite=" in first["invitation_url"]
        listed = await client.get(base)
        assert listed.json()[0]["status"] == "pending"

        resent = await client.post(f"{base}/{first['id']}/resend")
        assert resent.status_code == 200, resent.text
        second = resent.json()
        assert second["token"] != first["token"]
        assert second["invitation_url"].endswith(second["token"])

        await client.post("/api/v1/auth/logout")
        await _register(client, "resend-target@example.com", "Invitation Target")
        assert (
            await client.post(
                "/api/v1/workspaces/invitations/accept", json={"token": first["token"]}
            )
        ).status_code == 404
        accepted = await client.post(
            "/api/v1/workspaces/invitations/accept", json={"token": second["token"]}
        )
        assert accepted.status_code == 200, accepted.text
        await client.post("/api/v1/auth/logout")
        await client.post(
            "/api/v1/auth/login",
            json={
                "email": "invite-resend-owner@example.com",
                "password": "correct-horse-battery-staple",
            },
        )
        final_list = await client.get(base)
        assert final_list.json()[0]["status"] == "accepted"

    asyncio.run(_exercise_api(scenario))


def test_workspace_admin_can_manage_members_but_cannot_escalate_admin_role() -> None:
    async def scenario(client: httpx.AsyncClient, _: sessionmaker) -> None:
        owner = await _register(client, "admin-role-owner@example.com")
        workspace_id = owner["workspaces"][0]["id"]
        invitation = await client.post(
            f"/api/v1/workspaces/{workspace_id}/invitations",
            json={"email": "workspace-admin@example.com", "role": "admin"},
        )
        assert invitation.status_code == 201, invitation.text
        await client.post("/api/v1/auth/logout")
        admin = await _register(client, "workspace-admin@example.com", "Workspace Admin")
        admin_id = admin["user"]["id"]
        assert (
            await client.post(
                "/api/v1/workspaces/invitations/accept",
                json={"token": invitation.json()["token"]},
            )
        ).status_code == 200

        regular_invite = await client.post(
            f"/api/v1/workspaces/{workspace_id}/invitations",
            json={"email": "admin-invites-member@example.com", "role": "member"},
        )
        assert regular_invite.status_code == 201
        assert (
            await client.post(
                f"/api/v1/workspaces/{workspace_id}/invitations",
                json={"email": "admin-invites-admin@example.com", "role": "admin"},
            )
        ).status_code == 403
        assert (
            await client.patch(
                f"/api/v1/workspaces/{workspace_id}/members/{admin_id}",
                json={"role": "member"},
            )
        ).status_code == 403

    asyncio.run(_exercise_api(scenario))
