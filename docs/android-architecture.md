# Android Application Technical Architecture (`Dakini Caller`)

## 1. Overview & Dependency Choices

**Package Name**: `com.dakini.caller`  
**Minimum SDK**: `26` (Android 8.0) | **Target / Compile SDK**: `35` (Android 15)  
**JDK Target**: `17`

| Library | Version | Rationale |
| :--- | :--- | :--- |
| Android Gradle Plugin | `8.7.3` | Stable AGP supporting Kotlin 2.0.x and API 35 |
| Kotlin & Compose Compiler Plugin | `2.0.21` | Official Compose compiler plugin (`org.jetbrains.kotlin.plugin.compose`) |
| KSP | `2.0.21-1.0.28` | Annotation processing for Hilt and Room |
| Jetpack Compose BOM | `2024.12.01` | Material 3 UI components, edge-to-edge, light & dark themes |
| Hilt | `2.52` (`hilt-work` `1.2.0`) | Dependency injection across ViewModels, Repositories & WorkManager |
| Room | `2.6.1` | Local offline-first SQLite persistence & pending sync queue |
| DataStore Preferences + Keystore | `1.1.1` | AES-256-GCM hardware-backed Keystore encryption for persisted JWT tokens |
| WorkManager | `2.10.0` | Network-constrained exponential-backoff background sync |
| Retrofit + OkHttp + Kotlinx Serialization | `2.11.0` / `4.12.0` / `1.7.3` | Typed REST client for Dakini Backend `/api/v1` |
| Supabase-kt (`auth-kt`) + Ktor OkHttp | `3.1.1` / `3.0.3` | Official Supabase Auth client (`minSdk 26` native support) |

---

## 2. Layered Package Structure

```text
android/app/src/main/java/com/dakini/caller/
├── DakiniApplication.kt      # @HiltAndroidApp + HiltWorkerFactory configuration
├── MainActivity.kt           # SplashScreen API + edge-to-edge + tel: dial intent handler
├── core/
│   ├── common/               # AppDispatchers, NetworkMonitor, DeviceMetadataProvider
│   ├── database/             # Room DakiniDatabase, Entities & DAOs
│   ├── datastore/            # DataStoreSessionStore (encrypted tokens, deviceId, config cache)
│   ├── designsystem/         # Material 3 colors, typography, theme, reusable cards/banners
│   ├── network/              # AuthInterceptor, SessionExpiryBus, DakiniApiService, DTOs
│   ├── permissions/          # PermissionChecker & runtime snapshot
│   └── security/             # AndroidKeystoreCryptoManager (AES-256-GCM)
├── data/
│   ├── auth/                 # SupabaseAuthGateway & AuthRepositoryImpl
│   ├── calls/                # CallHistoryRepositoryImpl (/calls sync)
│   ├── config/               # AppConfigRepositoryImpl
│   ├── contacts/             # ContactsRepositoryImpl (READ_CONTACTS + backend lookup)
│   ├── devices/              # DeviceRepositoryImpl
│   ├── recordings/           # Recordings & Transcripts metadata + signed playback repositories
│   └── sync/                 # WorkManagerSyncScheduler, SyncQueueRepositoryImpl, DakiniSyncWorker
├── di/                       # Hilt CoreProvidersModule & AppBindingsModule
├── domain/                   # Pure Kotlin domain models & repository interfaces
├── features/                 # Auth, Dialer, History, Contacts, Campaigns, Recordings, Transcripts, Profile
├── navigation/               # DakiniRootApp auth gate & 7-tab NavigationBar
└── telecom/                  # NativeTelecomController, DakiniInCallService, OngoingCallActivity,
                              # DakiniCallForegroundService, TelecomCallBus,
                              # CallLifecycleSyncCoordinator, RecordingCaptureManager,
                              # AndroidRecordingCapabilityChecker, DefaultSimSelectionManager
```

---

## 3. Native Calling, Sync & Policy Flow

1. `DialerViewModel` discovers active SIMs (`SubscriptionManager` + `TelecomManager.callCapablePhoneAccounts`) and optionally launches `RoleManager.ROLE_DIALER`.
2. `NativeTelecomController.placeCellularCall` places cellular calls via `TelecomManager.placeCall(telUri, extras)` with `EXTRA_PHONE_ACCOUNT_HANDLE`.
3. `DakiniInCallService` tracks `android.telecom.Call` callbacks via `TelecomCallBus`, starts `DakiniCallForegroundService` (`foregroundServiceType="phoneCall"`), and launches `OngoingCallActivity` for answer/reject/hold/mute/speaker/DTMF.
4. When a call disconnects, `CallLifecycleSyncCoordinator` writes `CallLogEntity` to Room and enqueues `"call_log"` (plus `"recording_upload"` ONLY if genuinely recorded with consent) into `PendingSyncDao` for `DakiniSyncWorker`.
5. Any `401` (`TOKEN_EXPIRED`) or `403` (`DEVICE_REVOKED`, `EMPLOYEE_INACTIVE`, `ORGANISATION_INACTIVE`) emits on `SessionExpiryBus`, wiping persisted tokens cleanly.
