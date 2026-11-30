package com.dakini.caller.domain.repositories

import com.dakini.caller.core.database.entity.CallLogEntity
import com.dakini.caller.core.database.entity.ContactEntity
import com.dakini.caller.core.database.entity.PendingSyncEntity
import com.dakini.caller.domain.models.AuthSessionState
import com.dakini.caller.domain.models.BootstrapConfig
import com.dakini.caller.domain.models.RegisteredDevice
import com.dakini.caller.domain.models.SyncFlushResult
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.StateFlow

interface AuthRepository {
    val sessionState: StateFlow<AuthSessionState>
    val isSupabaseConfigured: Boolean
    val isDevAuthModeEnabled: Boolean

    suspend fun restoreSession()
    suspend fun signInWithEmailPassword(email: String, password: String): AuthSessionState
    suspend fun signUpWithEmailPassword(email: String, password: String): AuthSessionState =
        signInWithEmailPassword(email, password)
    suspend fun signInWithDevBearerToken(bearerToken: String): AuthSessionState
    suspend fun signOut()
}

interface DeviceRepository {
    suspend fun registerCurrentDevice(): RegisteredDevice
    suspend fun refreshDeviceStatus(): RegisteredDevice?
    suspend fun sendHeartbeat(): RegisteredDevice?
    fun observeLocalDevice(): Flow<RegisteredDevice?>
}

interface AppConfigRepository {
    suspend fun refreshBootstrapConfig(): BootstrapConfig
    fun observeBootstrapConfig(): Flow<BootstrapConfig?>
}

interface CallHistoryRepository {
    fun observeCallHistory(): Flow<List<CallLogEntity>>
    suspend fun upsertCallLog(entity: CallLogEntity)
    suspend fun syncFromBackend(): Int
}

interface ContactsRepository {
    fun observeContacts(query: String): Flow<List<ContactEntity>>
    suspend fun syncDeviceContactsFromProvider(): Int
}

interface SyncQueueRepository {
    fun observePendingCount(): Flow<Int>
    fun observeQueueItems(): Flow<List<PendingSyncEntity>>
    suspend fun enqueue(
        entityType: String,
        entityId: String,
        payloadJson: String,
    ): PendingSyncEntity
    suspend fun scheduleImmediateSync()
    suspend fun flushPendingNow(): SyncFlushResult = SyncFlushResult(0, 0)
}
