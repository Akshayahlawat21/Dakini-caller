package com.dakini.caller.core.database.dao

import androidx.room.Dao
import androidx.room.Insert
import androidx.room.OnConflictStrategy
import androidx.room.Query
import com.dakini.caller.core.database.entity.CallLogEntity
import com.dakini.caller.core.database.entity.ContactEntity
import com.dakini.caller.core.database.entity.PendingSyncEntity
import com.dakini.caller.core.database.entity.RecordingMetadataEntity
import com.dakini.caller.core.database.entity.RegisteredDeviceEntity
import com.dakini.caller.core.database.entity.TranscriptMetadataEntity
import kotlinx.coroutines.flow.Flow

@Dao
interface CallLogDao {
    @Query("SELECT * FROM call_logs ORDER BY started_at_epoch_ms DESC")
    fun observeAll(): Flow<List<CallLogEntity>>

    @Query("SELECT * FROM call_logs WHERE id = :id LIMIT 1")
    suspend fun getById(id: String): CallLogEntity?

    @Query("SELECT * FROM call_logs WHERE server_call_id = :serverCallId LIMIT 1")
    suspend fun getByServerCallId(serverCallId: String): CallLogEntity?

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun upsert(entity: CallLogEntity)

    @Query("DELETE FROM call_logs")
    suspend fun clearAll()
}

@Dao
interface ContactDao {
    @Query(
        "SELECT * FROM contacts " +
            "WHERE (:query = '' OR display_name LIKE '%' || :query || '%' OR phone_number LIKE '%' || :query || '%') " +
            "ORDER BY display_name ASC",
    )
    fun observeSearch(query: String): Flow<List<ContactEntity>>

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun upsertAll(items: List<ContactEntity>)

    @Query("DELETE FROM contacts")
    suspend fun clearAll()
}

@Dao
interface RecordingMetadataDao {
    @Query("SELECT * FROM recording_metadata ORDER BY created_at_epoch_ms DESC")
    fun observeAll(): Flow<List<RecordingMetadataEntity>>

    @Query("SELECT * FROM recording_metadata WHERE call_id = :callId LIMIT 1")
    suspend fun getByCallId(callId: String): RecordingMetadataEntity?

    @Query("SELECT * FROM recording_metadata WHERE server_recording_id = :serverRecordingId LIMIT 1")
    suspend fun getByServerRecordingId(serverRecordingId: String): RecordingMetadataEntity?

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun upsert(entity: RecordingMetadataEntity)

    @Query("DELETE FROM recording_metadata")
    suspend fun clearAll()
}

@Dao
interface TranscriptMetadataDao {
    @Query("SELECT * FROM transcript_metadata ORDER BY updated_at_epoch_ms DESC")
    fun observeAll(): Flow<List<TranscriptMetadataEntity>>

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun upsert(entity: TranscriptMetadataEntity)

    @Query("DELETE FROM transcript_metadata")
    suspend fun clearAll()
}

@Dao
interface PendingSyncDao {
    @Query("SELECT COUNT(*) FROM pending_sync_queue WHERE status IN ('PENDING', 'FAILED')")
    fun observePendingCount(): Flow<Int>

    @Query("SELECT * FROM pending_sync_queue ORDER BY created_at_epoch_ms ASC")
    fun observeAll(): Flow<List<PendingSyncEntity>>

    @Query(
        "SELECT * FROM pending_sync_queue " +
            "WHERE status IN ('PENDING', 'FAILED') AND next_attempt_at_epoch_ms <= :nowMs " +
            "ORDER BY created_at_epoch_ms ASC LIMIT :limit",
    )
    suspend fun claimDueItems(nowMs: Long, limit: Int = 25): List<PendingSyncEntity>

    @Query(
        "SELECT * FROM pending_sync_queue " +
            "WHERE status IN ('PENDING', 'FAILED') " +
            "ORDER BY created_at_epoch_ms ASC LIMIT :limit",
    )
    suspend fun claimAllPendingOrFailed(limit: Int = 50): List<PendingSyncEntity>

    @Insert(onConflict = OnConflictStrategy.IGNORE)
    suspend fun insertIfAbsent(entity: PendingSyncEntity): Long

    @Query(
        "UPDATE pending_sync_queue " +
            "SET status = :status, attempt_count = :attemptCount, next_attempt_at_epoch_ms = :nextAttemptAt, " +
            "last_error = :lastError, updated_at_epoch_ms = :updatedAt WHERE id = :id",
    )
    suspend fun updateAttempt(
        id: String,
        status: String,
        attemptCount: Int,
        nextAttemptAt: Long,
        lastError: String?,
        updatedAt: Long,
    )

    @Query("DELETE FROM pending_sync_queue")
    suspend fun clearAll()
}

@Dao
interface RegisteredDeviceDao {
    @Query("SELECT * FROM registered_device LIMIT 1")
    fun observeDevice(): Flow<RegisteredDeviceEntity?>

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun upsert(entity: RegisteredDeviceEntity)

    @Query("DELETE FROM registered_device")
    suspend fun clearAll()
}
