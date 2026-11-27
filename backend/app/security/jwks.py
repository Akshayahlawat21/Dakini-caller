"""Supabase Auth JWT verification using public JWKS with ES256/RS256 support."""

from abc import ABC, abstractmethod
from dataclasses import dataclass
import time
from typing import Any, Callable

import httpx
import jwt
from jwt import PyJWK

from app.core.errors import AuthenticationError


ALLOWED_JWT_ALGORITHMS = ("ES256", "RS256")


@dataclass
class VerifiedTokenClaims:
    """Validated claims extracted from a Supabase Auth access token."""

    sub: str
    email: str | None
    issuer: str
    audience: str | list[str] | None
    expires_at: int
    raw_claims: dict[str, Any]


class IdentityTokenVerifier(ABC):
    """Modular identity token verifier interface allowing replacement of auth IdPs."""

    @abstractmethod
    def verify_token(self, token: str) -> VerifiedTokenClaims: ...


class SupabaseJWTVerifier(IdentityTokenVerifier):
    """Verifies Supabase Auth access tokens locally against cached JWKS public keys."""

    def __init__(
        self,
        *,
        jwks_url: str,
        issuer: str,
        audience: str = "authenticated",
        cache_ttl_seconds: int = 300,
        jwks_fetcher: Callable[[], dict[str, Any]] | None = None,
    ) -> None:
        self._jwks_url = jwks_url
        self._issuer = issuer.rstrip("/")
        self._audience = audience
        self._cache_ttl_seconds = cache_ttl_seconds
        self._jwks_fetcher = jwks_fetcher or self._fetch_remote_jwks
        self._cached_keys: dict[str, PyJWK] = {}
        self._cache_loaded_at: float = 0.0

    def _fetch_remote_jwks(self) -> dict[str, Any]:
        with httpx.Client(timeout=5.0) as client:
            response = client.get(self._jwks_url)
            response.raise_for_status()
            return response.json()

    def _refresh_jwks(self, force: bool = False) -> None:
        now = time.monotonic()
        if (
            not force
            and self._cached_keys
            and (now - self._cache_loaded_at) < self._cache_ttl_seconds
        ):
            return
        try:
            jwks_payload = self._jwks_fetcher()
        except Exception as exc:
            if self._cached_keys and not force:
                return
            raise AuthenticationError(
                f"Unable to load JWKS verification keys: {exc}",
                code="JWKS_UNAVAILABLE",
            ) from exc

        keys_list = jwks_payload.get("keys", [])
        parsed: dict[str, PyJWK] = {}
        for jwk_dict in keys_list:
            kid = jwk_dict.get("kid")
            if kid:
                parsed[kid] = PyJWK.from_dict(jwk_dict)
        if not parsed:
            raise AuthenticationError(
                "JWKS endpoint returned no usable verification keys.",
                code="JWKS_EMPTY",
            )
        self._cached_keys = parsed
        self._cache_loaded_at = now

    def _resolve_signing_key(self, token: str) -> PyJWK:
        try:
            header = jwt.get_unverified_header(token)
        except jwt.PyJWTError as exc:
            raise AuthenticationError(f"Malformed JWT header: {exc}") from exc

        alg = header.get("alg")
        if alg not in ALLOWED_JWT_ALGORITHMS:
            raise AuthenticationError(
                f"Unsupported JWT algorithm '{alg}'. Allowed: {', '.join(ALLOWED_JWT_ALGORITHMS)}."
            )

        kid = header.get("kid")
        if not kid:
            raise AuthenticationError("JWT header missing key identifier ('kid').")

        self._refresh_jwks(force=False)
        jwk = self._cached_keys.get(kid)
        if jwk is None:
            # Handle key rotation by forcing one refresh when an unknown kid arrives
            self._refresh_jwks(force=True)
            jwk = self._cached_keys.get(kid)
        if jwk is None:
            raise AuthenticationError("Unknown signing key ('kid') in JWT.")
        return jwk

    def verify_token(self, token: str) -> VerifiedTokenClaims:
        """Verify signature, algorithm, expiry, issuer, and audience of a JWT."""
        if not token or token.count(".") != 2:
            raise AuthenticationError("Invalid bearer token format.")

        signing_key = self._resolve_signing_key(token)
        try:
            payload = jwt.decode(
                token,
                signing_key.key,
                algorithms=list(ALLOWED_JWT_ALGORITHMS),
                issuer=self._issuer,
                audience=self._audience,
                options={
                    "require": ["sub", "exp", "iss", "aud"],
                    "verify_signature": True,
                    "verify_exp": True,
                    "verify_iss": True,
                    "verify_aud": True,
                },
            )
        except jwt.ExpiredSignatureError as exc:
            raise AuthenticationError("Authentication token has expired.", code="TOKEN_EXPIRED") from exc
        except jwt.InvalidIssuerError as exc:
            raise AuthenticationError("Invalid token issuer.", code="INVALID_ISSUER") from exc
        except jwt.InvalidAudienceError as exc:
            raise AuthenticationError("Invalid token audience.", code="INVALID_AUDIENCE") from exc
        except jwt.PyJWTError as exc:
            raise AuthenticationError(f"Invalid authentication token: {exc}") from exc

        sub = payload.get("sub")
        if not sub:
            raise AuthenticationError("Token missing subject ('sub').")

        return VerifiedTokenClaims(
            sub=str(sub),
            email=payload.get("email"),
            issuer=str(payload.get("iss")),
            audience=payload.get("aud"),
            expires_at=int(payload["exp"]),
            raw_claims=payload,
        )
