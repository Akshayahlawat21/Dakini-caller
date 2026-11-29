package com.dakini.caller.telecom

import com.dakini.caller.domain.models.RecordingCapabilityState

data class SimSlotInfo(
    val slotIndex: Int,
    val subscriptionId: Int,
    val displayName: String,
    val carrierName: String,
    val phoneAccountHandleId: String?,
)

data class PhoneAccountInfo(
    val handleId: String,
    val label: String,
    val slotIndex: Int?,
    val isEnabled: Boolean,
)

sealed interface CallUiState {
    data object Idle : CallUiState
    data class Preparing(
        val phoneNumber: String,
        val simSlot: Int?,
    ) : CallUiState
    data class Ringing(
        val callId: String,
        val phoneNumber: String,
        val contactName: String?,
        val direction: String,
        val simSlot: Int?,
    ) : CallUiState
    data class Active(
        val callId: String,
        val phoneNumber: String,
        val contactName: String?,
        val simSlot: Int?,
        val muted: Boolean,
        val speakerOn: Boolean,
        val onHold: Boolean = false,
        val durationSeconds: Long,
        val captureMode: String = "unsupported",
        val direction: String = "outbound",
    ) : CallUiState
    data class Disconnected(val reason: String) : CallUiState
}

data class RecordingCapabilityReport(
    val state: RecordingCapabilityState,
    val androidApiLevel: Int,
    val manufacturer: String,
    val model: String,
    val explanation: String,
)

data class CompletedCallEvent(
    val callId: String,
    val customerPhone: String,
    val customerName: String?,
    val direction: String,
    val outcome: String,
    val simSlot: Int?,
    val carrierName: String?,
    val phoneAccountId: String?,
    val startedAtEpochMs: Long,
    val endedAtEpochMs: Long,
    val durationSeconds: Int,
    val campaignId: String? = null,
    val recordingStatus: String = "unsupported",
    val localAudioPath: String? = null,
    val recordingMimeType: String? = null,
    val recordingChecksumSha256: String? = null,
    val captureMode: String = "unsupported",
    val consentConfirmed: Boolean = false,
)
