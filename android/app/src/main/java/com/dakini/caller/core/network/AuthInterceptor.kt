package com.dakini.caller.core.network

import com.dakini.caller.core.datastore.SessionStore
import com.dakini.caller.core.network.dto.ApiErrorEnvelopeDto
import kotlinx.coroutines.runBlocking
import kotlinx.serialization.json.Json
import okhttp3.Interceptor
import okhttp3.Response
import java.util.UUID
import javax.inject.Inject
import javax.inject.Singleton

/**
 * Injects Authorization Bearer token, correlation X-Request-Id, and registered X-Device-Id.
 * Signals SessionExpiryBus on 401/account-revocation responses without logging credentials.
 */
@Singleton
class AuthInterceptor @Inject constructor(
    private val sessionStore: SessionStore,
    private val sessionExpiryBus: SessionExpiryBus,
    private val json: Json,
) : Interceptor {

    override fun intercept(chain: Interceptor.Chain): Response {
        val original = chain.request()
        val token = runBlocking { sessionStore.getAccessToken() }
        val deviceId = runBlocking { sessionStore.getRegisteredDeviceId() }
        val requestId = original.header("X-Request-Id")
            ?: "and_${UUID.randomUUID().toString().replace("-", "").take(16)}"

        val builder = original.newBuilder()
            .header("Accept", "application/json")
            .header("X-Request-Id", requestId)

        if (!token.isNullOrBlank() && original.header("Authorization") == null) {
            builder.header("Authorization", "Bearer $token")
        }
        if (!deviceId.isNullOrBlank() && original.header("X-Device-Id") == null) {
            builder.header("X-Device-Id", deviceId)
        }

        val response = chain.proceed(builder.build())
        val path = original.url.encodedPath
        if (!path.endsWith("/auth/logout")) {
            if (response.code == 401) {
                sessionExpiryBus.emit(SessionInvalidationReason.TOKEN_EXPIRED)
            } else if (response.code == 403) {
                val peek = response.peekBody(4096).string()
                val code = runCatching {
                    json.decodeFromString<ApiErrorEnvelopeDto>(peek).error.code
                }.getOrNull()
                when (code) {
                    "DEVICE_REVOKED" -> sessionExpiryBus.emit(SessionInvalidationReason.DEVICE_REVOKED)
                    "EMPLOYEE_INACTIVE" -> sessionExpiryBus.emit(SessionInvalidationReason.ACCOUNT_DISABLED)
                    "ORGANISATION_INACTIVE" -> sessionExpiryBus.emit(SessionInvalidationReason.ORGANISATION_DISABLED)
                }
            }
        }
        return response
    }
}
