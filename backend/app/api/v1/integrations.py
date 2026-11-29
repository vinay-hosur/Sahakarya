import asyncio
import hashlib
import logging
import secrets
from datetime import UTC, datetime, timedelta
from typing import Literal
from urllib.parse import urlencode
from uuid import UUID

import httpx2
from fastapi import APIRouter, Depends, HTTPException, Response, status
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from pydantic import BaseModel, Field, SecretStr, field_validator
from sqlalchemy import delete, select
from sqlalchemy.orm import Session
from starlette.responses import RedirectResponse

from app.api.v1.auth import current_user
from app.core.config import settings
from app.core.descope import (
    delete_outbound_user_token,
    fetch_outbound_token,
    list_outbound_user_app_ids,
    outbound_error_detail,
)
from app.core.integration_providers import MCP_PROVIDERS, PROVIDER_REGISTRY
from app.core.secret_store import (
    SecretStoreUnavailable,
    decrypt_secret,
    encrypt_secret,
    secret_store_error,
)
from app.db.session import get_db
from app.models.entities import (
    AuditEvent,
    Integration,
    IntegrationOAuthState,
    User,
    WorkspaceMember,
)

logger = logging.getLogger("sahakarya.integrations")
router = APIRouter(prefix="/workspaces/{workspace_id}/integrations", tags=["integrations"])
oauth_router = APIRouter(prefix="/integrations/slack/oauth", tags=["integrations"])

Provider = Literal["github", "slack"]
PROVIDERS: dict[Provider, dict[str, str]] = {
    provider: {
        "display_name": str(details["display_name"]),
        "endpoint": str(details["endpoint"]),
    }
    for provider, details in MCP_PROVIDERS.items()
}


class ConnectRequest(BaseModel):
    access_token: SecretStr | None = Field(default=None, min_length=10, max_length=4096)

    @field_validator("access_token")
    @classmethod
    def token_must_not_contain_controls(cls, value: SecretStr | None) -> SecretStr | None:
        if value and any(ord(char) < 32 or ord(char) == 127 for char in value.get_secret_value()):
            raise ValueError("Access token contains unsupported control characters")
        return value


class IntegrationView(BaseModel):
    id: UUID
    provider: str
    display_name: str
    endpoint: str
    status: str
    last_checked_at: datetime | None
    last_error: str | None
    capabilities: list[dict]
    credential_configured: bool


class ProviderCatalogEntry(BaseModel):
    id: str
    display_name: str
    auth_method: str
    endpoint: str
    protocol: str
    read_capabilities: list[str]
    verification_behavior: str
    status: str
    status_detail: str | None
    descope_connection_status: str
    descope_app_id: str | None
    credential_configured: bool
    last_checked_at: datetime | None
    last_error: str | None
    capabilities: list[dict]


class ProviderCatalogView(BaseModel):
    providers: list[ProviderCatalogEntry]
    descope_status: str
    descope_detail: str | None
    unsupported_descope_app_count: int
    encryption_status: str
    encryption_detail: str | None


async def discover_mcp(
    endpoint: str, access_token: str
) -> tuple[str | None, dict | None, list[dict]]:
    headers = {"Authorization": f"Bearer {access_token}"}
    timeout = httpx2.Timeout(20.0, read=45.0)
    async with httpx2.AsyncClient(headers=headers, timeout=timeout) as http_client:
        transport = streamable_http_client(endpoint, http_client=http_client)
        async with Client(transport, read_timeout_seconds=45.0) as client:
            protocol_version = client.protocol_version
            server_info = (
                client.server_info.model_dump(mode="json", exclude_none=True)
                if client.server_info
                else None
            )
            capabilities: list[dict] = []
            cursor: str | None = None
            for _ in range(10):
                page = await client.list_tools(cursor=cursor)
                for tool in page.tools:
                    capabilities.append(
                        tool.model_dump(mode="json", exclude_none=True, by_alias=True)
                    )
                    if len(capabilities) >= 100:
                        break
                if len(capabilities) >= 100 or not page.next_cursor:
                    break
                cursor = page.next_cursor
            return protocol_version, server_info, capabilities


def _view(integration: Integration) -> IntegrationView:
    return IntegrationView(
        id=integration.id,
        provider=integration.provider,
        display_name=integration.display_name,
        endpoint=integration.config_json.get("endpoint", ""),
        status=integration.status,
        last_checked_at=integration.last_checked_at,
        last_error=integration.last_error,
        capabilities=integration.capabilities_json,
        credential_configured=bool(
            integration.secret_ciphertext or integration.connected_by_user_id
        ),
    )


def _provider_failure_message(exc: Exception) -> str:
    response = getattr(exc, "response", None)
    code = getattr(exc, "status_code", None) or getattr(response, "status_code", None)
    if code == 401:
        return (
            "The provider rejected this token. Check that it is valid and has not expired, "
            "then reconnect."
        )
    if code == 403:
        return (
            "The provider denied access. Add the required read permissions or organization "
            "approval "
            "to the token, then reconnect."
        )
    if code == 404:
        return (
            "The configured provider endpoint did not recognize the MCP path. Check provider "
            "setup or availability, then retry."
        )
    if isinstance(exc, (httpx2.TimeoutException, httpx2.NetworkError)):
        return "The provider is temporarily unreachable. Check the network and retry."
    return (
        "MCP handshake or capability discovery failed. Check provider setup and permissions, "
        "then retry."
    )


def _descope_management_error(exc: Exception) -> str:
    response = getattr(exc, "response", None)
    code = getattr(exc, "status_code", None) or getattr(response, "status_code", None)
    if code == 401:
        return "Descope rejected its management key. Check DESCOPE_MANAGEMENT_KEY on the backend."
    if code == 403:
        return "Descope denied management access. Check the key permissions and project ID."
    if isinstance(exc, (httpx2.TimeoutException, httpx2.NetworkError)):
        return "Descope is temporarily unreachable. Retry the connection in a moment."
    return "Descope connection status could not be checked. Check backend configuration and retry."


def _require_workspace(
    db: Session, workspace_id: UUID, user_id: UUID, *, write: bool = False
) -> str:
    role = db.scalar(
        select(WorkspaceMember.role).where(
            WorkspaceMember.workspace_id == workspace_id,
            WorkspaceMember.user_id == user_id,
        )
    )
    if role is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Workspace not found")
    if write and role == "viewer":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Viewer access is read-only"
        )
    return role


async def _revoke_descope_token_if_unreferenced(db: Session, integration: Integration) -> None:
    connection_user_id = integration.connected_by_user_id
    if not connection_user_id:
        return
    other_link = db.scalar(
        select(Integration.id)
        .where(
            Integration.provider == integration.provider,
            Integration.connected_by_user_id == connection_user_id,
            Integration.id != integration.id,
        )
        .limit(1)
    )
    if other_link is not None:
        return
    connection_owner = db.get(User, connection_user_id)
    if not connection_owner or not connection_owner.descope_user_id:
        return
    app_id = integration.config_json.get("outbound_app_id") or settings.descope_outbound_app_id(
        integration.provider
    )
    try:
        await asyncio.to_thread(
            delete_outbound_user_token,
            app_id,
            connection_owner.descope_user_id,
        )
    except Exception as exc:
        logger.warning(
            "Descope outbound disconnect failed provider=%s error_type=%s",
            integration.provider,
            type(exc).__name__,
        )
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Descope could not revoke this provider connection; it was kept.",
        ) from exc


@router.get("", response_model=list[IntegrationView])
def list_integrations(
    workspace_id: UUID,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> list[IntegrationView]:
    _require_workspace(db, workspace_id, user.id)
    integrations = db.scalars(
        select(Integration)
        .where(Integration.workspace_id == workspace_id)
        .order_by(Integration.provider)
    ).all()
    return [_view(integration) for integration in integrations]


@router.get("/catalog", response_model=ProviderCatalogView)
async def integration_catalog(
    workspace_id: UUID,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> ProviderCatalogView:
    _require_workspace(db, workspace_id, user.id)
    integrations = {
        integration.provider: integration
        for integration in db.scalars(
            select(Integration).where(Integration.workspace_id == workspace_id)
        ).all()
    }

    connected_app_ids: set[str] = set()
    descope_status = "not_enabled"
    descope_detail = None
    if settings.descope_auth_configured:
        if (
            not settings.descope_management_key
            or not settings.descope_management_key.get_secret_value().strip()
        ):
            descope_status = "setup_incomplete"
            descope_detail = (
                "Configure DESCOPE_MANAGEMENT_KEY on the backend to check Descope Outbound Apps."
            )
        elif not user.descope_user_id:
            descope_status = "session_incomplete"
            descope_detail = "Sign out and sign in with Descope again to check your connected apps."
        else:
            try:
                connected_app_ids = await asyncio.to_thread(
                    list_outbound_user_app_ids, user.descope_user_id
                )
                descope_status = "ready"
            except Exception as exc:
                logger.warning("Descope app status failed error_type=%s", type(exc).__name__)
                descope_status = "error"
                descope_detail = _descope_management_error(exc)

    supported_app_ids = {
        settings.descope_outbound_app_id(provider)
        for provider in MCP_PROVIDERS
        if settings.descope_outbound_app_id(provider)
    }
    unsupported_count = (
        len(connected_app_ids - supported_app_ids) if descope_status == "ready" else 0
    )
    encryption_detail = secret_store_error()
    encryption_status = "ready" if encryption_detail is None else "setup_incomplete"

    entries = []
    for provider, details in PROVIDER_REGISTRY.items():
        integration = integrations.get(provider)
        app_id = settings.descope_outbound_app_id(provider) if provider in MCP_PROVIDERS else ""
        descope_connection_status = "not_applicable"
        if app_id and settings.descope_auth_configured:
            if descope_status == "ready":
                descope_connection_status = (
                    "connected" if app_id in connected_app_ids else "not_connected"
                )
            else:
                descope_connection_status = "unavailable"

        status_detail = None
        if integration and integration.secret_ciphertext and encryption_detail:
            provider_status = "setup_incomplete"
            status_detail = encryption_detail
        elif (
            integration
            and integration.config_json.get("auth_provider") == "descope_outbound"
            and settings.descope_auth_configured
            and descope_status != "ready"
        ):
            provider_status = "setup_incomplete"
            status_detail = descope_detail
        elif integration and integration.status == "error":
            provider_status = "error"
            status_detail = integration.last_error or "Provider verification failed."
        elif integration and integration.status == "connected":
            provider_status = "verified"
            if (
                integration.config_json.get("auth_provider") == "descope_outbound"
                and descope_connection_status == "not_connected"
                and integration.connected_by_user_id == user.id
            ):
                provider_status = "not_connected"
                status_detail = (
                    "Descope no longer reports this user's consented token. Reconnect the provider."
                )
            elif integration.config_json.get("auth_provider") == "descope_outbound":
                if descope_connection_status == "connected":
                    status_detail = "Connected in Descope and verified by MCP capability discovery."
                elif descope_connection_status == "unavailable":
                    status_detail = (
                        "Previously verified by MCP; current Descope connection status could not "
                        "be checked."
                    )
                elif integration.connected_by_user_id != user.id:
                    status_detail = (
                        "Workspace adapter was verified using a teammate's Descope connection."
                    )
                else:
                    status_detail = "Connected in Descope and verified by MCP capability discovery."
            else:
                status_detail = "Provider handshake and capability verification succeeded."
        elif descope_connection_status == "connected":
            provider_status = "connected_in_descope"
            status_detail = (
                "Connected in Descope; complete SAHAKARYA adapter verification to use this source."
            )
        elif (
            provider in MCP_PROVIDERS
            and settings.descope_auth_configured
            and descope_status in {"setup_incomplete", "session_incomplete", "error"}
        ):
            provider_status = "setup_incomplete"
            status_detail = descope_detail
        else:
            provider_status = "not_connected"
            if descope_connection_status == "not_connected":
                status_detail = (
                    "Not connected in Descope. Connect the provider and approve its requested "
                    "access."
                )

        entries.append(
            ProviderCatalogEntry(
                id=provider,
                display_name=str(details["display_name"]),
                auth_method=str(details["auth_method"]),
                endpoint=str(details["endpoint"]),
                protocol=str(details["protocol"]),
                read_capabilities=list(details["read_capabilities"]),
                verification_behavior=str(details["verification_behavior"]),
                status=provider_status,
                status_detail=status_detail,
                descope_connection_status=descope_connection_status,
                descope_app_id=app_id or None,
                credential_configured=bool(
                    integration
                    and (integration.secret_ciphertext or integration.connected_by_user_id)
                ),
                last_checked_at=integration.last_checked_at if integration else None,
                last_error=integration.last_error if integration else None,
                capabilities=integration.capabilities_json if integration else [],
            )
        )

    return ProviderCatalogView(
        providers=entries,
        descope_status=descope_status,
        descope_detail=descope_detail,
        unsupported_descope_app_count=unsupported_count,
        encryption_status=encryption_status,
        encryption_detail=encryption_detail,
    )


@router.post("/{provider}/connect", response_model=IntegrationView)
async def connect_integration(
    workspace_id: UUID,
    provider: Provider,
    payload: ConnectRequest,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> IntegrationView:
    _require_workspace(db, workspace_id, user.id, write=True)
    if settings.descope_auth_configured:
        raise HTTPException(
            status_code=409,
            detail="Connect providers through their Descope Outbound Apps.",
        )
    if provider == "slack":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Connect Slack through the registered-app OAuth flow.",
        )
    provider_config = PROVIDERS[provider]
    integration = db.scalar(
        select(Integration).where(
            Integration.workspace_id == workspace_id,
            Integration.provider == provider,
        )
    )

    token = payload.access_token.get_secret_value() if payload.access_token else None
    if token:
        try:
            encrypted_token = encrypt_secret(token)
        except SecretStoreUnavailable as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
    elif integration and integration.secret_ciphertext:
        try:
            token = decrypt_secret(integration.secret_ciphertext)
            encrypted_token = integration.secret_ciphertext
        except SecretStoreUnavailable as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
    else:
        raise HTTPException(
            status_code=422, detail="Enter an access token to connect this provider"
        )

    if integration is None:
        integration = Integration(
            workspace_id=workspace_id,
            provider=provider,
            display_name=provider_config["display_name"],
            status="connecting",
            config_json={"endpoint": provider_config["endpoint"], "protocol": "streamable_http"},
            capabilities_json=[],
        )
        db.add(integration)
    integration.secret_ciphertext = encrypted_token
    integration.secret_ref = "fernet-v1"
    integration.connected_by_user_id = None
    integration.status = "connecting"
    integration.last_error = None
    db.commit()
    db.refresh(integration)

    try:
        protocol_version, server_info, capabilities = await discover_mcp(
            provider_config["endpoint"], token
        )
        if not capabilities:
            raise ValueError("MCP server returned no capabilities")
        integration.status = "connected"
        integration.last_error = None
        integration.last_checked_at = datetime.now(UTC)
        integration.capabilities_json = capabilities
        integration.config_json = {
            "endpoint": provider_config["endpoint"],
            "protocol": "streamable_http",
            "protocol_version": protocol_version,
            "server_info": server_info,
        }
        audit_details = {
            "provider": provider,
            "status": "connected",
            "protocol_version": protocol_version,
            "tool_count": len(capabilities),
            "tool_names": [tool.get("name", "") for tool in capabilities],
        }
    except Exception as exc:
        error_message = _provider_failure_message(exc)
        logger.warning(
            "MCP verification failed provider=%s error_type=%s", provider, type(exc).__name__
        )
        integration.status = "error"
        integration.last_error = error_message
        integration.last_checked_at = datetime.now(UTC)
        integration.capabilities_json = []
        audit_details = {"provider": provider, "status": "error", "error_type": type(exc).__name__}
    db.add(
        AuditEvent(
            workspace_id=workspace_id,
            actor_user_id=user.id,
            event_type="integration.connection_checked",
            object_type="integration",
            object_id=integration.id,
            details_json=audit_details,
        )
    )
    db.commit()
    db.refresh(integration)

    if integration.status != "connected":
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=integration.last_error,
        )
    return _view(integration)


@router.post("/{provider}/descope/complete", response_model=IntegrationView)
async def complete_descope_outbound_connection(
    workspace_id: UUID,
    provider: Provider,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> IntegrationView:
    _require_workspace(db, workspace_id, user.id, write=True)
    if not settings.descope_auth_configured or not settings.descope_outbound_configured:
        raise HTTPException(
            status_code=503,
            detail="Configure Descope auth and the management key before connecting providers.",
        )
    if not user.descope_user_id:
        raise HTTPException(
            status_code=409, detail="Sign in again with Descope to connect this provider"
        )

    provider_config = PROVIDERS[provider]
    app_id = settings.descope_outbound_app_id(provider)
    try:
        connected_app_ids = await asyncio.to_thread(
            list_outbound_user_app_ids, user.descope_user_id
        )
    except Exception as exc:
        logger.warning(
            "Descope app status failed provider=%s error_type=%s",
            provider,
            type(exc).__name__,
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=_descope_management_error(exc),
        ) from exc
    if app_id not in connected_app_ids:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"No consented Descope token was found for {provider_config['display_name']}. "
                "Connect the app in Descope and approve its requested access first."
            ),
        )
    try:
        token = await asyncio.to_thread(fetch_outbound_token, app_id, user.descope_user_id)
    except Exception as exc:
        logger.warning(
            "Descope outbound token failed provider=%s error_type=%s",
            provider,
            type(exc).__name__,
        )
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=outbound_error_detail(exc, provider_config["display_name"]),
        ) from exc

    try:
        protocol_version, server_info, capabilities = await discover_mcp(
            provider_config["endpoint"], token
        )
        if not capabilities:
            raise ValueError("MCP server returned no capabilities")
    except Exception as exc:
        logger.warning(
            "Descope outbound verification failed provider=%s error_type=%s",
            provider,
            type(exc).__name__,
        )
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=_provider_failure_message(exc),
        ) from exc

    integration = db.scalar(
        select(Integration).where(
            Integration.workspace_id == workspace_id,
            Integration.provider == provider,
        )
    )
    if (
        integration
        and integration.connected_by_user_id
        and integration.connected_by_user_id != user.id
    ):
        await _revoke_descope_token_if_unreferenced(db, integration)
    if integration is None:
        integration = Integration(
            workspace_id=workspace_id,
            provider=provider,
            display_name=provider_config["display_name"],
            status="connecting",
            config_json={},
            capabilities_json=[],
        )
        db.add(integration)
        db.flush()

    integration.secret_ciphertext = None
    integration.secret_ref = None
    integration.connected_by_user_id = user.id
    integration.status = "connected"
    integration.last_error = None
    integration.last_checked_at = datetime.now(UTC)
    integration.capabilities_json = capabilities
    integration.config_json = {
        "endpoint": provider_config["endpoint"],
        "protocol": "streamable_http",
        "protocol_version": protocol_version,
        "server_info": server_info,
        "auth_provider": "descope_outbound",
        "outbound_app_id": app_id,
    }
    db.add(
        AuditEvent(
            workspace_id=workspace_id,
            actor_user_id=user.id,
            event_type="integration.connection_checked",
            object_type="integration",
            object_id=integration.id,
            details_json={
                "provider": provider,
                "status": "connected",
                "auth_provider": "descope_outbound",
                "protocol_version": protocol_version,
                "tool_count": len(capabilities),
                "tool_names": [tool.get("name", "") for tool in capabilities],
            },
        )
    )
    db.commit()
    db.refresh(integration)
    return _view(integration)


@router.delete("/{provider}", status_code=status.HTTP_204_NO_CONTENT)
async def disconnect_integration(
    workspace_id: UUID,
    provider: Provider,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> Response:
    _require_workspace(db, workspace_id, user.id, write=True)
    integration = db.scalar(
        select(Integration).where(
            Integration.workspace_id == workspace_id,
            Integration.provider == provider,
        )
    )
    if integration is None:
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    if integration.connected_by_user_id:
        await _revoke_descope_token_if_unreferenced(db, integration)

    if provider == "slack" and integration.secret_ciphertext:
        try:
            token = decrypt_secret(integration.secret_ciphertext)
            async with httpx2.AsyncClient(timeout=httpx2.Timeout(10.0, read=20.0)) as client:
                response = await client.post(
                    "https://slack.com/api/auth.revoke",
                    headers={"Authorization": f"Bearer {token}"},
                )
            response.raise_for_status()
            if response.json().get("ok") is not True:
                raise ValueError("Slack did not revoke the user token")
        except Exception as exc:
            logger.warning("Slack token revocation failed error_type=%s", type(exc).__name__)
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Slack could not confirm token revocation. The connection was kept.",
            ) from exc

    db.add(
        AuditEvent(
            workspace_id=workspace_id,
            actor_user_id=user.id,
            event_type="integration.disconnected",
            object_type="integration",
            object_id=integration.id,
            details_json={"provider": provider},
        )
    )
    db.delete(integration)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/slack/oauth/start")
def start_slack_oauth(
    workspace_id: UUID,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    _require_workspace(db, workspace_id, user.id, write=True)
    if settings.descope_auth_configured:
        raise HTTPException(
            status_code=409, detail="Connect Slack through its Descope Outbound App."
        )
    if not settings.slack_oauth_configured:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Configure Slack client ID, client secret, and HTTPS callback URL first.",
        )
    encryption_error = secret_store_error()
    if encryption_error:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=encryption_error,
        )
    scopes = [scope.strip() for scope in settings.slack_user_scopes.split(",") if scope.strip()]
    if not scopes:
        raise HTTPException(status_code=503, detail="Configure at least one Slack user scope.")

    now = datetime.now(UTC)
    db.execute(delete(IntegrationOAuthState).where(IntegrationOAuthState.expires_at <= now))
    state = secrets.token_urlsafe(32)
    db.add(
        IntegrationOAuthState(
            provider="slack",
            workspace_id=workspace_id,
            user_id=user.id,
            state_hash=hashlib.sha256(state.encode("utf-8")).hexdigest(),
            redirect_uri=settings.slack_callback_uri,
            expires_at=now + timedelta(minutes=10),
        )
    )
    db.commit()
    query = urlencode(
        {
            "client_id": settings.slack_client_id,
            "scope": ",".join(scopes),
            "redirect_uri": settings.slack_callback_uri,
            "state": state,
        }
    )
    return {"authorization_url": f"https://slack.com/oauth/v2_user/authorize?{query}"}


def _slack_result_redirect(result: str) -> RedirectResponse:
    base_url = settings.slack_frontend_url.rstrip("/")
    return RedirectResponse(
        url=f"{base_url}/?slack_oauth={result}#integrations",
        status_code=status.HTTP_303_SEE_OTHER,
    )


@oauth_router.get("/callback")
async def slack_oauth_callback(
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
    db: Session = Depends(get_db),
) -> RedirectResponse:
    if settings.descope_auth_configured:
        return _slack_result_redirect("configuration_error")
    if not state:
        return _slack_result_redirect("invalid_state")
    state_hash = hashlib.sha256(state.encode("utf-8")).hexdigest()
    oauth_state = db.scalar(
        select(IntegrationOAuthState).where(
            IntegrationOAuthState.provider == "slack",
            IntegrationOAuthState.state_hash == state_hash,
        )
    )
    if oauth_state is None:
        return _slack_result_redirect("invalid_state")
    expires_at = oauth_state.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=UTC)
    if expires_at <= datetime.now(UTC):
        db.delete(oauth_state)
        db.commit()
        return _slack_result_redirect("expired_state")
    workspace_id, user_id, redirect_uri = (
        oauth_state.workspace_id,
        oauth_state.user_id,
        oauth_state.redirect_uri,
    )
    db.delete(oauth_state)
    db.commit()
    if error:
        return _slack_result_redirect("cancelled")
    if not code or not settings.slack_oauth_configured:
        return _slack_result_redirect("configuration_error")
    role = db.scalar(
        select(WorkspaceMember.role).where(
            WorkspaceMember.workspace_id == workspace_id,
            WorkspaceMember.user_id == user_id,
        )
    )
    if role not in {"owner", "member"}:
        return _slack_result_redirect("access_changed")

    try:
        async with httpx2.AsyncClient(
            timeout=httpx2.Timeout(10.0, read=30.0), follow_redirects=False
        ) as client:
            response = await client.post(
                "https://slack.com/api/oauth.v2.user.access",
                data={"code": code, "redirect_uri": redirect_uri},
                auth=(
                    settings.slack_client_id or "",
                    settings.slack_client_secret.get_secret_value()
                    if settings.slack_client_secret
                    else "",
                ),
            )
        response.raise_for_status()
        token_payload = response.json()
        token = token_payload.get("access_token")
        if token_payload.get("ok") is not True or not isinstance(token, str) or not token:
            raise ValueError("Slack did not issue a user token")
        encrypted_token = encrypt_secret(token)
        protocol_version, server_info, capabilities = await discover_mcp(
            PROVIDERS["slack"]["endpoint"], token
        )
        if not capabilities:
            raise ValueError("MCP server returned no capabilities")
    except Exception as exc:
        logger.warning("Slack OAuth verification failed error_type=%s", type(exc).__name__)
        return _slack_result_redirect("connect_error")

    integration = db.scalar(
        select(Integration).where(
            Integration.workspace_id == workspace_id,
            Integration.provider == "slack",
        )
    )
    if integration is None:
        integration = Integration(
            workspace_id=workspace_id,
            provider="slack",
            display_name=PROVIDERS["slack"]["display_name"],
            status="connecting",
            config_json={},
            capabilities_json=[],
        )
        db.add(integration)
        db.flush()
    team = token_payload.get("team")
    team = team if isinstance(team, dict) else {}
    authed_user = token_payload.get("authed_user")
    authed_user = authed_user if isinstance(authed_user, dict) else {}
    integration.secret_ciphertext = encrypted_token
    integration.secret_ref = "fernet-v1"
    integration.connected_by_user_id = None
    integration.status = "connected"
    integration.last_error = None
    integration.last_checked_at = datetime.now(UTC)
    integration.capabilities_json = capabilities
    integration.config_json = {
        "endpoint": PROVIDERS["slack"]["endpoint"],
        "protocol": "streamable_http",
        "protocol_version": protocol_version,
        "server_info": server_info,
        "team_id": team.get("id"),
        "team_name": team.get("name"),
        "user_id": authed_user.get("id"),
        "scopes": token_payload.get("scope", ""),
    }
    db.add(
        AuditEvent(
            workspace_id=workspace_id,
            actor_user_id=user_id,
            event_type="integration.connection_checked",
            object_type="integration",
            object_id=integration.id,
            details_json={
                "provider": "slack",
                "status": "connected",
                "protocol_version": protocol_version,
                "tool_count": len(capabilities),
                "tool_names": [tool.get("name", "") for tool in capabilities],
                "team_id": team.get("id"),
            },
        )
    )
    db.commit()
    return _slack_result_redirect("connected")
