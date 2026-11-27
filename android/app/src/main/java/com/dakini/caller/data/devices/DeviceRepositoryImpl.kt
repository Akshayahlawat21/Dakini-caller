package com.dakini.caller.data.devices

import com.dakini.caller.core.common.AppDispatchers
import com.dakini.caller.core.common.DeviceMetadataProvider
import com.dakini.caller.core.database.dao.RegisteredDeviceDao
import com.dakini.caller.core.database.entity.RegisteredDeviceEntity
import com.dakini.caller.core.datastore.SessionStore
import com.dakini.caller.core.network.ApiErrorParser
import com.dakini.caller.core.network.DakiniApiService
import com.dakini.caller.core.network.dto.DeviceOutDto
import com.dakini.caller.core.network.dto.DeviceRegisterRequestDto
import com.dakini.caller.domain.models.DeviceRegistrationState
import com.dakini.caller.domain.models.RecordingCapabilityState
import com.dakini.caller.domain.models.RegisteredDevice
import com.dakini.caller.domain.repositories.DeviceRepository
import com.dakini.caller.telecom.RecordingCapabilityChecker
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.withContext
import kotlinx.serialization.json.Json
import javax.inject.Inject
import javax.inject.Singleton

@Singleton
class DeviceRepositoryImpl @Inject constructor(
    private val apiService: DakiniApiService,
    private val sessionStore: SessionStore,
    private val deviceDao: RegisteredDeviceDao,
    private val metadataProvider: DeviceMetadataProvider,
    private val recordingCapabilityChecker: RecordingCapabilityChecker,
    private val dispatchers: AppDispatchers,
    private val json: Json,
) : DeviceRepository {

    override suspend fun registerCurrentDevice(): RegisteredDevice = withContext(dispatchers.io) {
        try {
            val fingerprint = sessionStore.getOrCreateDeviceFingerprint()
            val meta = metadataProvider.snapshot()
            val capability = recordingCapabilityChecker.inspectCapability()
            val dto = apiService.registerDevice(
                DeviceRegisterRequestDto(
                    deviceFingerprint = fingerprint,
                    model = meta.model,
                    manufacturer = meta.manufacturer,
                    osVersion = meta.osVersion,
                    appVersion = meta.appVersion,
                    recordingCapability = capability.state.wireValue,
                ),
            )
            persistDevice(dto)
        } catch (ex: Throwable) {
            throw ApiErrorParser.toApiException(ex, json)
        }
    }

    override suspend fun refreshDeviceStatus(): RegisteredDevice? = withContext(dispatchers.io) {
        val deviceId = sessionStore.getRegisteredDeviceId() ?: return@withContext null
        try {
            val dto = apiService.getDevice(deviceId)
            persistDevice(dto)
        } catch (ex: Throwable) {
            throw ApiErrorParser.toApiException(ex, json)
        }
    }

    override suspend fun sendHeartbeat(): RegisteredDevice? = withContext(dispatchers.io) {
        val deviceId = sessionStore.getRegisteredDeviceId() ?: return@withContext null
        try {
            val dto = apiService.heartbeatDevice(deviceId)
            persistDevice(dto)
        } catch (ex: Throwable) {
            throw ApiErrorParser.toApiException(ex, json)
        }
    }

    override fun observeLocalDevice(): Flow<RegisteredDevice?> {
        return deviceDao.observeDevice().map { entity ->
            entity?.let {
                RegisteredDevice(
                    id = it.id,
                    organisationId = it.organisationId,
                    employeeId = it.employeeId,
                    deviceFingerprint = it.deviceFingerprint,
                    model = it.model,
                    manufacturer = it.manufacturer,
                    osVersion = it.osVersion,
                    appVersion = it.appVersion,
                    recordingCapability = RecordingCapabilityState.fromWire(it.recordingCapability),
                    status = parseDeviceStatus(it.status),
                    lastSeenAt = it.lastSeenAt,
                )
            }
        }
    }

    private suspend fun persistDevice(dto: DeviceOutDto): RegisteredDevice {
        sessionStore.setRegisteredDeviceId(dto.id)
        val now = System.currentTimeMillis()
        deviceDao.upsert(
            RegisteredDeviceEntity(
                id = dto.id,
                organisationId = dto.organisationId,
                employeeId = dto.employeeId,
                deviceFingerprint = dto.deviceFingerprint,
                model = dto.model,
                manufacturer = dto.manufacturer,
                osVersion = dto.osVersion,
                appVersion = dto.appVersion,
                recordingCapability = dto.recordingCapability,
                status = dto.status,
                lastSeenAt = dto.lastSeenAt,
                updatedAtEpochMs = now,
            ),
        )
        return RegisteredDevice(
            id = dto.id,
            organisationId = dto.organisationId,
            employeeId = dto.employeeId,
            deviceFingerprint = dto.deviceFingerprint,
            model = dto.model,
            manufacturer = dto.manufacturer,
            osVersion = dto.osVersion,
            appVersion = dto.appVersion,
            recordingCapability = RecordingCapabilityState.fromWire(dto.recordingCapability),
            status = parseDeviceStatus(dto.status),
            lastSeenAt = dto.lastSeenAt,
        )
    }

    private fun parseDeviceStatus(raw: String): DeviceRegistrationState {
        return when (raw.lowercase()) {
            "active" -> DeviceRegistrationState.ACTIVE
            "pending" -> DeviceRegistrationState.PENDING_APPROVAL
            "revoked" -> DeviceRegistrationState.REVOKED
            else -> DeviceRegistrationState.NOT_REGISTERED
        }
    }
}
