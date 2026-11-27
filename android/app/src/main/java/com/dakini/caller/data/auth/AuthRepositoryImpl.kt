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
            verifyAndHydrateSession()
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
            val tokens = supabaseAuthGateway.signInWithEmail(email.trim(), password)
            sessionStore.saveSessionTokens(tokens.accessToken, tokens.refreshToken, isDevMode = false)
            verifyAndHydrateSession()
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

    private suspend fun verifyAndHydrateSession(): AuthSessionState {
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
            val device = deviceRepository.registerCurrentDevice()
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
            if (mapped !is AuthSessionState.Error || mapped.code != "NETWORK_ERROR") {
                sessionStore.clearSessionTokens()
                supabaseAuthGateway.signOut()
            }
            _sessionState.value = mapped
            mapped
        }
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
