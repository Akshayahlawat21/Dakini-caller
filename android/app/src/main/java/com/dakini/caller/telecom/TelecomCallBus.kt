package com.dakini.caller.telecom

import android.telecom.Call
import android.telecom.CallAudioState
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharedFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asSharedFlow
import kotlinx.coroutines.flow.asStateFlow
import java.util.UUID
import javax.inject.Inject
import javax.inject.Singleton

/**
 * Process-local bridge between Android's Telecom InCallService callbacks and ViewModels/UI.
 */
@Singleton
class TelecomCallBus @Inject constructor() {

    private val _callUiState = MutableStateFlow<CallUiState>(CallUiState.Idle)
    val callUiState: StateFlow<CallUiState> = _callUiState.asStateFlow()

    private val _completedCalls = MutableSharedFlow<CompletedCallEvent>(extraBufferCapacity = 16)
    val completedCalls: SharedFlow<CompletedCallEvent> = _completedCalls.asSharedFlow()

    @Volatile
    private var activeCall: Call? = null

    @Volatile
    private var activeCallId: String? = null

    @Volatile
    private var activePhoneNumber: String = ""

    @Volatile
    private var activeContactName: String? = null

    @Volatile
    private var activeDirection: String = "outbound"

    @Volatile
    private var activeSimSlot: Int? = null

    @Volatile
    private var activeCarrierName: String? = null

    @Volatile
    private var activePhoneAccountId: String? = null

    @Volatile
    private var activeCampaignId: String? = null

    @Volatile
    private var createdEpochMs: Long = 0L

    @Volatile
    private var connectedEpochMs: Long = 0L

    @Volatile
    private var wasAnswered: Boolean = false

    @Volatile
    private var mutedState: Boolean = false

    @Volatile
    private var speakerState: Boolean = false

    @Volatile
    private var activeCaptureMode: String = "unsupported"

    @Volatile
    private var pendingDialMetadata: PendingDialMetadata? = null

    @Volatile
    private var serviceActions: InCallServiceActions? = null

    data class PendingDialMetadata(
        val phoneNumber: String,
        val simSlot: Int?,
        val carrierName: String?,
        val phoneAccountId: String?,
        val campaignId: String?,
    )

    interface InCallServiceActions {
        fun setMuted(muted: Boolean)
        fun toggleSpeaker(enableSpeaker: Boolean)
    }

    fun registerServiceActions(actions: InCallServiceActions?) {
        serviceActions = actions
    }

    fun setPendingOutgoingCallMetadata(metadata: PendingDialMetadata) {
        pendingDialMetadata = metadata
    }

    fun markPreparing(phoneNumber: String, simSlot: Int?) {
        _callUiState.value = CallUiState.Preparing(phoneNumber = phoneNumber, simSlot = simSlot)
    }

    fun onCallAttached(call: Call) {
        activeCall = call
        val callId = UUID.randomUUID().toString()
        activeCallId = callId
        val number = call.details?.handle?.schemeSpecificPart
            ?: pendingDialMetadata?.phoneNumber
            ?: "Unknown"
        activePhoneNumber = number
        activeContactName = call.details?.callerDisplayName?.toString()?.takeIf { it.isNotBlank() }

        val state = call.state
        activeDirection = if (state == Call.STATE_RINGING) "inbound" else "outbound"
        activeSimSlot = pendingDialMetadata?.simSlot
        activeCarrierName = pendingDialMetadata?.carrierName
        activePhoneAccountId = call.details?.accountHandle?.id ?: pendingDialMetadata?.phoneAccountId
        activeCampaignId = pendingDialMetadata?.campaignId
        pendingDialMetadata = null

        createdEpochMs = System.currentTimeMillis()
        if (state == Call.STATE_ACTIVE) {
            wasAnswered = true
            connectedEpochMs = createdEpochMs
        } else {
            wasAnswered = false
            connectedEpochMs = 0L
        }
        activeCaptureMode = "unsupported"
        publishState(state)
    }

    fun onCallStateChanged(call: Call, state: Int) {
        if (call !== activeCall) return
        if (state == Call.STATE_ACTIVE && !wasAnswered) {
            wasAnswered = true
            connectedEpochMs = System.currentTimeMillis()
        }
        publishState(state)
    }

    fun onAudioStateChanged(muted: Boolean, route: Int) {
        mutedState = muted
        speakerState = (route and CallAudioState.ROUTE_SPEAKER) != 0
        val current = _callUiState.value
        if (current is CallUiState.Active) {
            _callUiState.value = current.copy(muted = mutedState, speakerOn = speakerState)
        }
    }

    fun onCallDetached(call: Call) {
        if (call !== activeCall) return
        val endedAt = System.currentTimeMillis()
        val startedAt = if (createdEpochMs > 0L) createdEpochMs else endedAt
        val duration = if (wasAnswered && connectedEpochMs > 0L) {
            ((endedAt - connectedEpochMs) / 1000L).toInt().coerceAtLeast(1)
        } else {
            0
        }
        val outcome = resolveOutcome(call, wasAnswered, activeDirection)

        val completed = CompletedCallEvent(
            callId = activeCallId ?: UUID.randomUUID().toString(),
            customerPhone = activePhoneNumber,
            customerName = activeContactName,
            direction = activeDirection,
            outcome = outcome,
            simSlot = activeSimSlot,
            carrierName = activeCarrierName,
            phoneAccountId = activePhoneAccountId,
            startedAtEpochMs = startedAt,
            endedAtEpochMs = endedAt,
            durationSeconds = duration,
            campaignId = activeCampaignId,
        )
        _completedCalls.tryEmit(completed)

        activeCall = null
        activeCallId = null
        activeCaptureMode = "unsupported"
        _callUiState.value = CallUiState.Disconnected(
            call.details?.disconnectCause?.label?.toString()?.ifBlank { "Call ended ($outcome)" }
                ?: "Call ended ($outcome)",
        )
    }

    fun answerIncomingCall() {
        activeCall?.answer(android.telecom.VideoProfile.STATE_AUDIO_ONLY)
    }

    fun rejectOrDisconnectCall() {
        val call = activeCall ?: run {
            _callUiState.value = CallUiState.Idle
            return
        }
        if (call.state == Call.STATE_RINGING) {
            call.reject(false, null)
        } else {
            call.disconnect()
        }
    }

    fun toggleHold() {
        val call = activeCall ?: return
        if (call.state == Call.STATE_HOLDING) {
            call.unhold()
        } else if (call.state == Call.STATE_ACTIVE) {
            call.hold()
        }
    }

    fun toggleMute() {
        val next = !mutedState
        mutedState = next
        serviceActions?.setMuted(next)
        val current = _callUiState.value
        if (current is CallUiState.Active) {
            _callUiState.value = current.copy(muted = next)
        }
    }

    fun toggleSpeaker() {
        val next = !speakerState
        speakerState = next
        serviceActions?.toggleSpeaker(next)
        val current = _callUiState.value
        if (current is CallUiState.Active) {
            _callUiState.value = current.copy(speakerOn = next)
        }
    }

    fun playDtmf(digit: Char) {
        activeCall?.playDtmfTone(digit)
        activeCall?.stopDtmfTone()
    }

    fun resetToIdle() {
        if (activeCall == null) {
            _callUiState.value = CallUiState.Idle
        }
    }

    fun updateCaptureMode(callId: String, captureMode: String) {
        if (activeCallId != callId) return
        activeCaptureMode = captureMode
        val current = _callUiState.value
        if (current is CallUiState.Active && current.callId == callId) {
            _callUiState.value = current.copy(captureMode = captureMode)
        }
    }

    private fun publishState(state: Int) {
        val id = activeCallId ?: return
        when (state) {
            Call.STATE_RINGING,
            Call.STATE_DIALING,
            Call.STATE_CONNECTING,
            Call.STATE_SELECT_PHONE_ACCOUNT,
            -> {
                _callUiState.value = CallUiState.Ringing(
                    callId = id,
                    phoneNumber = activePhoneNumber,
                    contactName = activeContactName,
                    direction = activeDirection,
                    simSlot = activeSimSlot,
                )
            }
            Call.STATE_ACTIVE,
            Call.STATE_HOLDING,
            -> {
                val baseStart = if (connectedEpochMs > 0L) connectedEpochMs else System.currentTimeMillis()
                val elapsed = ((System.currentTimeMillis() - baseStart) / 1000L).coerceAtLeast(0L)
                _callUiState.value = CallUiState.Active(
                    callId = id,
                    phoneNumber = activePhoneNumber,
                    contactName = activeContactName,
                    simSlot = activeSimSlot,
                    muted = mutedState,
                    speakerOn = speakerState,
                    onHold = state == Call.STATE_HOLDING,
                    durationSeconds = elapsed,
                    captureMode = activeCaptureMode,
                    direction = activeDirection,
                )
            }
            Call.STATE_DISCONNECTED,
            Call.STATE_DISCONNECTING,
            -> {
                _callUiState.value = CallUiState.Disconnected("Disconnecting...")
            }
        }
    }

    private fun resolveOutcome(call: Call, answered: Boolean, direction: String): String {
        if (answered) return "answered"
        val code = call.details?.disconnectCause?.code
        return when (code) {
            android.telecom.DisconnectCause.MISSED -> "missed"
            android.telecom.DisconnectCause.REJECTED -> "rejected"
            android.telecom.DisconnectCause.BUSY -> "busy"
            android.telecom.DisconnectCause.ERROR -> "failed"
            else -> if (direction == "inbound") "missed" else "no_answer"
        }
    }
}
