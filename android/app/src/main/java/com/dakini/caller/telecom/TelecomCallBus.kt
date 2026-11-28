package com.dakini.caller.telecom

import android.content.Context
import android.telecom.Call
import android.telecom.CallAudioState
import android.telecom.TelecomManager
import android.telephony.SubscriptionManager
import dagger.hilt.android.qualifiers.ApplicationContext
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharedFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asSharedFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch
import java.util.UUID
import javax.inject.Inject
import javax.inject.Singleton

/**
 * Process-local bridge between Android's Telecom InCallService callbacks and ViewModels/UI.
 */
@Singleton
class TelecomCallBus @Inject constructor(
    @ApplicationContext private val context: Context? = null,
) {

    private val scope = CoroutineScope(Dispatchers.Main.immediate + SupervisorJob())
    private var preparingTimeoutJob: Job? = null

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

    fun markPreparing(phoneNumber: String, simSlot: Int?, timeoutMs: Long = 5000L) {
        _callUiState.value = CallUiState.Preparing(phoneNumber = phoneNumber, simSlot = simSlot)
        preparingTimeoutJob?.cancel()
        preparingTimeoutJob = scope.launch {
            delay(timeoutMs)
            if (_callUiState.value is CallUiState.Preparing) {
                _callUiState.value = CallUiState.Idle
            }
        }
    }

    fun onCallAttached(call: Call) {
        preparingTimeoutJob?.cancel()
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

        // If SIM slot was not resolved from outbound dial metadata (e.g. for incoming calls),
        // resolve it from the call's accountHandle
        if (activeSimSlot == null && context != null) {
            val handle = call.details?.accountHandle
            if (handle != null) {
                resolveInboundSimInfo(handle)
            }
        }

        createdEpochMs = System.currentTimeMillis()
        connectedEpochMs = 0L
        wasAnswered = state == Call.STATE_ACTIVE
        publishState(state)
    }

    private fun resolveInboundSimInfo(handle: android.telecom.PhoneAccountHandle) {
        if (context == null) return
        val subMgr = runCatching {
            context.getSystemService(Context.TELEPHONY_SUBSCRIPTION_SERVICE) as? SubscriptionManager
        }.getOrNull()
        val subs = runCatching { subMgr?.activeSubscriptionInfoList }.getOrNull().orEmpty()
        val matchedSub = subs.firstOrNull { sub ->
            sub.subscriptionId.toString() == handle.id ||
            handle.id.contains(sub.subscriptionId.toString()) ||
            runCatching { sub.iccId != null && handle.id.contains(sub.iccId) }.getOrDefault(false) ||
            handle.id.endsWith(sub.simSlotIndex.toString()) ||
            handle.id.contains("slot_${sub.simSlotIndex}", ignoreCase = true) ||
            handle.id.contains("sim${sub.simSlotIndex + 1}", ignoreCase = true)
        }
        if (matchedSub != null) {
            activeSimSlot = matchedSub.simSlotIndex + 1
            activeCarrierName = matchedSub.carrierName?.toString()?.ifBlank {
                matchedSub.displayName?.toString()?.ifBlank { "SIM ${matchedSub.simSlotIndex + 1}" }
            } ?: "SIM ${matchedSub.simSlotIndex + 1}"
            return
        }

        val telecomMgr = runCatching {
            context.getSystemService(Context.TELECOM_SERVICE) as? TelecomManager
        }.getOrNull()
        val handles = runCatching { telecomMgr?.callCapablePhoneAccounts }.getOrNull().orEmpty()
        val idx = handles.indexOfFirst { it.id == handle.id }
        if (idx >= 0) {
            activeSimSlot = idx + 1
            val acct = runCatching { telecomMgr?.getPhoneAccount(handle) }.getOrNull()
            activeCarrierName = acct?.label?.toString() ?: "SIM ${idx + 1}"
            return
        }

        // Fallback: If only one SIM is active on the phone, the inbound call is on that SIM
        if (subs.size == 1) {
            val soleSub = subs[0]
            activeSimSlot = soleSub.simSlotIndex + 1
            activeCarrierName = soleSub.carrierName?.toString()?.ifBlank {
                soleSub.displayName?.toString()?.ifBlank { "SIM ${soleSub.simSlotIndex + 1}" }
            } ?: "SIM 1"
            return
        }

        // Fallback: Default to SIM 1
        val digitInHandle = handle.id.filter { it.isDigit() }.toIntOrNull()
        if (digitInHandle != null && digitInHandle in 0..1) {
            activeSimSlot = digitInHandle + 1
        } else if (subs.isNotEmpty()) {
            activeSimSlot = subs[0].simSlotIndex + 1
            activeCarrierName = subs[0].carrierName?.toString() ?: "SIM 1"
        } else {
            activeSimSlot = 1
            activeCarrierName = "SIM 1"
        }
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
            _callUiState.value = current.copy(
                muted = mutedState,
                speakerOn = speakerState,
                durationSeconds = currentElapsedSeconds(),
            )
        }
    }

    fun onCallDetached(call: Call) {
        preparingTimeoutJob?.cancel()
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
            _callUiState.value = current.copy(
                muted = next,
                durationSeconds = currentElapsedSeconds(),
            )
        }
    }

    fun toggleSpeaker() {
        val next = !speakerState
        speakerState = next
        serviceActions?.toggleSpeaker(next)
        val current = _callUiState.value
        if (current is CallUiState.Active) {
            _callUiState.value = current.copy(
                speakerOn = next,
                durationSeconds = currentElapsedSeconds(),
            )
        }
    }

    fun playDtmf(digit: Char) {
        val call = activeCall ?: return
        call.playDtmfTone(digit)
        scope.launch {
            delay(200L)
            call.stopDtmfTone()
        }
    }

    fun resetToIdle() {
        preparingTimeoutJob?.cancel()
        if (activeCall == null) {
            _callUiState.value = CallUiState.Idle
        }
    }

    private fun currentElapsedSeconds(): Long {
        if (connectedEpochMs <= 0L) return 0L
        return ((System.currentTimeMillis() - connectedEpochMs) / 1000L).coerceAtLeast(0L)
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
                val elapsed = currentElapsedSeconds()
                _callUiState.value = CallUiState.Active(
                    callId = id,
                    phoneNumber = activePhoneNumber,
                    contactName = activeContactName,
                    simSlot = activeSimSlot,
                    muted = mutedState,
                    speakerOn = speakerState,
                    onHold = state == Call.STATE_HOLDING,
                    durationSeconds = elapsed,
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
