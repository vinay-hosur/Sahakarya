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


def list_outbound_user_app_ids(descope_user_id: str) -> set[str]:
    result = descope_client(
        require_management_key=True
    ).mgmt.outbound_application.list_apps_with_user_token(descope_user_id)
    app_ids = result.get("appIds") if isinstance(result, dict) else None
    if not isinstance(app_ids, list) or any(not isinstance(app_id, str) for app_id in app_ids):
        raise ValueError("Descope returned an invalid connected-app list")
    return set(app_ids)


def outbound_error_detail(exc: Exception, provider_name: str) -> str:
    """Turn Descope errors into actionable messages without exposing SDK details."""
    status_code = getattr(exc, "status_code", None)
    response = getattr(exc, "response", None)
    if status_code is None and response is not None:
        status_code = getattr(response, "status_code", None)

    if status_code == 401:
        return "Descope rejected its management key. Check DESCOPE_MANAGEMENT_KEY on the backend."
    if status_code == 403:
        return (
            f"Descope denied access to this user's {provider_name} token. Check Outbound App "
            "consent and access policies."
        )
    if status_code == 404:
        return (
            f"No consented Descope token was found for {provider_name}. Connect the app in Descope "
            "and approve its requested access."
        )
    if "timeout" in type(exc).__name__.lower() or "connection" in type(exc).__name__.lower():
        return "Descope is temporarily unreachable. Retry the connection in a moment."
    return "Descope could not provide the provider token. Check its setup and retry."


def delete_outbound_user_token(app_id: str, descope_user_id: str) -> None:
    if not app_id:
        raise DescopeNotConfigured("Descope Outbound App ID is not configured")
    descope_client(require_management_key=True).mgmt.outbound_application.delete_user_tokens(
        app_id, descope_user_id
    )
