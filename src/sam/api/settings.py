"""Control-plane settings read from the environment. No secrets are managed here.

The shell supports only the modes it actually implements; additional network modes
are added when the network broker exists, not announced in advance.
"""
import os
from functools import lru_cache

from pydantic import BaseModel, field_validator

NETWORK_MODES = ("offline",)


class Settings(BaseModel):
    network_mode: str = "offline"
    allowed_origins: tuple[str, ...] = (
        "http://127.0.0.1:5173",
        "https://calebfbyker-lab.github.io",
    )
    data_dir: str = "runs/api"
    inference_checkpoint: str | None = None
    inference_tokenizer: str | None = None

    @field_validator("network_mode")
    @classmethod
    def _known_mode(cls, value: str) -> str:
        if value not in NETWORK_MODES:
            raise ValueError(f"network_mode must be one of {NETWORK_MODES}")
        return value

    @field_validator("allowed_origins")
    @classmethod
    def _valid_origins(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        for origin in value:
            if not origin.startswith(("http://", "https://")):
                raise ValueError("allowed_origins entries must be http(s) URLs")
        return value

    @field_validator("data_dir")
    @classmethod
    def _nonempty_dir(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("data_dir must be a nonempty path")
        return value


def settings_from_env() -> Settings:
    mode = os.environ.get("SAM_NETWORK_MODE", "offline")
    raw = os.environ.get("SAM_ALLOWED_ORIGINS", "")
    origins = tuple(entry.strip() for entry in raw.split(",") if entry.strip())
    data_dir = os.environ.get("SAM_DATA_DIR", "runs/api")
    checkpoint = os.environ.get("SAM_INFERENCE_CHECKPOINT", "").strip() or None
    tokenizer = os.environ.get("SAM_INFERENCE_TOKENIZER", "").strip() or None
    if origins:
        return Settings(network_mode=mode, allowed_origins=origins, data_dir=data_dir,
                        inference_checkpoint=checkpoint, inference_tokenizer=tokenizer)
    return Settings(network_mode=mode, data_dir=data_dir,
                    inference_checkpoint=checkpoint, inference_tokenizer=tokenizer)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return settings_from_env()
