from types import SimpleNamespace

from app.core.origin_policy import (
    LOCAL_FRONTEND_ORIGINS,
    allowed_browser_origins,
    is_allowed_browser_origin,
)


def test_development_allows_local_frontend_origins_and_keeps_configured_hosts() -> None:
    settings = SimpleNamespace(
        app_env="development",
        allowed_origins=["https://sahakarya.example/", "http://127.0.0.1:5173"],
    )

    origins = allowed_browser_origins(settings)

    assert "https://sahakarya.example" in origins
    assert all(origin in origins for origin in LOCAL_FRONTEND_ORIGINS)
    assert len(origins) == len(set(origins))


def test_production_does_not_add_local_frontend_origins() -> None:
    settings = SimpleNamespace(
        app_env="production",
        allowed_origins=["https://sahakarya.example"],
    )

    origins = allowed_browser_origins(settings)

    assert origins == ["https://sahakarya.example"]
    assert not is_allowed_browser_origin("http://localhost:5173", settings)
