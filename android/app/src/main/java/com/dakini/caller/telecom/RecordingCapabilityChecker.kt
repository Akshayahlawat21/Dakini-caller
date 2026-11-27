package com.dakini.caller.telecom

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
 * Ordinary third-party apps on Android 10+ cannot hold CAPTURE_AUDIO_OUTPUT.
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

        val state = if (hasPrivilegedCapture) {
            RecordingCapabilityState.SYSTEM_TWO_WAY_SUPPORTED
        } else {
            RecordingCapabilityState.UNSUPPORTED
        }

        val explanation = when (state) {
            RecordingCapabilityState.SYSTEM_TWO_WAY_SUPPORTED ->
                "Privileged system audio capture permission detected. Two-way capture will be verified in Phase 6."
            RecordingCapabilityState.UPLINK_ONLY_SUPPORTED ->
                "Only local employee microphone capture may be available; remote caller audio is restricted by Android."
            RecordingCapabilityState.UNSUPPORTED ->
                "Two-way cellular call recording is restricted on Android ${Build.VERSION.RELEASE} for standard apps (CAPTURE_AUDIO_OUTPUT is reserved for system/OEM packages). Dakini Caller never simulates or fakes call recording."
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
