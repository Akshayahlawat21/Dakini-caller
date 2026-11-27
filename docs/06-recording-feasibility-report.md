# 06 — Cellular Call-Recording Feasibility Report (Android 10–16)

## 1. Executive Summary

Under Part 3 and Part 8.7 of the Dakini Caller requirements:
- Calls **must** use the physical SIM on the cellular network (no VoIP/SIP).
- Recording **must** use only lawful, officially supported mechanisms (no Accessibility-service workarounds, no hidden recording tricks, no rooting assumptions, and no false claims of success when audio cannot be captured).

**Technical Conclusion**:
1. **Standard Third-Party / Play Store Android Apps (`ROLE_DIALER`)**: Android 10–15 intentionally blocks non-system third-party apps from capturing **both sides (Tx + Rx)** of a cellular PSTN voice call.
2. **Enterprise / Pre-Installed / Platform-Signed Devices**: Two-way capture via `MediaRecorder.AudioSource.VOICE_CALL` is technically possible **only** if the app holds the privileged `android.permission.CAPTURE_AUDIO_OUTPUT` permission (granted exclusively to system/pre-installed privileged OEM or platform-signed MDM images, never regular third-party installs).
3. **Dakini Caller Design Mandate**: The app must execute a runtime `RecordingCapabilityChecker` and honestly surface the device's actual capability (`PRIVILEGED_TWO_WAY`, `UPLINK_MIC_ONLY` if explicitly permitted by org policy with visible disclosure, or `UNSUPPORTED_TWO_WAY`), never faking two-way call capture.

---

## 2. Detailed API & Policy Investigation

| Mechanism | Target Audio | Android 10–15 Behavior for Regular Third-Party Apps | Play Store Policy / Compliance | Feasibility for Dakini Caller |
| :--- | :--- | :--- | :--- | :--- |
| **`MediaRecorder.AudioSource.VOICE_CALL`** | Uplink (mic) + Downlink (caller) | **Blocked** unless holding `CAPTURE_AUDIO_OUTPUT` (`signature\|privileged`). Fails with `SecurityException` / `RuntimeException` on `prepare()`/`start()`. | N/A (OS blocks at runtime) | **Only viable on company-owned privileged/OEM-signed builds**; unsupported on standard sideloaded/Play builds. |
| **`AudioPlaybackCaptureConfiguration`** (`MediaProjection`) | App playback audio | Explicitly restricts capture to `USAGE_UNKNOWN`, `USAGE_GAME`, `USAGE_MEDIA`. **Blocks `USAGE_VOICE_COMMUNICATION` and PSTN telephony streams.** | Compliant for media, useless for cellular voice | **Infeasible** for cellular calls (produces silence / fails). |
| **`AccessibilityService` audio routing / sniffing** | Downlink workaround | Restricted settings on Android 13+; OEM dependent. | **Explicitly banned** by Google Play Developer Policy (May 2022) & prohibited by Part 8.7. | **Rejected (Prohibited)**. |
| **`MediaRecorder.AudioSource.MIC` / `VOICE_RECOGNITION`** during `MODE_IN_CALL` | Local microphone (uplink) | May fail if telephony subsystem holds exclusive mic focus on certain chipsets/OS versions; when allowed, captures **employee microphone only** (remote party is routed to earpiece, not mic; speakerphone bleed is unreliable and low quality). | Requires `RECORD_AUDIO` + `FOREGROUND_SERVICE_MICROPHONE` + clear visible consent indicator. | **Limited / Optional**: Can support **uplink-only / post-call agent voice summary** only when explicitly labeled as such; **never** advertised as two-way recording. |
| **Root / Magisk / Kernel Mods** | Direct HAL mixer | Requires unlocked bootloader & root. | Explicitly prohibited by Part 8.7 & enterprise security. | **Rejected (Prohibited)**. |

---

## 3. Architectural Handling in Dakini Caller

### Runtime Capability Matrix (`RecordingCapabilityStatus`)
On app startup, `RecordingCapabilityChecker` inspects:
1. `ContextCompat.checkSelfPermission(context, Manifest.permission.CAPTURE_AUDIO_OUTPUT) == PERMISSION_GRANTED`
2. Runtime `RECORD_AUDIO` permission state + active `RoleManager.ROLE_DIALER` state.
3. Device metadata (`Build.MANUFACTURER`, `Build.MODEL`, `Build.VERSION.SDK_INT`) synced to `devices.recording_capability`.

Resulting explicit states reported to both the Android UI and Dakini Backend:
- **`SYSTEM_TWO_WAY_SUPPORTED`**: Device/build genuinely holds `CAPTURE_AUDIO_OUTPUT` (e.g., dedicated OEM/enterprise image). Both Tx+Rx recording via `VOICE_CALL` can proceed after visible consent confirmation.
- **`UPLINK_ONLY_SUPPORTED`**: Standard unprivileged device where `RECORD_AUDIO` succeeds during calls or post-call memos, capturing employee side only — UI clearly displays *"Employee Mic Only (Remote Caller Audio Restricted by Android)"*.
- **`UNSUPPORTED`**: Android or device audio HAL denies capture during active cellular call (or org policy disables recording). UI disables recording toggle, explains OS restriction clearly, marks `call_logs.recording_status = "unsupported"` and `call_transcripts.status = "unsupported"`, and **never creates an empty/fake recording**.

---

## 4. Phase 6 Physical-Device Verification Plan

Before marking call recording supported for any client rollout, Dakini Caller must run a physical-device test matrix across target company handsets (e.g., Samsung OneUI, Xiaomi HyperOS/MIUI, Pixel/AOSP, OnePlus/ColorOS on Android 12–15):
1. Verify `TelecomManager.placeCall` + `InCallService` active state with SIM 1 and SIM 2.
2. Probe `CAPTURE_AUDIO_OUTPUT` grant status.
3. Probe `AudioRecord`/`MediaRecorder` during active PSTN call (`MODE_IN_CALL`) on both earpiece and speakerphone.
4. Record exact observed behavior (success / `SecurityException` / silent audio / uplink-only) in `TEST_REPORT.md` per device model.
