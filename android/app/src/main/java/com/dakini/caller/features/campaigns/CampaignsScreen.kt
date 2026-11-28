package com.dakini.caller.features.campaigns

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.Campaign
import androidx.compose.material.icons.outlined.PhoneForwarded
import androidx.compose.material.icons.outlined.Refresh
import androidx.compose.material3.Button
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
import com.dakini.caller.core.designsystem.DakiniNoticeBanner
import com.dakini.caller.core.designsystem.DakiniSectionCard
import com.dakini.caller.core.designsystem.DakiniStatusPill
import com.dakini.caller.core.designsystem.NoticeTone
import com.dakini.caller.core.network.ApiErrorParser
import com.dakini.caller.core.network.DakiniApiService
import com.dakini.caller.core.network.dto.CampaignAttemptRequestDto
import com.dakini.caller.core.network.dto.CampaignContactOutDto
import com.dakini.caller.core.network.dto.CampaignOutDto
import com.dakini.caller.domain.repositories.AppConfigRepository
import dagger.hilt.android.lifecycle.HiltViewModel
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharingStarted
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.stateIn
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import javax.inject.Inject

data class CampaignsUiState(
    val campaigns: List<CampaignOutDto> = emptyList(),
    val activeCampaignId: String? = null,
    val currentContact: CampaignContactOutDto? = null,
    val loading: Boolean = false,
    val statusMessage: String? = null,
    val error: String? = null,
)

@HiltViewModel
class CampaignsViewModel @Inject constructor(
    private val apiService: DakiniApiService,
    private val sessionStore: com.dakini.caller.core.datastore.SessionStore,
    appConfigRepository: AppConfigRepository,
) : ViewModel() {

    private val _uiState = MutableStateFlow(CampaignsUiState())
    val uiState: StateFlow<CampaignsUiState> = _uiState.asStateFlow()

    val bootstrapConfig = appConfigRepository.observeBootstrapConfig()
        .stateIn(viewModelScope, SharingStarted.WhileSubscribed(5000), null)

    fun refreshCampaigns() {
        viewModelScope.launch {
            val token = sessionStore.getAccessToken()
            if (token.isNullOrBlank()) {
                _uiState.update { it.copy(loading = false, error = null) }
                return@launch
            }
            _uiState.update { it.copy(loading = true, error = null) }
            runCatching { apiService.listCampaigns(status = null) }
                .onSuccess { list ->
                    _uiState.update { it.copy(campaigns = list, loading = false) }
                }
                .onFailure { exc ->
                    _uiState.update { it.copy(loading = false, error = ApiErrorParser.toUserMessage(exc)) }
                }
        }
    }

    fun fetchNextContact(campaignId: String) {
        viewModelScope.launch {
            _uiState.update { it.copy(loading = true, error = null, statusMessage = null, activeCampaignId = campaignId) }
            runCatching { apiService.getNextCampaignContact(campaignId) }
                .onSuccess { contact ->
                    _uiState.update { it.copy(currentContact = contact, loading = false) }
                }
                .onFailure { exc ->
                    _uiState.update {
                        it.copy(
                            currentContact = null,
                            loading = false,
                            error = ApiErrorParser.toUserMessage(exc),
                        )
                    }
                }
        }
    }

    fun logAttemptOutcome(outcome: String) {
        val campaignId = _uiState.value.activeCampaignId ?: return
        val contactId = _uiState.value.currentContact?.id ?: return
        viewModelScope.launch {
            _uiState.update { it.copy(loading = true, error = null) }
            runCatching {
                apiService.recordCampaignAttempt(
                    campaignId = campaignId,
                    contactId = contactId,
                    request = CampaignAttemptRequestDto(outcome = outcome),
                )
            }.onSuccess { updated ->
                _uiState.update {
                    it.copy(
                        loading = false,
                        currentContact = null,
                        statusMessage = "Logged '$outcome' for ${updated.phoneE164}. Tap Next Contact to continue.",
                    )
                }
                refreshCampaigns()
            }.onFailure { exc ->
                _uiState.update { it.copy(loading = false, error = ApiErrorParser.toUserMessage(exc)) }
            }
        }
    }
}

@Composable
fun CampaignsScreen(
    onOpenSupervisedDial: (phoneNumber: String, campaignId: String, simSlot: Int?) -> Unit,
    viewModel: CampaignsViewModel = hiltViewModel(),
) {
    val state by viewModel.uiState.collectAsStateWithLifecycle()
    val config by viewModel.bootstrapConfig.collectAsStateWithLifecycle()

    LaunchedEffect(Unit) {
        viewModel.refreshCampaigns()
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
                Text("Campaigns", style = MaterialTheme.typography.titleLarge)
                Text(
                    "Supervised sequential SIM queue (never auto-dials)",
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
            IconButton(onClick = viewModel::refreshCampaigns) {
                Icon(Icons.Outlined.Refresh, contentDescription = "Refresh campaigns")
            }
        }

        if (config?.campaignsEnabled == false) {
            DakiniNoticeBanner(
                title = "Campaigns Disabled",
                message = "Your organisation administrator disabled supervised campaigns.",
                tone = NoticeTone.WARNING,
                icon = Icons.Outlined.Campaign,
            )
            return@Column
        }

        state.error?.let { err ->
            DakiniNoticeBanner(title = "Campaign Notice", message = err, tone = NoticeTone.WARNING)
        }
        state.statusMessage?.let { msg ->
            DakiniNoticeBanner(title = "Attempt Logged", message = msg, tone = NoticeTone.SUCCESS)
        }

        state.currentContact?.let { contact ->
            val campaign = state.campaigns.firstOrNull { it.id == contact.campaignId }
            DakiniSectionCard(
                title = contact.contactName ?: contact.phoneE164,
                subtitle = "${contact.phoneE164} • Attempt #${contact.attemptCount + 1}",
            ) {
                Button(
                    onClick = {
                        onOpenSupervisedDial(
                            contact.phoneE164,
                            contact.campaignId,
                            campaign?.preferredSimSlot,
                        )
                    },
                    modifier = Modifier.fillMaxWidth(),
                ) {
                    Icon(Icons.Outlined.PhoneForwarded, contentDescription = null)
                    Text("Open in Dialer", modifier = Modifier.padding(start = 8.dp))
                }
                Row(
                    modifier = Modifier.fillMaxWidth().padding(top = 8.dp),
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    OutlinedButton(
                        onClick = { viewModel.logAttemptOutcome("completed") },
                        modifier = Modifier.weight(1f),
                    ) { Text("Answered") }
                    OutlinedButton(
                        onClick = { viewModel.logAttemptOutcome("no_answer") },
                        modifier = Modifier.weight(1f),
                    ) { Text("No Answer") }
                    OutlinedButton(
                        onClick = { viewModel.logAttemptOutcome("opted_out") },
                        modifier = Modifier.weight(1f),
                    ) { Text("Opt-Out") }
                }
            }
        }

        if (state.campaigns.isEmpty() && !state.loading) {
            DakiniNoticeBanner(
                title = "No Active Campaigns",
                message = "Company admins can upload consent-verified campaign contact lists in Dakini Admin.",
                tone = NoticeTone.INFO,
                icon = Icons.Outlined.Campaign,
            )
        } else {
            LazyColumn(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                items(state.campaigns, key = { it.id }) { camp ->
                    DakiniSectionCard {
                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            horizontalArrangement = Arrangement.SpaceBetween,
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            Column(modifier = Modifier.weight(1f)) {
                                Text(camp.name, style = MaterialTheme.typography.titleMedium)
                                Text(
                                    "${camp.pendingContacts} pending / ${camp.totalContacts} total • SIM ${camp.preferredSimSlot ?: "Any"}",
                                    style = MaterialTheme.typography.bodyMedium,
                                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                                )
                            }
                            DakiniStatusPill(label = camp.status)
                        }
                        if (camp.status == "active") {
                            OutlinedButton(
                                onClick = { viewModel.fetchNextContact(camp.id) },
                                modifier = Modifier.fillMaxWidth().padding(top = 8.dp),
                            ) {
                                Text("Fetch Next Contact")
                            }
                        }
                    }
                }
            }
        }
    }
}
