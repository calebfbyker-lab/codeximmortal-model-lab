"""Pure token-verification tests; no fastapi required."""
from sam.api.auth import verify_token


def test_valid_token_accepted():
    assert verify_token("secret-value", "secret-value") is True


def test_wrong_token_rejected():
    assert verify_token("secret-value", "wrong") is False


def test_missing_inputs_rejected():
    assert verify_token(None, "x") is False
    assert verify_token("x", None) is False
    assert verify_token("", "") is False


def test_length_mismatch_rejected():
    assert verify_token("short", "a-much-longer-attacker-guess") is False
