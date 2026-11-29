package com.dakini.caller.telecom

import android.Manifest
import android.content.Context
import android.content.pm.PackageManager
import android.os.Build
import androidx.core.content.ContextCompat
import com.dakini.caller.domain.models.RecordingCapabilityState
import dagger.hilt.android.qualifiers.ApplicationContext
import javax.inject.Inject
import javax.inject.Singleton

interface RecordingCapabilityChecker {
    fun inspectCapability(): RecordingCapabilityReport
}

/**
 * Honest runtime recording capability detector.
 * Never attempts Accessibility workarounds or privileged permission spoofing.
 * Ordinary third-party apps on Android 10+ cannot hold CAPTURE_AUDIO_OUTPUT,
 * so they can lawfully perform uplink-only employee microphone capture when
 * RECORD_AUDIO is granted and permitted by org policy & consent.
 */
@Singleton
class AndroidRecordingCapabilityChecker @Inject constructor(
    @ApplicationContext private val context: Context,
) : RecordingCapabilityChecker {

    override fun inspectCapability(): RecordingCapabilityReport {
        val hasPrivilegedCapture = ContextCompat.checkSelfPermission(
            context,
            "android.permission.CAPTURE_AUDIO_OUTPUT",
        ) == PackageManager.PERMISSION_GRANTED

        val hasMicPermission = ContextCompat.checkSelfPermission(
            context,
            Manifest.permission.RECORD_AUDIO,
        ) == PackageManager.PERMISSION_GRANTED

        val state = when {
            hasPrivilegedCapture -> RecordingCapabilityState.SYSTEM_TWO_WAY_SUPPORTED
            hasMicPermission -> RecordingCapabilityState.UPLINK_ONLY_SUPPORTED
            else -> RecordingCapabilityState.UNSUPPORTED
        }

        val explanation = when (state) {
            RecordingCapabilityState.SYSTEM_TWO_WAY_SUPPORTED ->
                "Privileged system audio capture permission detected. Two-way PSTN capture via VOICE_CALL is supported when org policy and consent are enabled."
            RecordingCapabilityState.UPLINK_ONLY_SUPPORTED ->
                "Employee Mic Only (Remote Caller Audio Restricted by Android ${Build.VERSION.RELEASE}). Standard apps cannot hold CAPTURE_AUDIO_OUTPUT for two-way PSTN audio; local microphone capture runs when org policy and consent are enabled."
            RecordingCapabilityState.UNSUPPORTED ->
                "Two-way cellular call recording is restricted on Android ${Build.VERSION.RELEASE} for standard apps (CAPTURE_AUDIO_OUTPUT is reserved for system/OEM packages). Grant Microphone (RECORD_AUDIO) permission to enable lawful Employee Mic Only (uplink) recording."
        }

        return RecordingCapabilityReport(
            state = state,
            androidApiLevel = Build.VERSION.SDK_INT,
            manufacturer = Build.MANUFACTURER,
            model = Build.MODEL,
            explanation = explanation,
        )
    }
}
