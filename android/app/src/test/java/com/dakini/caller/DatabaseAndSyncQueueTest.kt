package com.dakini.caller

import android.content.Context
import androidx.room.Room
import androidx.test.core.app.ApplicationProvider
import com.dakini.caller.core.database.DakiniDatabase
import com.dakini.caller.core.database.entity.CallLogEntity
import com.dakini.caller.core.database.entity.ContactEntity
import com.dakini.caller.data.sync.SyncQueueRepositoryImpl
import com.dakini.caller.data.sync.SyncScheduler
import com.dakini.caller.domain.models.SyncStatus
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.test.runTest
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
class DatabaseAndSyncQueueTest {

    private lateinit var db: DakiniDatabase

    @Before
    fun setUp() {
        val context = ApplicationProvider.getApplicationContext<Context>()
        db = Room.inMemoryDatabaseBuilder(context, DakiniDatabase::class.java)
            .allowMainThreadQueries()
            .build()
    }

    @After
    fun tearDown() {
        db.close()
    }

    @Test
    fun `room persists call logs and searches contacts cleanly`() = runTest {
        val now = 1_700_000_000_000L
        db.callLogDao().upsert(
            CallLogEntity(
                id = "call-1",
                organisationId = "org-1",
                employeeId = "emp-1",
                customerPhone = "+919876543210",
                customerName = "Ravi Kumar",
                direction = "outgoing",
                outcome = "completed",
                simSlot = 1,
                startedAtEpochMs = now,
                durationSeconds = 95,
                createdAtEpochMs = now,
                updatedAtEpochMs = now,
            ),
        )
        val calls = db.callLogDao().observeAll().first()
        assertEquals(1, calls.size)
        assertEquals("+919876543210", calls.first().customerPhone)

        db.contactDao().upsertAll(
            listOf(
                ContactEntity("c1", "Anita Desai", "+919900112233", "+919900112233", createdAtEpochMs = now, updatedAtEpochMs = now),
                ContactEntity("c2", "Vikram Rao", "+919811223344", "+919811223344", createdAtEpochMs = now, updatedAtEpochMs = now),
            ),
        )
        val matched = db.contactDao().observeSearch("Anita").first()
        assertEquals(1, matched.size)
        assertEquals("Anita Desai", matched.first().displayName)
    }

    @Test
    fun `sync queue prevents duplicate idempotency keys and tracks retry attempts`() = runTest {
        var scheduledCalls = 0
        val fakeScheduler = SyncScheduler { scheduledCalls += 1 }
        val syncRepo = SyncQueueRepositoryImpl(db.pendingSyncDao(), fakeScheduler)

        syncRepo.enqueue("device_heartbeat", "dev-1", "{}")
        syncRepo.enqueue("device_heartbeat", "dev-1", "{}") // duplicate idempotency key

        val items = syncRepo.observeQueueItems().first()
        assertEquals(1, items.size)
        assertEquals(1, syncRepo.observePendingCount().first())
        assertEquals(2, scheduledCalls)

        val item = items.first()
        db.pendingSyncDao().updateAttempt(
            id = item.id,
            status = SyncStatus.SYNCED.name,
            attemptCount = 1,
            nextAttemptAt = item.nextAttemptAtEpochMs,
            lastError = null,
            updatedAt = System.currentTimeMillis(),
        )
        assertEquals(0, syncRepo.observePendingCount().first())
    }

    @Test
    fun `claimAllPendingOrFailed returns backed off failed items for manual sync`() = runTest {
        val fakeScheduler = SyncScheduler { }
        val syncRepo = SyncQueueRepositoryImpl(db.pendingSyncDao(), fakeScheduler)
        val item = syncRepo.enqueue("call_log", "call-99", "{}")

        val futureRetry = System.currentTimeMillis() + 60_000L
        db.pendingSyncDao().updateAttempt(
            id = item.id,
            status = SyncStatus.FAILED.name,
            attemptCount = 1,
            nextAttemptAt = futureRetry,
            lastError = "Offline",
            updatedAt = System.currentTimeMillis(),
        )

        assertEquals(0, db.pendingSyncDao().claimDueItems(System.currentTimeMillis()).size)
        assertEquals(1, db.pendingSyncDao().claimAllPendingOrFailed().size)
    }
}
