"""Bearer-token authentication for the SAM control plane.

Single shared secret for a single-user local system. This is NOT multi-user
authorization, role-based access, or session management. When SAM_AUTH_TOKEN is
unset, the API allows unauthenticated access ONLY under the local profile
(loopback-only); non-local profiles must configure a token or the app refuses
to start (no automatic public exposure).
"""
import hmac


def verify_token(expected: str | None, provided: str | None) -> bool:
    """Constant-time comparison. Rejects unset or empty tokens."""
    if not expected or not provided:
        return False
    return hmac.compare_digest(expected.encode("utf-8"), provided.encode("utf-8"))
