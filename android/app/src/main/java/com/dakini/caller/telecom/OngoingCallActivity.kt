package com.dakini.caller.telecom

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.outlined.VolumeUp
import androidx.compose.material.icons.outlined.Call
import androidx.compose.material.icons.outlined.CallEnd
import androidx.compose.material.icons.outlined.Dialpad
import androidx.compose.material.icons.outlined.Mic
import androidx.compose.material.icons.outlined.MicOff
import androidx.compose.material.icons.outlined.Pause
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.FilledTonalIconButton
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.dakini.caller.core.designsystem.DakiniCallerTheme
import com.dakini.caller.core.designsystem.DakiniStatusPill
import com.dakini.caller.core.designsystem.Teal600
import com.dakini.caller.domain.models.RecordingCapabilityState
import dagger.hilt.android.AndroidEntryPoint
import kotlinx.coroutines.delay
import javax.inject.Inject

/**
 * Full-screen native incoming and active cellular call controls screen.
 */
@AndroidEntryPoint
class OngoingCallActivity : ComponentActivity() {

    @Inject lateinit var callBus: TelecomCallBus
    @Inject lateinit var capabilityChecker: RecordingCapabilityChecker

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        setContent {
            DakiniCallerTheme {
                val state by callBus.callUiState.collectAsStateWithLifecycle()
                val capability = remember(state) { capabilityChecker.inspectCapability() }
                LaunchedEffect(state) {
                    if (state is CallUiState.Idle) {
                        finish()
                    } else if (state is CallUiState.Disconnected) {
                        delay(1200)
                        callBus.resetToIdle()
                        finish()
                    }
                }
                val recordingStatusLabel = when (val s = state) {
                    is CallUiState.Active -> when (s.captureMode) {
                        "system_two_way" -> "Recording: Two-Way System"
                        "uplink_only" -> "Recording: Employee Mic Only"
                        "disabled" -> "Recording: Disabled by Org Policy"
                        "consent_required" -> "Recording: Consent Required"
                        "failed" -> "Recording: Mic Capture Failed"
                        else -> "Recording: ${capability.state.wireValue}"
                    }
                    else -> when (capability.state) {
                        RecordingCapabilityState.SYSTEM_TWO_WAY_SUPPORTED -> "Recording: Two-Way Ready"
                        RecordingCapabilityState.UPLINK_ONLY_SUPPORTED -> "Recording: Employee Mic Ready"
                        RecordingCapabilityState.UNSUPPORTED -> "Recording: Mic Permission Needed"
                    }
                }
                OngoingCallScreenContent(
                    callState = state,
                    recordingStatusLabel = recordingStatusLabel,
                    onAnswer = callBus::answerIncomingCall,
                    onRejectOrEnd = callBus::rejectOrDisconnectCall,
                    onToggleMute = callBus::toggleMute,
                    onToggleSpeaker = callBus::toggleSpeaker,
                    onToggleHold = callBus::toggleHold,
                    onDtmfDigit = callBus::playDtmf,
                )
            }
        }
    }
}

@Composable
fun OngoingCallScreenContent(
    callState: CallUiState,
    recordingStatusLabel: String,
    onAnswer: () -> Unit,
    onRejectOrEnd: () -> Unit,
    onToggleMute: () -> Unit,
    onToggleSpeaker: () -> Unit,
    onToggleHold: () -> Unit,
    onDtmfDigit: (Char) -> Unit,
) {
    var showKeypad by remember { mutableStateOf(false) }
    var liveSeconds by remember { mutableLongStateOf(0L) }

    LaunchedEffect(callState) {
        if (callState is CallUiState.Active) {
            liveSeconds = callState.durationSeconds
            while (true) {
                delay(1000L)
                liveSeconds += 1
            }
        }
    }

    Scaffold { padding ->
        Column(
            modifier = Modifier
                .fillMaxSize()
                .padding(padding)
                .padding(24.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
            verticalArrangement = Arrangement.SpaceBetween,
        ) {
            Column(horizontalAlignment = Alignment.CenterHorizontally) {
                DakiniStatusPill(label = recordingStatusLabel)
                Spacer(modifier = Modifier.height(20.dp))
                when (callState) {
                    is CallUiState.Ringing -> {
                        Text(
                            callState.contactName ?: callState.phoneNumber,
                            style = MaterialTheme.typography.headlineMedium,
                        )
                        Text(
                            "${callState.direction.uppercase()} • SIM ${callState.simSlot ?: 1}",
                            style = MaterialTheme.typography.bodyLarge,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    }
                    is CallUiState.Active -> {
                        Text(
                            callState.contactName ?: callState.phoneNumber,
                            style = MaterialTheme.typography.headlineMedium,
                        )
                        val mm = liveSeconds / 60L
                        val ss = liveSeconds % 60L
                        Text(
                            text = if (callState.onHold) "ON HOLD" else "%02d:%02d".format(mm, ss),
                            style = MaterialTheme.typography.titleMedium,
                            color = MaterialTheme.colorScheme.primary,
                        )
                    }
                    is CallUiState.Preparing -> {
                        Text(callState.phoneNumber, style = MaterialTheme.typography.headlineMedium)
                        Text("Connecting native cellular SIM...", style = MaterialTheme.typography.bodyLarge)
                    }
                    is CallUiState.Disconnected -> {
                        Text(callState.reason, style = MaterialTheme.typography.titleLarge)
                    }
                    CallUiState.Idle -> {
                        Text("No active call", style = MaterialTheme.typography.titleLarge)
                    }
                }
            }

            if (showKeypad && callState is CallUiState.Active) {
                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    listOf(listOf('1', '2', '3'), listOf('4', '5', '6'), listOf('7', '8', '9'), listOf('*', '0', '#')).forEach { row ->
                        Row(horizontalArrangement = Arrangement.spacedBy(16.dp)) {
                            row.forEach { d ->
                                OutlinedButton(onClick = { onDtmfDigit(d) }) {
                                    Text(d.toString())
                                }
                            }
                        }
                    }
                }
            }

            Column(horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(24.dp)) {
                if (callState is CallUiState.Active) {
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.SpaceEvenly,
                    ) {
                        FilledTonalIconButton(onClick = onToggleMute) {
                            Icon(
                                if (callState.muted) Icons.Outlined.MicOff else Icons.Outlined.Mic,
                                contentDescription = "Mute",
                            )
                        }
                        FilledTonalIconButton(onClick = onToggleSpeaker) {
                            Icon(
                                Icons.AutoMirrored.Outlined.VolumeUp,
                                contentDescription = "Speaker",
                            )
                        }
                        FilledTonalIconButton(onClick = onToggleHold) {
                            Icon(Icons.Outlined.Pause, contentDescription = "Hold")
                        }
                        FilledTonalIconButton(onClick = { showKeypad = !showKeypad }) {
                            Icon(Icons.Outlined.Dialpad, contentDescription = "Keypad")
                        }
                    }
                }

                if (callState is CallUiState.Ringing && callState.direction == "inbound") {
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.SpaceEvenly,
                    ) {
                        Button(
                            onClick = onRejectOrEnd,
                            colors = ButtonDefaults.buttonColors(containerColor = Color(0xFFD32F2F)),
                            shape = CircleShape,
                            modifier = Modifier.size(64.dp),
                        ) {
                            Icon(Icons.Outlined.CallEnd, contentDescription = "Reject call")
                        }
                        Button(
                            onClick = onAnswer,
                            colors = ButtonDefaults.buttonColors(containerColor = Teal600),
                            shape = CircleShape,
                            modifier = Modifier.size(64.dp),
                        ) {
                            Icon(Icons.Outlined.Call, contentDescription = "Answer call")
                        }
                    }
                } else {
                    Button(
                        onClick = onRejectOrEnd,
                        colors = ButtonDefaults.buttonColors(containerColor = Color(0xFFD32F2F)),
                        shape = CircleShape,
                        modifier = Modifier.size(68.dp),
                    ) {
                        Icon(Icons.Outlined.CallEnd, contentDescription = "End call")
                    }
                }
            }
        }
    }
}
