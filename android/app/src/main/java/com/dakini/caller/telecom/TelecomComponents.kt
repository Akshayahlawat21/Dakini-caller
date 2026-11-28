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
    suspend fun resolveSlotForHandle(handle: PhoneAccountHandle?): SimSlotInfo? = null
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
        val activeList = runCatching { subscriptionManager?.activeSubscriptionInfoList }.getOrNull().orEmpty()
        val telecomAccounts = listCallCapablePhoneAccounts()

        val foundSlots = mutableListOf<SimSlotInfo>()
        val matchedHandleIds = mutableSetOf<String>()

        activeList.sortedBy { it.simSlotIndex }.forEach { sub ->
            val slotNum = sub.simSlotIndex + 1
            val matchedAccount = telecomAccounts.firstOrNull { acc ->
                acc.handleId == sub.subscriptionId.toString() ||
                    acc.handleId.contains(sub.subscriptionId.toString()) ||
                    (sub.iccId != null && acc.handleId.contains(sub.iccId))
            } ?: telecomAccounts.getOrNull(sub.simSlotIndex) ?: telecomAccounts.getOrNull(foundSlots.size)

            matchedAccount?.handleId?.let { matchedHandleIds.add(it) }

            val carrier = sub.carrierName?.toString()?.takeIf { it.isNotBlank() }
                ?: sub.displayName?.toString()?.takeIf { it.isNotBlank() }
                ?: matchedAccount?.label?.takeIf { it.isNotBlank() }
                ?: "SIM $slotNum"

            val display = sub.displayName?.toString()?.takeIf { it.isNotBlank() }
                ?: "SIM $slotNum"

            foundSlots.add(
                SimSlotInfo(
                    slotIndex = slotNum,
                    subscriptionId = sub.subscriptionId,
                    displayName = display,
                    carrierName = carrier,
                    phoneAccountHandleId = matchedAccount?.handleId,
                ),
            )
        }

        // If telecomAccounts exposes accounts not matched to active subscriptions (e.g. secondary SIM on dual-SIM devices where OEM SubscriptionManager unprovisions or hides it):
        telecomAccounts.forEachIndexed { idx, acc ->
            val candidateSlot = acc.slotIndex ?: (idx + 1)
            if (!matchedHandleIds.contains(acc.handleId) && foundSlots.none { it.slotIndex == candidateSlot }) {
                val nextSlot = if (foundSlots.any { it.slotIndex == candidateSlot }) {
                    (foundSlots.maxOfOrNull { it.slotIndex } ?: 0) + 1
                } else {
                    candidateSlot
                }
                foundSlots.add(
                    SimSlotInfo(
                        slotIndex = nextSlot,
                        subscriptionId = acc.handleId.toIntOrNull() ?: nextSlot,
                        displayName = acc.label,
                        carrierName = acc.label,
                        phoneAccountHandleId = acc.handleId,
                    ),
                )
            }
        }

        // Fallback: If SubscriptionInfo was empty, use telecomAccounts directly
        if (foundSlots.isEmpty() && telecomAccounts.isNotEmpty()) {
            telecomAccounts.forEachIndexed { idx, acc ->
                val slot = acc.slotIndex ?: (idx + 1)
                foundSlots.add(
                    SimSlotInfo(
                        slotIndex = slot,
                        subscriptionId = acc.handleId.toIntOrNull() ?: slot,
                        displayName = acc.label,
                        carrierName = acc.label,
                        phoneAccountHandleId = acc.handleId,
                    ),
                )
            }
        }

        return foundSlots.sortedBy { it.slotIndex }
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
        val handles = runCatching { telecomManager.callCapablePhoneAccounts }.getOrNull().orEmpty()
        if (handles.isEmpty()) return null

        val allSlots = discoverSimSlots()
        val targetSlot = allSlots.firstOrNull { it.slotIndex == slotIndex }
        if (targetSlot?.phoneAccountHandleId != null) {
            val matched = handles.firstOrNull { it.id == targetSlot.phoneAccountHandleId }
            if (matched != null) return matched
        }
        if (targetSlot != null) {
            val subIdStr = targetSlot.subscriptionId.toString()
            val matched = handles.firstOrNull { it.id == subIdStr || it.id.contains(subIdStr) }
            if (matched != null) return matched
        }

        return handles.getOrNull(slotIndex - 1) ?: handles.firstOrNull()
    }

    override suspend fun resolveSlotForHandle(handle: PhoneAccountHandle?): SimSlotInfo? {
        if (handle == null) return null
        val allSlots = discoverSimSlots()
        return allSlots.firstOrNull { it.phoneAccountHandleId == handle.id }
            ?: allSlots.firstOrNull { it.subscriptionId.toString() == handle.id || handle.id.contains(it.subscriptionId.toString()) }
            ?: allSlots.firstOrNull()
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

        val isDefault = callPermissionManager.isDefaultDialer()
        if (isDefault) {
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
        }

        val extras = Bundle().apply {
            if (handle != null) {
                putParcelable(TelecomManager.EXTRA_PHONE_ACCOUNT_HANDLE, handle)
            }
        }

        return runCatching {
            val uri = Uri.fromParts("tel", phoneNumber, null)
            telecomManager.placeCall(uri, extras)
            if (!isDefault) {
                // When Dakini is not the default dialer, the call runs in the system/stock dialer.
                // Reset callBus to Idle so it does not remain stuck in Preparing.
                callBus.resetToIdle()
                CallUiState.Idle
            } else {
                callBus.callUiState.value
            }
        }.getOrElse { exc ->
            callBus.resetToIdle()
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
