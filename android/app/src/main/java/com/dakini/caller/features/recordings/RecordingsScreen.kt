package com.dakini.caller.features.recordings

import android.media.AudioAttributes
import android.media.MediaPlayer
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.MicOff
import androidx.compose.material.icons.outlined.PlayArrow
import androidx.compose.material.icons.outlined.Refresh
import androidx.compose.material.icons.outlined.Stop
import androidx.compose.material.icons.outlined.VerifiedUser
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import androidx.hilt.navigation.compose.hiltViewModel
import androidx.lifecycle.ViewModel
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.viewModelScope
import com.dakini.caller.core.database.entity.RecordingMetadataEntity
import com.dakini.caller.core.designsystem.DakiniNoticeBanner
import com.dakini.caller.core.designsystem.DakiniSectionCard
import com.dakini.caller.core.designsystem.DakiniStatusPill
import com.dakini.caller.core.designsystem.NoticeTone
import com.dakini.caller.core.network.ApiErrorParser
import com.dakini.caller.data.recordings.RecordingsMetadataRepository
import com.dakini.caller.domain.models.BootstrapConfig
import com.dakini.caller.domain.models.RecordingCapabilityState
import com.dakini.caller.domain.repositories.AppConfigRepository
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
class RecordingsViewModel @Inject constructor(
    private val recordingsRepository: RecordingsMetadataRepository,
    appConfigRepository: AppConfigRepository,
    capabilityChecker: RecordingCapabilityChecker,
) : ViewModel() {

    val capabilityReport: RecordingCapabilityReport = capabilityChecker.inspectCapability()

    val recordings: StateFlow<List<RecordingMetadataEntity>> = recordingsRepository.observeAll()
        .stateIn(viewModelScope, SharingStarted.WhileSubscribed(5000), emptyList())

    val bootstrapConfig: StateFlow<BootstrapConfig?> = appConfigRepository.observeBootstrapConfig()
        .stateIn(viewModelScope, SharingStarted.WhileSubscribed(5000), null)

    private val _playingRecordingId = MutableStateFlow<String?>(null)
    val playingRecordingId: StateFlow<String?> = _playingRecordingId.asStateFlow()

    private val _statusMessage = MutableStateFlow<String?>(null)
    val statusMessage: StateFlow<String?> = _statusMessage.asStateFlow()

    private var mediaPlayer: MediaPlayer? = null

    fun refreshFromBackend() {
        viewModelScope.launch {
            runCatching { recordingsRepository.refreshFromBackend() }
                .onFailure { exc -> _statusMessage.value = ApiErrorParser.toUserMessage(exc) }
        }
    }

    fun togglePlayback(recording: RecordingMetadataEntity) {
        if (_playingRecordingId.value == recording.id) {
            stopPlayback()
            return
        }
        val targetId = recording.serverRecordingId ?: recording.id
        viewModelScope.launch {
            stopPlayback()
            runCatching {
                val url = if (!recording.localFilePath.isNullOrBlank()) {
                    recording.localFilePath
                } else {
                    recordingsRepository.fetchSignedPlaybackUrl(targetId)
                }
                val mp = MediaPlayer().apply {
                    setAudioAttributes(
                        AudioAttributes.Builder()
                            .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH)
                            .setUsage(AudioAttributes.USAGE_MEDIA)
                            .build(),
                    )
                    setDataSource(url)
                    setOnPreparedListener { it.start() }
                    setOnCompletionListener {
                        _playingRecordingId.value = null
                    }
                    prepareAsync()
                }
                mediaPlayer = mp
                _playingRecordingId.value = recording.id
            }.onFailure { exc ->
                _statusMessage.value = ApiErrorParser.toUserMessage(exc)
            }
        }
    }

    fun stopPlayback() {
        runCatching {
            mediaPlayer?.stop()
            mediaPlayer?.release()
        }
        mediaPlayer = null
        _playingRecordingId.value = null
    }

    override fun onCleared() {
        stopPlayback()
        super.onCleared()
    }
}

@Composable
fun RecordingsScreen(
    viewModel: RecordingsViewModel = hiltViewModel(),
) {
    val report = viewModel.capabilityReport
    val recordings by viewModel.recordings.collectAsStateWithLifecycle()
    val config by viewModel.bootstrapConfig.collectAsStateWithLifecycle()
    val playingId by viewModel.playingRecordingId.collectAsStateWithLifecycle()
    val statusMessage by viewModel.statusMessage.collectAsStateWithLifecycle()

    LaunchedEffect(Unit) {
        viewModel.refreshFromBackend()
    }
    DisposableEffect(Unit) {
        onDispose { viewModel.stopPlayback() }
    }

    Column(
        modifier = Modifier
            .fillMaxSize()
            .padding(16.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.SpaceBetween,
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Text("Recordings", style = MaterialTheme.typography.titleLarge)
            IconButton(onClick = viewModel::refreshFromBackend) {
                Icon(Icons.Outlined.Refresh, contentDescription = "Refresh recordings")
            }
        }

        DakiniNoticeBanner(
            title = "Device Capability: ${report.state.name}",
            message = report.explanation,
            tone = when (report.state) {
                RecordingCapabilityState.SYSTEM_TWO_WAY_SUPPORTED -> NoticeTone.SUCCESS
                RecordingCapabilityState.UPLINK_ONLY_SUPPORTED -> NoticeTone.INFO
                RecordingCapabilityState.UNSUPPORTED -> NoticeTone.WARNING
            },
            icon = if (report.state == RecordingCapabilityState.UNSUPPORTED) {
                Icons.Outlined.MicOff
            } else {
                Icons.Outlined.VerifiedUser
            },
        )

        DakiniSectionCard(
            title = "Organisation Recording Policy",
            subtitle = "Controlled by Dakini Admin (cannot override Android OS restrictions)",
        ) {
            Text(
                text = if (config?.recordingEnabled == true) {
                    "Policy Enabled — Valid consented recordings stream via short-lived signed URLs."
                } else {
                    "Policy Disabled for your organisation."
                },
                style = MaterialTheme.typography.bodyMedium,
            )
        }

        statusMessage?.let { msg ->
            DakiniNoticeBanner(title = "Playback Status", message = msg, tone = NoticeTone.WARNING)
        }

        if (recordings.isEmpty()) {
            DakiniNoticeBanner(
                title = "No Recordings Stored",
                message = "Only genuine, consented audio recordings stored in private backend/app storage appear here.",
                tone = NoticeTone.INFO,
            )
        } else {
            LazyColumn(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                items(recordings, key = { it.id }) { rec ->
                    DakiniSectionCard {
                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            horizontalArrangement = Arrangement.SpaceBetween,
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            Column(modifier = Modifier.weight(1f)) {
                                Text("Call ${rec.callId}", style = MaterialTheme.typography.titleMedium)
                                Text(
                                    "${rec.captureMode} • ${rec.durationSeconds}s",
                                    style = MaterialTheme.typography.bodyMedium,
                                )
                            }
                            DakiniStatusPill(label = rec.uploadStatus)
                            if (rec.uploadStatus == "available" || !rec.localFilePath.isNullOrBlank()) {
                                IconButton(onClick = { viewModel.togglePlayback(rec) }) {
                                    Icon(
                                        if (playingId == rec.id) Icons.Outlined.Stop else Icons.Outlined.PlayArrow,
                                        contentDescription = "Play recording",
                                    )
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}
