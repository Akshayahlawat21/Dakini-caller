package com.dakini.caller.data.sync

import android.content.Context
import androidx.hilt.work.HiltWorker
import androidx.work.BackoffPolicy
import androidx.work.Constraints
import androidx.work.CoroutineWorker
import androidx.work.ExistingWorkPolicy
import androidx.work.NetworkType
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import com.dakini.caller.core.database.dao.CallLogDao
import com.dakini.caller.core.database.dao.PendingSyncDao
import com.dakini.caller.core.database.dao.RecordingMetadataDao
import com.dakini.caller.core.database.dao.TranscriptMetadataDao
import com.dakini.caller.core.database.entity.PendingSyncEntity
import com.dakini.caller.core.database.entity.TranscriptMetadataEntity
import com.dakini.caller.core.datastore.SessionStore
import com.dakini.caller.core.network.DakiniApiService
import com.dakini.caller.core.network.dto.CallSyncItemDto
import com.dakini.caller.core.network.dto.CallSyncRequestDto
import com.dakini.caller.core.network.dto.RecordingCompleteRequestDto
import com.dakini.caller.core.network.dto.RecordingInitRequestDto
import com.dakini.caller.domain.models.SyncStatus
import com.dakini.caller.domain.repositories.AppConfigRepository
import com.dakini.caller.domain.repositories.DeviceRepository
import com.dakini.caller.domain.repositories.SyncQueueRepository
import dagger.assisted.Assisted
import dagger.assisted.AssistedInject
import dagger.hilt.android.qualifiers.ApplicationContext
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.first
import kotlinx.serialization.json.Json
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.RequestBody.Companion.asRequestBody
import java.io.File
import java.util.UUID
import java.util.concurrent.TimeUnit
import javax.inject.Inject
import javax.inject.Singleton

fun interface SyncScheduler {
    fun enqueuePendingSync()
}

@Singleton
class WorkManagerSyncScheduler @Inject constructor(
    @ApplicationContext private val context: Context,
) : SyncScheduler {

    override fun enqueuePendingSync() {
        val constraints = Constraints.Builder()
            .setRequiredNetworkType(NetworkType.CONNECTED)
            .build()

        val request = OneTimeWorkRequestBuilder<DakiniSyncWorker>()
            .setConstraints(constraints)
            .setBackoffCriteria(BackoffPolicy.EXPONENTIAL, 30, TimeUnit.SECONDS)
            .build()

        WorkManager.getInstance(context).enqueueUniqueWork(
            UNIQUE_SYNC_WORK,
            ExistingWorkPolicy.KEEP,
            request,
        )
    }

    companion object {
        const val UNIQUE_SYNC_WORK = "dakini_pending_sync_work"
    }
}

@Singleton
class SyncQueueRepositoryImpl @Inject constructor(
    private val pendingSyncDao: PendingSyncDao,
    private val syncScheduler: SyncScheduler,
) : SyncQueueRepository {

    override fun observePendingCount(): Flow<Int> = pendingSyncDao.observePendingCount()

    override fun observeQueueItems(): Flow<List<PendingSyncEntity>> = pendingSyncDao.observeAll()

    override suspend fun enqueue(
        entityType: String,
        entityId: String,
        payloadJson: String,
    ): PendingSyncEntity {
        val now = System.currentTimeMillis()
        val idempotencyKey = "$entityType:$entityId"
        val item = PendingSyncEntity(
            id = UUID.randomUUID().toString(),
            entityType = entityType,
            entityId = entityId,
            idempotencyKey = idempotencyKey,
            payloadJson = payloadJson,
            status = SyncStatus.PENDING.name,
            attemptCount = 0,
            nextAttemptAtEpochMs = now,
            lastError = null,
            createdAtEpochMs = now,
            updatedAtEpochMs = now,
        )
        pendingSyncDao.insertIfAbsent(item)
        syncScheduler.enqueuePendingSync()
        return item
    }

    override suspend fun scheduleImmediateSync() {
        syncScheduler.enqueuePendingSync()
    }
}

@HiltWorker
class DakiniSyncWorker @AssistedInject constructor(
    @Assisted appContext: Context,
    @Assisted params: WorkerParameters,
    private val pendingSyncDao: PendingSyncDao,
    private val callLogDao: CallLogDao,
    private val recordingMetadataDao: RecordingMetadataDao,
    private val transcriptMetadataDao: TranscriptMetadataDao,
    private val sessionStore: SessionStore,
    private val deviceRepository: DeviceRepository,
    private val appConfigRepository: AppConfigRepository,
    private val apiService: DakiniApiService,
    private val json: Json,
) : CoroutineWorker(appContext, params) {

    override suspend fun doWork(): Result {
        val token = sessionStore.getAccessToken()
        if (token.isNullOrBlank()) {
            return Result.success()
        }

        runCatching {
            deviceRepository.sendHeartbeat()
            appConfigRepository.refreshBootstrapConfig()
        }

        val now = System.currentTimeMillis()
        val dueItems = pendingSyncDao.claimDueItems(nowMs = now)
        var anyFailed = false

        for (item in dueItems) {
            val nextAttemptCount = item.attemptCount + 1
            pendingSyncDao.updateAttempt(
                id = item.id,
                status = SyncStatus.IN_PROGRESS.name,
                attemptCount = nextAttemptCount,
                nextAttemptAt = now,
                lastError = null,
                updatedAt = now,
            )

            val outcome = runCatching {
                when (item.entityType) {
                    "device_heartbeat" -> deviceRepository.sendHeartbeat()
                    "config_refresh" -> appConfigRepository.refreshBootstrapConfig()
                    "call_log" -> syncCallLog(item.entityId, item.payloadJson)
                    "recording_upload" -> syncRecordingUpload(item.entityId)
                    "transcript_refresh" -> refreshTranscriptForCall(item.entityId)
                    else -> throw UnsupportedOperationException("Unknown sync entity: ${item.entityType}")
                }
            }

            if (outcome.isSuccess) {
                pendingSyncDao.updateAttempt(
                    id = item.id,
                    status = SyncStatus.SYNCED.name,
                    attemptCount = nextAttemptCount,
                    nextAttemptAt = now,
                    lastError = null,
                    updatedAt = System.currentTimeMillis(),
                )
            } else {
                anyFailed = true
                val err = outcome.exceptionOrNull()?.message ?: "Sync failed"
                val delayMs = (30_000L shl (nextAttemptCount.coerceAtMost(5) - 1))
                pendingSyncDao.updateAttempt(
                    id = item.id,
                    status = SyncStatus.FAILED.name,
                    attemptCount = nextAttemptCount,
                    nextAttemptAt = System.currentTimeMillis() + delayMs,
                    lastError = err,
                    updatedAt = System.currentTimeMillis(),
                )
            }
        }

        return if (anyFailed && runAttemptCount < 3) Result.retry() else Result.success()
    }

    private suspend fun syncCallLog(localCallId: String, payloadJson: String) {
        val dto = json.decodeFromString<CallSyncItemDto>(payloadJson)
        val deviceId = sessionStore.getRegisteredDeviceId()
        val resp = apiService.syncCalls(CallSyncRequestDto(deviceId = deviceId, calls = listOf(dto)))
        val serverCall = resp.calls.firstOrNull()
        val existing = callLogDao.observeAll().first().firstOrNull { it.id == localCallId }
        if (existing != null && serverCall != null) {
            callLogDao.upsert(
                existing.copy(
                    syncStatus = "SYNCED",
                    serverCallId = serverCall.id,
                    recordingStatus = serverCall.recordingStatus,
                    transcriptionStatus = serverCall.transcriptionStatus,
                    updatedAtEpochMs = System.currentTimeMillis(),
                ),
            )
        }
    }

    private suspend fun syncRecordingUpload(localCallId: String) {
        val rec = recordingMetadataDao.observeAll().first().firstOrNull { it.callId == localCallId }
            ?: return
        if (rec.captureMode == "unsupported" || !rec.consentConfirmed) {
            return
        }
        val audioFile = rec.localFilePath?.let { File(it) }
            ?: error("Missing local recording path for call $localCallId")
        if (!audioFile.exists() || audioFile.length() <= 0L) {
            error("Local recording file missing or empty")
        }

        // Resolve server_call_id from Room (sync call_log first if needed)
        val localCall = callLogDao.observeAll().first().firstOrNull { it.id == localCallId }
        val serverCallId = localCall?.serverCallId
            ?: error("Waiting for call_log sync before uploading recording for call $localCallId")

        val initResp = apiService.initRecordingUpload(
            RecordingInitRequestDto(
                callId = serverCallId,
                mimeType = rec.mimeType,
                extension = "m4a",
                captureMode = rec.captureMode,
                consentConfirmed = rec.consentConfirmed,
                fileSizeBytes = rec.fileSizeBytes,
                durationSeconds = rec.durationSeconds,
            ),
        )
        val serverRecId = initResp.recording.id
        apiService.uploadRecordingBytes(
            recordingId = serverRecId,
            body = audioFile.asRequestBody(rec.mimeType.toMediaType()),
        )
        val completed = apiService.completeRecordingUpload(
            recordingId = serverRecId,
            request = RecordingCompleteRequestDto(
                durationSeconds = rec.durationSeconds,
                sha256Checksum = rec.sha256Checksum,
            ),
        )
        recordingMetadataDao.upsert(
            rec.copy(
                uploadStatus = completed.uploadStatus,
                serverRecordingId = completed.id,
                updatedAtEpochMs = System.currentTimeMillis(),
            ),
        )
    }

    private suspend fun refreshTranscriptForCall(serverCallId: String) {
        val list = apiService.listTranscripts(callId = serverCallId, limit = 1)
        val tx = list.firstOrNull() ?: return
        val now = System.currentTimeMillis()
        transcriptMetadataDao.upsert(
            TranscriptMetadataEntity(
                id = tx.id,
                callId = tx.callId,
                recordingId = tx.recordingId,
                status = tx.status,
                language = tx.language,
                fullText = tx.fullText,
                serverTranscriptId = tx.id,
                lastError = tx.errorMessage,
                createdAtEpochMs = now,
                updatedAtEpochMs = now,
            ),
        )
    }
}
