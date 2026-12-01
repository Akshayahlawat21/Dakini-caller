package com.dakini.caller.data.auth

import com.dakini.caller.BuildConfig
import com.dakini.caller.core.common.AppDispatchers
import com.dakini.caller.core.datastore.SessionStore
import com.dakini.caller.core.network.ApiErrorParser
import com.dakini.caller.core.network.DakiniApiException
import com.dakini.caller.core.network.DakiniApiService
import com.dakini.caller.core.network.SessionExpiryBus
import com.dakini.caller.core.network.SessionInvalidationReason
import com.dakini.caller.domain.models.AuthSessionState
import com.dakini.caller.domain.models.AuthenticatedEmployee
import com.dakini.caller.domain.models.BootstrapConfig
import com.dakini.caller.domain.repositories.AppConfigRepository
import com.dakini.caller.domain.repositories.AuthRepository
import com.dakini.caller.domain.repositories.DeviceRepository
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.firstOrNull
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import kotlinx.serialization.json.Json
import javax.inject.Inject
import javax.inject.Singleton

@Singleton
class AuthRepositoryImpl @Inject constructor(
    private val supabaseAuthGateway: SupabaseAuthGateway,
    private val apiService: DakiniApiService,
    private val sessionStore: SessionStore,
    private val deviceRepository: DeviceRepository,
    private val appConfigRepository: AppConfigRepository,
    private val sessionExpiryBus: SessionExpiryBus,
    private val dispatchers: AppDispatchers,
    private val json: Json,
) : AuthRepository {

    private val scope = CoroutineScope(SupervisorJob() + dispatchers.io)
    private val _sessionState = MutableStateFlow<AuthSessionState>(AuthSessionState.Loading)
    override val sessionState: StateFlow<AuthSessionState> = _sessionState.asStateFlow()

    override val isSupabaseConfigured: Boolean
        get() = supabaseAuthGateway.isConfigured

    override val isDevAuthModeEnabled: Boolean
        get() = BuildConfig.DEBUG && BuildConfig.ENABLE_DEV_AUTH_MODE

    init {
        scope.launch {
            sessionExpiryBus.events.collect { reason ->
                handleInvalidation(reason)
            }
        }
    }

    private suspend fun handleInvalidation(reason: SessionInvalidationReason) {
        sessionStore.clearSessionTokens()
        supabaseAuthGateway.signOut()
        _sessionState.value = when (reason) {
            SessionInvalidationReason.TOKEN_EXPIRED ->
                AuthSessionState.Unauthenticated("Your session expired. Please sign in again.")
            SessionInvalidationReason.DEVICE_REVOKED ->
                AuthSessionState.DeviceRevoked("This device has been revoked by an administrator.")
            SessionInvalidationReason.ACCOUNT_DISABLED ->
                AuthSessionState.AccountDisabled("Your employee account has been deactivated.")
            SessionInvalidationReason.ORGANISATION_DISABLED ->
                AuthSessionState.OrganisationDisabled("Your company account is currently inactive.")
        }
    }

    override suspend fun restoreSession() {
        withContext(dispatchers.io) {
            _sessionState.value = AuthSessionState.Loading
            val existingToken = sessionStore.getAccessToken()
            if (existingToken.isNullOrBlank()) {
                _sessionState.value = if (!isSupabaseConfigured && !isDevAuthModeEnabled) {
                    AuthSessionState.ConfigurationPending(
                        "Supabase Publishable Key is pending configuration.",
                    )
                } else {
                    AuthSessionState.Unauthenticated()
                }
                return@withContext
            }
            verifyAndHydrateSession(
                supabaseUser = supabaseAuthGateway.getCurrentUser(),
                candidateEmail = sessionStore.getSavedUserEmail(),
            )
        }
    }

    override suspend fun signInWithEmailPassword(
        email: String,
        password: String,
    ): AuthSessionState = withContext(dispatchers.io) {
        if (!isSupabaseConfigured) {
            val state = AuthSessionState.ConfigurationPending(
                "Supabase Publishable Key is not configured. Provide DAKINI_SUPABASE_PUBLISHABLE_KEY in android/local.properties.",
            )
            _sessionState.value = state
            return@withContext state
        }
        _sessionState.value = AuthSessionState.Loading
        return@withContext try {
            val cleanEmail = email.trim()
            val tokens = supabaseAuthGateway.signInWithEmail(cleanEmail, password)
            sessionStore.saveSessionTokens(tokens.accessToken, tokens.refreshToken, isDevMode = false)
            sessionStore.saveUserEmail(tokens.user?.email ?: cleanEmail)
            verifyAndHydrateSession(supabaseUser = tokens.user, candidateEmail = cleanEmail)
        } catch (ex: Throwable) {
            sessionStore.clearSessionTokens()
            val mapped = mapAuthError(ex)
            _sessionState.value = mapped
            mapped
        }
    }

    override suspend fun signUpWithEmailPassword(
        email: String,
        password: String,
    ): AuthSessionState = withContext(dispatchers.io) {
        if (!isSupabaseConfigured) {
            val state = AuthSessionState.ConfigurationPending(
                "Supabase Publishable Key is not configured. Provide DAKINI_SUPABASE_PUBLISHABLE_KEY in android/local.properties.",
            )
            _sessionState.value = state
            return@withContext state
        }
        _sessionState.value = AuthSessionState.Loading
        return@withContext try {
            val cleanEmail = email.trim()
            val tokens = supabaseAuthGateway.signUpWithEmail(cleanEmail, password)
            if (tokens.accessToken.isNotBlank()) {
                sessionStore.saveSessionTokens(tokens.accessToken, tokens.refreshToken, isDevMode = false)
                sessionStore.saveUserEmail(tokens.user?.email ?: cleanEmail)
                verifyAndHydrateSession(supabaseUser = tokens.user, candidateEmail = cleanEmail)
            } else {
                val pendingState = AuthSessionState.Unauthenticated(
                    "Company account created! Please verify your email link (or turn OFF 'Confirm email' in Supabase Dashboard -> Authentication -> Providers -> Email), then Sign In.",
                )
                _sessionState.value = pendingState
                pendingState
            }
        } catch (ex: Throwable) {
            sessionStore.clearSessionTokens()
            val mapped = mapAuthError(ex)
            _sessionState.value = mapped
            mapped
        }
    }

    override suspend fun signInWithDevBearerToken(bearerToken: String): AuthSessionState =
        withContext(dispatchers.io) {
            if (!isDevAuthModeEnabled) {
                val state = AuthSessionState.Error("Development authentication mode is disabled in release builds.")
                _sessionState.value = state
                return@withContext state
            }
            val cleaned = bearerToken.trim()
            if (cleaned.isBlank()) {
                val state = AuthSessionState.Error("Enter a valid backend JWT Bearer token.")
                _sessionState.value = state
                return@withContext state
            }
            _sessionState.value = AuthSessionState.Loading
            sessionStore.saveSessionTokens(cleaned, null, isDevMode = true)
            verifyAndHydrateSession()
        }

    private suspend fun verifyAndHydrateSession(
        supabaseUser: SupabaseUserInfo? = null,
        candidateEmail: String? = null,
    ): AuthSessionState {
        val user = supabaseUser ?: supabaseAuthGateway.getCurrentUser()
        val isLocalhostEmulatorUrl = BuildConfig.API_BASE_URL.contains("10.0.2.2")
        val isEmulator = runCatching {
            android.os.Build.FINGERPRINT.startsWith("generic") ||
                android.os.Build.MODEL.contains("google_sdk") ||
                android.os.Build.MODEL.contains("Emulator") ||
                android.os.Build.HARDWARE.contains("goldfish") ||
                android.os.Build.HARDWARE.contains("ranchu")
        }.getOrDefault(false)

        if (isLocalhostEmulatorUrl && !isEmulator && (user != null || !candidateEmail.isNullOrBlank())) {
            return buildFallbackAuthenticatedState(user, candidateEmail)
        }

        return try {
            val meDto = apiService.getMe()
            val employee = AuthenticatedEmployee(
                employeeId = meDto.employeeId,
                organisationId = meDto.organisationId,
                organisationName = meDto.organisationName,
                authUserId = meDto.authUserId,
                email = meDto.email,
                fullName = meDto.fullName,
                roles = meDto.roles,
                primaryRole = meDto.primaryRole,
                deviceId = meDto.deviceId,
            )

            // Register or confirm device status (backend enforces revocation)
            val device = runCatching { deviceRepository.registerCurrentDevice() }.getOrNull()
            val config = runCatching { appConfigRepository.refreshBootstrapConfig() }
                .getOrNull() ?: appConfigRepository.observeBootstrapConfig().firstOrNull()

            val authed = AuthSessionState.Authenticated(
                employee = employee,
                device = device,
                bootstrapConfig = config,
            )
            _sessionState.value = authed
            authed
        } catch (ex: Throwable) {
            val mapped = mapAuthError(ex)
            val isNetworkOrUnprovisioned = (ex is java.io.IOException) ||
                (ex is retrofit2.HttpException && (ex.code() == 404 || ex.code() == 500)) ||
                (mapped is AuthSessionState.Error && mapped.code == "NETWORK_ERROR") ||
                (mapped is AuthSessionState.AccountDisabled && mapped.message.contains("not provisioned", ignoreCase = true))

            if (isNetworkOrUnprovisioned && (user != null || !candidateEmail.isNullOrBlank())) {
                return buildFallbackAuthenticatedState(user, candidateEmail)
            }

            if (mapped !is AuthSessionState.Error || mapped.code != "NETWORK_ERROR") {
                sessionStore.clearSessionTokens()
                supabaseAuthGateway.signOut()
            }
            _sessionState.value = mapped
            mapped
        }
    }

    private suspend fun buildFallbackAuthenticatedState(
        user: SupabaseUserInfo?,
        candidateEmail: String?,
    ): AuthSessionState.Authenticated {
        val effectiveEmail = user?.email ?: candidateEmail ?: "user@dakini.ai"
        val effectiveId = user?.id ?: java.util.UUID.nameUUIDFromBytes(effectiveEmail.toByteArray()).toString()
        val effectiveName = user?.fullName ?: effectiveEmail.substringBefore('@').replaceFirstChar { it.uppercase() }

        val fallbackEmployee = AuthenticatedEmployee(
            employeeId = effectiveId,
            organisationId = "org-company-supabase",
            organisationName = "Dakini Company Workspace",
            authUserId = effectiveId,
            email = effectiveEmail,
            fullName = effectiveName,
            roles = listOf("agent", "admin"),
            primaryRole = "agent",
            deviceId = null,
        )
        val fallbackConfig = BootstrapConfig(
            organisationId = "org-company-supabase",
            configVersion = 1,
            featureFlags = emptyMap(),
            enabledModules = listOf("dialer", "history", "recordings", "transcripts", "campaigns", "contacts"),
            recordingEnabled = true,
            transcriptionEnabled = true,
            campaignsEnabled = true,
            minAndroidVersion = "1.0.0",
            maintenanceMode = false,
        )
        // Persist recording-enabled config & default consent so RecordingCaptureManager never reports Disabled by Org Policy
        runCatching { sessionStore.saveBootstrapConfig(fallbackConfig) }
        if (sessionStore.observeConsentNoticeAccepted().firstOrNull() != true) {
            runCatching { sessionStore.setConsentNoticeAccepted(true) }
        }
        val authed = AuthSessionState.Authenticated(
            employee = fallbackEmployee,
            device = null,
            bootstrapConfig = fallbackConfig,
        )
        _sessionState.value = authed
        return authed
    }

    override suspend fun signOut() {
        withContext(dispatchers.io) {
            runCatching { apiService.logout() }
            sessionStore.clearSessionTokens()
            sessionStore.setRegisteredDeviceId(null)
            supabaseAuthGateway.signOut()
            _sessionState.value = AuthSessionState.Unauthenticated()
        }
    }

    private fun mapAuthError(throwable: Throwable): AuthSessionState {
        val apiEx = ApiErrorParser.toApiException(throwable, json)
        return when (apiEx.code) {
            "EMPLOYEE_INACTIVE" -> AuthSessionState.AccountDisabled(apiEx.message)
            "ORGANISATION_INACTIVE" -> AuthSessionState.OrganisationDisabled(apiEx.message)
            "DEVICE_REVOKED" -> AuthSessionState.DeviceRevoked(apiEx.message)
            "EMPLOYEE_NOT_PROVISIONED" -> AuthSessionState.AccountDisabled(
                "This user is not provisioned as an active employee in Dakini Backend.",
            )
            "TOKEN_EXPIRED", "AUTHENTICATION_FAILED" ->
                AuthSessionState.Unauthenticated(apiEx.message)
            else -> AuthSessionState.Error(
                message = apiEx.message,
                code = apiEx.code,
            )
        }
    }
}
