"""Async-safe transcript worker processing strictly backed by verified recordings."""

from datetime import datetime, timezone
from typing import Callable
from uuid import UUID

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.crm.service import enqueue_crm_events
from app.database.models import CallLog, CallRecording, CallTranscript
from app.storage.providers import resolve_storage_for_recording
from app.transcription.providers import build_transcription_provider, resolve_transcription_spec


def process_transcript_job(
    session: Session,
    settings: Settings,
    transcript: CallTranscript,
    *,
    http_client_factory: Callable[[], httpx.Client] | None = None,
) -> CallTranscript:
    """
    Transcribe one CallTranscript job ONLY if an available CallRecording object exists.
    Never invents transcript text when audio is missing or transcription is disabled.
    """
    call = session.get(CallLog, transcript.call_id)
    recording = (
        session.get(CallRecording, transcript.recording_id)
        if transcript.recording_id is not None
        else session.execute(
            select(CallRecording).where(CallRecording.call_id == transcript.call_id)
        ).scalar_one_or_none()
    )

    if recording is None or recording.upload_status != "available":
        transcript.status = "failed"
        transcript.error_message = "No valid available call recording exists for transcription."
        if call is not None:
            call.transcription_status = "failed"
        session.flush()
        return transcript

    _, spec = resolve_transcription_spec(session, settings, transcript.organisation_id)
    provider = build_transcription_provider(spec, http_client_factory=http_client_factory)
    transcript.provider = provider.provider_name
    transcript.status = "processing"
    if call is not None:
        call.transcription_status = "processing"
    session.flush()

    try:
        _, storage_provider = resolve_storage_for_recording(session, settings, recording)
        audio_bytes = storage_provider.get_bytes(recording.storage_bucket, recording.storage_key)
        output = provider.transcribe(
            audio_bytes,
            filename=f"{recording.id}.{recording.storage_key.rsplit('.', 1)[-1]}",
            mime_type=recording.mime_type,
            language=transcript.language or spec.default_language,
        )
        transcript.full_text = output.full_text
        transcript.language = output.language
        transcript.segments_json = output.segments
        transcript.error_message = None
        transcript.status = "completed"
        transcript.completed_at = datetime.now(timezone.utc)
        if call is not None:
            call.transcription_status = "completed"
        enqueue_crm_events(
            session,
            organisation_id=transcript.organisation_id,
            event_type="transcription.completed",
            resource_key=str(transcript.id),
            base_payload={
                "call_id": str(transcript.call_id),
                "recording_id": str(recording.id),
                "transcript_id": str(transcript.id),
                "provider": transcript.provider,
                "language": transcript.language,
                "full_text": transcript.full_text,
            },
        )
    except Exception as exc:
        transcript.retry_count += 1
        transcript.status = "failed"
        transcript.error_message = f"{type(exc).__name__}: {str(exc)[:300]}"
        if call is not None:
            call.transcription_status = "failed"
        enqueue_crm_events(
            session,
            organisation_id=transcript.organisation_id,
            event_type="transcription.failed",
            resource_key=f"{transcript.id}:{transcript.retry_count}",
            base_payload={
                "call_id": str(transcript.call_id),
                "transcript_id": str(transcript.id),
                "retry_count": transcript.retry_count,
                "error_message": transcript.error_message,
            },
        )

    session.flush()
    return transcript


def process_pending_transcripts(
    session: Session,
    settings: Settings,
    *,
    organisation_id: UUID | None = None,
    limit: int = 20,
    http_client_factory: Callable[[], httpx.Client] | None = None,
) -> int:
    stmt = select(CallTranscript).where(CallTranscript.status == "pending")
    if organisation_id is not None:
        stmt = stmt.where(CallTranscript.organisation_id == organisation_id)
    stmt = stmt.order_by(CallTranscript.created_at.asc()).limit(limit)
    jobs = list(session.execute(stmt).scalars().all())
    for job in jobs:
        process_transcript_job(session, settings, job, http_client_factory=http_client_factory)
    return len(jobs)
