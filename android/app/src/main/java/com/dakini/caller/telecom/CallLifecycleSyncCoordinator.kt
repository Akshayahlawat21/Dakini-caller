package com.dakini.caller.telecom

import com.dakini.caller.core.common.AppDispatchers
import com.dakini.caller.core.database.entity.CallLogEntity
import com.dakini.caller.core.network.DakiniApiService
import com.dakini.caller.core.network.dto.CallStartedRequestDto
import com.dakini.caller.core.network.dto.CallSyncItemDto
import com.dakini.caller.domain.models.AuthSessionState
import com.dakini.caller.domain.repositories.AuthRepository
import com.dakini.caller.domain.repositories.CallHistoryRepository
import com.dakini.caller.domain.repositories.SyncQueueRepository
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.launch
import kotlinx.serialization.encodeToString
import kotlinx.serialization.json.Json
import java.time.Instant
import java.util.concurrent.atomic.AtomicBoolean
import javax.inject.Inject
import javax.inject.Singleton

/**
 * Coordinates active-call recording capture, optional online call.started notification,
 * offline Room persistence, and WorkManager synchronization.
 */
@Singleton
class CallLifecycleSyncCoordinator @Inject constructor(
    private val callBus: TelecomCallBus,
    private val authRepository: AuthRepository,
    private val callHistoryRepository: CallHistoryRepository,
    private val syncQueueRepository: SyncQueueRepository,
    private val recordingCaptureManager: RecordingCaptureManager,
    private val apiService: DakiniApiService,
    private val dispatchers: AppDispatchers,
    private val json: Json,
) {
    private val scope = CoroutineScope(dispatchers.io + SupervisorJob())
    private val started = AtomicBoolean(false)
    private var lastStartedCallId: String? = null

    fun startObserving() {
        if (!started.compareAndSet(false, true)) return

        scope.launch {
            callBus.callUiState.collect { uiState ->
                if (uiState is CallUiState.Active && uiState.callId != lastStartedCallId) {
                    lastStartedCallId = uiState.callId
                    val captureMode = recordingCaptureManager.startCaptureIfPermitted(uiState.callId)
                    callBus.updateCaptureMode(uiState.callId, captureMode)
                    val session = authRepository.sessionState.value as? AuthSessionState.Authenticated
                    if (session != null) {
                        runCatching {
                            apiService.reportCallStarted(
                                CallStartedRequestDto(
                                    idempotencyKey = uiState.callId,
                                    customerPhone = uiState.phoneNumber.ifBlank { "Unknown" }.take(32),
                                    direction = uiState.direction,
                                    simSlot = uiState.simSlot?.takeIf { it in 1..2 },
                                    startedAt = Instant.now().toString(),
                                    deviceId = session.device?.id,
                                ),
                            )
                        }
                    }
                }
            }
        }

        scope.launch {
            callBus.completedCalls.collect { event ->
                val session = authRepository.sessionState.value as? AuthSessionState.Authenticated
                val orgId = session?.employee?.organisationId ?: "offline-org"
                val empId = session?.employee?.employeeId ?: "offline-emp"

                val recording = recordingCaptureManager.stopAndQueueIfCaptured(
                    callId = event.callId,
                    durationSeconds = event.durationSeconds,
                )
                val lastMode = recordingCaptureManager.consumeLastModeForCall(event.callId)
                val recordingStatus = if (recording != null) {
                    "pending_upload"
                } else {
                    when (lastMode) {
                        "disabled" -> "disabled"
                        "failed" -> "failed"
                        else -> "unsupported"
                    }
                }
                val transcriptionStatus = if (recording != null) {
                    if (recordingCaptureManager.isTranscriptionEnabled()) "pending" else "disabled"
                } else {
                    when (recordingStatus) {
                        "disabled" -> "disabled"
                        "failed" -> "failed"
                        else -> "unsupported"
                    }
                }

                val safePhone = event.customerPhone.ifBlank { "Unknown" }.take(32)
                val safeSim = event.simSlot?.takeIf { it in 1..2 }
                val safeCarrier = event.carrierName?.take(100)
                val safeAccountId = event.phoneAccountId?.take(128)
                val safeDuration = event.durationSeconds.coerceIn(0, 86400)

                val now = System.currentTimeMillis()
                val entity = CallLogEntity(
                    id = event.callId,
                    organisationId = orgId,
                    employeeId = empId,
                    customerPhone = safePhone,
                    customerName = event.customerName,
                    direction = event.direction,
                    outcome = event.outcome,
                    simSlot = safeSim,
                    carrierName = safeCarrier,
                    startedAtEpochMs = event.startedAtEpochMs,
                    endedAtEpochMs = event.endedAtEpochMs,
                    durationSeconds = safeDuration,
                    recordingStatus = recordingStatus,
                    transcriptionStatus = transcriptionStatus,
                    syncStatus = "PENDING",
                    createdAtEpochMs = now,
                    updatedAtEpochMs = now,
                )
                callHistoryRepository.upsertCallLog(entity)

                val dto = CallSyncItemDto(
                    idempotencyKey = event.callId,
                    customerPhone = safePhone,
                    direction = event.direction,
                    outcome = event.outcome,
                    simSlot = safeSim,
                    carrierName = safeCarrier,
                    phoneAccountId = safeAccountId,
                    startedAt = Instant.ofEpochMilli(event.startedAtEpochMs).toString(),
                    endedAt = Instant.ofEpochMilli(event.endedAtEpochMs).toString(),
                    durationSeconds = safeDuration,
                    recordingStatus = recordingStatus,
                    transcriptionStatus = transcriptionStatus,
                    campaignId = event.campaignId,
                    deviceId = session?.device?.id,
                )
                syncQueueRepository.enqueue(
                    entityType = "call_log",
                    entityId = event.callId,
                    payloadJson = json.encodeToString(dto),
                )
                if (recording != null) {
                    syncQueueRepository.enqueue(
                        entityType = "recording_upload",
                        entityId = event.callId,
                        payloadJson = json.encodeToString(
                            mapOf("call_id" to event.callId, "recording_id" to recording.id),
                        ),
                    )
                }
            }
        }
    }
}
