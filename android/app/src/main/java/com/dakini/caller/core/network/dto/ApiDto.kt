package com.dakini.caller.core.network.dto

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.JsonElement

@Serializable
data class ApiErrorDetailDto(
    val code: String,
    val message: String,
    @SerialName("request_id") val requestId: String,
    val details: JsonElement? = null,
)

@Serializable
data class ApiErrorEnvelopeDto(
    val error: ApiErrorDetailDto,
)

@Serializable
data class AuthMeResponseDto(
    @SerialName("employee_id") val employeeId: String,
    @SerialName("organisation_id") val organisationId: String,
    @SerialName("organisation_name") val organisationName: String,
    @SerialName("auth_user_id") val authUserId: String,
    val email: String,
    @SerialName("full_name") val fullName: String,
    val roles: List<String>,
    @SerialName("primary_role") val primaryRole: String,
    @SerialName("device_id") val deviceId: String? = null,
)

@Serializable
data class SessionStatusResponseDto(
    val authenticated: Boolean,
    @SerialName("employee_id") val employeeId: String,
    @SerialName("organisation_id") val organisationId: String,
    @SerialName("employee_status") val employeeStatus: String,
    @SerialName("organisation_status") val organisationStatus: String,
    val roles: List<String>,
)

@Serializable
data class LogoutResponseDto(
    val status: String,
    val message: String,
)

@Serializable
data class BootstrapConfigResponseDto(
    @SerialName("organisation_id") val organisationId: String,
    @SerialName("config_version") val configVersion: Int,
    @SerialName("feature_flags") val featureFlags: Map<String, Boolean>,
    @SerialName("enabled_modules") val enabledModules: List<String>,
    @SerialName("recording_enabled") val recordingEnabled: Boolean,
    @SerialName("transcription_enabled") val transcriptionEnabled: Boolean,
    @SerialName("campaigns_enabled") val campaignsEnabled: Boolean,
    @SerialName("min_android_version") val minAndroidVersion: String,
    @SerialName("maintenance_mode") val maintenanceMode: Boolean,
)

@Serializable
data class DeviceRegisterRequestDto(
    @SerialName("device_fingerprint") val deviceFingerprint: String,
    val model: String,
    val manufacturer: String,
    @SerialName("os_version") val osVersion: String,
    @SerialName("app_version") val appVersion: String,
    @SerialName("recording_capability") val recordingCapability: String = "unsupported",
)

@Serializable
data class DeviceOutDto(
    val id: String,
    @SerialName("organisation_id") val organisationId: String,
    @SerialName("employee_id") val employeeId: String,
    @SerialName("device_fingerprint") val deviceFingerprint: String,
    val model: String,
    val manufacturer: String,
    @SerialName("os_version") val osVersion: String,
    @SerialName("app_version") val appVersion: String,
    @SerialName("recording_capability") val recordingCapability: String,
    val status: String,
    @SerialName("last_seen_at") val lastSeenAt: String? = null,
    @SerialName("created_at") val createdAt: String,
    @SerialName("updated_at") val updatedAt: String,
)

@Serializable
data class EmployeeOutDto(
    val id: String,
    @SerialName("organisation_id") val organisationId: String,
    @SerialName("auth_user_id") val authUserId: String,
    @SerialName("full_name") val fullName: String,
    val email: String,
    @SerialName("phone_number") val phoneNumber: String? = null,
    val status: String,
    val roles: List<String>,
    @SerialName("created_at") val createdAt: String,
    @SerialName("updated_at") val updatedAt: String,
)

@Serializable
data class CallSyncItemDto(
    @SerialName("idempotency_key") val idempotencyKey: String,
    @SerialName("customer_phone") val customerPhone: String,
    val direction: String,
    val outcome: String,
    @SerialName("sim_slot") val simSlot: Int? = null,
    @SerialName("carrier_name") val carrierName: String? = null,
    @SerialName("phone_account_id") val phoneAccountId: String? = null,
    @SerialName("started_at") val startedAt: String,
    @SerialName("ended_at") val endedAt: String? = null,
    @SerialName("duration_seconds") val durationSeconds: Int = 0,
    @SerialName("recording_status") val recordingStatus: String = "unsupported",
    @SerialName("transcription_status") val transcriptionStatus: String = "unsupported",
    @SerialName("campaign_id") val campaignId: String? = null,
    @SerialName("device_id") val deviceId: String? = null,
)

@Serializable
data class CallSyncRequestDto(
    @SerialName("device_id") val deviceId: String? = null,
    val calls: List<CallSyncItemDto>,
)

@Serializable
data class CallStartedRequestDto(
    @SerialName("idempotency_key") val idempotencyKey: String,
    @SerialName("customer_phone") val customerPhone: String,
    val direction: String,
    @SerialName("sim_slot") val simSlot: Int? = null,
    @SerialName("carrier_name") val carrierName: String? = null,
    @SerialName("phone_account_id") val phoneAccountId: String? = null,
    @SerialName("started_at") val startedAt: String,
    @SerialName("device_id") val deviceId: String? = null,
    @SerialName("campaign_id") val campaignId: String? = null,
)

@Serializable
data class CallLogOutDto(
    val id: String,
    @SerialName("organisation_id") val organisationId: String,
    @SerialName("employee_id") val employeeId: String,
    @SerialName("customer_id") val customerId: String? = null,
    @SerialName("customer_name") val customerName: String? = null,
    @SerialName("campaign_id") val campaignId: String? = null,
    @SerialName("idempotency_key") val idempotencyKey: String,
    @SerialName("customer_phone") val customerPhone: String,
    val direction: String,
    val outcome: String,
    @SerialName("sim_slot") val simSlot: Int? = null,
    @SerialName("carrier_name") val carrierName: String? = null,
    @SerialName("started_at") val startedAt: String,
    @SerialName("ended_at") val endedAt: String? = null,
    @SerialName("duration_seconds") val durationSeconds: Int,
    @SerialName("recording_status") val recordingStatus: String,
    @SerialName("transcription_status") val transcriptionStatus: String,
    @SerialName("crm_sync_status") val crmSyncStatus: String,
    @SerialName("recording_id") val recordingId: String? = null,
    @SerialName("transcript_id") val transcriptId: String? = null,
)

@Serializable
data class CallSyncResponseDto(
    @SerialName("synced_count") val syncedCount: Int,
    @SerialName("created_count") val createdCount: Int,
    @SerialName("updated_count") val updatedCount: Int,
    val calls: List<CallLogOutDto>,
)

@Serializable
data class CustomerCreateDto(
    @SerialName("phone_e164") val phoneE164: String,
    @SerialName("display_name") val displayName: String? = null,
    @SerialName("external_crm_id") val externalCrmId: String? = null,
)

@Serializable
data class CustomerOutDto(
    val id: String,
    @SerialName("organisation_id") val organisationId: String,
    @SerialName("phone_e164") val phoneE164: String,
    @SerialName("display_name") val displayName: String? = null,
    @SerialName("external_crm_id") val externalCrmId: String? = null,
)

@Serializable
data class ConsentCreateDto(
    @SerialName("phone_e164") val phoneE164: String,
    @SerialName("consent_type") val consentType: String = "calling_and_recording",
    val status: String = "granted",
    val source: String = "android_app",
)

@Serializable
data class ConsentOutDto(
    val id: String,
    @SerialName("phone_e164") val phoneE164: String,
    @SerialName("consent_type") val consentType: String,
    val status: String,
)

@Serializable
data class RecordingInitRequestDto(
    @SerialName("call_id") val callId: String,
    @SerialName("mime_type") val mimeType: String = "audio/mp4",
    val extension: String = "m4a",
    @SerialName("capture_mode") val captureMode: String,
    @SerialName("consent_confirmed") val consentConfirmed: Boolean,
    @SerialName("file_size_bytes") val fileSizeBytes: Long = 0L,
    @SerialName("duration_seconds") val durationSeconds: Int = 0,
)

@Serializable
data class RecordingOutDto(
    val id: String,
    @SerialName("organisation_id") val organisationId: String,
    @SerialName("call_id") val callId: String,
    @SerialName("storage_provider") val storageProvider: String,
    @SerialName("mime_type") val mimeType: String,
    @SerialName("file_size_bytes") val fileSizeBytes: Long,
    @SerialName("duration_seconds") val durationSeconds: Int,
    @SerialName("sha256_checksum") val sha256Checksum: String? = null,
    @SerialName("capture_mode") val captureMode: String,
    @SerialName("consent_confirmed") val consentConfirmed: Boolean,
    @SerialName("upload_status") val uploadStatus: String,
    @SerialName("created_at") val createdAt: String,
)

@Serializable
data class RecordingInitResponseDto(
    val recording: RecordingOutDto,
    @SerialName("upload_method") val uploadMethod: String,
    @SerialName("upload_path") val uploadPath: String,
)

@Serializable
data class RecordingCompleteRequestDto(
    @SerialName("duration_seconds") val durationSeconds: Int? = null,
    @SerialName("sha256_checksum") val sha256Checksum: String? = null,
)

@Serializable
data class PlaybackUrlOutDto(
    @SerialName("recording_id") val recordingId: String,
    @SerialName("playback_url") val playbackUrl: String,
    @SerialName("expires_at_epoch") val expiresAtEpoch: Long,
    @SerialName("ttl_seconds") val ttlSeconds: Int,
)

@Serializable
data class TranscriptOutDto(
    val id: String,
    @SerialName("organisation_id") val organisationId: String,
    @SerialName("call_id") val callId: String,
    @SerialName("recording_id") val recordingId: String? = null,
    @SerialName("customer_phone") val customerPhone: String? = null,
    val provider: String,
    val language: String? = null,
    val status: String,
    @SerialName("full_text") val fullText: String? = null,
    @SerialName("error_message") val errorMessage: String? = null,
    @SerialName("updated_at") val updatedAt: String,
)

@Serializable
data class CampaignOutDto(
    val id: String,
    @SerialName("organisation_id") val organisationId: String,
    val name: String,
    val status: String,
    @SerialName("preferred_sim_slot") val preferredSimSlot: Int? = null,
    @SerialName("max_attempts") val maxAttempts: Int,
    @SerialName("total_contacts") val totalContacts: Int = 0,
    @SerialName("pending_contacts") val pendingContacts: Int = 0,
    @SerialName("completed_contacts") val completedContacts: Int = 0,
)

@Serializable
data class CampaignContactOutDto(
    val id: String,
    @SerialName("campaign_id") val campaignId: String,
    @SerialName("phone_e164") val phoneE164: String,
    @SerialName("contact_name") val contactName: String? = null,
    val status: String,
    @SerialName("attempt_count") val attemptCount: Int,
)

@Serializable
data class CampaignAttemptRequestDto(
    val outcome: String,
    @SerialName("opt_out_reason") val optOutReason: String? = null,
)
