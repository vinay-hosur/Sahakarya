from collections.abc import Sequence
from typing import Protocol

LOCAL_FRONTEND_ORIGINS = (
    "http://localhost:5173",
    "http://127.0.0.1:5173",
)


class OriginSettings(Protocol):
    app_env: str
    allowed_origins: Sequence[str]


def allowed_browser_origins(settings: OriginSettings) -> list[str]:
    """Return configured origins plus safe local Vite origins in dev and tests."""
    origins = [origin.rstrip("/") for origin in settings.allowed_origins if origin.strip()]
    if settings.app_env.strip().lower() in {"development", "test"}:
        origins.extend(LOCAL_FRONTEND_ORIGINS)
    return list(dict.fromkeys(origins))


def is_allowed_browser_origin(origin: str, settings: OriginSettings) -> bool:
    normalized_origin = origin.rstrip("/")
    return normalized_origin in set(allowed_browser_origins(settings))
