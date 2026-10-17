"""Adapter connecting the control plane to SAM's own trained checkpoint.

Loads lazily: no torch import at module import, so configuration and error paths
are testable without the training backend. A configured checkpoint is NOT proof
of model capability; generation quality is a separate evaluation concern.
"""
from pathlib import Path


class InferenceError(Exception):
    """Base inference-adapter error."""


class InferenceNotConfigured(InferenceError):
    """No SAM checkpoint is configured for this control plane."""


class InferenceUnavailable(InferenceError):
    """A configured checkpoint exists but cannot currently serve generation."""


class InferenceAdapter:
    """Bridges HTTP generation requests to sam.engine.generate.

    All torch-dependent work is deferred to generate() so misconfiguration is
    reported without importing the training backend.
    """

    def __init__(self, checkpoint=None, tokenizer=None):
        self.checkpoint = Path(checkpoint).resolve() if checkpoint else None
        self.tokenizer = Path(tokenizer).resolve() if tokenizer else None
        if (self.checkpoint is None) != (self.tokenizer is None):
            raise InferenceNotConfigured(
                "checkpoint and tokenizer must be configured together")

    @property
    def configured(self) -> bool:
        return self.checkpoint is not None and self.tokenizer is not None

    def status(self) -> dict:
        if not self.configured:
            return {"available": False,
                    "detail": "No SAM checkpoint configured "
                              "(set SAM_INFERENCE_CHECKPOINT and SAM_INFERENCE_TOKENIZER)."}
        missing = [p for p in (self.checkpoint, self.tokenizer) if not p.is_file()]
        if missing:
            return {"available": False,
                    "detail": "Configured file(s) missing: "
                              + ", ".join(p.name for p in missing)}
        return {"available": True,
                "detail": "Checkpoint configured; loads on first use."}

    def model_label(self) -> str:
        return self.checkpoint.name if self.checkpoint else "unconfigured"

    def generate(self, prompt, max_new_tokens=32) -> str:
        if not isinstance(prompt, str) or not prompt.strip():
            raise ValueError("prompt must be a nonempty string")
        if (isinstance(max_new_tokens, bool) or not isinstance(max_new_tokens, int)
                or not 1 <= max_new_tokens <= 256):
            raise ValueError("max_new_tokens must be an integer in 1..256")
        if not self.configured:
            raise InferenceNotConfigured("No SAM checkpoint configured.")
        missing = [p for p in (self.checkpoint, self.tokenizer) if not p.is_file()]
        if missing:
            raise InferenceUnavailable("Missing: " + ", ".join(p.name for p in missing))
        try:
            from sam.engine import generate as engine_generate
        except ImportError as error:
            raise InferenceUnavailable(
                "Inference backend unavailable: torch is not installed.") from error
        try:
            return engine_generate(str(self.checkpoint), str(self.tokenizer),
                                   prompt, max_new_tokens)
        except ValueError as error:
            raise InferenceUnavailable(f"Generation rejected: {error}") from error
        except Exception as error:
            raise InferenceUnavailable(
                f"Generation failed: {type(error).__name__}") from error
