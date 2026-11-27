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
import kotlinx.coroutines.flow.first
import kotlinx.serialization.encodeToString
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
    private var recorder: MediaRecorder? = null
    private var activeRecordingCallId: String? = null
    private var activeOutputFile: File? = null
    private var activeCaptureMode: String = "unsupported"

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

    suspend fun startCaptureIfPermitted(callId: String): String {
        val mode = evaluateCaptureMode()
        if (mode != "system_two_way" && mode != "uplink_only") {
            return mode
        }

        val micGranted = ContextCompat.checkSelfPermission(
            context,
            Manifest.permission.RECORD_AUDIO,
        ) == PackageManager.PERMISSION_GRANTED
        if (!micGranted) {
            return "unsupported"
        }

        val dir = File(context.filesDir, "recordings").apply { mkdirs() }
        val outFile = File(dir, "$callId.m4a")
        val audioSource = if (mode == "system_two_way") {
            MediaRecorder.AudioSource.VOICE_CALL
        } else {
            MediaRecorder.AudioSource.MIC
        }

        return runCatching {
            val mr = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
                MediaRecorder(context)
            } else {
                @Suppress("DEPRECATION")
                MediaRecorder()
            }
            mr.setAudioSource(audioSource)
            mr.setOutputFormat(MediaRecorder.OutputFormat.MPEG_4)
            mr.setAudioEncoder(MediaRecorder.AudioEncoder.AAC)
            mr.setAudioEncodingBitRate(64_000)
            mr.setAudioSamplingRate(16_000)
            mr.setOutputFile(outFile.absolutePath)
            mr.prepare()
            mr.start()

            recorder = mr
            activeRecordingCallId = callId
            activeOutputFile = outFile
            activeCaptureMode = mode
            mode
        }.getOrElse {
            runCatching { outFile.delete() }
            recorder = null
            activeRecordingCallId = null
            activeOutputFile = null
            "failed"
        }
    }

    suspend fun stopAndQueueIfCaptured(callId: String, durationSeconds: Int): RecordingMetadataEntity? {
        if (activeRecordingCallId != callId) return null
        val mr = recorder
        val file = activeOutputFile
        val mode = activeCaptureMode

        recorder = null
        activeRecordingCallId = null
        activeOutputFile = null
        activeCaptureMode = "unsupported"

        runCatching {
            mr?.stop()
            mr?.reset()
            mr?.release()
        }

        if (file == null || !file.exists() || file.length() <= 0L) {
            return null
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
            durationSeconds = durationSeconds,
            sha256Checksum = sha256,
            captureMode = mode,
            consentConfirmed = true,
            uploadStatus = "PENDING",
            createdAtEpochMs = now,
            updatedAtEpochMs = now,
        )
        recordingMetadataDao.upsert(entity)
        return entity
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
}
