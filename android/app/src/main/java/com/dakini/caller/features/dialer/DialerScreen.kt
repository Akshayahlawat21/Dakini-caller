package com.dakini.caller.features.dialer

import android.content.Intent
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
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.outlined.Backspace
import androidx.compose.material.icons.outlined.Call
import androidx.compose.material.icons.outlined.Clear
import androidx.compose.material.icons.outlined.Info
import androidx.compose.material.icons.outlined.Mic
import androidx.compose.material.icons.outlined.PhoneInTalk
import androidx.compose.material.icons.outlined.SimCard
import androidx.compose.material.icons.outlined.VerifiedUser
import androidx.compose.material.icons.outlined.WarningAmber
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.FilterChip
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.hilt.navigation.compose.hiltViewModel
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.dakini.caller.core.database.entity.ContactEntity
import com.dakini.caller.core.designsystem.DakiniNoticeBanner
import com.dakini.caller.core.designsystem.DakiniSectionCard
import com.dakini.caller.core.designsystem.NoticeTone
import com.dakini.caller.core.designsystem.Teal600
import com.dakini.caller.telecom.CallUiState
import com.dakini.caller.telecom.OngoingCallActivity
import com.dakini.caller.telecom.SimSlotInfo

private val DIAL_PAD_ROWS = listOf(
    listOf("1" to "", "2" to "ABC", "3" to "DEF"),
    listOf("4" to "GHI", "5" to "JKL", "6" to "MNO"),
    listOf("7" to "PQRS", "8" to "TUV", "9" to "WXYZ"),
    listOf("*" to "", "0" to "+", "#" to ""),
)

@Composable
fun DialerScreen(
    prefilledNumber: String? = null,
    prefilledCampaignId: String? = null,
    prefilledSimSlot: Int? = null,
    viewModel: DialerViewModel = hiltViewModel(),
) {
    val context = LocalContext.current
    val uiState by viewModel.uiState.collectAsStateWithLifecycle()
    val sims by viewModel.availableSims.collectAsStateWithLifecycle()
    val selectedSim by viewModel.selectedSimSlot.collectAsStateWithLifecycle()
    val callState by viewModel.callUiState.collectAsStateWithLifecycle()
    val matches by viewModel.matchingContacts.collectAsStateWithLifecycle()

    LaunchedEffect(prefilledNumber, prefilledCampaignId, prefilledSimSlot) {
        if (!prefilledNumber.isNullOrBlank()) {
            viewModel.setNumber(prefilledNumber, prefilledCampaignId, prefilledSimSlot)
        }
    }

    val permLauncher = rememberLauncherForActivityResult(
        contract = ActivityResultContracts.RequestMultiplePermissions(),
    ) {
        viewModel.refreshTelecomState()
    }

    val defaultDialerLauncher = rememberLauncherForActivityResult(
        contract = ActivityResultContracts.StartActivityForResult(),
    ) {
        viewModel.refreshTelecomState()
    }

    val micPermissionLauncher = rememberLauncherForActivityResult(
        contract = ActivityResultContracts.RequestPermission(),
    ) { granted ->
        viewModel.onMicPermissionResult(granted)
    }

    DialerScreenContent(
        uiState = uiState,
        sims = sims,
        selectedSim = selectedSim,
        callState = callState,
        matchingContacts = matches,
        onDigitClick = viewModel::appendDigit,
        onBackspace = viewModel::backspace,
        onClear = viewModel::clearNumber,
        onSelectSim = viewModel::selectSim,
        onSelectContact = { viewModel.setNumber(it.phoneNumber, uiState.activeCampaignId) },
        onRequestPermissions = {
            val missing = viewModel.missingPermissions()
            if (missing.isNotEmpty()) {
                permLauncher.launch(missing.toTypedArray())
            }
        },
        onRequestDefaultDialer = {
            val intent = viewModel.requestDefaultDialerIntent()
            if (intent != null) {
                defaultDialerLauncher.launch(intent)
            }
        },
        onRequestMicPermission = {
            micPermissionLauncher.launch(viewModel.recordingPermission())
        },
        onAcceptRecordingConsent = viewModel::acceptRecordingConsent,
        onOpenOngoingCall = {
            context.startActivity(
                Intent(context, OngoingCallActivity::class.java).apply {
                    addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP)
                },
            )
        },
        onCallClick = viewModel::initiateCall,
    )
}

@Composable
fun DialerScreenContent(
    uiState: DialerUiState,
    sims: List<SimSlotInfo>,
    selectedSim: Int?,
    callState: CallUiState,
    matchingContacts: List<ContactEntity>,
    onDigitClick: (String) -> Unit,
    onBackspace: () -> Unit,
    onClear: () -> Unit,
    onSelectSim: (Int) -> Unit,
    onSelectContact: (ContactEntity) -> Unit,
    onRequestPermissions: () -> Unit,
    onRequestDefaultDialer: () -> Unit = {},
    onRequestMicPermission: () -> Unit = {},
    onAcceptRecordingConsent: () -> Unit = {},
    onOpenOngoingCall: () -> Unit = {},
    onCallClick: () -> Unit,
) {
    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(16.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        if (!uiState.hasCallingPermissions) {
            DakiniNoticeBanner(
                title = "Phone & SIM Permissions Required",
                message = "Grant CALL_PHONE and READ_PHONE_STATE to discover SIM slots and place native cellular calls.",
                tone = NoticeTone.WARNING,
                icon = Icons.Outlined.WarningAmber,
            )
            OutlinedButton(
                onClick = onRequestPermissions,
                modifier = Modifier.fillMaxWidth(),
            ) {
                Text("Grant Calling Permissions")
            }
        } else if (!uiState.isDefaultDialer) {
            DakiniNoticeBanner(
                title = "Default Phone App Optional",
                message = "Set Dakini Caller as default dialer to enable native full-screen incoming and in-call controls via InCallService.",
                tone = NoticeTone.INFO,
                icon = Icons.Outlined.Info,
            )
            OutlinedButton(
                onClick = onRequestDefaultDialer,
                modifier = Modifier.fillMaxWidth(),
            ) {
                Text("Set as Default Dialer")
            }
        }

        if (uiState.recordingPolicyEnabled && !uiState.recordAudioGranted) {
            DakiniNoticeBanner(
                title = "Microphone Permission Needed for Recording",
                message = "Org recording is enabled. Android restricts two-way PSTN audio for standard apps; grant Microphone access for Employee Mic Only (uplink) recording.",
                tone = NoticeTone.INFO,
                icon = Icons.Outlined.Mic,
            )
            OutlinedButton(
                onClick = onRequestMicPermission,
                modifier = Modifier.fillMaxWidth(),
            ) {
                Text("Allow Microphone Recording")
            }
        } else if (uiState.recordingPolicyEnabled && uiState.recordAudioGranted && !uiState.recordingConsentAccepted) {
            DakiniNoticeBanner(
                title = "Recording Consent Required",
                message = "Acknowledge company call recording policy before audio capture starts on SIM calls.",
                tone = NoticeTone.WARNING,
                icon = Icons.Outlined.VerifiedUser,
            )
            OutlinedButton(
                onClick = onAcceptRecordingConsent,
                modifier = Modifier.fillMaxWidth(),
            ) {
                Text("Acknowledge Recording Policy")
            }
        }

        if (callState is CallUiState.Active || callState is CallUiState.Ringing || callState is CallUiState.Preparing) {
            DakiniNoticeBanner(
                title = "Native Cellular Call Active",
                message = "Cellular call running via Android Telecom APIs.",
                tone = NoticeTone.SUCCESS,
                icon = Icons.Outlined.PhoneInTalk,
            )
            Button(
                onClick = onOpenOngoingCall,
                modifier = Modifier.fillMaxWidth(),
            ) {
                Text("Open Call Controls")
            }
        } else if (callState is CallUiState.Disconnected) {
            DakiniNoticeBanner(
                title = "Call Ended",
                message = callState.reason,
                tone = NoticeTone.INFO,
                icon = Icons.Outlined.Info,
            )
        }

        if (uiState.activeCampaignId != null) {
            DakiniNoticeBanner(
                title = "Supervised Campaign Dial",
                message = "Calling queued campaign contact via your SIM; return to Campaigns tab after call to log outcome.",
                tone = NoticeTone.INFO,
            )
        }

        uiState.validationError?.let { err ->
            DakiniNoticeBanner(
                title = "Invalid Number",
                message = err,
                tone = NoticeTone.ERROR,
                icon = Icons.Outlined.WarningAmber,
            )
        }

        DakiniSectionCard(
            title = "SIM Selection",
            subtitle = if (sims.isEmpty()) "No active SIM metadata exposed yet" else "Select cellular SIM slot",
        ) {
            if (sims.isEmpty()) {
                Row(
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    FilterChip(
                        selected = (selectedSim ?: 1) == 1,
                        onClick = { onSelectSim(1) },
                        label = { Text("SIM 1 (Default)") },
                        leadingIcon = { Icon(Icons.Outlined.SimCard, contentDescription = null) },
                    )
                    FilterChip(
                        selected = selectedSim == 2,
                        onClick = { onSelectSim(2) },
                        label = { Text("SIM 2") },
                        leadingIcon = { Icon(Icons.Outlined.SimCard, contentDescription = null) },
                    )
                }
            } else {
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    sims.forEach { sim ->
                        FilterChip(
                            selected = selectedSim == sim.slotIndex,
                            onClick = { onSelectSim(sim.slotIndex) },
                            label = { Text("SIM ${sim.slotIndex}: ${sim.carrierName}") },
                            leadingIcon = { Icon(Icons.Outlined.SimCard, contentDescription = null) },
                        )
                    }
                }
            }
        }

        DakiniSectionCard {
            Row(
                modifier = Modifier.fillMaxWidth(),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.SpaceBetween,
            ) {
                IconButton(
                    onClick = onClear,
                    enabled = uiState.phoneNumber.isNotEmpty(),
                ) {
                    Icon(Icons.Outlined.Clear, contentDescription = "Clear number")
                }
                Text(
                    text = uiState.phoneNumber.ifEmpty { "Enter number" },
                    style = MaterialTheme.typography.headlineMedium,
                    color = if (uiState.phoneNumber.isEmpty()) {
                        MaterialTheme.colorScheme.onSurfaceVariant
                    } else {
                        MaterialTheme.colorScheme.onSurface
                    },
                    textAlign = TextAlign.Center,
                    modifier = Modifier.weight(1f),
                )
                IconButton(
                    onClick = onBackspace,
                    enabled = uiState.phoneNumber.isNotEmpty(),
                ) {
                    Icon(Icons.AutoMirrored.Outlined.Backspace, contentDescription = "Delete digit")
                }
            }

            if (matchingContacts.isNotEmpty()) {
                Spacer(modifier = Modifier.height(8.dp))
                matchingContacts.take(3).forEach { contact ->
                    TextButton(
                        onClick = { onSelectContact(contact) },
                        modifier = Modifier.fillMaxWidth(),
                    ) {
                        Text("${contact.displayName} • ${contact.phoneNumber}")
                    }
                }
            }
        }

        Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
            DIAL_PAD_ROWS.forEach { row ->
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceEvenly,
                ) {
                    row.forEach { (digit, letters) ->
                        DialPadKey(
                            digit = digit,
                            letters = letters,
                            onClick = { onDigitClick(digit) },
                        )
                    }
                }
            }
        }

        Row(
            modifier = Modifier
                .fillMaxWidth()
                .padding(top = 6.dp),
            horizontalArrangement = Arrangement.Center,
            verticalAlignment = Alignment.CenterVertically,
        ) {
            OutlinedButton(
                onClick = { onDigitClick("+") },
                modifier = Modifier.padding(end = 16.dp),
            ) {
                Text("+")
            }
            Button(
                onClick = onCallClick,
                colors = ButtonDefaults.buttonColors(containerColor = Teal600),
                shape = CircleShape,
                modifier = Modifier.size(64.dp),
            ) {
                Icon(
                    imageVector = Icons.Outlined.Call,
                    contentDescription = "Place cellular call",
                    modifier = Modifier.size(28.dp),
                )
            }
        }
    }
}

@Composable
private fun DialPadKey(
    digit: String,
    letters: String,
    onClick: () -> Unit,
) {
    Surface(
        onClick = onClick,
        shape = CircleShape,
        color = MaterialTheme.colorScheme.surface,
        tonalElevation = 1.dp,
        modifier = Modifier.size(72.dp),
    ) {
        Column(
            modifier = Modifier.fillMaxSize(),
            horizontalAlignment = Alignment.CenterHorizontally,
            verticalArrangement = Arrangement.Center,
        ) {
            Text(
                text = digit,
                fontSize = 24.sp,
                fontWeight = FontWeight.Medium,
                color = MaterialTheme.colorScheme.onSurface,
            )
            if (letters.isNotEmpty()) {
                Text(
                    text = letters,
                    fontSize = 10.sp,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
        }
    }
}
