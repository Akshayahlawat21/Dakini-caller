package com.dakini.caller.core.datastore

import android.content.Context
import androidx.datastore.core.DataStore
import androidx.datastore.preferences.core.Preferences
import androidx.datastore.preferences.core.booleanPreferencesKey
import androidx.datastore.preferences.core.edit
import androidx.datastore.preferences.core.intPreferencesKey
import androidx.datastore.preferences.core.stringPreferencesKey
import androidx.datastore.preferences.preferencesDataStore
import com.dakini.caller.core.security.CryptoManager
import com.dakini.caller.domain.models.BootstrapConfig
import dagger.hilt.android.qualifiers.ApplicationContext
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.map
import kotlinx.serialization.encodeToString
import kotlinx.serialization.json.Json
import java.util.UUID
import javax.inject.Inject
import javax.inject.Singleton

private val Context.dakiniDataStore: DataStore<Preferences> by preferencesDataStore(
    name = "dakini_caller_prefs",
)

interface SessionStore {
    suspend fun getAccessToken(): String?
    suspend fun getRefreshToken(): String?
    suspend fun saveSessionTokens(accessToken: String, refreshToken: String?, isDevMode: Boolean)
    suspend fun clearSessionTokens()
    suspend fun isDevTokenSession(): Boolean
    suspend fun getOrCreateDeviceFingerprint(): String
    suspend fun getRegisteredDeviceId(): String?
    suspend fun setRegisteredDeviceId(deviceId: String?)
    suspend fun saveBootstrapConfig(config: BootstrapConfig)
    fun observeBootstrapConfig(): Flow<BootstrapConfig?>
    fun observePreferredSimSlot(): Flow<Int?>
    suspend fun setPreferredSimSlot(slotIndex: Int?)
    fun observeConsentNoticeAccepted(): Flow<Boolean>
    suspend fun setConsentNoticeAccepted(accepted: Boolean)
    suspend fun getSavedUserEmail(): String? = null
    suspend fun saveUserEmail(email: String?) {}
}

@Singleton
class DataStoreSessionStore @Inject constructor(
    @ApplicationContext private val context: Context,
    private val cryptoManager: CryptoManager,
    private val json: Json,
) : SessionStore {

    private object Keys {
        val ACCESS_TOKEN_ENC = stringPreferencesKey("access_token_enc")
        val REFRESH_TOKEN_ENC = stringPreferencesKey("refresh_token_enc")
        val IS_DEV_SESSION = booleanPreferencesKey("is_dev_session")
        val DEVICE_FINGERPRINT = stringPreferencesKey("device_fingerprint")
        val REGISTERED_DEVICE_ID = stringPreferencesKey("registered_device_id")
        val BOOTSTRAP_CONFIG_JSON = stringPreferencesKey("bootstrap_config_json")
        val PREFERRED_SIM_SLOT = intPreferencesKey("preferred_sim_slot")
        val CONSENT_ACCEPTED = booleanPreferencesKey("consent_notice_accepted")
        val LAST_USER_EMAIL = stringPreferencesKey("last_user_email")
    }

    override suspend fun getAccessToken(): String? {
        val prefs = context.dakiniDataStore.data.first()
        val enc = prefs[Keys.ACCESS_TOKEN_ENC] ?: return null
        return runCatching { cryptoManager.decrypt(enc) }.getOrNull()
    }

    override suspend fun getRefreshToken(): String? {
        val prefs = context.dakiniDataStore.data.first()
        val enc = prefs[Keys.REFRESH_TOKEN_ENC] ?: return null
        return runCatching { cryptoManager.decrypt(enc) }.getOrNull()
    }

    override suspend fun saveSessionTokens(
        accessToken: String,
        refreshToken: String?,
        isDevMode: Boolean,
    ) {
        val encAccess = cryptoManager.encrypt(accessToken)
        val encRefresh = refreshToken?.let { cryptoManager.encrypt(it) }
        context.dakiniDataStore.edit { prefs ->
            prefs[Keys.ACCESS_TOKEN_ENC] = encAccess
            if (encRefresh != null) {
                prefs[Keys.REFRESH_TOKEN_ENC] = encRefresh
            } else {
                prefs.remove(Keys.REFRESH_TOKEN_ENC)
            }
            prefs[Keys.IS_DEV_SESSION] = isDevMode
        }
    }

    override suspend fun clearSessionTokens() {
        context.dakiniDataStore.edit { prefs ->
            prefs.remove(Keys.ACCESS_TOKEN_ENC)
            prefs.remove(Keys.REFRESH_TOKEN_ENC)
            prefs.remove(Keys.IS_DEV_SESSION)
            prefs.remove(Keys.LAST_USER_EMAIL)
        }
    }

    override suspend fun isDevTokenSession(): Boolean {
        return context.dakiniDataStore.data.first()[Keys.IS_DEV_SESSION] ?: false
    }

    override suspend fun getOrCreateDeviceFingerprint(): String {
        val existing = context.dakiniDataStore.data.first()[Keys.DEVICE_FINGERPRINT]
        if (!existing.isNullOrBlank()) return existing
        val generated = "dk_dev_${UUID.randomUUID()}"
        context.dakiniDataStore.edit { prefs ->
            prefs[Keys.DEVICE_FINGERPRINT] = generated
        }
        return generated
    }

    override suspend fun getRegisteredDeviceId(): String? {
        return context.dakiniDataStore.data.first()[Keys.REGISTERED_DEVICE_ID]
    }

    override suspend fun setRegisteredDeviceId(deviceId: String?) {
        context.dakiniDataStore.edit { prefs ->
            if (deviceId != null) {
                prefs[Keys.REGISTERED_DEVICE_ID] = deviceId
            } else {
                prefs.remove(Keys.REGISTERED_DEVICE_ID)
            }
        }
    }

    override suspend fun saveBootstrapConfig(config: BootstrapConfig) {
        val serialized = json.encodeToString(config)
        context.dakiniDataStore.edit { prefs ->
            prefs[Keys.BOOTSTRAP_CONFIG_JSON] = serialized
        }
    }

    override fun observeBootstrapConfig(): Flow<BootstrapConfig?> {
        return context.dakiniDataStore.data.map { prefs ->
            val raw = prefs[Keys.BOOTSTRAP_CONFIG_JSON] ?: return@map null
            runCatching { json.decodeFromString<BootstrapConfig>(raw) }.getOrNull()
        }
    }

    override fun observePreferredSimSlot(): Flow<Int?> {
        return context.dakiniDataStore.data.map { prefs -> prefs[Keys.PREFERRED_SIM_SLOT] }
    }

    override suspend fun setPreferredSimSlot(slotIndex: Int?) {
        context.dakiniDataStore.edit { prefs ->
            if (slotIndex != null) {
                prefs[Keys.PREFERRED_SIM_SLOT] = slotIndex
            } else {
                prefs.remove(Keys.PREFERRED_SIM_SLOT)
            }
        }
    }

    override fun observeConsentNoticeAccepted(): Flow<Boolean> {
        return context.dakiniDataStore.data.map { prefs -> prefs[Keys.CONSENT_ACCEPTED] ?: false }
    }

    override suspend fun setConsentNoticeAccepted(accepted: Boolean) {
        context.dakiniDataStore.edit { prefs ->
            prefs[Keys.CONSENT_ACCEPTED] = accepted
        }
    }

    override suspend fun getSavedUserEmail(): String? {
        return context.dakiniDataStore.data.first()[Keys.LAST_USER_EMAIL]
    }

    override suspend fun saveUserEmail(email: String?) {
        context.dakiniDataStore.edit { prefs ->
            if (!email.isNullOrBlank()) {
                prefs[Keys.LAST_USER_EMAIL] = email.trim()
            } else {
                prefs.remove(Keys.LAST_USER_EMAIL)
            }
        }
    }
}
