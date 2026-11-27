package com.dakini.caller.core.database.entity

import androidx.room.ColumnInfo
import androidx.room.Entity
import androidx.room.Index
import androidx.room.PrimaryKey

@Entity(
    tableName = "call_logs",
    indices = [
        Index(value = ["started_at_epoch_ms"]),
        Index(value = ["sync_status"]),
    ],
)
data class CallLogEntity(
    @PrimaryKey val id: String,
    @ColumnInfo(name = "organisation_id") val organisationId: String,
    @ColumnInfo(name = "employee_id") val employeeId: String,
    @ColumnInfo(name = "customer_phone") val customerPhone: String,
    @ColumnInfo(name = "customer_name") val customerName: String? = null,
    val direction: String,
    val outcome: String,
    @ColumnInfo(name = "sim_slot") val simSlot: Int? = null,
    @ColumnInfo(name = "carrier_name") val carrierName: String? = null,
    @ColumnInfo(name = "started_at_epoch_ms") val startedAtEpochMs: Long,
    @ColumnInfo(name = "ended_at_epoch_ms") val endedAtEpochMs: Long? = null,
    @ColumnInfo(name = "duration_seconds") val durationSeconds: Int = 0,
    @ColumnInfo(name = "recording_status") val recordingStatus: String = "unsupported",
    @ColumnInfo(name = "transcription_status") val transcriptionStatus: String = "unsupported",
    @ColumnInfo(name = "sync_status") val syncStatus: String = "PENDING",
    @ColumnInfo(name = "server_call_id") val serverCallId: String? = null,
    @ColumnInfo(name = "last_error") val lastError: String? = null,
    @ColumnInfo(name = "created_at_epoch_ms") val createdAtEpochMs: Long,
    @ColumnInfo(name = "updated_at_epoch_ms") val updatedAtEpochMs: Long,
)

@Entity(
    tableName = "contacts",
    indices = [
        Index(value = ["phone_normalized"]),
        Index(value = ["display_name"]),
    ],
)
data class ContactEntity(
    @PrimaryKey val id: String,
    @ColumnInfo(name = "display_name") val displayName: String,
    @ColumnInfo(name = "phone_number") val phoneNumber: String,
    @ColumnInfo(name = "phone_normalized") val phoneNormalized: String,
    @ColumnInfo(name = "customer_id") val customerId: String? = null,
    @ColumnInfo(name = "external_crm_id") val externalCrmId: String? = null,
    @ColumnInfo(name = "created_at_epoch_ms") val createdAtEpochMs: Long,
    @ColumnInfo(name = "updated_at_epoch_ms") val updatedAtEpochMs: Long,
)

@Entity(
    tableName = "recording_metadata",
    indices = [
        Index(value = ["call_id"], unique = true),
        Index(value = ["upload_status"]),
    ],
)
data class RecordingMetadataEntity(
    @PrimaryKey val id: String,
    @ColumnInfo(name = "call_id") val callId: String,
    @ColumnInfo(name = "local_file_path") val localFilePath: String? = null,
    @ColumnInfo(name = "mime_type") val mimeType: String,
    @ColumnInfo(name = "file_size_bytes") val fileSizeBytes: Long = 0L,
    @ColumnInfo(name = "duration_seconds") val durationSeconds: Int = 0,
    @ColumnInfo(name = "sha256_checksum") val sha256Checksum: String? = null,
    @ColumnInfo(name = "capture_mode") val captureMode: String,
    @ColumnInfo(name = "consent_confirmed") val consentConfirmed: Boolean = false,
    @ColumnInfo(name = "upload_status") val uploadStatus: String = "PENDING",
    @ColumnInfo(name = "server_recording_id") val serverRecordingId: String? = null,
    @ColumnInfo(name = "last_error") val lastError: String? = null,
    @ColumnInfo(name = "created_at_epoch_ms") val createdAtEpochMs: Long,
    @ColumnInfo(name = "updated_at_epoch_ms") val updatedAtEpochMs: Long,
)

@Entity(
    tableName = "transcript_metadata",
    indices = [
        Index(value = ["call_id"], unique = true),
        Index(value = ["status"]),
    ],
)
data class TranscriptMetadataEntity(
    @PrimaryKey val id: String,
    @ColumnInfo(name = "call_id") val callId: String,
    @ColumnInfo(name = "recording_id") val recordingId: String? = null,
    val status: String = "unsupported",
    val language: String? = null,
    @ColumnInfo(name = "full_text") val fullText: String? = null,
    @ColumnInfo(name = "server_transcript_id") val serverTranscriptId: String? = null,
    @ColumnInfo(name = "last_error") val lastError: String? = null,
    @ColumnInfo(name = "created_at_epoch_ms") val createdAtEpochMs: Long,
    @ColumnInfo(name = "updated_at_epoch_ms") val updatedAtEpochMs: Long,
)

@Entity(
    tableName = "pending_sync_queue",
    indices = [
        Index(value = ["idempotency_key"], unique = true),
        Index(value = ["status", "next_attempt_at_epoch_ms"]),
    ],
)
data class PendingSyncEntity(
    @PrimaryKey val id: String,
    @ColumnInfo(name = "entity_type") val entityType: String,
    @ColumnInfo(name = "entity_id") val entityId: String,
    @ColumnInfo(name = "idempotency_key") val idempotencyKey: String,
    @ColumnInfo(name = "payload_json") val payloadJson: String,
    val status: String = "PENDING",
    @ColumnInfo(name = "attempt_count") val attemptCount: Int = 0,
    @ColumnInfo(name = "next_attempt_at_epoch_ms") val nextAttemptAtEpochMs: Long,
    @ColumnInfo(name = "last_error") val lastError: String? = null,
    @ColumnInfo(name = "created_at_epoch_ms") val createdAtEpochMs: Long,
    @ColumnInfo(name = "updated_at_epoch_ms") val updatedAtEpochMs: Long,
)

@Entity(tableName = "registered_device")
data class RegisteredDeviceEntity(
    @PrimaryKey val id: String,
    @ColumnInfo(name = "organisation_id") val organisationId: String,
    @ColumnInfo(name = "employee_id") val employeeId: String,
    @ColumnInfo(name = "device_fingerprint") val deviceFingerprint: String,
    val model: String,
    val manufacturer: String,
    @ColumnInfo(name = "os_version") val osVersion: String,
    @ColumnInfo(name = "app_version") val appVersion: String,
    @ColumnInfo(name = "recording_capability") val recordingCapability: String,
    val status: String,
    @ColumnInfo(name = "last_seen_at") val lastSeenAt: String? = null,
    @ColumnInfo(name = "updated_at_epoch_ms") val updatedAtEpochMs: Long,
)
