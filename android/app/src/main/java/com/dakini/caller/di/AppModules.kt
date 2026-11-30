package com.dakini.caller.di

import android.content.Context
import androidx.room.Room
import com.dakini.caller.BuildConfig
import com.dakini.caller.core.common.AndroidDeviceMetadataProvider
import com.dakini.caller.core.common.AndroidNetworkMonitor
import com.dakini.caller.core.common.AppDispatchers
import com.dakini.caller.core.common.DefaultAppDispatchers
import com.dakini.caller.core.common.DeviceMetadataProvider
import com.dakini.caller.core.common.NetworkMonitor
import com.dakini.caller.core.database.DakiniDatabase
import com.dakini.caller.core.database.dao.CallLogDao
import com.dakini.caller.core.database.dao.ContactDao
import com.dakini.caller.core.database.dao.PendingSyncDao
import com.dakini.caller.core.database.dao.RecordingMetadataDao
import com.dakini.caller.core.database.dao.RegisteredDeviceDao
import com.dakini.caller.core.database.dao.TranscriptMetadataDao
import com.dakini.caller.core.datastore.DataStoreSessionStore
import com.dakini.caller.core.datastore.SessionStore
import com.dakini.caller.core.network.AuthInterceptor
import com.dakini.caller.core.network.DakiniApiService
import com.dakini.caller.core.permissions.AndroidPermissionChecker
import com.dakini.caller.core.permissions.PermissionChecker
import com.dakini.caller.core.security.AndroidKeystoreCryptoManager
import com.dakini.caller.core.security.CryptoManager
import com.dakini.caller.data.auth.AuthRepositoryImpl
import com.dakini.caller.data.auth.RealSupabaseAuthGateway
import com.dakini.caller.data.auth.SupabaseAuthGateway
import com.dakini.caller.data.calls.CallHistoryRepositoryImpl
import com.dakini.caller.data.config.AppConfigRepositoryImpl
import com.dakini.caller.data.contacts.ContactsRepositoryImpl
import com.dakini.caller.data.devices.DeviceRepositoryImpl
import com.dakini.caller.data.sync.SyncQueueRepositoryImpl
import com.dakini.caller.data.sync.SyncScheduler
import com.dakini.caller.data.sync.WorkManagerSyncScheduler
import com.dakini.caller.domain.repositories.AppConfigRepository
import com.dakini.caller.domain.repositories.AuthRepository
import com.dakini.caller.domain.repositories.CallHistoryRepository
import com.dakini.caller.domain.repositories.ContactsRepository
import com.dakini.caller.domain.repositories.DeviceRepository
import com.dakini.caller.domain.repositories.SyncQueueRepository
import com.dakini.caller.telecom.AndroidCallPermissionManager
import com.dakini.caller.telecom.AndroidPhoneAccountRepository
import com.dakini.caller.telecom.AndroidRecordingCapabilityChecker
import com.dakini.caller.telecom.CallManager
import com.dakini.caller.telecom.CallPermissionManager
import com.dakini.caller.telecom.CallStateObserver
import com.dakini.caller.telecom.DefaultCallManager
import com.dakini.caller.telecom.DefaultSimSelectionManager
import com.dakini.caller.telecom.NativeTelecomController
import com.dakini.caller.telecom.PhoneAccountRepository
import com.dakini.caller.telecom.RecordingCapabilityChecker
import com.dakini.caller.telecom.SimSelectionManager
import com.dakini.caller.telecom.TelecomController
import dagger.Binds
import dagger.Module
import dagger.Provides
import dagger.hilt.InstallIn
import dagger.hilt.android.qualifiers.ApplicationContext
import dagger.hilt.components.SingletonComponent
import kotlinx.serialization.json.Json
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.logging.HttpLoggingInterceptor
import retrofit2.Retrofit
import retrofit2.converter.kotlinx.serialization.asConverterFactory
import java.util.concurrent.TimeUnit
import javax.inject.Singleton

@Module
@InstallIn(SingletonComponent::class)
object CoreProvidersModule {

    @Provides
    @Singleton
    fun provideJson(): Json = Json {
        ignoreUnknownKeys = true
        explicitNulls = false
        encodeDefaults = true
    }

    @Provides
    @Singleton
    fun provideDispatchers(): AppDispatchers = DefaultAppDispatchers()

    @Provides
    @Singleton
    fun provideOkHttpClient(authInterceptor: AuthInterceptor): OkHttpClient {
        val logging = HttpLoggingInterceptor().apply {
            level = if (BuildConfig.DEBUG) {
                HttpLoggingInterceptor.Level.BASIC
            } else {
                HttpLoggingInterceptor.Level.NONE
            }
            redactHeader("Authorization")
            redactHeader("X-Device-Id")
        }
        return OkHttpClient.Builder()
            .addInterceptor(authInterceptor)
            .addInterceptor(logging)
            .connectTimeout(15, TimeUnit.SECONDS)
            .readTimeout(30, TimeUnit.SECONDS)
            .writeTimeout(60, TimeUnit.SECONDS)
            .build()
    }

    @Provides
    @Singleton
    fun provideRetrofit(okHttpClient: OkHttpClient, json: Json): Retrofit {
        val contentType = "application/json".toMediaType()
        return Retrofit.Builder()
            .baseUrl(BuildConfig.API_BASE_URL)
            .client(okHttpClient)
            .addConverterFactory(json.asConverterFactory(contentType))
            .build()
    }

    @Provides
    @Singleton
    fun provideDakiniApiService(retrofit: Retrofit): DakiniApiService =
        retrofit.create(DakiniApiService::class.java)

    @Provides
    @Singleton
    fun provideDatabase(@ApplicationContext context: Context): DakiniDatabase {
        return Room.databaseBuilder(
            context,
            DakiniDatabase::class.java,
            "dakini_caller.db",
        ).build()
    }

    @Provides fun provideCallLogDao(db: DakiniDatabase): CallLogDao = db.callLogDao()
    @Provides fun provideContactDao(db: DakiniDatabase): ContactDao = db.contactDao()
    @Provides fun provideRecordingDao(db: DakiniDatabase): RecordingMetadataDao = db.recordingMetadataDao()
    @Provides fun provideTranscriptDao(db: DakiniDatabase): TranscriptMetadataDao = db.transcriptMetadataDao()
    @Provides fun providePendingSyncDao(db: DakiniDatabase): PendingSyncDao = db.pendingSyncDao()
    @Provides fun provideRegisteredDeviceDao(db: DakiniDatabase): RegisteredDeviceDao = db.registeredDeviceDao()
}

@Module
@InstallIn(SingletonComponent::class)
abstract class AppBindingsModule {

    @Binds @Singleton abstract fun bindCryptoManager(impl: AndroidKeystoreCryptoManager): CryptoManager
    @Binds @Singleton abstract fun bindSessionStore(impl: DataStoreSessionStore): SessionStore
    @Binds @Singleton abstract fun bindNetworkMonitor(impl: AndroidNetworkMonitor): NetworkMonitor
    @Binds @Singleton abstract fun bindDeviceMetadataProvider(impl: AndroidDeviceMetadataProvider): DeviceMetadataProvider
    @Binds @Singleton abstract fun bindPermissionChecker(impl: AndroidPermissionChecker): PermissionChecker
    @Binds @Singleton abstract fun bindSupabaseGateway(impl: RealSupabaseAuthGateway): SupabaseAuthGateway

    @Binds @Singleton abstract fun bindAuthRepository(impl: AuthRepositoryImpl): AuthRepository
    @Binds @Singleton abstract fun bindDeviceRepository(impl: DeviceRepositoryImpl): DeviceRepository
    @Binds @Singleton abstract fun bindAppConfigRepository(impl: AppConfigRepositoryImpl): AppConfigRepository
    @Binds @Singleton abstract fun bindCallHistoryRepository(impl: CallHistoryRepositoryImpl): CallHistoryRepository
    @Binds @Singleton abstract fun bindContactsRepository(impl: ContactsRepositoryImpl): ContactsRepository
    @Binds @Singleton abstract fun bindSyncQueueRepository(impl: SyncQueueRepositoryImpl): SyncQueueRepository
    @Binds @Singleton abstract fun bindSyncScheduler(impl: WorkManagerSyncScheduler): SyncScheduler

    @Binds @Singleton abstract fun bindPhoneAccountRepo(impl: AndroidPhoneAccountRepository): PhoneAccountRepository
    @Binds @Singleton abstract fun bindSimSelectionManager(impl: DefaultSimSelectionManager): SimSelectionManager
    @Binds @Singleton abstract fun bindCallPermissionManager(impl: AndroidCallPermissionManager): CallPermissionManager
    @Binds @Singleton abstract fun bindRecordingCapability(impl: AndroidRecordingCapabilityChecker): RecordingCapabilityChecker
    @Binds @Singleton abstract fun bindTelecomController(impl: NativeTelecomController): TelecomController
    @Binds @Singleton abstract fun bindCallStateObserver(impl: NativeTelecomController): CallStateObserver
    @Binds @Singleton abstract fun bindCallManager(impl: DefaultCallManager): CallManager
}
