package com.dakini.caller.data.recordings

import com.dakini.caller.BuildConfig
import com.dakini.caller.core.database.dao.CallLogDao
import com.dakini.caller.core.database.dao.RecordingMetadataDao
import com.dakini.caller.core.database.dao.TranscriptMetadataDao
import com.dakini.caller.core.database.entity.RecordingMetadataEntity
import com.dakini.caller.core.database.entity.TranscriptMetadataEntity
import com.dakini.caller.core.network.DakiniApiService
import kotlinx.coroutines.flow.Flow
import javax.inject.Inject
import javax.inject.Singleton

@Singleton
class RecordingsMetadataRepository @Inject constructor(
    private val recordingMetadataDao: RecordingMetadataDao,
    private val callLogDao: CallLogDao,
    private val apiService: DakiniApiService,
) {
    fun observeAll(): Flow<List<RecordingMetadataEntity>> = recordingMetadataDao.observeAll()

    suspend fun refreshFromBackend(): Int {
        val remote = apiService.listRecordings(limit = 100)
        val now = System.currentTimeMillis()
        remote.forEach { r ->
            val localCall = callLogDao.getByServerCallId(r.callId)
            val existing = recordingMetadataDao.getByServerRecordingId(r.id)
                ?: localCall?.let { recordingMetadataDao.getByCallId(it.id) }
                ?: recordingMetadataDao.getByCallId(r.callId)

            recordingMetadataDao.upsert(
                RecordingMetadataEntity(
                    id = existing?.id ?: r.id,
                    callId = existing?.callId ?: (localCall?.id ?: r.callId),
                    localFilePath = existing?.localFilePath,
                    mimeType = r.mimeType,
                    fileSizeBytes = r.fileSizeBytes,
                    durationSeconds = r.durationSeconds,
                    sha256Checksum = r.sha256Checksum,
                    captureMode = r.captureMode,
                    consentConfirmed = r.consentConfirmed,
                    uploadStatus = r.uploadStatus,
                    serverRecordingId = r.id,
                    lastError = null,
                    createdAtEpochMs = existing?.createdAtEpochMs ?: now,
                    updatedAtEpochMs = now,
                ),
            )
        }
        return remote.size
    }

    suspend fun fetchSignedPlaybackUrl(recordingId: String): String {
        val res = apiService.getPlaybackUrl(recordingId)
        val rel = res.playbackUrl
        if (rel.startsWith("http://") || rel.startsWith("https://")) return rel
        val baseRoot = BuildConfig.API_BASE_URL.substringBefore("/api/v1").trimEnd('/')
        return "$baseRoot$rel"
    }
}

@Singleton
class TranscriptsMetadataRepository @Inject constructor(
    private val transcriptMetadataDao: TranscriptMetadataDao,
    private val apiService: DakiniApiService,
) {
    fun observeAll(): Flow<List<TranscriptMetadataEntity>> = transcriptMetadataDao.observeAll()

    suspend fun refreshFromBackend(query: String? = null): Int {
        val remote = apiService.listTranscripts(query = query?.takeIf { it.isNotBlank() }, limit = 100)
        val now = System.currentTimeMillis()
        remote.forEach { t ->
            transcriptMetadataDao.upsert(
                TranscriptMetadataEntity(
                    id = t.id,
                    callId = t.callId,
                    recordingId = t.recordingId,
                    status = t.status,
                    language = t.language,
                    fullText = t.fullText,
                    serverTranscriptId = t.id,
                    lastError = t.errorMessage,
                    createdAtEpochMs = now,
                    updatedAtEpochMs = now,
                ),
            )
        }
        return remote.size
    }
}
