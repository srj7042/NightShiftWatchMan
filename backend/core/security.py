"""Security utilities: password hashing, HMAC session tokens, CSRF, rate limiting, redaction, and path/diff policy checks."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import time
from collections import defaultdict, deque
from pathlib import Path
from typing import Any

# Patterns for secrets redaction in logs, evidence, and LLM payloads
_SECRET_PATTERNS = [
    re.compile(r"(?i)(bearer\s+)[A-Za-z0-9\-._~+/]+=*"),
    re.compile(r"(?i)(api[_-]?key|secret|password|token|authorization)\s*[:=]\s*['\"]?([^\s'\",;]+)['\"]?"),
    re.compile(r"\bsk-[A-Za-z0-9]{16,}\b"),
    re.compile(r"(?i)(postgresql(?:\+\w+)?://[^:\s]+:)([^@\s]+)(@)"),
]

_SENSITIVE_KEYS = {"password", "secret", "api_key", "token", "authorization", "session_secret", "cookie"}


def redact_secrets(value: Any) -> Any:
    """Recursively redact credentials, tokens, and secrets from strings, dicts, and lists."""
    if isinstance(value, str):
        out = value
        out = _SECRET_PATTERNS[0].sub(r"\1[REDACTED]", out)
        out = _SECRET_PATTERNS[1].sub(r"\1=[REDACTED]", out)
        out = _SECRET_PATTERNS[2].sub("[REDACTED_KEY]", out)
        out = _SECRET_PATTERNS[3].sub(r"\1[REDACTED]\3", out)
        return out
    if isinstance(value, dict):
        return {
            k: ("[REDACTED]" if str(k).lower() in _SENSITIVE_KEYS else redact_secrets(v))
            for k, v in value.items()
        }
    if isinstance(value, list):
        return [redact_secrets(item) for item in value]
    return value


def hash_password(password: str) -> str:
    """Hash password using scrypt with a unique 16-byte random salt."""
    if len(password) < 8 or len(password) > 128:
        raise ValueError("Password must be between 8 and 128 characters")
    salt = os.urandom(16)
    digest = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=16384, r=8, p=1)
    return f"scrypt${base64.b64encode(salt).decode()}${base64.b64encode(digest).decode()}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify password against stored scrypt hash in constant time."""
    try:
        scheme, salt_b64, digest_b64 = stored_hash.split("$", 2)
        if scheme != "scrypt":
            return False
        salt = base64.b64decode(salt_b64)
        expected = base64.b64decode(digest_b64)
        actual = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=16384, r=8, p=1)
        return hmac.compare_digest(actual, expected)
    except Exception:
        return False


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(data: str) -> bytes:
    padding = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(data + padding)


def create_session_token(
    username: str,
    role: str,
    secret: str,
    ttl_seconds: int = 3600 * 8,
) -> tuple[str, str]:
    """Create an HMAC-SHA256 signed session token and matching CSRF token."""
    now = int(time.time())
    csrf_token = secrets.token_urlsafe(24)
    payload = {
        "sub": username,
        "role": role,
        "iat": now,
        "exp": now + ttl_seconds,
        "csrf": csrf_token,
        "alg": "HS256",
    }
    header_b64 = _b64url_encode(json.dumps({"alg": "HS256", "typ": "JWT"}).encode("utf-8"))
    payload_b64 = _b64url_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    sig = hmac.new(secret.encode("utf-8"), signing_input, hashlib.sha256).digest()
    return f"{header_b64}.{payload_b64}.{_b64url_encode(sig)}", csrf_token


def verify_session_token(token: str, secret: str) -> dict[str, Any] | None:
    """Verify HMAC-SHA256 token, enforcing hardcoded HS256 and checking expiration."""
    try:
        parts = token.split(".")
        if len(parts) != 3:
            return None
        header_b64, payload_b64, sig_b64 = parts
        header = json.loads(_b64url_decode(header_b64))
        # Reject 'none' or any algorithm other than HS256
        if header.get("alg") != "HS256":
            return None
        signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
        expected_sig = hmac.new(secret.encode("utf-8"), signing_input, hashlib.sha256).digest()
        actual_sig = _b64url_decode(sig_b64)
        if not hmac.compare_digest(actual_sig, expected_sig):
            return None
        payload = json.loads(_b64url_decode(payload_b64))
        if int(payload.get("exp", 0)) < int(time.time()):
            return None
        return payload
    except Exception:
        return None


class SlidingWindowRateLimiter:
    """Simple per-key sliding window rate limiter."""

    def __init__(self, max_requests: int = 120, window_seconds: int = 60) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def allow(self, key: str) -> bool:
        now = time.monotonic()
        cutoff = now - self.window_seconds
        bucket = self._hits[key]
        while bucket and bucket[0] < cutoff:
            bucket.popleft()
        if len(bucket) >= self.max_requests:
            return False
        bucket.append(now)
        return True


ALLOWED_PATCH_TARGETS = {"app/main.py", "app/db_pool.py"}


def validate_safe_path(base_dir: Path, relative_path: str) -> Path:
    """Resolve relative_path inside base_dir and reject path traversal."""
    if not relative_path or relative_path.startswith("/") or "\\" in relative_path:
        raise ValueError(f"Invalid relative path: {relative_path}")
    resolved_base = base_dir.resolve()
    resolved_target = (resolved_base / relative_path).resolve()
    base_prefix = str(resolved_base) + os.sep
    if not str(resolved_target).startswith(base_prefix):
        raise ValueError(f"Path traversal detected: {relative_path}")
    return resolved_target


def validate_unified_diff(target_file: str, unified_diff: str) -> None:
    """Validate that a generated patch only touches allow-listed files and contains no unsafe constructs."""
    if target_file not in ALLOWED_PATCH_TARGETS:
        raise ValueError(f"Target file '{target_file}' is not in ALLOWED_PATCH_TARGETS")
    if not unified_diff.strip() or "@@" not in unified_diff:
        raise ValueError("Invalid unified diff format")
    # Reject dangerous imports/calls in generated patches
    forbidden = ("subprocess", "os.system", "eval(", "exec(", "__import__", "socket.")
    for line in unified_diff.splitlines():
        if line.startswith("+") and not line.startswith("+++"):
            for token in forbidden:
                if token in line:
                    raise ValueError(f"Policy violation: forbidden construct '{token}' in patch")
