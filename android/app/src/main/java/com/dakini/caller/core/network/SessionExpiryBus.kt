package com.dakini.caller.core.network

import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.SharedFlow
import kotlinx.coroutines.flow.asSharedFlow
import javax.inject.Inject
import javax.inject.Singleton

enum class SessionInvalidationReason {
    TOKEN_EXPIRED,
    DEVICE_REVOKED,
    ACCOUNT_DISABLED,
    ORGANISATION_DISABLED,
}

@Singleton
class SessionExpiryBus @Inject constructor() {
    private val _events = MutableSharedFlow<SessionInvalidationReason>(extraBufferCapacity = 4)
    val events: SharedFlow<SessionInvalidationReason> = _events.asSharedFlow()

    fun emit(reason: SessionInvalidationReason) {
        _events.tryEmit(reason)
    }
}
