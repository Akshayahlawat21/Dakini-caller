package com.dakini.caller.data.auth

import com.dakini.caller.BuildConfig
import io.github.jan.supabase.SupabaseClient
import io.github.jan.supabase.auth.Auth
import io.github.jan.supabase.auth.auth
import io.github.jan.supabase.auth.providers.builtin.Email
import io.github.jan.supabase.createSupabaseClient
import io.ktor.client.engine.okhttp.OkHttp
import javax.inject.Inject
import javax.inject.Singleton

data class AuthTokenPair(
    val accessToken: String,
    val refreshToken: String?,
)

interface SupabaseAuthGateway {
    val isConfigured: Boolean
    suspend fun signInWithEmail(email: String, password: String): AuthTokenPair
    suspend fun signOut()
}

@Singleton
class RealSupabaseAuthGateway @Inject constructor() : SupabaseAuthGateway {

    override val isConfigured: Boolean
        get() {
            val key = BuildConfig.SUPABASE_PUBLISHABLE_KEY.trim()
            return BuildConfig.SUPABASE_URL.isNotBlank() &&
                key.isNotBlank() &&
                !key.startsWith("<") &&
                !key.startsWith("REPLACE_")
        }

    private val client: SupabaseClient? by lazy {
        if (!isConfigured) {
            null
        } else {
            createSupabaseClient(
                supabaseUrl = BuildConfig.SUPABASE_URL,
                supabaseKey = BuildConfig.SUPABASE_PUBLISHABLE_KEY,
            ) {
                httpEngine = OkHttp.create()
                install(Auth)
            }
        }
    }

    override suspend fun signInWithEmail(email: String, password: String): AuthTokenPair {
        val supabase = client
            ?: throw IllegalStateException(
                "Supabase Publishable Key is not configured. Add DAKINI_SUPABASE_PUBLISHABLE_KEY to android/local.properties.",
            )
        supabase.auth.signInWith(Email) {
            this.email = email
            this.password = password
        }
        val session = supabase.auth.currentSessionOrNull()
        val access = session?.accessToken
            ?: supabase.auth.currentAccessTokenOrNull()
            ?: throw IllegalStateException("Supabase did not return an access token.")
        return AuthTokenPair(
            accessToken = access,
            refreshToken = session?.refreshToken,
        )
    }

    override suspend fun signOut() {
        runCatching { client?.auth?.signOut() }
    }
}
