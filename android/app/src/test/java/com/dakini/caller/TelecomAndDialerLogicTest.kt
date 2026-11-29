package com.dakini.caller

import android.Manifest
import android.app.Application
import android.content.Context
import android.telecom.PhoneAccountHandle
import androidx.test.core.app.ApplicationProvider
import com.dakini.caller.core.common.AppDispatchers
import com.dakini.caller.core.database.dao.CallLogDao
import com.dakini.caller.core.database.dao.RecordingMetadataDao
import com.dakini.caller.core.network.DakiniApiService
import com.dakini.caller.core.database.entity.CallLogEntity
import com.dakini.caller.core.database.entity.PendingSyncEntity
import com.dakini.caller.core.database.entity.RecordingMetadataEntity
import com.dakini.caller.domain.models.AuthSessionState
import com.dakini.caller.domain.models.BootstrapConfig
import com.dakini.caller.domain.models.RecordingCapabilityState
import com.dakini.caller.domain.models.SyncStatus
import com.dakini.caller.domain.repositories.AppConfigRepository
import com.dakini.caller.domain.repositories.AuthRepository
import com.dakini.caller.domain.repositories.CallHistoryRepository
import com.dakini.caller.domain.repositories.SyncQueueRepository
import com.dakini.caller.features.dialer.DialerValidator
import com.dakini.caller.telecom.AndroidCallPermissionManager
import com.dakini.caller.telecom.AndroidRecordingCapabilityChecker
import com.dakini.caller.telecom.CallLifecycleSyncCoordinator
import com.dakini.caller.telecom.CallUiState
import com.dakini.caller.telecom.DefaultSimSelectionManager
import com.dakini.caller.telecom.NativeTelecomController
import com.dakini.caller.telecom.PhoneAccountInfo
import com.dakini.caller.telecom.PhoneAccountRepository
import com.dakini.caller.telecom.RecordingCaptureManager
import com.dakini.caller.telecom.SimSlotInfo
import com.dakini.caller.telecom.TelecomCallBus
import kotlinx.coroutines.CoroutineDispatcher
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.flowOf
import kotlinx.coroutines.test.StandardTestDispatcher
import kotlinx.coroutines.test.runTest
import kotlinx.serialization.json.Json
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows
import org.robolectric.annotation.Config

@OptIn(ExperimentalCoroutinesApi::class)
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
class TelecomAndDialerLogicTest {

    @Test
    fun `dialer validator validates cellular phone numbers`() {
        assertTrue(DialerValidator.isDialable("+919876543210"))
        assertTrue(DialerValidator.isDialable("*123#"))
        assertFalse(DialerValidator.isDialable(""))
        assertFalse(DialerValidator.isDialable("12"))
        assertFalse(DialerValidator.isDialable("abc"))
    }

    @Test
    fun `sim selection manager discovers and switches between dual sims`() = runTest {
        val fakeRepo = object : PhoneAccountRepository {
            override suspend fun discoverSimSlots() = listOf(
                SimSlotInfo(1, 10, "Work SIM", "Airtel", "acct-1"),
                SimSlotInfo(2, 11, "Personal SIM", "Jio", "acct-2"),
            )
            override suspend fun listCallCapablePhoneAccounts() = emptyList<PhoneAccountInfo>()
            override suspend fun resolveHandleForSlot(slotIndex: Int?): PhoneAccountHandle? = null
        }

        val simManager = DefaultSimSelectionManager(fakeRepo)
        simManager.refreshSims()
        assertEquals(2, simManager.availableSims.value.size)
        assertEquals(1, simManager.selectedSimSlot.value)

        simManager.selectSimSlot(2)
        assertEquals(2, simManager.selectedSimSlot.value)
    }

    @Test
    fun `recording capability checker and capture manager refuse fake capture when unsupported`() = runTest {
        val context = ApplicationProvider.getApplicationContext<Context>()
        val checker = AndroidRecordingCapabilityChecker(context)
        val report = checker.inspectCapability()
        assertEquals(RecordingCapabilityState.UNSUPPORTED, report.state)
        assertTrue(report.explanation.contains("CAPTURE_AUDIO_OUTPUT"))

        val sessionStore = InMemorySessionStore()
        sessionStore.setConsentNoticeAccepted(true)
        sessionStore.saveBootstrapConfig(
            BootstrapConfig(
                organisationId = "org-1",
                configVersion = 1,
                featureFlags = emptyMap(),
                enabledModules = listOf("dialer"),
                recordingEnabled = true,
                transcriptionEnabled = false,
                campaignsEnabled = true,
                minAndroidVersion = "1.0.0",
                maintenanceMode = false,
            ),
        )
        val appConfigRepo = object : AppConfigRepository {
            override suspend fun refreshBootstrapConfig(): BootstrapConfig = error("unused")
            override fun observeBootstrapConfig() = sessionStore.observeBootstrapConfig()
        }
        val recDao = object : RecordingMetadataDao {
            override fun observeAll() = flowOf(emptyList<RecordingMetadataEntity>())
            override suspend fun upsert(entity: RecordingMetadataEntity) = Unit
            override suspend fun clearAll() = Unit
        }
        val syncRepo = object : SyncQueueRepository {
            override fun observePendingCount() = flowOf(0)
            override fun observeQueueItems() = flowOf(emptyList<PendingSyncEntity>())
            override suspend fun enqueue(entityType: String, entityId: String, payloadJson: String) =
                PendingSyncEntity("1", entityType, entityId, "k", payloadJson, SyncStatus.PENDING.name, 0, 0L, null, 0L, 0L)
            override suspend fun scheduleImmediateSync() = Unit
        }

        val manager = RecordingCaptureManager(
            context = context,
            capabilityChecker = checker,
            appConfigRepository = appConfigRepo,
            sessionStore = sessionStore,
            recordingMetadataDao = recDao,
            syncQueueRepository = syncRepo,
            json = Json,
        )
        assertEquals("unsupported", manager.startCaptureIfPermitted("call-1"))
        assertNull(manager.stopAndQueueIfCaptured("call-1", 15))
    }

    @Test
    fun `recording capability reports uplink only when RECORD_AUDIO is granted and enforces policy and consent`() = runTest {
        val app = ApplicationProvider.getApplicationContext<Application>()
        Shadows.shadowOf(app).grantPermissions(Manifest.permission.RECORD_AUDIO)

        val checker = AndroidRecordingCapabilityChecker(app)
        val report = checker.inspectCapability()
        assertEquals(RecordingCapabilityState.UPLINK_ONLY_SUPPORTED, report.state)
        assertTrue(report.explanation.contains("Employee Mic Only"))

        val sessionStore = InMemorySessionStore()
        val appConfigRepo = object : AppConfigRepository {
            override suspend fun refreshBootstrapConfig(): BootstrapConfig = error("unused")
            override fun observeBootstrapConfig() = sessionStore.observeBootstrapConfig()
        }
        val recDao = object : RecordingMetadataDao {
            override fun observeAll() = flowOf(emptyList<RecordingMetadataEntity>())
            override suspend fun upsert(entity: RecordingMetadataEntity) = Unit
            override suspend fun clearAll() = Unit
        }
        val syncRepo = object : SyncQueueRepository {
            override fun observePendingCount() = flowOf(0)
            override fun observeQueueItems() = flowOf(emptyList<PendingSyncEntity>())
            override suspend fun enqueue(entityType: String, entityId: String, payloadJson: String) =
                PendingSyncEntity("1", entityType, entityId, "k", payloadJson, SyncStatus.PENDING.name, 0, 0L, null, 0L, 0L)
            override suspend fun scheduleImmediateSync() = Unit
        }

        val manager = RecordingCaptureManager(
            context = app,
            capabilityChecker = checker,
            appConfigRepository = appConfigRepo,
            sessionStore = sessionStore,
            recordingMetadataDao = recDao,
            syncQueueRepository = syncRepo,
            json = Json,
        )

        assertEquals("disabled", manager.evaluateCaptureMode())

        sessionStore.saveBootstrapConfig(
            BootstrapConfig(
                organisationId = "org-1",
                configVersion = 1,
                featureFlags = emptyMap(),
                enabledModules = listOf("dialer"),
                recordingEnabled = true,
                transcriptionEnabled = false,
                campaignsEnabled = true,
                minAndroidVersion = "1.0.0",
                maintenanceMode = false,
            ),
        )
        assertEquals("consent_required", manager.evaluateCaptureMode())

        sessionStore.setConsentNoticeAccepted(true)
        assertEquals("uplink_only", manager.evaluateCaptureMode())
    }

    @Test
    fun `native telecom controller enforces missing calling permissions safely`() = runTest {
        val context = ApplicationProvider.getApplicationContext<Context>()
        val permManager = AndroidCallPermissionManager(context)
        assertFalse(permManager.hasCallingPermissions())
        assertEquals(2, permManager.missingCallingPermissions().size)

        val phoneAccountRepo = object : PhoneAccountRepository {
            override suspend fun discoverSimSlots() = emptyList<SimSlotInfo>()
            override suspend fun listCallCapablePhoneAccounts() = emptyList<PhoneAccountInfo>()
            override suspend fun resolveHandleForSlot(slotIndex: Int?): PhoneAccountHandle? = null
        }
        val dispatcher = StandardTestDispatcher(testScheduler)
        val dispatchers = object : AppDispatchers {
            override val io: CoroutineDispatcher = dispatcher
            override val default: CoroutineDispatcher = dispatcher
            override val main: CoroutineDispatcher = dispatcher
        }
        val bus = TelecomCallBus()
        val authRepo = object : AuthRepository {
            override val sessionState: StateFlow<AuthSessionState> =
                MutableStateFlow(AuthSessionState.Unauthenticated())
            override val isSupabaseConfigured = false
            override val isDevAuthModeEnabled = true
            override suspend fun restoreSession() = Unit
            override suspend fun signInWithEmailPassword(email: String, password: String) = sessionState.value
            override suspend fun signInWithDevBearerToken(bearerToken: String) = sessionState.value
            override suspend fun signOut() = Unit
        }
        val historyRepo = object : CallHistoryRepository {
            override fun observeCallHistory() = flowOf(emptyList<CallLogEntity>())
            override suspend fun upsertCallLog(entity: CallLogEntity) = Unit
            override suspend fun syncFromBackend() = 0
        }
        val syncRepo = object : SyncQueueRepository {
            override fun observePendingCount() = flowOf(0)
            override fun observeQueueItems() = flowOf(emptyList<PendingSyncEntity>())
            override suspend fun enqueue(entityType: String, entityId: String, payloadJson: String) =
                PendingSyncEntity("1", entityType, entityId, "k", payloadJson, SyncStatus.PENDING.name, 0, 0L, null, 0L, 0L)
            override suspend fun scheduleImmediateSync() = Unit
        }
        val captureMgr = RecordingCaptureManager(
            context,
            AndroidRecordingCapabilityChecker(context),
            object : AppConfigRepository {
                override suspend fun refreshBootstrapConfig() = error("unused")
                override fun observeBootstrapConfig() = flowOf(null)
            },
            InMemorySessionStore(),
            object : RecordingMetadataDao {
                override fun observeAll() = flowOf(emptyList<RecordingMetadataEntity>())
                override suspend fun upsert(entity: RecordingMetadataEntity) = Unit
                override suspend fun clearAll() = Unit
            },
            syncRepo,
            Json,
        )
        val apiStub = java.lang.reflect.Proxy.newProxyInstance(
            DakiniApiService::class.java.classLoader,
            arrayOf(DakiniApiService::class.java),
        ) { _, _, _ -> throw UnsupportedOperationException("Unused in offline test") } as DakiniApiService
        val coordinator = CallLifecycleSyncCoordinator(
            bus, authRepo, historyRepo, syncRepo, captureMgr, apiStub, dispatchers, Json,
        )

        val controller = NativeTelecomController(
            context = context,
            phoneAccountRepository = phoneAccountRepo,
            callPermissionManager = permManager,
            callBus = bus,
            callRecorder = coordinator,
        )
        val state = controller.placeCellularCall("+919876543210", 1)
        assertTrue(state is CallUiState.Disconnected)
    }
}
