import pytest

from sam.api.settings import Settings, settings_from_env


def test_defaults():
    settings = Settings()
    assert settings.network_mode == "offline"
    assert settings.allowed_origins == ("http://127.0.0.1:5173",)


def test_env_overrides(monkeypatch):
    monkeypatch.setenv("SAM_NETWORK_MODE", "offline")
    monkeypatch.setenv("SAM_ALLOWED_ORIGINS", "http://127.0.0.1:5173, http://localhost:5173")
    assert settings_from_env().allowed_origins == (
        "http://127.0.0.1:5173",
        "http://localhost:5173",
    )


def test_blank_env_keeps_default(monkeypatch):
    monkeypatch.setenv("SAM_ALLOWED_ORIGINS", " , ")
    assert settings_from_env().allowed_origins == ("http://127.0.0.1:5173",)


def test_unimplemented_network_mode_rejected():
    with pytest.raises(ValueError):
        Settings(network_mode="public_research")


def test_non_http_origin_rejected():
    with pytest.raises(ValueError):
        Settings(allowed_origins=("ftp://example",))
