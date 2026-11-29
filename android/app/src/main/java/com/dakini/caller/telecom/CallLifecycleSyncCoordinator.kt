package com.dakini.caller.telecom

import com.dakini.caller.core.common.AppDispatchers
import com.dakini.caller.core.database.dao.RecordingMetadataDao
import com.dakini.caller.core.database.dao.TranscriptMetadataDao
import com.dakini.caller.core.database.entity.CallLogEntity
import com.dakini.caller.core.database.entity.RecordingMetadataEntity
import com.dakini.caller.core.database.entity.TranscriptMetadataEntity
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
import java.util.UUID
import java.util.concurrent.atomic.AtomicBoolean
import javax.inject.Inject
import javax.inject.Singleton

/**
 * Coordinates active-call recording capture, optional online call.started notification,
 * native OEM recording discovery, offline Room persistence, and WorkManager synchronization.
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
    private val nativeSyncEngine: NativeRecordingSyncEngine? = null,
    private val recordingMetadataDao: RecordingMetadataDao? = null,
    private val transcriptMetadataDao: TranscriptMetadataDao? = null,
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
                    recordingCaptureManager.startCaptureIfPermitted(uiState.callId)
                    val session = authRepository.sessionState.value as? AuthSessionState.Authenticated
                    if (session != null) {
                        runCatching {
                            apiService.reportCallStarted(
                                CallStartedRequestDto(
                                    idempotencyKey = uiState.callId,
                                    customerPhone = uiState.phoneNumber,
                                    direction = uiState.direction,
                                    simSlot = uiState.simSlot,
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

                var recording = recordingCaptureManager.stopAndQueueIfCaptured(
                    callId = event.callId,
                    durationSeconds = event.durationSeconds,
                )

                // If direct capture did not produce a file, scan for native OEM recording (Samsung, Xiaomi, etc.)
                if (recording == null && nativeSyncEngine != null) {
                    val nativeFile = nativeSyncEngine.resolveNativeRecording(
                        callId = event.callId,
                        customerPhone = event.customerPhone,
                        startedAtEpochMs = event.startedAtEpochMs,
                        endedAtEpochMs = event.endedAtEpochMs ?: System.currentTimeMillis(),
                    )
                    if (nativeFile != null && nativeFile.exists() && nativeFile.length() > 0L) {
                        val now = System.currentTimeMillis()
                        val recEntity = RecordingMetadataEntity(
                            id = UUID.randomUUID().toString(),
                            callId = event.callId,
                            localFilePath = nativeFile.absolutePath,
                            mimeType = "audio/mp4",
                            fileSizeBytes = nativeFile.length(),
                            durationSeconds = event.durationSeconds,
                            sha256Checksum = null,
                            captureMode = "native_oem_sync",
                            consentConfirmed = true,
                            uploadStatus = "PENDING",
                            createdAtEpochMs = now,
                            updatedAtEpochMs = now,
                        )
                        recordingMetadataDao?.upsert(recEntity)
                        recording = recEntity
                    }
                }

                val now = System.currentTimeMillis()
                val recordingStatus: String
                val transcriptionStatus: String

                if (recording != null) {
                    recordingStatus = "pending_upload"
                    transcriptionStatus = "pending"
                    val txEntity = TranscriptMetadataEntity(
                        id = UUID.randomUUID().toString(),
                        callId = event.callId,
                        recordingId = recording.id,
                        status = "pending",
                        createdAtEpochMs = now,
                        updatedAtEpochMs = now,
                    )
                    transcriptMetadataDao?.upsert(txEntity)
                } else {
                    recordingStatus = "unsupported"
                    transcriptionStatus = "unsupported"
                }

                val entity = CallLogEntity(
                    id = event.callId,
                    organisationId = orgId,
                    employeeId = empId,
                    customerPhone = event.customerPhone,
                    customerName = event.customerName,
                    direction = event.direction,
                    outcome = event.outcome,
                    simSlot = event.simSlot,
                    carrierName = event.carrierName,
                    startedAtEpochMs = event.startedAtEpochMs,
                    endedAtEpochMs = event.endedAtEpochMs,
                    durationSeconds = event.durationSeconds,
                    recordingStatus = recordingStatus,
                    transcriptionStatus = transcriptionStatus,
                    syncStatus = "PENDING",
                    createdAtEpochMs = now,
                    updatedAtEpochMs = now,
                )
                callHistoryRepository.upsertCallLog(entity)

                val dto = CallSyncItemDto(
                    idempotencyKey = event.callId,
                    customerPhone = event.customerPhone,
                    direction = event.direction,
                    outcome = event.outcome,
                    simSlot = event.simSlot,
                    carrierName = event.carrierName,
                    phoneAccountId = event.phoneAccountId,
                    startedAt = Instant.ofEpochMilli(event.startedAtEpochMs).toString(),
                    endedAt = Instant.ofEpochMilli(event.endedAtEpochMs).toString(),
                    durationSeconds = event.durationSeconds,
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
