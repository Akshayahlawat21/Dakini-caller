package com.dakini.caller.telecom

import android.Manifest
import android.annotation.SuppressLint
import android.app.role.RoleManager
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.telecom.PhoneAccountHandle
import android.telecom.TelecomManager
import android.telephony.SubscriptionManager
import androidx.core.content.ContextCompat
import dagger.hilt.android.qualifiers.ApplicationContext
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import javax.inject.Inject
import javax.inject.Singleton

interface PhoneAccountRepository {
    suspend fun discoverSimSlots(): List<SimSlotInfo>
    suspend fun listCallCapablePhoneAccounts(): List<PhoneAccountInfo>
    suspend fun resolveHandleForSlot(slotIndex: Int?): PhoneAccountHandle?
}

interface SimSelectionManager {
    val availableSims: StateFlow<List<SimSlotInfo>>
    val selectedSimSlot: StateFlow<Int?>
    suspend fun refreshSims()
    suspend fun selectSimSlot(slotIndex: Int)
}

interface CallStateObserver {
    val currentCallState: StateFlow<CallUiState>
}

interface CallPermissionManager {
    fun hasCallingPermissions(): Boolean
    fun missingCallingPermissions(): List<String>
    fun isDefaultDialer(): Boolean
    fun createRequestDefaultDialerIntent(): Intent?
}

interface TelecomController {
    suspend fun placeCellularCall(
        phoneNumber: String,
        simSlotIndex: Int?,
        campaignId: String? = null,
    ): CallUiState

    suspend fun endActiveCall()
    suspend fun toggleMute()
    suspend fun toggleSpeaker()
}

interface CallManager {
    val callState: Flow<CallUiState>
    suspend fun initiateCall(
        rawNumber: String,
        simSlotIndex: Int?,
        campaignId: String? = null,
    ): CallUiState
}

@Singleton
class AndroidPhoneAccountRepository @Inject constructor(
    @ApplicationContext private val context: Context,
) : PhoneAccountRepository {

    @SuppressLint("MissingPermission")
    override suspend fun discoverSimSlots(): List<SimSlotInfo> {
        val hasPhoneState = ContextCompat.checkSelfPermission(
            context,
            Manifest.permission.READ_PHONE_STATE,
        ) == PackageManager.PERMISSION_GRANTED
        if (!hasPhoneState) return emptyList()

        val subscriptionManager =
            context.getSystemService(Context.TELEPHONY_SUBSCRIPTION_SERVICE) as? SubscriptionManager
                ?: return emptyList()
        val activeList = runCatching { subscriptionManager.activeSubscriptionInfoList }.getOrNull()
            ?: return emptyList()

        val telecomAccounts = listCallCapablePhoneAccounts()
        return activeList.sortedBy { it.simSlotIndex }.map { sub ->
            val matchedAccount = telecomAccounts.getOrNull(sub.simSlotIndex)
            SimSlotInfo(
                slotIndex = sub.simSlotIndex + 1,
                subscriptionId = sub.subscriptionId,
                displayName = sub.displayName?.toString()?.ifBlank { "SIM ${sub.simSlotIndex + 1}" }
                    ?: "SIM ${sub.simSlotIndex + 1}",
                carrierName = sub.carrierName?.toString()?.ifBlank { "Carrier" } ?: "Carrier",
                phoneAccountHandleId = matchedAccount?.handleId,
            )
        }
    }

    @SuppressLint("MissingPermission")
    override suspend fun listCallCapablePhoneAccounts(): List<PhoneAccountInfo> {
        val hasPhoneState = ContextCompat.checkSelfPermission(
            context,
            Manifest.permission.READ_PHONE_STATE,
        ) == PackageManager.PERMISSION_GRANTED
        if (!hasPhoneState) return emptyList()

        val telecomManager =
            context.getSystemService(Context.TELECOM_SERVICE) as? TelecomManager ?: return emptyList()
        val handles = runCatching { telecomManager.callCapablePhoneAccounts }.getOrNull()
            ?: return emptyList()

        return handles.mapIndexed { idx, handle ->
            val account = runCatching { telecomManager.getPhoneAccount(handle) }.getOrNull()
            PhoneAccountInfo(
                handleId = handle.id,
                label = account?.label?.toString() ?: "SIM ${idx + 1}",
                slotIndex = idx + 1,
                isEnabled = account?.isEnabled ?: true,
            )
        }
    }

    @SuppressLint("MissingPermission")
    override suspend fun resolveHandleForSlot(slotIndex: Int?): PhoneAccountHandle? {
        if (slotIndex == null || slotIndex < 1) return null
        val hasPhoneState = ContextCompat.checkSelfPermission(
            context,
            Manifest.permission.READ_PHONE_STATE,
        ) == PackageManager.PERMISSION_GRANTED
        if (!hasPhoneState) return null

        val telecomManager =
            context.getSystemService(Context.TELECOM_SERVICE) as? TelecomManager ?: return null
        val handles = runCatching { telecomManager.callCapablePhoneAccounts }.getOrNull()
            ?: return null
        return handles.getOrNull(slotIndex - 1) ?: handles.firstOrNull()
    }
}

@Singleton
class DefaultSimSelectionManager @Inject constructor(
    private val phoneAccountRepository: PhoneAccountRepository,
) : SimSelectionManager {

    private val _availableSims = MutableStateFlow<List<SimSlotInfo>>(emptyList())
    override val availableSims: StateFlow<List<SimSlotInfo>> = _availableSims.asStateFlow()

    private val _selectedSimSlot = MutableStateFlow<Int?>(null)
    override val selectedSimSlot: StateFlow<Int?> = _selectedSimSlot.asStateFlow()

    override suspend fun refreshSims() {
        val sims = phoneAccountRepository.discoverSimSlots()
        _availableSims.value = sims
        if (_selectedSimSlot.value == null && sims.isNotEmpty()) {
            _selectedSimSlot.value = sims.first().slotIndex
        }
    }

    override suspend fun selectSimSlot(slotIndex: Int) {
        _selectedSimSlot.value = slotIndex
    }
}

@Singleton
class AndroidCallPermissionManager @Inject constructor(
    @ApplicationContext private val context: Context,
) : CallPermissionManager {

    private val required = listOf(
        Manifest.permission.CALL_PHONE,
        Manifest.permission.READ_PHONE_STATE,
    )

    override fun hasCallingPermissions(): Boolean = missingCallingPermissions().isEmpty()

    override fun missingCallingPermissions(): List<String> = required.filter { perm ->
        ContextCompat.checkSelfPermission(context, perm) != PackageManager.PERMISSION_GRANTED
    }

    override fun isDefaultDialer(): Boolean {
        val telecomManager =
            context.getSystemService(Context.TELECOM_SERVICE) as? TelecomManager ?: return false
        return telecomManager.defaultDialerPackage == context.packageName
    }

    override fun createRequestDefaultDialerIntent(): Intent? {
        if (isDefaultDialer()) return null
        return if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            val roleManager = context.getSystemService(RoleManager::class.java)
            if (roleManager != null && roleManager.isRoleAvailable(RoleManager.ROLE_DIALER)) {
                roleManager.createRequestRoleIntent(RoleManager.ROLE_DIALER)
            } else {
                null
            }
        } else {
            @Suppress("DEPRECATION")
            Intent(TelecomManager.ACTION_CHANGE_DEFAULT_DIALER).apply {
                putExtra(TelecomManager.EXTRA_CHANGE_DEFAULT_DIALER_PACKAGE_NAME, context.packageName)
            }
        }
    }
}

/**
 * Native cellular TelecomController powered by Android TelecomManager + DakiniInCallService.
 * Physical SIM verification runs on real Android hardware with telephony capabilities.
 */
@Singleton
class NativeTelecomController @Inject constructor(
    @ApplicationContext private val context: Context,
    private val phoneAccountRepository: PhoneAccountRepository,
    private val callPermissionManager: CallPermissionManager,
    private val callBus: TelecomCallBus,
    private val callRecorder: CallLifecycleSyncCoordinator,
) : TelecomController, CallStateObserver {

    override val currentCallState: StateFlow<CallUiState> = callBus.callUiState

    @SuppressLint("MissingPermission")
    override suspend fun placeCellularCall(
        phoneNumber: String,
        simSlotIndex: Int?,
        campaignId: String?,
    ): CallUiState {
        callRecorder.startObserving()
        if (!callPermissionManager.hasCallingPermissions()) {
            return CallUiState.Disconnected("Grant CALL_PHONE and READ_PHONE_STATE to place calls.")
        }

        val telecomManager =
            context.getSystemService(Context.TELECOM_SERVICE) as? TelecomManager
                ?: return CallUiState.Disconnected("Android Telecom service unavailable on this device.")

        val sims = phoneAccountRepository.discoverSimSlots()
        val chosenSim = sims.firstOrNull { it.slotIndex == simSlotIndex } ?: sims.firstOrNull()
        val handle = phoneAccountRepository.resolveHandleForSlot(simSlotIndex)

        callBus.setPendingOutgoingCallMetadata(
            TelecomCallBus.PendingDialMetadata(
                phoneNumber = phoneNumber,
                simSlot = chosenSim?.slotIndex ?: simSlotIndex,
                carrierName = chosenSim?.carrierName,
                phoneAccountId = handle?.id,
                campaignId = campaignId,
            ),
        )
        callBus.markPreparing(phoneNumber, chosenSim?.slotIndex ?: simSlotIndex)

        val extras = Bundle().apply {
            if (handle != null) {
                putParcelable(TelecomManager.EXTRA_PHONE_ACCOUNT_HANDLE, handle)
            }
        }

        return runCatching {
            val uri = Uri.fromParts("tel", phoneNumber, null)
            telecomManager.placeCall(uri, extras)
            callBus.callUiState.value
        }.getOrElse { exc ->
            CallUiState.Disconnected(exc.message ?: "Unable to place cellular call.")
        }
    }

    override suspend fun endActiveCall() {
        callBus.rejectOrDisconnectCall()
    }

    override suspend fun toggleMute() {
        callBus.toggleMute()
    }

    override suspend fun toggleSpeaker() {
        callBus.toggleSpeaker()
    }
}

@Singleton
class DefaultCallManager @Inject constructor(
    private val telecomController: TelecomController,
    private val callStateObserver: CallStateObserver,
) : CallManager {
    override val callState: Flow<CallUiState> = callStateObserver.currentCallState

    override suspend fun initiateCall(
        rawNumber: String,
        simSlotIndex: Int?,
        campaignId: String?,
    ): CallUiState {
        return telecomController.placeCellularCall(rawNumber, simSlotIndex, campaignId)
    }
}
