package com.dakini.caller.core.common

import android.os.Build
import com.dakini.caller.BuildConfig
import javax.inject.Inject
import javax.inject.Singleton

data class DeviceMetadataSnapshot(
    val model: String,
    val manufacturer: String,
    val osVersion: String,
    val appVersion: String,
)

interface DeviceMetadataProvider {
    fun snapshot(): DeviceMetadataSnapshot
}

/**
 * Collects only non-privileged hardware metadata required for device inventory.
 * Never accesses IMEI, IMSI, or hardware serial numbers.
 */
@Singleton
class AndroidDeviceMetadataProvider @Inject constructor() : DeviceMetadataProvider {
    override fun snapshot(): DeviceMetadataSnapshot = DeviceMetadataSnapshot(
        model = Build.MODEL.ifBlank { "Unknown" },
        manufacturer = Build.MANUFACTURER.ifBlank { "Unknown" },
        osVersion = Build.VERSION.RELEASE.ifBlank { Build.VERSION.SDK_INT.toString() },
        appVersion = BuildConfig.VERSION_NAME,
    )
}
