from typing import Any

from app.core.config import settings


class DescopeNotConfigured(RuntimeError):
    pass


def _client(project_id: str, management_key: str | None):
    from descope import DescopeClient

    options = {"management_key": management_key} if management_key else {}
    return DescopeClient(project_id, **options)


def descope_client(*, require_management_key: bool = False):
    project_id = (settings.descope_project_id or "").strip()
    if not project_id:
        raise DescopeNotConfigured("Descope project ID is not configured")

    management_key = (
        settings.descope_management_key.get_secret_value().strip()
        if settings.descope_management_key
        else ""
    )
    if require_management_key and not management_key:
        raise DescopeNotConfigured("Descope management key is not configured")
    return _client(project_id, management_key or None)


def validate_descope_session(session_jwt: str) -> dict[str, Any]:
    claims = descope_client().validate_session(session_jwt)
    if not isinstance(claims, dict):
        raise ValueError("Descope returned invalid session claims")
    return claims


def fetch_outbound_token(app_id: str, descope_user_id: str) -> str:
    if not app_id:
        raise DescopeNotConfigured("Descope Outbound App ID is not configured")
    result = descope_client(require_management_key=True).mgmt.outbound_application.fetch_token(
        app_id, descope_user_id
    )
    token_payload = result.get("token") if isinstance(result, dict) else None
    if not isinstance(token_payload, dict):
        raise ValueError("Descope returned no Outbound App token")
    access_token = token_payload.get("token") or token_payload.get("accessToken")
    if not isinstance(access_token, str) or not access_token:
        raise ValueError("Descope returned no usable Outbound App token")
    return access_token


def delete_outbound_user_token(app_id: str, descope_user_id: str) -> None:
    if not app_id:
        raise DescopeNotConfigured("Descope Outbound App ID is not configured")
    descope_client(require_management_key=True).mgmt.outbound_application.delete_user_tokens(
        app_id, descope_user_id
    )
