"""Pluggable ASR transcription providers (disabled, openai_whisper, deepgram, self_hosted_whisper)."""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Callable
from uuid import UUID

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import ValidationDomainError
from app.database.models import TranscriptionConfiguration
from app.security.encryption import SecretEncryptor


@dataclass(frozen=True)
class TranscriptionConfigSpec:
    provider_name: str
    model_name: str | None = None
    base_url: str | None = None
    api_key: str = ""
    default_language: str = "en"
    auto_transcribe: bool = True


@dataclass(frozen=True)
class TranscriptionOutput:
    full_text: str
    language: str
    segments: list[dict[str, Any]] = field(default_factory=list)


class TranscriptionProvider(ABC):
    @property
    @abstractmethod
    def provider_name(self) -> str: ...

    @abstractmethod
    def transcribe(
        self,
        audio_bytes: bytes,
        *,
        filename: str,
        mime_type: str,
        language: str,
    ) -> TranscriptionOutput: ...


class DisabledTranscriptionProvider(TranscriptionProvider):
    @property
    def provider_name(self) -> str:
        return "disabled"

    def transcribe(
        self,
        audio_bytes: bytes,
        *,
        filename: str,
        mime_type: str,
        language: str,
    ) -> TranscriptionOutput:
        raise ValidationDomainError("Transcription provider is disabled.")


class OpenAIWhisperTranscriptionProvider(TranscriptionProvider):
    def __init__(
        self,
        spec: TranscriptionConfigSpec,
        http_client_factory: Callable[[], httpx.Client] | None = None,
    ) -> None:
        self._spec = spec
        self._client_factory = http_client_factory or (lambda: httpx.Client(timeout=60.0))

    @property
    def provider_name(self) -> str:
        return "openai_whisper"

    def transcribe(
        self,
        audio_bytes: bytes,
        *,
        filename: str,
        mime_type: str,
        language: str,
    ) -> TranscriptionOutput:
        if not self._spec.api_key:
            raise ValidationDomainError("OpenAI Whisper API key is not configured.")
        base = (self._spec.base_url or "https://api.openai.com/v1").rstrip("/")
        url = f"{base}/audio/transcriptions"
        with self._client_factory() as client:
            resp = client.post(
                url,
                headers={"Authorization": f"Bearer {self._spec.api_key}"},
                data={
                    "model": self._spec.model_name or "whisper-1",
                    "language": language or self._spec.default_language,
                    "response_format": "verbose_json",
                },
                files={"file": (filename, audio_bytes, mime_type)},
            )
            resp.raise_for_status()
            payload = resp.json()
        return TranscriptionOutput(
            full_text=str(payload.get("text", "")).strip(),
            language=str(payload.get("language") or language or self._spec.default_language),
            segments=list(payload.get("segments") or []),
        )


class DeepgramTranscriptionProvider(TranscriptionProvider):
    def __init__(
        self,
        spec: TranscriptionConfigSpec,
        http_client_factory: Callable[[], httpx.Client] | None = None,
    ) -> None:
        self._spec = spec
        self._client_factory = http_client_factory or (lambda: httpx.Client(timeout=60.0))

    @property
    def provider_name(self) -> str:
        return "deepgram"

    def transcribe(
        self,
        audio_bytes: bytes,
        *,
        filename: str,
        mime_type: str,
        language: str,
    ) -> TranscriptionOutput:
        if not self._spec.api_key:
            raise ValidationDomainError("Deepgram API key is not configured.")
        base = (self._spec.base_url or "https://api.deepgram.com/v1").rstrip("/")
        model = self._spec.model_name or "nova-2"
        lang = language or self._spec.default_language
        url = f"{base}/listen?model={model}&language={lang}&smart_format=true&utterances=true"
        with self._client_factory() as client:
            resp = client.post(
                url,
                headers={
                    "Authorization": f"Token {self._spec.api_key}",
                    "Content-Type": mime_type or "audio/mp4",
                },
                content=audio_bytes,
            )
            resp.raise_for_status()
            payload = resp.json()
        alt = (
            payload.get("results", {})
            .get("channels", [{}])[0]
            .get("alternatives", [{}])[0]
        )
        segments = payload.get("results", {}).get("utterances") or []
        return TranscriptionOutput(
            full_text=str(alt.get("transcript", "")).strip(),
            language=lang,
            segments=list(segments),
        )


class SelfHostedWhisperTranscriptionProvider(TranscriptionProvider):
    def __init__(
        self,
        spec: TranscriptionConfigSpec,
        http_client_factory: Callable[[], httpx.Client] | None = None,
    ) -> None:
        self._spec = spec
        self._client_factory = http_client_factory or (lambda: httpx.Client(timeout=90.0))

    @property
    def provider_name(self) -> str:
        return "self_hosted_whisper"

    def transcribe(
        self,
        audio_bytes: bytes,
        *,
        filename: str,
        mime_type: str,
        language: str,
    ) -> TranscriptionOutput:
        if not self._spec.base_url:
            raise ValidationDomainError("Self-hosted Whisper base_url is required.")
        url = f"{self._spec.base_url.rstrip('/')}/audio/transcriptions"
        headers: dict[str, str] = {}
        if self._spec.api_key:
            headers["Authorization"] = f"Bearer {self._spec.api_key}"
        with self._client_factory() as client:
            resp = client.post(
                url,
                headers=headers,
                data={
                    "model": self._spec.model_name or "whisper-large-v3",
                    "language": language or self._spec.default_language,
                },
                files={"file": (filename, audio_bytes, mime_type)},
            )
            resp.raise_for_status()
            payload = resp.json()
        return TranscriptionOutput(
            full_text=str(payload.get("text", "")).strip(),
            language=str(payload.get("language") or language or self._spec.default_language),
            segments=list(payload.get("segments") or []),
        )


def resolve_transcription_spec(
    session: Session,
    settings: Settings,
    organisation_id: UUID | None,
) -> tuple[TranscriptionConfiguration | None, TranscriptionConfigSpec]:
    row = None
    if organisation_id is not None:
        row = session.execute(
            select(TranscriptionConfiguration)
            .where(
                TranscriptionConfiguration.organisation_id == organisation_id,
                TranscriptionConfiguration.is_active.is_(True),
            )
            .order_by(TranscriptionConfiguration.updated_at.desc())
        ).scalar_one_or_none()
    if row is None:
        row = session.execute(
            select(TranscriptionConfiguration)
            .where(
                TranscriptionConfiguration.organisation_id.is_(None),
                TranscriptionConfiguration.is_active.is_(True),
            )
            .order_by(TranscriptionConfiguration.updated_at.desc())
        ).scalar_one_or_none()

    if row is not None:
        api_key = ""
        if row.encrypted_api_key and settings.dakini_master_encryption_key:
            api_key = SecretEncryptor(settings.dakini_master_encryption_key).decrypt(
                row.encrypted_api_key
            )
        return row, TranscriptionConfigSpec(
            provider_name=row.provider_name,
            model_name=row.model_name,
            base_url=row.base_url,
            api_key=api_key,
            default_language=row.default_language,
            auto_transcribe=row.auto_transcribe,
        )

    return None, TranscriptionConfigSpec(
        provider_name=settings.transcription_provider or "disabled",
        base_url=settings.transcription_base_url or None,
        api_key=settings.transcription_api_key or "",
        default_language="en",
        auto_transcribe=(settings.transcription_provider != "disabled"),
    )


def build_transcription_provider(
    spec: TranscriptionConfigSpec,
    http_client_factory: Callable[[], httpx.Client] | None = None,
) -> TranscriptionProvider:
    if spec.provider_name == "disabled":
        return DisabledTranscriptionProvider()
    if spec.provider_name == "openai_whisper":
        return OpenAIWhisperTranscriptionProvider(spec, http_client_factory=http_client_factory)
    if spec.provider_name == "deepgram":
        return DeepgramTranscriptionProvider(spec, http_client_factory=http_client_factory)
    if spec.provider_name == "self_hosted_whisper":
        return SelfHostedWhisperTranscriptionProvider(spec, http_client_factory=http_client_factory)
    raise ValidationDomainError(f"Unsupported transcription provider '{spec.provider_name}'.")
