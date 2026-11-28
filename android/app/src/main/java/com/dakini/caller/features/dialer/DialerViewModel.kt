package com.dakini.caller.features.dialer

import android.content.Intent
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.dakini.caller.core.database.entity.ContactEntity
import com.dakini.caller.core.datastore.SessionStore
import com.dakini.caller.domain.repositories.ContactsRepository
import com.dakini.caller.telecom.CallManager
import com.dakini.caller.telecom.CallPermissionManager
import com.dakini.caller.telecom.CallUiState
import com.dakini.caller.telecom.SimSelectionManager
import com.dakini.caller.telecom.SimSlotInfo
import dagger.hilt.android.lifecycle.HiltViewModel
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharingStarted
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.flatMapLatest
import kotlinx.coroutines.flow.flowOf
import kotlinx.coroutines.flow.stateIn
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import javax.inject.Inject

object DialerValidator {
    private val validDialChars = Regex("^[+*#0-9\\s()-]+$")

    fun isDialable(raw: String): Boolean {
        val trimmed = raw.trim()
        if (trimmed.isEmpty() || !validDialChars.matches(trimmed)) return false
        val digits = trimmed.count { it.isDigit() || it == '*' || it == '#' }
        return digits in 3..20
    }

    fun normalizeDialInput(raw: String): String {
        return raw.filter { it.isDigit() || it in charArrayOf('+', '*', '#') }
    }
}

data class DialerUiState(
    val phoneNumber: String = "",
    val validationError: String? = null,
    val hasCallingPermissions: Boolean = false,
    val isDefaultDialer: Boolean = false,
    val activeCampaignId: String? = null,
)

@OptIn(ExperimentalCoroutinesApi::class)
@HiltViewModel
class DialerViewModel @Inject constructor(
    private val callManager: CallManager,
    private val simSelectionManager: SimSelectionManager,
    private val callPermissionManager: CallPermissionManager,
    private val contactsRepository: ContactsRepository,
    private val sessionStore: SessionStore,
) : ViewModel() {

    private val _uiState = MutableStateFlow(
        DialerUiState(
            hasCallingPermissions = callPermissionManager.hasCallingPermissions(),
            isDefaultDialer = callPermissionManager.isDefaultDialer(),
        ),
    )
    val uiState: StateFlow<DialerUiState> = _uiState.asStateFlow()

    val availableSims: StateFlow<List<SimSlotInfo>> = simSelectionManager.availableSims
    val selectedSimSlot: StateFlow<Int?> = simSelectionManager.selectedSimSlot
    val callUiState: StateFlow<CallUiState> = callManager.callState.stateIn(
        viewModelScope,
        SharingStarted.WhileSubscribed(5000),
        CallUiState.Idle,
    )

    val matchingContacts: StateFlow<List<ContactEntity>> = _uiState
        .flatMapLatest { state ->
            val q = state.phoneNumber.trim()
            if (q.length < 2) flowOf(emptyList()) else contactsRepository.observeContacts(q)
        }
        .stateIn(viewModelScope, SharingStarted.WhileSubscribed(5000), emptyList())

    init {
        refreshTelecomState()
    }

    fun refreshTelecomState() {
        val granted = callPermissionManager.hasCallingPermissions()
        val isDefault = callPermissionManager.isDefaultDialer()
        _uiState.update { current ->
            val updatedError = if (granted && current.validationError?.contains("permission", ignoreCase = true) == true) {
                null
            } else {
                current.validationError
            }
            current.copy(
                hasCallingPermissions = granted,
                isDefaultDialer = isDefault,
                validationError = updatedError,
            )
        }
        viewModelScope.launch {
            simSelectionManager.refreshSims()
        }
    }

    fun requestDefaultDialerIntent(): Intent? = callPermissionManager.createRequestDefaultDialerIntent()

    fun appendDigit(digit: String) {
        _uiState.update {
            if (it.phoneNumber.length >= 20) it
            else it.copy(phoneNumber = it.phoneNumber + digit, validationError = null)
        }
    }

    fun setNumber(number: String, campaignId: String? = null, preferredSimSlot: Int? = null) {
        _uiState.update {
            it.copy(
                phoneNumber = DialerValidator.normalizeDialInput(number).take(20),
                validationError = null,
                activeCampaignId = campaignId,
            )
        }
        if (preferredSimSlot != null) {
            selectSim(preferredSimSlot)
        }
    }

    fun backspace() {
        _uiState.update {
            it.copy(phoneNumber = it.phoneNumber.dropLast(1), validationError = null)
        }
    }

    fun clearNumber() {
        _uiState.update { it.copy(phoneNumber = "", validationError = null, activeCampaignId = null) }
    }

    fun selectSim(slotIndex: Int) {
        viewModelScope.launch {
            simSelectionManager.selectSimSlot(slotIndex)
            sessionStore.setPreferredSimSlot(slotIndex)
        }
    }

    fun missingPermissions(): List<String> = callPermissionManager.missingCallingPermissions()

    fun initiateCall() {
        val number = _uiState.value.phoneNumber.trim()
        if (!DialerValidator.isDialable(number)) {
            _uiState.update { it.copy(validationError = "Enter a valid phone number (3-20 digits).") }
            return
        }
        if (!callPermissionManager.hasCallingPermissions()) {
            _uiState.update {
                it.copy(validationError = "Grant Phone & Call permissions before placing cellular calls.")
            }
            return
        }
        val campId = _uiState.value.activeCampaignId
        viewModelScope.launch {
            callManager.initiateCall(number, selectedSimSlot.value, campId)
        }
    }
}
