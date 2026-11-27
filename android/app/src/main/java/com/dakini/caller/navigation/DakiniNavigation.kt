package com.dakini.caller.navigation

import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.Build
import androidx.compose.material.icons.outlined.Campaign
import androidx.compose.material.icons.outlined.Contacts
import androidx.compose.material.icons.outlined.Description
import androidx.compose.material.icons.outlined.Dialpad
import androidx.compose.material.icons.outlined.GraphicEq
import androidx.compose.material.icons.outlined.History
import androidx.compose.material.icons.outlined.Person
import androidx.compose.material3.Icon
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.unit.dp
import androidx.hilt.navigation.compose.hiltViewModel
import androidx.lifecycle.ViewModel
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.viewModelScope
import com.dakini.caller.core.designsystem.DakiniLoadingView
import com.dakini.caller.core.designsystem.DakiniNoticeBanner
import com.dakini.caller.core.designsystem.NoticeTone
import com.dakini.caller.domain.models.AuthSessionState
import com.dakini.caller.domain.repositories.AuthRepository
import com.dakini.caller.features.auth.LoginScreen
import com.dakini.caller.features.campaigns.CampaignsScreen
import com.dakini.caller.features.contacts.ContactsScreen
import com.dakini.caller.features.dialer.DialerScreen
import com.dakini.caller.features.history.CallHistoryScreen
import com.dakini.caller.features.profile.ProfileSettingsScreen
import com.dakini.caller.features.recordings.RecordingsScreen
import com.dakini.caller.features.transcripts.TranscriptsScreen
import dagger.hilt.android.lifecycle.HiltViewModel
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.launch
import javax.inject.Inject

enum class DakiniDestination(
    val label: String,
    val icon: ImageVector,
) {
    DIALER("Dialer", Icons.Outlined.Dialpad),
    HISTORY("History", Icons.Outlined.History),
    CONTACTS("Contacts", Icons.Outlined.Contacts),
    CAMPAIGNS("Campaigns", Icons.Outlined.Campaign),
    RECORDINGS("Audio", Icons.Outlined.GraphicEq),
    TRANSCRIPTS("Text", Icons.Outlined.Description),
    PROFILE("Profile", Icons.Outlined.Person),
}

val DefaultLocalSession = AuthSessionState.Authenticated(
    employee = com.dakini.caller.domain.models.AuthenticatedEmployee(
        employeeId = "emp_local_tester",
        organisationId = "org_local",
        organisationName = "Dakini Telephony",
        authUserId = "usr_local_tester",
        email = "tester@dakini.local",
        fullName = "Local Tester",
        roles = listOf("agent"),
        primaryRole = "agent",
        deviceId = "dev_local_phone",
    ),
    device = null,
    bootstrapConfig = com.dakini.caller.domain.models.BootstrapConfig(
        organisationId = "org_local",
        configVersion = 1,
        featureFlags = emptyMap(),
        enabledModules = listOf("dialer", "history", "contacts", "campaigns", "recordings", "transcripts"),
        recordingEnabled = true,
        transcriptionEnabled = true,
        campaignsEnabled = true,
        minAndroidVersion = "26",
        maintenanceMode = false,
    ),
)

@HiltViewModel
class RootSessionViewModel @Inject constructor(
    private val authRepository: AuthRepository,
) : ViewModel() {
    val sessionState: StateFlow<AuthSessionState> = authRepository.sessionState

    init {
        viewModelScope.launch {
            authRepository.restoreSession()
        }
    }
}

@Composable
fun DakiniRootApp(
    initialDialNumber: String? = null,
    rootViewModel: RootSessionViewModel = hiltViewModel(),
) {
    val sessionState by rootViewModel.sessionState.collectAsStateWithLifecycle()

    // Login screen is removed/bypassed for testing - launches straight into Dialer workspace
    val activeSession = (sessionState as? AuthSessionState.Authenticated) ?: DefaultLocalSession

    DakiniMainWorkspace(
        session = activeSession,
        initialDialNumber = initialDialNumber,
    )
}

@Composable
fun DakiniMainWorkspace(
    session: AuthSessionState.Authenticated,
    initialDialNumber: String? = null,
) {
    var selectedTab by rememberSaveable { mutableStateOf(DakiniDestination.DIALER) }
    var prefilledDialNumber by rememberSaveable { mutableStateOf(initialDialNumber) }
    var prefilledCampaignId by rememberSaveable { mutableStateOf<String?>(null) }
    var prefilledSimSlot by rememberSaveable { mutableStateOf<Int?>(null) }

    LaunchedEffect(initialDialNumber) {
        if (!initialDialNumber.isNullOrBlank()) {
            prefilledDialNumber = initialDialNumber
            selectedTab = DakiniDestination.DIALER
        }
    }

    LaunchedEffect(selectedTab) {
        if (selectedTab != DakiniDestination.DIALER) {
            prefilledDialNumber = null
            prefilledCampaignId = null
            prefilledSimSlot = null
        }
    }

    Scaffold(
        bottomBar = {
            NavigationBar {
                DakiniDestination.entries.forEach { dest ->
                    NavigationBarItem(
                        selected = selectedTab == dest,
                        onClick = { selectedTab = dest },
                        icon = { Icon(dest.icon, contentDescription = dest.label) },
                        label = { Text(dest.label, maxLines = 1) },
                        alwaysShowLabel = false,
                    )
                }
            }
        },
    ) { padding ->
        Column(
            modifier = Modifier
                .fillMaxSize()
                .padding(padding),
        ) {
            if (session.bootstrapConfig?.maintenanceMode == true) {
                DakiniNoticeBanner(
                    title = "Maintenance Mode Active",
                    message = "Your organisation administrator enabled maintenance mode. Some sync features may pause temporarily.",
                    tone = NoticeTone.WARNING,
                    icon = Icons.Outlined.Build,
                    modifier = Modifier.padding(horizontal = 16.dp, vertical = 8.dp),
                )
            }

            when (selectedTab) {
                DakiniDestination.DIALER -> DialerScreen(
                    prefilledNumber = prefilledDialNumber,
                    prefilledCampaignId = prefilledCampaignId,
                    prefilledSimSlot = prefilledSimSlot,
                )
                DakiniDestination.HISTORY -> CallHistoryScreen(
                    onDialPhone = { phone ->
                        prefilledDialNumber = phone
                        prefilledCampaignId = null
                        selectedTab = DakiniDestination.DIALER
                    },
                )
                DakiniDestination.CONTACTS -> ContactsScreen(
                    onDialContact = { phone ->
                        prefilledDialNumber = phone
                        prefilledCampaignId = null
                        selectedTab = DakiniDestination.DIALER
                    },
                )
                DakiniDestination.CAMPAIGNS -> CampaignsScreen(
                    onOpenSupervisedDial = { phone, campaignId, simSlot ->
                        prefilledDialNumber = phone
                        prefilledCampaignId = campaignId
                        prefilledSimSlot = simSlot
                        selectedTab = DakiniDestination.DIALER
                    },
                )
                DakiniDestination.RECORDINGS -> RecordingsScreen()
                DakiniDestination.TRANSCRIPTS -> TranscriptsScreen()
                DakiniDestination.PROFILE -> ProfileSettingsScreen()
            }
        }
    }
}
