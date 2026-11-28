package com.dakini.caller.data.recordings

import com.dakini.caller.BuildConfig
import com.dakini.caller.core.database.dao.RecordingMetadataDao
import com.dakini.caller.core.database.dao.TranscriptMetadataDao
import com.dakini.caller.core.database.entity.RecordingMetadataEntity
import com.dakini.caller.core.database.entity.TranscriptMetadataEntity
import com.dakini.caller.core.datastore.SessionStore
import com.dakini.caller.core.network.DakiniApiService
import kotlinx.coroutines.flow.Flow
import javax.inject.Inject
import javax.inject.Singleton

@Singleton
class RecordingsMetadataRepository @Inject constructor(
    private val recordingMetadataDao: RecordingMetadataDao,
    private val apiService: DakiniApiService,
    private val sessionStore: SessionStore,
) {
    fun observeAll(): Flow<List<RecordingMetadataEntity>> = recordingMetadataDao.observeAll()

    suspend fun refreshFromBackend(): Int {
        val token = sessionStore.getAccessToken()
        if (token.isNullOrBlank()) return 0
        val remote = apiService.listRecordings(limit = 100)
        val now = System.currentTimeMillis()
        remote.forEach { r ->
            recordingMetadataDao.upsert(
                RecordingMetadataEntity(
                    id = r.id,
                    callId = r.callId,
                    mimeType = r.mimeType,
                    fileSizeBytes = r.fileSizeBytes,
                    durationSeconds = r.durationSeconds,
                    sha256Checksum = r.sha256Checksum,
                    captureMode = r.captureMode,
                    consentConfirmed = r.consentConfirmed,
                    uploadStatus = r.uploadStatus,
                    serverRecordingId = r.id,
                    createdAtEpochMs = now,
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
    private val sessionStore: SessionStore,
) {
    fun observeAll(): Flow<List<TranscriptMetadataEntity>> = transcriptMetadataDao.observeAll()

    suspend fun refreshFromBackend(query: String? = null): Int {
        val token = sessionStore.getAccessToken()
        if (token.isNullOrBlank()) return 0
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
