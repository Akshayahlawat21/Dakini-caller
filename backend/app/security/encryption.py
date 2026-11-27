"""Symmetric envelope encryption for infrastructure and integration secrets."""

from typing import Any
from cryptography.fernet import Fernet, InvalidToken


SENSITIVE_KEY_MARKERS = (
    "password",
    "secret",
    "token",
    "apikey",
    "api_key",
    "authorization",
    "private_key",
    "encrypted_",
)


class SecretEncryptionError(RuntimeError):
    """Raised when master encryption key is invalid or decryption fails."""


class SecretEncryptor:
    """Encrypts and decrypts infrastructure secrets using Fernet (AES-CBC + HMAC)."""

    def __init__(self, master_key: str) -> None:
        if not master_key:
            raise SecretEncryptionError(
                "DAKINI_MASTER_ENCRYPTION_KEY is not configured."
            )
        try:
            self._fernet = Fernet(master_key.encode("utf-8"))
        except Exception as exc:
            raise SecretEncryptionError(
                "Invalid DAKINI_MASTER_ENCRYPTION_KEY format; expected URL-safe base64 32-byte Fernet key."
            ) from exc

    def encrypt(self, plaintext: str) -> str:
        """Encrypt plaintext string into a UTF-8 token."""
        return self._fernet.encrypt(plaintext.encode("utf-8")).decode("utf-8")

    def decrypt(self, ciphertext: str) -> str:
        """Decrypt ciphertext token back into plaintext."""
        try:
            return self._fernet.decrypt(ciphertext.encode("utf-8")).decode("utf-8")
        except InvalidToken as exc:
            raise SecretEncryptionError("Failed to decrypt stored secret.") from exc


def redact_mapping(data: dict[str, Any]) -> dict[str, Any]:
    """Recursively redact sensitive keys in dictionaries before logging."""
    sanitized: dict[str, Any] = {}
    for key, value in data.items():
        lowered = key.lower()
        if any(marker in lowered for marker in SENSITIVE_KEY_MARKERS):
            sanitized[key] = "[REDACTED]"
        elif isinstance(value, dict):
            sanitized[key] = redact_mapping(value)
        elif isinstance(value, list):
            sanitized[key] = [
                redact_mapping(item) if isinstance(item, dict) else item
                for item in value
            ]
        else:
            sanitized[key] = value
    return sanitized
