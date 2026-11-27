# Android Permissions, Telecom Boundaries & Privacy Guide

## 1. Declared Permissions (`AndroidManifest.xml`)

| Permission | Purpose | When Requested |
| :--- | :--- | :--- |
| `INTERNET` | HTTPS communication with Supabase Auth & Dakini Backend | Install-time (normal) |
| `ACCESS_NETWORK_STATE` | WorkManager `NetworkType.CONNECTED` constraint & offline awareness | Install-time (normal) |
| `READ_CONTACTS` | Local caller identification & dialer contact lookup | Runtime, only on Contacts screen |
| `CALL_PHONE` | Initiating native SIM calls via `TelecomManager.placeCall` | Runtime, only when dialing |
| `READ_PHONE_STATE` | Discovering active SIM slots & operator names via `SubscriptionManager` | Runtime, alongside Dialer SIM selection |
| `MANAGE_OWN_CALLS` | Telecom framework awareness alongside `InCallService` | Install-time (normal) |
| `FOREGROUND_SERVICE` / `FOREGROUND_SERVICE_PHONE_CALL` | Explicit active cellular call notification via `DakiniCallForegroundService` | Active call lifecycle |
| `POST_NOTIFICATIONS` | Ongoing call & sync notifications on Android 13+ | Runtime, when needed |
| `RECORD_AUDIO` | Consented local/uplink capture strictly when org policy & hardware allow | Runtime, only when supported & consented |

---

## 2. Explicitly Prohibited Permissions & Practices

Dakini Caller **never** declares or uses:
- `CAPTURE_AUDIO_OUTPUT` in `AndroidManifest.xml` (reserved for system/OEM packages; cannot be granted to standard Play apps).
- `BIND_ACCESSIBILITY_SERVICE` for call audio capture (violates Google Play policy and security boundaries).
- `READ_SMS` / `SEND_SMS` / `RECEIVE_SMS`.
- `ACCESS_FINE_LOCATION` / `ACCESS_COARSE_LOCATION`.
- `READ_CALL_LOG` / `WRITE_CALL_LOG` (Dakini Caller maintains its own app-managed `call_logs` Room table).
- IMEI (`TelephonyManager.getImei()`), IMSI, or hardware serial numbers (`Build.getSerial()`). Device registration uses an app-scoped UUID stored in private DataStore.

---

## 3. Cellular Recording & Telecom Restrictions

1. **Physical SIM Only**: No VoIP, SIP, Asterisk, or internet-based voice calling. Calls use `TelecomManager.placeCall` and `DakiniInCallService` (`BIND_INCALL_SERVICE`).
2. **Android 10–15 Call Recording Reality**: Standard third-party apps cannot capture both uplink and downlink PSTN call audio. `AndroidRecordingCapabilityChecker` probes genuine OS capability and reports `UNSUPPORTED` unless the app genuinely holds `CAPTURE_AUDIO_OUTPUT` (e.g., an enterprise OEM/MDM system build).
3. **No Fake Recording**: `RecordingCaptureManager` aborts cleanly without emitting empty or simulated files unless recording policy is enabled, consent is confirmed, and hardware capability permits capture.
