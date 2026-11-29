package com.dakini.caller.domain.models

import kotlinx.serialization.Serializable

data class AuthenticatedEmployee(
    val employeeId: String,
    val organisationId: String,
    val organisationName: String,
    val authUserId: String,
    val email: String,
    val fullName: String,
    val roles: List<String>,
    val primaryRole: String,
    val deviceId: String?,
)

@Serializable
data class BootstrapConfig(
    val organisationId: String,
    val configVersion: Int,
    val featureFlags: Map<String, Boolean>,
    val enabledModules: List<String>,
    val recordingEnabled: Boolean,
    val transcriptionEnabled: Boolean,
    val campaignsEnabled: Boolean,
    val minAndroidVersion: String,
    val maintenanceMode: Boolean,
)

enum class DeviceRegistrationState {
    NOT_REGISTERED,
    ACTIVE,
    PENDING_APPROVAL,
    REVOKED,
}

data class RegisteredDevice(
    val id: String,
    val organisationId: String,
    val employeeId: String,
    val deviceFingerprint: String,
    val model: String,
    val manufacturer: String,
    val osVersion: String,
    val appVersion: String,
    val recordingCapability: RecordingCapabilityState,
    val status: DeviceRegistrationState,
    val lastSeenAt: String?,
)

sealed interface AuthSessionState {
    data object Loading : AuthSessionState
    data class Unauthenticated(val notice: String? = null) : AuthSessionState
    data class ConfigurationPending(val message: String) : AuthSessionState
    data class AccountDisabled(val message: String) : AuthSessionState
    data class OrganisationDisabled(val message: String) : AuthSessionState
    data class DeviceRevoked(val message: String) : AuthSessionState
    data class Error(val message: String, val code: String? = null) : AuthSessionState
    data class Authenticated(
        val employee: AuthenticatedEmployee,
        val device: RegisteredDevice?,
        val bootstrapConfig: BootstrapConfig?,
    ) : AuthSessionState
}

enum class SyncStatus {
    PENDING,
    IN_PROGRESS,
    SYNCED,
    FAILED,
}

data class SyncFlushResult(
    val syncedCount: Int,
    val failedCount: Int,
    val lastError: String? = null,
)

enum class CallDirection {
    INCOMING,
    OUTGOING,
    MISSED,
}

enum class RecordingCapabilityState(val wireValue: String) {
    SYSTEM_TWO_WAY_SUPPORTED("system_two_way_supported"),
    UPLINK_ONLY_SUPPORTED("uplink_only_supported"),
    UNSUPPORTED("unsupported");

    companion object {
        fun fromWire(value: String): RecordingCapabilityState {
            return entries.firstOrNull { it.wireValue == value.lowercase() } ?: UNSUPPORTED
        }
    }
}
