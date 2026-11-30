import asyncio
from collections.abc import Awaitable, Callable

import httpx
from pydantic import SecretStr
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.v1 import auth
from app.core.config import Settings
from app.db.base import Base
from app.db.session import get_db
from app.main import app
from app.models import AuthSession
from app.models.entities import User


async def _exercise_api(
    action: Callable[[httpx.AsyncClient], Awaitable[None]],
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
            await action(client)
    finally:
        app.dependency_overrides.clear()
        Base.metadata.drop_all(engine)
        engine.dispose()


def test_register_workspace_session_and_logout() -> None:
    async def scenario(client: httpx.AsyncClient) -> None:
        unauthenticated = await client.get("/api/v1/workspaces")
        assert unauthenticated.status_code == 401

        registered = await client.post(
            "/api/v1/auth/register",
            json={
                "email": "owner@example.com",
                "display_name": "Workspace Owner",
                "password": "correct-horse-battery-staple",
            },
        )
        assert registered.status_code == 201
        user = registered.json()["user"]
        assert user["email"] == "owner@example.com"
        assert len(registered.json()["workspaces"]) == 1
        assert "httponly" in registered.headers["set-cookie"].lower()

        whoami = await client.get("/api/v1/auth/me")
        assert whoami.status_code == 200
        assert whoami.json()["user"]["id"] == user["id"]
        assert whoami.json()["workspaces"][0]["description"] == ""

        created = await client.post(
            "/api/v1/workspaces",
            json={"name": "Product Team", "description": "  Product operations  "},
        )
        assert created.status_code == 201
        workspace = created.json()
        assert workspace["role"] == "owner"
        assert workspace["description"] == "Product operations"

        read = await client.get(f"/api/v1/workspaces/{workspace['id']}")
        assert read.status_code == 200
        assert read.json()["name"] == "Product Team"
        assert read.json()["description"] == "Product operations"

        renamed = await client.patch(
            f"/api/v1/workspaces/{workspace['id']}", json={"name": "Platform Team"}
        )
        assert renamed.status_code == 200
        assert renamed.json()["name"] == "Platform Team"

        described = await client.patch(
            f"/api/v1/workspaces/{workspace['id']}",
            json={"description": "Platform reliability and delivery"},
        )
        assert described.status_code == 200
        assert described.json()["description"] == "Platform reliability and delivery"

        logged_out = await client.post("/api/v1/auth/logout")
        assert logged_out.status_code == 204
        assert (await client.get("/api/v1/auth/me")).status_code == 401

    asyncio.run(_exercise_api(scenario))


def test_password_is_hashed_and_duplicate_registration_is_rejected() -> None:
    async def scenario(client: httpx.AsyncClient) -> None:
        body = {
            "email": "member@example.com",
            "display_name": "Workspace Member",
            "password": "long-enough-password",
        }
        registered = await client.post("/api/v1/auth/register", json=body)
        assert registered.status_code == 201
        duplicate = await client.post("/api/v1/auth/register", json=body)
        assert duplicate.status_code == 409

        test_db = next(app.dependency_overrides[get_db]())
        try:
            user = test_db.scalar(select(User).where(User.email == body["email"]))
            assert user is not None
            assert user.password_hash != body["password"]
            assert user.password_hash.startswith("$argon2")
            assert test_db.scalar(select(AuthSession)) is not None
        finally:
            test_db.close()

    asyncio.run(_exercise_api(scenario))


def test_invalid_credentials_and_foreign_workspace_access_are_rejected() -> None:
    async def scenario(client: httpx.AsyncClient) -> None:
        first = await client.post(
            "/api/v1/auth/register",
            json={
                "email": "first@example.com",
                "display_name": "First Person",
                "password": "correct-horse-battery-staple",
            },
        )
        assert first.status_code == 201
        private_workspace_id = first.json()["workspaces"][0]["id"]

        wrong = await client.post(
            "/api/v1/auth/login",
            json={"email": "first@example.com", "password": "wrong-password"},
        )
        assert wrong.status_code == 401

        await client.post("/api/v1/auth/logout")
        second = await client.post(
            "/api/v1/auth/register",
            json={
                "email": "second@example.com",
                "display_name": "Second Person",
                "password": "correct-horse-battery-staple",
            },
        )
        assert second.status_code == 201
        inaccessible = await client.get(f"/api/v1/workspaces/{private_workspace_id}")
        assert inaccessible.status_code == 404

    asyncio.run(_exercise_api(scenario))


def test_descope_login_links_existing_account_and_accepts_workspace_invite(monkeypatch) -> None:
    class FakeUserManagement:
        email = "new.teammate@example.com"

        def load_by_user_id(self, user_id: str) -> dict:
            return {
                "user": {
                    "userId": user_id,
                    "email": self.email,
                    "verifiedEmail": True,
                    "name": "New Teammate",
                }
            }

    fake_user_management = FakeUserManagement()

    class FakeManagement:
        user = fake_user_management

    class FakeDescopeClient:
        mgmt = FakeManagement()

        def validate_session(self, session_jwt: str, *, audience: str) -> dict:
            assert session_jwt == "verified-descope-session-jwt-value"
            assert audience == "test-project"
            return {"sub": "descope-user-123"}

    monkeypatch.setattr(auth, "settings", Settings(
        app_env="test",
        descope_project_id="test-project",
        descope_management_key=SecretStr("test-management-key"),
        _env_file=None,
    ))
    monkeypatch.setattr(auth, "_descope_client", lambda: FakeDescopeClient())

    async def scenario(client: httpx.AsyncClient) -> None:
        owner = await client.post(
            "/api/v1/auth/register",
            json={
                "email": "descope-invite-owner@example.com",
                "display_name": "Invite Owner",
                "password": "correct-horse-battery-staple",
            },
        )
        workspace_id = owner.json()["workspaces"][0]["id"]
        await client.post("/api/v1/auth/logout")
        existing_account = await client.post(
            "/api/v1/auth/register",
            json={
                "email": "new.teammate@example.com",
                "display_name": "Existing SAHAKARYA User",
                "password": "correct-horse-battery-staple",
            },
        )
        previous_workspace_id = existing_account.json()["workspaces"][0]["id"]
        await client.post("/api/v1/auth/logout")
        await client.post(
            "/api/v1/auth/login",
            json={
                "email": "descope-invite-owner@example.com",
                "password": "correct-horse-battery-staple",
            },
        )
        invitation = await client.post(
            f"/api/v1/workspaces/{workspace_id}/invitations",
            json={"email": "new.teammate@example.com", "role": "viewer"},
        )
        assert invitation.status_code == 201
        await client.post("/api/v1/auth/logout")

        fake_user_management.email = "not-the-invited-address@example.com"
        rejected = await client.post(
            "/api/v1/auth/descope",
            json={
                "session_jwt": "verified-descope-session-jwt-value",
                "invitation_token": invitation.json()["token"],
            },
        )
        assert rejected.status_code == 403

        fake_user_management.email = "new.teammate@example.com"
        exchanged = await client.post(
            "/api/v1/auth/descope",
            json={
                "session_jwt": "verified-descope-session-jwt-value",
                "invitation_token": invitation.json()["token"],
            },
        )
        assert exchanged.status_code == 200, exchanged.text
        result = exchanged.json()
        assert result["user"]["id"] == existing_account.json()["user"]["id"]
        assert result["joined_workspace_id"] == workspace_id
        assert {workspace["id"] for workspace in result["workspaces"]} == {
            previous_workspace_id,
            workspace_id,
        }
        invited_workspace = next(
            workspace for workspace in result["workspaces"] if workspace["id"] == workspace_id
        )
        assert invited_workspace["role"] == "viewer"
        assert (await client.get("/api/v1/auth/me")).status_code == 200

    asyncio.run(_exercise_api(scenario))


def test_descope_exchange_rejects_unverified_identity(monkeypatch) -> None:
    class FakeUserManagement:
        def load_by_user_id(self, user_id: str) -> dict:
            return {
                "user": {
                    "userId": user_id,
                    "email": "unverified@example.com",
                    "verifiedEmail": False,
                }
            }

    class FakeManagement:
        user = FakeUserManagement()

    class FakeDescopeClient:
        mgmt = FakeManagement()

        def validate_session(self, _session_jwt: str, *, audience: str) -> dict:
            return {"sub": "descope-user-unverified"}

    monkeypatch.setattr(auth, "settings", Settings(
        app_env="test",
        descope_project_id="test-project",
        descope_management_key=SecretStr("test-management-key"),
        _env_file=None,
    ))
    monkeypatch.setattr(auth, "_descope_client", lambda: FakeDescopeClient())

    async def scenario(client: httpx.AsyncClient) -> None:
        response = await client.post(
            "/api/v1/auth/descope",
            json={"session_jwt": "verified-descope-session-jwt-value"},
        )
        assert response.status_code == 403
        assert response.json()["detail"] == (
            "Verify your email in Descope before continuing to SAHAKARYA."
        )

    asyncio.run(_exercise_api(scenario))


def test_descope_sign_in_joins_pending_invite_without_opening_email(monkeypatch) -> None:
    class FakeUserManagement:
        def load_by_user_id(self, user_id: str) -> dict:
            return {
                "user": {
                    "userId": user_id,
                    "email": "direct.join@example.com",
                    "verifiedEmail": True,
                    "name": "Direct Join",
                }
            }

    class FakeManagement:
        user = FakeUserManagement()

    class FakeDescopeClient:
        mgmt = FakeManagement()

        def validate_session(self, _session_jwt: str, *, audience: str) -> dict:
            return {"sub": "descope-direct-join"}

    monkeypatch.setattr(auth, "settings", Settings(
        app_env="test",
        descope_project_id="test-project",
        descope_management_key=SecretStr("test-management-key"),
        _env_file=None,
    ))
    monkeypatch.setattr(auth, "_descope_client", lambda: FakeDescopeClient())

    async def scenario(client: httpx.AsyncClient) -> None:
        owner = await client.post(
            "/api/v1/auth/register",
            json={
                "email": "direct-invite-owner@example.com",
                "display_name": "Invite Owner",
                "password": "correct-horse-battery-staple",
            },
        )
        workspace_id = owner.json()["workspaces"][0]["id"]
        invitation = await client.post(
            f"/api/v1/workspaces/{workspace_id}/invitations",
            json={"email": "direct.join@example.com", "role": "member"},
        )
        assert invitation.status_code == 201
        await client.post("/api/v1/auth/logout")

        response = await client.post(
            "/api/v1/auth/descope",
            json={"session_jwt": "verified-descope-session-jwt-value"},
        )
        assert response.status_code == 200, response.text
        result = response.json()
        assert result["joined_workspace_id"] == workspace_id
        assert len(result["workspaces"]) == 1
        assert result["workspaces"][0]["role"] == "member"

    asyncio.run(_exercise_api(scenario))
