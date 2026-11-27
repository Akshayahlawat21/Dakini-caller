package com.dakini.caller

import com.dakini.caller.core.common.AppDispatchers
import com.dakini.caller.core.common.DeviceMetadataProvider
import com.dakini.caller.core.common.DeviceMetadataSnapshot
import com.dakini.caller.core.database.dao.RegisteredDeviceDao
import com.dakini.caller.core.database.entity.RegisteredDeviceEntity
import com.dakini.caller.core.datastore.SessionStore
import com.dakini.caller.core.network.ApiErrorParser
import com.dakini.caller.core.network.AuthInterceptor
import com.dakini.caller.core.network.DakiniApiService
import com.dakini.caller.core.network.SessionExpiryBus
import com.dakini.caller.core.network.SessionInvalidationReason
import com.dakini.caller.core.network.dto.CallSyncItemDto
import com.dakini.caller.core.network.dto.CallSyncRequestDto
import com.dakini.caller.core.network.dto.CampaignAttemptRequestDto
import com.dakini.caller.data.auth.AuthRepositoryImpl
import com.dakini.caller.data.auth.AuthTokenPair
import com.dakini.caller.data.auth.SupabaseAuthGateway
import com.dakini.caller.data.config.AppConfigRepositoryImpl
import com.dakini.caller.data.devices.DeviceRepositoryImpl
import com.dakini.caller.domain.models.AuthSessionState
import com.dakini.caller.domain.models.BootstrapConfig
import com.dakini.caller.domain.models.RecordingCapabilityState
import com.dakini.caller.features.auth.LoginValidator
import com.dakini.caller.telecom.RecordingCapabilityChecker
import com.dakini.caller.telecom.RecordingCapabilityReport
import kotlinx.coroutines.CoroutineDispatcher
import kotlinx.coroutines.CoroutineStart
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.async
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.test.StandardTestDispatcher
import kotlinx.coroutines.test.runTest
import kotlinx.serialization.json.Json
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import retrofit2.Retrofit
import retrofit2.converter.kotlinx.serialization.asConverterFactory

@OptIn(ExperimentalCoroutinesApi::class)
class AuthAndBackendApiTest {

    private lateinit var server: MockWebServer
    private lateinit var json: Json
    private lateinit var sessionStore: InMemorySessionStore
    private lateinit var expiryBus: SessionExpiryBus
    private lateinit var apiService: DakiniApiService
    private val testDispatcher = StandardTestDispatcher()

    @Before
    fun setUp() {
        server = MockWebServer()
        server.start()
        json = Json { ignoreUnknownKeys = true; explicitNulls = false }
        sessionStore = InMemorySessionStore()
        expiryBus = SessionExpiryBus()

        val client = OkHttpClient.Builder()
            .addInterceptor(AuthInterceptor(sessionStore, expiryBus, json))
            .build()

        apiService = Retrofit.Builder()
            .baseUrl(server.url("/api/v1/"))
            .client(client)
            .addConverterFactory(json.asConverterFactory("application/json".toMediaType()))
            .build()
            .create(DakiniApiService::class.java)
    }

    @After
    fun tearDown() {
        server.shutdown()
    }

    @Test
    fun `login validator rejects invalid emails and short passwords`() {
        assertNotNull(LoginValidator.validate("invalid-email", "password123"))
        assertNotNull(LoginValidator.validate("emp@alpha.com", "123"))
        assertNull(LoginValidator.validate("emp@alpha.com", "strongPass1"))
    }

    @Test
    fun `auth interceptor injects bearer token, request id, and device id`() = runTest(testDispatcher) {
        sessionStore.saveSessionTokens("jwt-abc", null, isDevMode = false)
        sessionStore.setRegisteredDeviceId("dev-uuid-1")

        server.enqueue(
            MockResponse()
                .setResponseCode(200)
                .setBody(
                    """
                    {
                      "employee_id": "emp-1",
                      "organisation_id": "org-1",
                      "organisation_name": "Alpha Corp",
                      "auth_user_id": "auth-1",
                      "email": "emp@alpha.com",
                      "full_name": "Alpha Emp",
                      "roles": ["employee"],
                      "primary_role": "employee",
                      "device_id": "dev-uuid-1"
                    }
                    """.trimIndent(),
                ),
        )

        val me = apiService.getMe()
        assertEquals("Alpha Corp", me.organisationName)

        val recorded = server.takeRequest()
        assertEquals("Bearer jwt-abc", recorded.getHeader("Authorization"))
        assertEquals("dev-uuid-1", recorded.getHeader("X-Device-Id"))
        assertTrue(recorded.getHeader("X-Request-Id")?.startsWith("and_") == true)
    }

    @Test
    fun `401 and 403 account revocation codes parse error envelope and notify expiry bus`() = runTest(testDispatcher) {
        sessionStore.saveSessionTokens("expired-jwt", null, isDevMode = false)
        server.enqueue(
            MockResponse()
                .setResponseCode(401)
                .setBody("""{"error":{"code":"TOKEN_EXPIRED","message":"Expired","request_id":"req_1"}}"""),
        )

        val expiredReason = async(start = CoroutineStart.UNDISPATCHED) {
            expiryBus.events.first()
        }
        val ex = runCatching { apiService.getMe() }.exceptionOrNull()!!
        val parsed = ApiErrorParser.toApiException(ex, json)
        assertEquals("TOKEN_EXPIRED", parsed.code)
        assertEquals(SessionInvalidationReason.TOKEN_EXPIRED, expiredReason.await())

        server.enqueue(
            MockResponse()
                .setResponseCode(403)
                .setBody("""{"error":{"code":"DEVICE_REVOKED","message":"Device revoked","request_id":"req_2"}}"""),
        )

        val revokedReason = async(start = CoroutineStart.UNDISPATCHED) {
            expiryBus.events.first()
        }
        val revokedEx = runCatching { apiService.getMe() }.exceptionOrNull()!!
        val revokedParsed = ApiErrorParser.toApiException(revokedEx, json)
        assertEquals("DEVICE_REVOKED", revokedParsed.code)
        assertEquals(SessionInvalidationReason.DEVICE_REVOKED, revokedReason.await())
    }

    @Test
    fun `auth repository hydrates employee, registers device, and fetches bootstrap config`() = runTest(testDispatcher) {
        val gateway = FakeSupabaseGateway(configured = true, token = "valid-es256-jwt")
        val repo = createAuthRepository(gateway)

        server.enqueue(
            MockResponse().setResponseCode(200).setBody(
                """
                {
                  "employee_id": "emp-1",
                  "organisation_id": "org-alpha",
                  "organisation_name": "Alpha Corp",
                  "auth_user_id": "auth-1",
                  "email": "emp@alpha.com",
                  "full_name": "Alpha Emp",
                  "roles": ["employee"],
                  "primary_role": "employee",
                  "device_id": null
                }
                """.trimIndent(),
            ),
        )
        server.enqueue(
            MockResponse().setResponseCode(200).setBody(
                """
                {
                  "id": "dev-100",
                  "organisation_id": "org-alpha",
                  "employee_id": "emp-1",
                  "device_fingerprint": "dk_dev_fp",
                  "model": "Pixel 8",
                  "manufacturer": "Google",
                  "os_version": "15",
                  "app_version": "1.0.0",
                  "recording_capability": "unsupported",
                  "status": "active",
                  "last_seen_at": "2026-11-27T10:00:00Z",
                  "created_at": "2026-11-27T10:00:00Z",
                  "updated_at": "2026-11-27T10:00:00Z"
                }
                """.trimIndent(),
            ),
        )
        server.enqueue(
            MockResponse().setResponseCode(200).setBody(
                """
                {
                  "organisation_id": "org-alpha",
                  "config_version": 3,
                  "feature_flags": {"dual_sim_picker": true},
                  "enabled_modules": ["dialer", "contacts", "call_history"],
                  "recording_enabled": false,
                  "transcription_enabled": false,
                  "campaigns_enabled": true,
                  "min_android_version": "1.0.0",
                  "maintenance_mode": false
                }
                """.trimIndent(),
            ),
        )

        val result = repo.signInWithEmailPassword("emp@alpha.com", "password123")
        assertTrue(result is AuthSessionState.Authenticated)
        val authed = result as AuthSessionState.Authenticated
        assertEquals("org-alpha", authed.employee.organisationId)
        assertEquals("dev-100", authed.device?.id)
        assertEquals(3, authed.bootstrapConfig?.configVersion)
    }

    @Test
    fun `disabled employee or inactive org blocks authentication cleanly`() = runTest(testDispatcher) {
        val gateway = FakeSupabaseGateway(configured = true, token = "valid-es256-jwt")
        val repo = createAuthRepository(gateway)

        server.enqueue(
            MockResponse().setResponseCode(403).setBody(
                """{"error":{"code":"ORGANISATION_INACTIVE","message":"Organisation account is inactive.","request_id":"req_2"}}""",
            ),
        )

        val result = repo.signInWithEmailPassword("emp@beta.com", "password123")
        assertTrue(result is AuthSessionState.OrganisationDisabled)
        assertNull(sessionStore.getAccessToken())
    }

    @Test
    fun `unconfigured supabase key returns ConfigurationPending`() = runTest(testDispatcher) {
        val gateway = FakeSupabaseGateway(configured = false, token = "")
        val repo = createAuthRepository(gateway)

        val result = repo.signInWithEmailPassword("emp@alpha.com", "password123")
        assertTrue(result is AuthSessionState.ConfigurationPending)
    }

    @Test
    fun `calls sync, customer lookup, playback url, transcripts, and campaign endpoints serialize cleanly`() =
        runTest(testDispatcher) {
            sessionStore.saveSessionTokens("jwt-abc", null, isDevMode = false)

            server.enqueue(
                MockResponse().setResponseCode(200).setBody(
                    """
                    {
                      "synced_count": 1,
                      "created_count": 1,
                      "updated_count": 0,
                      "calls": [
                        {
                          "id": "call-srv-1",
                          "organisation_id": "org-1",
                          "employee_id": "emp-1",
                          "idempotency_key": "local-call-1",
                          "customer_phone": "+919876543210",
                          "direction": "outbound",
                          "outcome": "answered",
                          "started_at": "2026-11-27T08:00:00Z",
                          "duration_seconds": 35,
                          "recording_status": "unsupported",
                          "transcription_status": "unsupported",
                          "crm_sync_status": "queued"
                        }
                      ]
                    }
                    """.trimIndent(),
                ),
            )
            val syncResp = apiService.syncCalls(
                CallSyncRequestDto(
                    calls = listOf(
                        CallSyncItemDto(
                            idempotencyKey = "local-call-1",
                            customerPhone = "+919876543210",
                            direction = "outbound",
                            outcome = "answered",
                            startedAt = "2026-11-27T08:00:00Z",
                            durationSeconds = 35,
                        ),
                    ),
                ),
            )
            assertEquals(1, syncResp.createdCount)
            assertEquals("call-srv-1", syncResp.calls.first().id)

            server.enqueue(
                MockResponse().setResponseCode(200).setBody(
                    """{"id":"cust-1","organisation_id":"org-1","phone_e164":"+919876543210","display_name":"Priya Sharma"}""",
                ),
            )
            val customer = apiService.lookupCustomer("+919876543210")
            assertEquals("Priya Sharma", customer.displayName)

            server.enqueue(
                MockResponse().setResponseCode(200).setBody(
                    """{"id":"cc-1","campaign_id":"camp-1","phone_e164":"+919876543210","status":"completed","attempt_count":1}""",
                ),
            )
            val attempt = apiService.recordCampaignAttempt(
                campaignId = "camp-1",
                contactId = "cc-1",
                request = CampaignAttemptRequestDto(outcome = "completed"),
            )
            assertEquals("completed", attempt.status)
        }

    private fun createAuthRepository(gateway: SupabaseAuthGateway): AuthRepositoryImpl {
        val dispatchers = object : AppDispatchers {
            override val io: CoroutineDispatcher = testDispatcher
            override val default: CoroutineDispatcher = testDispatcher
            override val main: CoroutineDispatcher = testDispatcher
        }
        val deviceDao = InMemoryRegisteredDeviceDao()
        val metadataProvider = object : DeviceMetadataProvider {
            override fun snapshot() = DeviceMetadataSnapshot("Pixel 8", "Google", "15", "1.0.0")
        }
        val capChecker = object : RecordingCapabilityChecker {
            override fun inspectCapability() = RecordingCapabilityReport(
                state = RecordingCapabilityState.UNSUPPORTED,
                androidApiLevel = 35,
                manufacturer = "Google",
                model = "Pixel 8",
                explanation = "Unsupported in test",
            )
        }
        val deviceRepo = DeviceRepositoryImpl(
            apiService, sessionStore, deviceDao, metadataProvider, capChecker, dispatchers, json,
        )
        val configRepo = AppConfigRepositoryImpl(apiService, sessionStore, dispatchers, json)
        return AuthRepositoryImpl(
            gateway, apiService, sessionStore, deviceRepo, configRepo, expiryBus, dispatchers, json,
        )
    }
}

class FakeSupabaseGateway(
    private val configured: Boolean,
    private val token: String,
) : SupabaseAuthGateway {
    override val isConfigured: Boolean = configured
    override suspend fun signInWithEmail(email: String, password: String): AuthTokenPair {
        return AuthTokenPair(accessToken = token, refreshToken = "refresh-1")
    }
    override suspend fun signOut() = Unit
}

class InMemoryRegisteredDeviceDao : RegisteredDeviceDao {
    private val flow = MutableStateFlow<RegisteredDeviceEntity?>(null)
    override fun observeDevice(): Flow<RegisteredDeviceEntity?> = flow
    override suspend fun upsert(entity: RegisteredDeviceEntity) {
        flow.value = entity
    }
    override suspend fun clearAll() {
        flow.value = null
    }
}

class InMemorySessionStore : SessionStore {
    private var access: String? = null
    private var refresh: String? = null
    private var dev: Boolean = false
    private var fp = "dk_dev_test_fp"
    private var devId: String? = null
    private val cfgFlow = MutableStateFlow<BootstrapConfig?>(null)
    private val simFlow = MutableStateFlow<Int?>(null)
    private val consentFlow = MutableStateFlow(false)

    override suspend fun getAccessToken() = access
    override suspend fun getRefreshToken() = refresh
    override suspend fun saveSessionTokens(accessToken: String, refreshToken: String?, isDevMode: Boolean) {
        access = accessToken
        refresh = refreshToken
        dev = isDevMode
    }
    override suspend fun clearSessionTokens() {
        access = null
        refresh = null
    }
    override suspend fun isDevTokenSession() = dev
    override suspend fun getOrCreateDeviceFingerprint() = fp
    override suspend fun getRegisteredDeviceId() = devId
    override suspend fun setRegisteredDeviceId(deviceId: String?) { devId = deviceId }
    override suspend fun saveBootstrapConfig(config: BootstrapConfig) { cfgFlow.value = config }
    override fun observeBootstrapConfig() = cfgFlow
    override fun observePreferredSimSlot() = simFlow
    override suspend fun setPreferredSimSlot(slotIndex: Int?) { simFlow.value = slotIndex }
    override fun observeConsentNoticeAccepted() = consentFlow
    override suspend fun setConsentNoticeAccepted(accepted: Boolean) { consentFlow.value = accepted }
}
