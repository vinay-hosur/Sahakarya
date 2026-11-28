import asyncio

from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.descope import fetch_outbound_token
from app.core.secret_store import decrypt_secret
from app.models.entities import Integration, User


class IntegrationCredentialUnavailable(RuntimeError):
    pass


async def integration_access_token(db: Session, integration: Integration) -> str:
    if integration.secret_ciphertext:
        return decrypt_secret(integration.secret_ciphertext)

    if not integration.connected_by_user_id:
        raise IntegrationCredentialUnavailable("No provider credential is linked")
    owner = db.get(User, integration.connected_by_user_id)
    if owner is None or not owner.descope_user_id:
        raise IntegrationCredentialUnavailable("The Descope connection owner is unavailable")

    app_id = integration.config_json.get("outbound_app_id") or settings.descope_outbound_app_id(
        integration.provider
    )
    try:
        return await asyncio.to_thread(fetch_outbound_token, app_id, owner.descope_user_id)
    except Exception as exc:
        raise IntegrationCredentialUnavailable(
            "Descope could not provide the provider token"
        ) from exc
