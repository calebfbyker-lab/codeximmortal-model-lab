"""Adapter configuration and error-path tests; no torch required.

The happy path (real generation) needs torch plus a trained checkpoint and is
NOT executed here; the acceptance gate and target machine cover execution.
"""
import pytest

from sam.inference.adapter import (InferenceAdapter, InferenceNotConfigured,
                                   InferenceUnavailable)


def test_unconfigured():
    adapter = InferenceAdapter()
    assert not adapter.configured
    assert adapter.model_label() == "unconfigured"
    status = adapter.status()
    assert status["available"] is False and "SAM_INFERENCE_CHECKPOINT" in status["detail"]
    with pytest.raises(InferenceNotConfigured):
        adapter.generate("def ", 4)


def test_half_configured_rejected():
    with pytest.raises(InferenceNotConfigured):
        InferenceAdapter(checkpoint="model.pt")


def test_missing_files(tmp_path):
    adapter = InferenceAdapter(checkpoint=tmp_path / "missing.pt",
                               tokenizer=tmp_path / "missing.json")
    assert adapter.configured
    assert adapter.status()["available"] is False
    with pytest.raises(InferenceUnavailable, match="Missing"):
        adapter.generate("def ", 4)


def test_status_reports_which_files_exist(tmp_path):
    checkpoint = tmp_path / "model.pt"
    checkpoint.write_bytes(b"x")
    adapter = InferenceAdapter(checkpoint=checkpoint, tokenizer=tmp_path / "tok.json")
    status = adapter.status()
    assert status["available"] is False and "tok.json" in status["detail"]


def test_prompt_and_token_bounds():
    adapter = InferenceAdapter()
    with pytest.raises(ValueError):
        adapter.generate("", 4)
    with pytest.raises(ValueError):
        adapter.generate("   ", 4)
    with pytest.raises(ValueError):
        adapter.generate("def ", 0)
    with pytest.raises(ValueError):
        adapter.generate("def ", 257)
    with pytest.raises(ValueError):
        adapter.generate("def ", True)


def test_configured_pair_reports_available(tmp_path):
    checkpoint = tmp_path / "model.pt"; checkpoint.write_bytes(b"x")
    tokenizer = tmp_path / "tok.json"; tokenizer.write_bytes(b"x")
    adapter = InferenceAdapter(checkpoint=checkpoint, tokenizer=tokenizer)
    status = adapter.status()
    assert status["available"] is True
    assert adapter.model_label() == "model.pt"
