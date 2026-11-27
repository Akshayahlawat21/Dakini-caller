package com.dakini.caller.data.config

import com.dakini.caller.core.common.AppDispatchers
import com.dakini.caller.core.datastore.SessionStore
import com.dakini.caller.core.network.ApiErrorParser
import com.dakini.caller.core.network.DakiniApiService
import com.dakini.caller.domain.models.BootstrapConfig
import com.dakini.caller.domain.repositories.AppConfigRepository
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.withContext
import kotlinx.serialization.json.Json
import javax.inject.Inject
import javax.inject.Singleton

@Singleton
class AppConfigRepositoryImpl @Inject constructor(
    private val apiService: DakiniApiService,
    private val sessionStore: SessionStore,
    private val dispatchers: AppDispatchers,
    private val json: Json,
) : AppConfigRepository {

    override suspend fun refreshBootstrapConfig(): BootstrapConfig = withContext(dispatchers.io) {
        try {
            val dto = apiService.getBootstrapConfig()
            val config = BootstrapConfig(
                organisationId = dto.organisationId,
                configVersion = dto.configVersion,
                featureFlags = dto.featureFlags,
                enabledModules = dto.enabledModules,
                recordingEnabled = dto.recordingEnabled,
                transcriptionEnabled = dto.transcriptionEnabled,
                campaignsEnabled = dto.campaignsEnabled,
                minAndroidVersion = dto.minAndroidVersion,
                maintenanceMode = dto.maintenanceMode,
            )
            sessionStore.saveBootstrapConfig(config)
            config
        } catch (ex: Throwable) {
            throw ApiErrorParser.toApiException(ex, json)
        }
    }

    override fun observeBootstrapConfig(): Flow<BootstrapConfig?> =
        sessionStore.observeBootstrapConfig()
}
