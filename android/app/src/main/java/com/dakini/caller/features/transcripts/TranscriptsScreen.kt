package com.dakini.caller.features.transcripts

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.Description
import androidx.compose.material.icons.outlined.Refresh
import androidx.compose.material.icons.outlined.Search
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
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
import com.dakini.caller.core.database.entity.TranscriptMetadataEntity
import com.dakini.caller.core.designsystem.DakiniNoticeBanner
import com.dakini.caller.core.designsystem.DakiniSectionCard
import com.dakini.caller.core.designsystem.DakiniStatusPill
import com.dakini.caller.core.designsystem.NoticeTone
import com.dakini.caller.core.network.ApiErrorParser
import com.dakini.caller.data.recordings.TranscriptsMetadataRepository
import dagger.hilt.android.lifecycle.HiltViewModel
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharingStarted
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.combine
import kotlinx.coroutines.flow.stateIn
import kotlinx.coroutines.launch
import javax.inject.Inject

@HiltViewModel
class TranscriptsViewModel @Inject constructor(
    private val transcriptsRepository: TranscriptsMetadataRepository,
) : ViewModel() {

    private val _search = MutableStateFlow("")
    val search: StateFlow<String> = _search.asStateFlow()

    private val _error = MutableStateFlow<String?>(null)
    val error: StateFlow<String?> = _error.asStateFlow()

    val transcripts: StateFlow<List<TranscriptMetadataEntity>> = combine(
        transcriptsRepository.observeAll(),
        _search,
    ) { items, q ->
        val trimmed = q.trim().lowercase()
        if (trimmed.isEmpty()) items
        else items.filter {
            (it.fullText?.lowercase()?.contains(trimmed) == true) ||
                it.callId.lowercase().contains(trimmed)
        }
    }.stateIn(viewModelScope, SharingStarted.WhileSubscribed(5000), emptyList())

    fun onSearchChanged(q: String) {
        _search.value = q
    }

    fun refreshTranscripts() {
        viewModelScope.launch {
            _error.value = null
            runCatching { transcriptsRepository.refreshFromBackend(_search.value) }
                .onFailure { exc -> _error.value = ApiErrorParser.toUserMessage(exc) }
        }
    }
}

@Composable
fun TranscriptsScreen(
    viewModel: TranscriptsViewModel = hiltViewModel(),
) {
    val transcripts by viewModel.transcripts.collectAsStateWithLifecycle()
    val search by viewModel.search.collectAsStateWithLifecycle()
    val error by viewModel.error.collectAsStateWithLifecycle()

    LaunchedEffect(Unit) {
        viewModel.refreshTranscripts()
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
            Text("Transcripts", style = MaterialTheme.typography.titleLarge)
            IconButton(onClick = viewModel::refreshTranscripts) {
                Icon(Icons.Outlined.Refresh, contentDescription = "Refresh transcripts")
            }
        }

        OutlinedTextField(
            value = search,
            onValueChange = viewModel::onSearchChanged,
            label = { Text("Search transcript text or call ID") },
            leadingIcon = { Icon(Icons.Outlined.Search, contentDescription = null) },
            singleLine = true,
            modifier = Modifier.fillMaxWidth(),
        )

        error?.let { msg ->
            DakiniNoticeBanner(title = "Sync Error", message = msg, tone = NoticeTone.WARNING)
        }

        if (transcripts.isEmpty()) {
            DakiniNoticeBanner(
                title = "No Transcripts Available",
                message = "Automatic transcription runs on Dakini Backend strictly for calls with valid uploaded recordings. Calls without recordings remain unsupported.",
                tone = NoticeTone.INFO,
                icon = Icons.Outlined.Description,
            )
        } else {
            LazyColumn(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                items(transcripts, key = { it.id }) { item ->
                    DakiniSectionCard {
                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            horizontalArrangement = Arrangement.SpaceBetween,
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            Text("Call ${item.callId}", style = MaterialTheme.typography.titleMedium)
                            DakiniStatusPill(label = item.status)
                        }
                        item.fullText?.let { text ->
                            Text(
                                text = text,
                                style = MaterialTheme.typography.bodyMedium,
                                modifier = Modifier.padding(top = 8.dp),
                            )
                        }
                    }
                }
            }
        }
    }
}
