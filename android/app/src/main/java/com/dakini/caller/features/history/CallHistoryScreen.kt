package com.dakini.caller.features.history

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.Call
import androidx.compose.material.icons.outlined.History
import androidx.compose.material.icons.outlined.Sync
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import androidx.hilt.navigation.compose.hiltViewModel
import androidx.lifecycle.ViewModel
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.viewModelScope
import com.dakini.caller.core.database.entity.CallLogEntity
import com.dakini.caller.core.designsystem.DakiniNoticeBanner
import com.dakini.caller.core.designsystem.DakiniSectionCard
import com.dakini.caller.core.designsystem.DakiniStatusPill
import com.dakini.caller.core.designsystem.NoticeTone
import com.dakini.caller.core.network.ApiErrorParser
import com.dakini.caller.domain.repositories.CallHistoryRepository
import com.dakini.caller.domain.repositories.SyncQueueRepository
import dagger.hilt.android.lifecycle.HiltViewModel
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharingStarted
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.stateIn
import kotlinx.coroutines.launch
import javax.inject.Inject

@HiltViewModel
class CallHistoryViewModel @Inject constructor(
    private val callHistoryRepository: CallHistoryRepository,
    private val syncQueueRepository: SyncQueueRepository,
) : ViewModel() {

    val calls: StateFlow<List<CallLogEntity>> = callHistoryRepository.observeCallHistory()
        .stateIn(viewModelScope, SharingStarted.WhileSubscribed(5000), emptyList())

    val pendingSyncCount: StateFlow<Int> = syncQueueRepository.observePendingCount()
        .stateIn(viewModelScope, SharingStarted.WhileSubscribed(5000), 0)

    private val _syncNotice = MutableStateFlow<String?>(null)
    val syncNotice: StateFlow<String?> = _syncNotice.asStateFlow()

    fun triggerSync() {
        viewModelScope.launch {
            syncQueueRepository.scheduleImmediateSync()
            val flushResult = runCatching { syncQueueRepository.flushPendingNow() }.getOrNull()
            runCatching { callHistoryRepository.syncFromBackend() }
                .onSuccess { count ->
                    _syncNotice.value = when {
                        flushResult != null && flushResult.failedCount > 0 ->
                            "Synced $count server call logs (${flushResult.failedCount} queued op(s) failed: ${flushResult.lastError ?: "Check connection"})."
                        flushResult != null && flushResult.syncedCount > 0 ->
                            "Uploaded ${flushResult.syncedCount} call op(s); synchronized $count server call logs."
                        else -> "Synchronized $count server call logs."
                    }
                }
                .onFailure { exc ->
                    _syncNotice.value = ApiErrorParser.toUserMessage(exc)
                }
        }
    }
}

@Composable
fun CallHistoryScreen(
    onDialPhone: (String) -> Unit = {},
    viewModel: CallHistoryViewModel = hiltViewModel(),
) {
    val calls by viewModel.calls.collectAsStateWithLifecycle()
    val pendingCount by viewModel.pendingSyncCount.collectAsStateWithLifecycle()
    val syncNotice by viewModel.syncNotice.collectAsStateWithLifecycle()

    LaunchedEffect(Unit) {
        viewModel.triggerSync()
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
            Column {
                Text("Call History", style = MaterialTheme.typography.titleLarge)
                Text(
                    "Synced SIM calls ($pendingCount queued)",
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
            OutlinedButton(onClick = viewModel::triggerSync) {
                Icon(Icons.Outlined.Sync, contentDescription = null)
                Text("Sync", modifier = Modifier.padding(start = 6.dp))
            }
        }

        syncNotice?.let { msg ->
            DakiniNoticeBanner(title = "Sync Status", message = msg, tone = NoticeTone.INFO)
        }

        if (calls.isEmpty()) {
            DakiniNoticeBanner(
                title = "No Call Events Recorded",
                message = "Native cellular call events populate automatically when cellular SIM calls complete or sync from Dakini Backend.",
                tone = NoticeTone.INFO,
                icon = Icons.Outlined.History,
            )
        } else {
            LazyColumn(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                items(calls, key = { it.id }) { call ->
                    DakiniSectionCard {
                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            horizontalArrangement = Arrangement.SpaceBetween,
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            Column(modifier = Modifier.weight(1f)) {
                                Text(
                                    text = call.customerName ?: call.customerPhone,
                                    style = MaterialTheme.typography.titleMedium,
                                )
                                Text(
                                    text = "${call.direction} • ${call.outcome} • ${call.durationSeconds}s • SIM ${call.simSlot ?: "-"}",
                                    style = MaterialTheme.typography.bodyMedium,
                                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                                )
                                Text(
                                    text = "Rec: ${call.recordingStatus} • Trans: ${call.transcriptionStatus}",
                                    style = MaterialTheme.typography.labelSmall,
                                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                                )
                            }
                            DakiniStatusPill(label = call.syncStatus)
                            IconButton(onClick = { onDialPhone(call.customerPhone) }) {
                                Icon(Icons.Outlined.Call, contentDescription = "Redial")
                            }
                        }
                    }
                }
            }
        }
    }
}
