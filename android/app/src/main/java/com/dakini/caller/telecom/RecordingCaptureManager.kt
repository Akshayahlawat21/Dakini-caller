package com.dakini.caller.telecom

import android.Manifest
import android.content.Context
import android.content.pm.PackageManager
import android.media.MediaRecorder
import android.os.Build
import androidx.core.content.ContextCompat
import com.dakini.caller.core.database.dao.RecordingMetadataDao
import com.dakini.caller.core.database.entity.RecordingMetadataEntity
import com.dakini.caller.core.datastore.SessionStore
import com.dakini.caller.domain.models.RecordingCapabilityState
import com.dakini.caller.domain.repositories.AppConfigRepository
import com.dakini.caller.domain.repositories.SyncQueueRepository
import dagger.hilt.android.qualifiers.ApplicationContext
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.serialization.json.Json
import java.io.File
import java.security.MessageDigest
import java.util.UUID
import javax.inject.Inject
import javax.inject.Singleton

/**
 * Policy-aware lawful recording manager.
 * Enforces:
 * 1) Organisation recording policy enabled in BootstrapConfig.
 * 2) Explicit employee/customer consent accepted.
 * 3) Honest device capability check (UNSUPPORTED devices never emit fake audio files).
 */
@Singleton
class RecordingCaptureManager @Inject constructor(
    @ApplicationContext private val context: Context,
    private val capabilityChecker: RecordingCapabilityChecker,
    private val appConfigRepository: AppConfigRepository,
    private val sessionStore: SessionStore,
    private val recordingMetadataDao: RecordingMetadataDao,
    private val syncQueueRepository: SyncQueueRepository,
    private val json: Json,
) {
    private val mutex = Mutex()
    private var recorder: MediaRecorder? = null
    private var activeRecordingCallId: String? = null
    private var activeOutputFile: File? = null
    private var activeCaptureMode: String = "unsupported"
    private val lastModesByCallId = LinkedHashMap<String, String>()

    @Volatile
    var lastFailureReason: String? = null
        private set

    suspend fun evaluateCaptureMode(): String {
        val cfg = appConfigRepository.observeBootstrapConfig().first()
        if (cfg?.recordingEnabled != true) return "disabled"

        val consentAccepted = sessionStore.observeConsentNoticeAccepted().first()
        if (!consentAccepted) return "consent_required"

        val report = capabilityChecker.inspectCapability()
        return when (report.state) {
            RecordingCapabilityState.SYSTEM_TWO_WAY_SUPPORTED -> "system_two_way"
            RecordingCapabilityState.UPLINK_ONLY_SUPPORTED -> "uplink_only"
            RecordingCapabilityState.UNSUPPORTED -> "unsupported"
        }
    }

    suspend fun isTranscriptionEnabled(): Boolean =
        appConfigRepository.observeBootstrapConfig().first()?.transcriptionEnabled == true

    suspend fun consumeLastModeForCall(callId: String): String = mutex.withLock {
        lastModesByCallId.remove(callId) ?: "unsupported"
    }

    private fun recordCallModeLocked(callId: String, mode: String) {
        if (lastModesByCallId.size >= 32) {
            val oldest = lastModesByCallId.keys.firstOrNull()
            if (oldest != null) lastModesByCallId.remove(oldest)
        }
        lastModesByCallId[callId] = mode
    }

    suspend fun startCaptureIfPermitted(callId: String): String = mutex.withLock {
        if (activeRecordingCallId == callId && recorder != null) {
            return@withLock activeCaptureMode
        }
        if (activeRecordingCallId != null && activeRecordingCallId != callId) {
            releaseActiveRecorderLocked(deleteFile = true)
        }

        val mode = evaluateCaptureMode()
        recordCallModeLocked(callId, mode)
        if (mode != "system_two_way" && mode != "uplink_only") {
            lastFailureReason = when (mode) {
                "disabled" -> "Call recording is disabled in organisation settings."
                "consent_required" -> "Recording consent policy must be accepted before capture."
                else -> capabilityChecker.inspectCapability().explanation
            }
            return@withLock mode
        }

        val micGranted = ContextCompat.checkSelfPermission(
            context,
            Manifest.permission.RECORD_AUDIO,
        ) == PackageManager.PERMISSION_GRANTED
        if (!micGranted) {
            recordCallModeLocked(callId, "unsupported")
            lastFailureReason = "Grant RECORD_AUDIO microphone permission to enable recording."
            return@withLock "unsupported"
        }

        val dir = File(context.filesDir, "recordings").apply { mkdirs() }
        val outFile = File(dir, "$callId.m4a")
        val sourceCandidates = if (mode == "system_two_way") {
            listOf(MediaRecorder.AudioSource.VOICE_CALL)
        } else {
            listOf(
                MediaRecorder.AudioSource.MIC,
                MediaRecorder.AudioSource.VOICE_RECOGNITION,
            )
        }

        var lastError: Throwable? = null
        for ((index, audioSource) in sourceCandidates.withIndex()) {
            if (index > 0) {
                delay(150L)
            }
            var mr: MediaRecorder? = null
            val started = runCatching {
                runCatching { outFile.delete() }
                val candidate = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
                    MediaRecorder(context)
                } else {
                    @Suppress("DEPRECATION")
                    MediaRecorder()
                }
                mr = candidate
                candidate.apply {
                    setAudioSource(audioSource)
                    setOutputFormat(MediaRecorder.OutputFormat.MPEG_4)
                    setAudioEncoder(MediaRecorder.AudioEncoder.AAC)
                    setAudioChannels(1)
                    setAudioEncodingBitRate(64_000)
                    setAudioSamplingRate(44_100)
                    setOutputFile(outFile.absolutePath)
                    prepare()
                    start()
                }
            }.onFailure { exc ->
                lastError = exc
                runCatching { mr?.reset() }
                runCatching { mr?.release() }
                runCatching { outFile.delete() }
            }

            if (started.isSuccess && mr != null) {
                recorder = mr
                activeRecordingCallId = callId
                activeOutputFile = outFile
                activeCaptureMode = mode
                lastFailureReason = null
                return@withLock mode
            }
        }

        recorder = null
        activeRecordingCallId = null
        activeOutputFile = null
        activeCaptureMode = "unsupported"
        lastFailureReason = lastError?.let { "${it.javaClass.simpleName}: ${it.message ?: "HAL denied capture"}" }
            ?: "Device audio HAL rejected microphone capture during call."
        recordCallModeLocked(callId, "failed")
        return@withLock "failed"
    }

    suspend fun stopAndQueueIfCaptured(callId: String, durationSeconds: Int): RecordingMetadataEntity? = mutex.withLock {
        if (activeRecordingCallId != callId) return@withLock null
        val mr = recorder
        val file = activeOutputFile
        val mode = activeCaptureMode

        recorder = null
        activeRecordingCallId = null
        activeOutputFile = null
        activeCaptureMode = "unsupported"

        val stoppedCleanly = runCatching {
            mr?.stop()
        }.onFailure { exc ->
            lastFailureReason = "${exc.javaClass.simpleName}: ${exc.message ?: "stop failed"}"
        }.isSuccess
        runCatching { mr?.reset() }
        runCatching { mr?.release() }

        if (!stoppedCleanly || file == null || !file.exists() || file.length() <= MIN_VALID_AUDIO_BYTES) {
            runCatching { file?.delete() }
            recordCallModeLocked(callId, "failed")
            if (lastFailureReason == null) {
                lastFailureReason = "Call ended before valid audio frames were captured."
            }
            return@withLock null
        }

        val sha256 = sha256File(file)
        val now = System.currentTimeMillis()
        val recId = UUID.randomUUID().toString()
        val entity = RecordingMetadataEntity(
            id = recId,
            callId = callId,
            localFilePath = file.absolutePath,
            mimeType = "audio/mp4",
            fileSizeBytes = file.length(),
            durationSeconds = durationSeconds.coerceAtLeast(1),
            sha256Checksum = sha256,
            captureMode = mode,
            consentConfirmed = true,
            uploadStatus = "PENDING",
            createdAtEpochMs = now,
            updatedAtEpochMs = now,
        )
        recordingMetadataDao.upsert(entity)
        return@withLock entity
    }

    private fun releaseActiveRecorderLocked(deleteFile: Boolean) {
        val mr = recorder
        val file = activeOutputFile
        recorder = null
        activeRecordingCallId = null
        activeOutputFile = null
        activeCaptureMode = "unsupported"
        runCatching { mr?.stop() }
        runCatching { mr?.reset() }
        runCatching { mr?.release() }
        if (deleteFile) {
            runCatching { file?.delete() }
        }
    }

    private fun sha256File(file: File): String {
        val digest = MessageDigest.getInstance("SHA-256")
        file.inputStream().use { input ->
            val buf = ByteArray(8192)
            while (true) {
                val read = input.read(buf)
                if (read <= 0) break
                digest.update(buf, 0, read)
            }
        }
        return digest.digest().joinToString("") { "%02x".format(it) }
    }

    companion object {
        private const val MIN_VALID_AUDIO_BYTES = 128L
    }
}
