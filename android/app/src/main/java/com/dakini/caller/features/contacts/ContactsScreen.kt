package com.dakini.caller.features.contacts

import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.BusinessCenter
import androidx.compose.material.icons.outlined.Call
import androidx.compose.material.icons.outlined.Contacts
import androidx.compose.material.icons.outlined.Search
import androidx.compose.material3.Button
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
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
import com.dakini.caller.core.database.entity.ContactEntity
import com.dakini.caller.core.designsystem.DakiniNoticeBanner
import com.dakini.caller.core.designsystem.DakiniSectionCard
import com.dakini.caller.core.designsystem.NoticeTone
import com.dakini.caller.core.network.ApiErrorParser
import com.dakini.caller.core.network.DakiniApiService
import com.dakini.caller.core.network.dto.CustomerOutDto
import com.dakini.caller.core.permissions.PermissionChecker
import com.dakini.caller.domain.repositories.ContactsRepository
import dagger.hilt.android.lifecycle.HiltViewModel
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharingStarted
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.flatMapLatest
import kotlinx.coroutines.flow.stateIn
import kotlinx.coroutines.launch
import javax.inject.Inject

@OptIn(ExperimentalCoroutinesApi::class)
@HiltViewModel
class ContactsViewModel @Inject constructor(
    private val contactsRepository: ContactsRepository,
    private val permissionChecker: PermissionChecker,
    private val apiService: DakiniApiService,
) : ViewModel() {

    private val _query = MutableStateFlow("")
    val query: StateFlow<String> = _query.asStateFlow()

    private val _contactsGranted = MutableStateFlow(
        permissionChecker.currentSnapshot().contactsGranted,
    )
    val contactsGranted: StateFlow<Boolean> = _contactsGranted.asStateFlow()

    private val _lookedUpCustomer = MutableStateFlow<CustomerOutDto?>(null)
    val lookedUpCustomer: StateFlow<CustomerOutDto?> = _lookedUpCustomer.asStateFlow()

    private val _lookupMessage = MutableStateFlow<String?>(null)
    val lookupMessage: StateFlow<String?> = _lookupMessage.asStateFlow()

    val contacts: StateFlow<List<ContactEntity>> = _query
        .flatMapLatest { q -> contactsRepository.observeContacts(q) }
        .stateIn(viewModelScope, SharingStarted.WhileSubscribed(5000), emptyList())

    fun contactsPermission(): String = permissionChecker.requiredPermissionForContacts()

    fun onQueryChanged(value: String) {
        _query.value = value
        _lookupMessage.value = null
    }

    fun lookupCustomerOnBackend() {
        val phone = _query.value.trim()
        if (phone.length < 3) {
            _lookupMessage.value = "Enter at least 3 digits in E.164 or phone format to search Dakini CRM."
            return
        }
        viewModelScope.launch {
            _lookupMessage.value = null
            runCatching { apiService.lookupCustomer(phone) }
                .onSuccess { cust ->
                    _lookedUpCustomer.value = cust
                }
                .onFailure { exc ->
                    _lookedUpCustomer.value = null
                    _lookupMessage.value = ApiErrorParser.toUserMessage(exc)
                }
        }
    }

    fun refreshContacts() {
        val granted = permissionChecker.currentSnapshot().contactsGranted
        _contactsGranted.value = granted
        if (granted) {
            viewModelScope.launch {
                contactsRepository.syncDeviceContactsFromProvider()
            }
        }
    }
}

@Composable
fun ContactsScreen(
    onDialContact: (String) -> Unit,
    viewModel: ContactsViewModel = hiltViewModel(),
) {
    val query by viewModel.query.collectAsStateWithLifecycle()
    val granted by viewModel.contactsGranted.collectAsStateWithLifecycle()
    val contacts by viewModel.contacts.collectAsStateWithLifecycle()
    val lookedUpCustomer by viewModel.lookedUpCustomer.collectAsStateWithLifecycle()
    val lookupMessage by viewModel.lookupMessage.collectAsStateWithLifecycle()

    val permissionLauncher = rememberLauncherForActivityResult(
        contract = ActivityResultContracts.RequestPermission(),
    ) { isGranted ->
        if (isGranted) {
            viewModel.refreshContacts()
        }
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
            Text("Contacts & CRM", style = MaterialTheme.typography.titleLarge)
            if (granted) {
                OutlinedButton(onClick = viewModel::refreshContacts) {
                    Text("Refresh")
                }
            }
        }

        OutlinedTextField(
            value = query,
            onValueChange = viewModel::onQueryChanged,
            label = { Text("Search device contacts or lookup E.164 customer") },
            leadingIcon = { Icon(Icons.Outlined.Search, contentDescription = null) },
            singleLine = true,
            modifier = Modifier.fillMaxWidth(),
        )

        OutlinedButton(
            onClick = viewModel::lookupCustomerOnBackend,
            modifier = Modifier.fillMaxWidth(),
        ) {
            Icon(Icons.Outlined.BusinessCenter, contentDescription = null)
            Text("Lookup in Dakini Customer Directory", modifier = Modifier.padding(start = 6.dp))
        }

        lookedUpCustomer?.let { cust ->
            DakiniSectionCard(
                title = cust.displayName ?: "Verified Business Customer",
                subtitle = "${cust.phoneE164} • CRM ID: ${cust.externalCrmId ?: "-"}",
            ) {
                Button(
                    onClick = { onDialContact(cust.phoneE164) },
                    modifier = Modifier.fillMaxWidth(),
                ) {
                    Icon(Icons.Outlined.Call, contentDescription = null)
                    Text("Dial Customer", modifier = Modifier.padding(start = 6.dp))
                }
            }
        }

        lookupMessage?.let { msg ->
            DakiniNoticeBanner(title = "Customer Lookup", message = msg, tone = NoticeTone.INFO)
        }

        if (!granted) {
            DakiniNoticeBanner(
                title = "Permission Required for Device Contacts",
                message = "Grant READ_CONTACTS to view address book entries alongside Dakini CRM lookup.",
                tone = NoticeTone.INFO,
                icon = Icons.Outlined.Contacts,
            )
            Button(
                onClick = { permissionLauncher.launch(viewModel.contactsPermission()) },
                modifier = Modifier.fillMaxWidth(),
            ) {
                Text("Allow Contacts Access")
            }
        } else if (contacts.isEmpty()) {
            DakiniNoticeBanner(
                title = "No Device Contacts Cached",
                message = "Tap Refresh to sync device contacts into encrypted-device Room cache.",
                tone = NoticeTone.INFO,
                icon = Icons.Outlined.Contacts,
            )
        } else {
            LazyColumn(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                items(contacts, key = { it.id }) { contact ->
                    DakiniSectionCard {
                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            horizontalArrangement = Arrangement.SpaceBetween,
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            Column(modifier = Modifier.weight(1f)) {
                                Text(contact.displayName, style = MaterialTheme.typography.titleMedium)
                                Text(
                                    contact.phoneNumber,
                                    style = MaterialTheme.typography.bodyMedium,
                                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                                )
                            }
                            IconButton(onClick = { onDialContact(contact.phoneNumber) }) {
                                Icon(Icons.Outlined.Call, contentDescription = "Dial contact")
                            }
                        }
                    }
                }
            }
        }
    }
}
