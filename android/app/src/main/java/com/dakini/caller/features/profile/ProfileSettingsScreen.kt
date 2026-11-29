package com.dakini.caller.features.profile

import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.outlined.Logout
import androidx.compose.material.icons.outlined.Security
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Checkbox
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import androidx.hilt.navigation.compose.hiltViewModel
import androidx.lifecycle.ViewModel
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.viewModelScope
import com.dakini.caller.BuildConfig
import com.dakini.caller.core.datastore.SessionStore
import com.dakini.caller.core.designsystem.DakiniNoticeBanner
import com.dakini.caller.core.designsystem.DakiniSectionCard
import com.dakini.caller.core.designsystem.DakiniStatusPill
import com.dakini.caller.core.designsystem.NoticeTone
import com.dakini.caller.core.permissions.AppPermissionSnapshot
import com.dakini.caller.core.permissions.PermissionChecker
import com.dakini.caller.domain.models.AuthSessionState
import com.dakini.caller.domain.models.RegisteredDevice
import com.dakini.caller.domain.repositories.AppConfigRepository
import com.dakini.caller.domain.repositories.AuthRepository
import com.dakini.caller.domain.repositories.DeviceRepository
import com.dakini.caller.domain.repositories.SyncQueueRepository
import com.dakini.caller.telecom.RecordingCapabilityChecker
import com.dakini.caller.telecom.RecordingCapabilityReport
import dagger.hilt.android.lifecycle.HiltViewModel
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharingStarted
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.stateIn
import kotlinx.coroutines.launch
import javax.inject.Inject

@HiltViewModel
class ProfileSettingsViewModel @Inject constructor(
    private val authRepository: AuthRepository,
    private val deviceRepository: DeviceRepository,
    private val appConfigRepository: AppConfigRepository,
    private val syncQueueRepository: SyncQueueRepository,
    private val sessionStore: SessionStore,
    private val permissionChecker: PermissionChecker,
    private val recordingCapabilityChecker: RecordingCapabilityChecker,
) : ViewModel() {

    val sessionState: StateFlow<AuthSessionState> = authRepository.sessionState
    val localDevice: StateFlow<RegisteredDevice?> = deviceRepository.observeLocalDevice()
        .stateIn(viewModelScope, SharingStarted.WhileSubscribed(5000), null)
    val pendingSyncCount: StateFlow<Int> = syncQueueRepository.observePendingCount()
        .stateIn(viewModelScope, SharingStarted.WhileSubscribed(5000), 0)
    val consentAccepted: StateFlow<Boolean> = sessionStore.observeConsentNoticeAccepted()
        .stateIn(viewModelScope, SharingStarted.WhileSubscribed(5000), false)

    private val _capabilityReport = MutableStateFlow(recordingCapabilityChecker.inspectCapability())
    val capabilityReport: StateFlow<RecordingCapabilityReport> = _capabilityReport.asStateFlow()

    private val _permissions = MutableStateFlow(permissionChecker.currentSnapshot())
    val permissions: StateFlow<AppPermissionSnapshot> = _permissions.asStateFlow()

    private val _statusMessage = MutableStateFlow<String?>(null)
    val statusMessage: StateFlow<String?> = _statusMessage.asStateFlow()

    fun requiredMicPermission(): String = permissionChecker.requiredPermissionForRecording()

    fun onMicPermissionChanged() {
        _permissions.value = permissionChecker.currentSnapshot()
        _capabilityReport.value = recordingCapabilityChecker.inspectCapability()
        viewModelScope.launch {
            runCatching { deviceRepository.registerCurrentDevice() }
        }
    }

    fun refreshDeviceAndConfig() {
        _permissions.value = permissionChecker.currentSnapshot()
        _capabilityReport.value = recordingCapabilityChecker.inspectCapability()
        viewModelScope.launch {
            val result = runCatching {
                deviceRepository.registerCurrentDevice()
                deviceRepository.sendHeartbeat()
                appConfigRepository.refreshBootstrapConfig()
            }
            _statusMessage.value = if (result.isSuccess) {
                "Device capability & configuration refreshed from backend."
            } else {
                result.exceptionOrNull()?.message ?: "Refresh failed."
            }
        }
    }

    fun setConsentAccepted(accepted: Boolean) {
        viewModelScope.launch {
            sessionStore.setConsentNoticeAccepted(accepted)
        }
    }

    fun signOut() {
        viewModelScope.launch {
            authRepository.signOut()
        }
    }
}

@Composable
fun ProfileSettingsScreen(
    viewModel: ProfileSettingsViewModel = hiltViewModel(),
) {
    val session by viewModel.sessionState.collectAsStateWithLifecycle()
    val device by viewModel.localDevice.collectAsStateWithLifecycle()
    val pendingCount by viewModel.pendingSyncCount.collectAsStateWithLifecycle()
    val permissions by viewModel.permissions.collectAsStateWithLifecycle()
    val capabilityReport by viewModel.capabilityReport.collectAsStateWithLifecycle()
    val consentAccepted by viewModel.consentAccepted.collectAsStateWithLifecycle()
    val statusMessage by viewModel.statusMessage.collectAsStateWithLifecycle()

    val micPermLauncher = rememberLauncherForActivityResult(
        contract = ActivityResultContracts.RequestPermission(),
    ) {
        viewModel.onMicPermissionChanged()
    }

    val authed = session as? AuthSessionState.Authenticated ?: return

    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(16.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        Text("Profile & Settings", style = MaterialTheme.typography.titleLarge)

        statusMessage?.let { msg ->
            DakiniNoticeBanner(
                title = "Sync Status",
                message = msg,
                tone = NoticeTone.INFO,
            )
        }

        DakiniSectionCard(
            title = authed.employee.fullName,
            subtitle = "${authed.employee.organisationName} • ${authed.employee.primaryRole}",
        ) {
            KeyValueRow("Email", authed.employee.email)
            KeyValueRow("Employee ID", authed.employee.employeeId.take(12) + "…")
            KeyValueRow("Backend API", BuildConfig.API_BASE_URL)
        }

        DakiniSectionCard(
            title = "Device Registration",
            subtitle = "Enforced by Dakini Backend (revoked devices are blocked automatically)",
        ) {
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Text(
                    device?.let { "${it.manufacturer} ${it.model}" } ?: "Pending registration",
                    style = MaterialTheme.typography.bodyLarge,
                )
                DakiniStatusPill(label = device?.status?.name ?: "NOT_REGISTERED")
            }
            Spacer(modifier = Modifier.height(8.dp))
            KeyValueRow("Device ID", device?.id?.take(12)?.plus("…") ?: "—")
            KeyValueRow("OS / App", device?.let { "Android ${it.osVersion} / v${it.appVersion}" } ?: "—")
            KeyValueRow("Recording Check", capabilityReport.state.name)
            Spacer(modifier = Modifier.height(10.dp))
            OutlinedButton(
                onClick = viewModel::refreshDeviceAndConfig,
                modifier = Modifier.fillMaxWidth(),
            ) {
                Text("Refresh Device Status & Config")
            }
        }

        DakiniSectionCard(
            title = "Bootstrap Config & Sync",
            subtitle = "Version v${authed.bootstrapConfig?.configVersion ?: "-"} • $pendingCount pending ops",
        ) {
            KeyValueRow(
                "Enabled Modules",
                authed.bootstrapConfig?.enabledModules?.joinToString(", ") ?: "Default",
            )
            KeyValueRow(
                "Campaigns Enabled",
                if (authed.bootstrapConfig?.campaignsEnabled == true) "Yes" else "No",
            )
            KeyValueRow(
                "Org Recording Policy",
                if (authed.bootstrapConfig?.recordingEnabled == true) "Enabled" else "Disabled (Admin)",
            )
        }

        DakiniSectionCard(
            title = "Permissions & Privacy Disclosure",
            subtitle = "No Accessibility workarounds, SMS reading, or IMEI tracking",
        ) {
            KeyValueRow("Contacts (READ_CONTACTS)", if (permissions.contactsGranted) "Granted" else "Not Granted")
            KeyValueRow("Calling (CALL_PHONE)", if (permissions.callPhoneGranted) "Granted" else "Not Granted")
            KeyValueRow("Phone State (SIM)", if (permissions.phoneStateGranted) "Granted" else "Not Granted")
            KeyValueRow("Microphone (RECORD_AUDIO)", if (permissions.recordAudioGranted) "Granted" else "Not Granted")
            KeyValueRow("Default Dialer Role", if (permissions.isDefaultDialerRoleHeld) "Held" else "Not Requested (Phase 4)")
            if (!permissions.recordAudioGranted) {
                Spacer(modifier = Modifier.height(8.dp))
                OutlinedButton(
                    onClick = { micPermLauncher.launch(viewModel.requiredMicPermission()) },
                    modifier = Modifier.fillMaxWidth(),
                ) {
                    Text("Allow Microphone Permission")
                }
            }
            Spacer(modifier = Modifier.height(8.dp))
            Row(verticalAlignment = Alignment.CenterVertically) {
                Checkbox(
                    checked = consentAccepted,
                    onCheckedChange = viewModel::setConsentAccepted,
                )
                Text(
                    text = "I acknowledge company cellular calling and recording consent policies.",
                    style = MaterialTheme.typography.bodyMedium,
                )
            }
        }

        Button(
            onClick = viewModel::signOut,
            colors = ButtonDefaults.buttonColors(containerColor = MaterialTheme.colorScheme.error),
            modifier = Modifier
                .fillMaxWidth()
                .height(50.dp),
        ) {
            Icon(Icons.AutoMirrored.Outlined.Logout, contentDescription = null)
            Text("Sign Out", modifier = Modifier.padding(start = 8.dp))
        }
    }
}

@Composable
private fun KeyValueRow(label: String, value: String) {
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .padding(vertical = 3.dp),
        horizontalArrangement = Arrangement.SpaceBetween,
    ) {
        Text(
            text = label,
            style = MaterialTheme.typography.bodyMedium,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )
        Text(
            text = value,
            style = MaterialTheme.typography.bodyMedium,
            color = MaterialTheme.colorScheme.onSurface,
        )
    }
}
