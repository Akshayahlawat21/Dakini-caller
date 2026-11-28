package com.dakini.caller.data.calls

import com.dakini.caller.core.database.dao.CallLogDao
import com.dakini.caller.core.database.entity.CallLogEntity
import com.dakini.caller.core.datastore.SessionStore
import com.dakini.caller.core.network.DakiniApiService
import com.dakini.caller.domain.repositories.CallHistoryRepository
import kotlinx.coroutines.flow.Flow
import java.time.Instant
import javax.inject.Inject
import javax.inject.Singleton

@Singleton
class CallHistoryRepositoryImpl @Inject constructor(
    private val callLogDao: CallLogDao,
    private val apiService: DakiniApiService,
    private val sessionStore: SessionStore,
) : CallHistoryRepository {

    override fun observeCallHistory(): Flow<List<CallLogEntity>> = callLogDao.observeAll()

    override suspend fun upsertCallLog(entity: CallLogEntity) {
        callLogDao.upsert(entity)
    }

    override suspend fun syncFromBackend(): Int {
        val token = sessionStore.getAccessToken()
        if (token.isNullOrBlank()) {
            return 0
        }
        val remoteCalls = apiService.listCalls(limit = 100)
        val now = System.currentTimeMillis()
        remoteCalls.forEach { dto ->
            val startedMs = runCatching { Instant.parse(dto.startedAt).toEpochMilli() }.getOrElse { now }
            val endedMs = dto.endedAt?.let { runCatching { Instant.parse(it).toEpochMilli() }.getOrNull() }
            callLogDao.upsert(
                CallLogEntity(
                    id = dto.idempotencyKey.ifBlank { dto.id },
                    organisationId = dto.organisationId,
                    employeeId = dto.employeeId,
                    customerPhone = dto.customerPhone,
                    customerName = dto.customerName,
                    direction = dto.direction,
                    outcome = dto.outcome,
                    simSlot = dto.simSlot,
                    carrierName = dto.carrierName,
                    startedAtEpochMs = startedMs,
                    endedAtEpochMs = endedMs,
                    durationSeconds = dto.durationSeconds,
                    recordingStatus = dto.recordingStatus,
                    transcriptionStatus = dto.transcriptionStatus,
                    syncStatus = "SYNCED",
                    serverCallId = dto.id,
                    createdAtEpochMs = now,
                    updatedAtEpochMs = now,
                ),
            )
        }
        return remoteCalls.size
    }
}
