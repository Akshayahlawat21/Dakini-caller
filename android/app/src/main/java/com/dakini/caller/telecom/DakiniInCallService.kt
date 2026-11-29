package com.dakini.caller.telecom

import android.content.Intent
import android.telecom.Call
import android.telecom.CallAudioState
import android.telecom.InCallService
import dagger.hilt.android.AndroidEntryPoint
import javax.inject.Inject

/**
 * Official Android Telecom InCallService managing native SIM call lifecycle,
 * audio routing, ForegroundService notification, and OngoingCallActivity launch.
 */
@AndroidEntryPoint
class DakiniInCallService : InCallService() {

    @Inject lateinit var callBus: TelecomCallBus
    @Inject lateinit var callRecorder: CallLifecycleSyncCoordinator

    private val activeCallbacks = mutableMapOf<Call, Call.Callback>()

    override fun onCreate() {
        super.onCreate()
        callRecorder.startObserving()
        callBus.registerServiceActions(
            object : TelecomCallBus.InCallServiceActions {
                override fun setMuted(muted: Boolean) {
                    this@DakiniInCallService.setMuted(muted)
                }

                override fun toggleSpeaker(enableSpeaker: Boolean) {
                    @Suppress("DEPRECATION")
                    setAudioRoute(
                        if (enableSpeaker) CallAudioState.ROUTE_SPEAKER
                        else CallAudioState.ROUTE_WIRED_OR_EARPIECE,
                    )
                }
            },
        )
    }

    override fun onDestroy() {
        callBus.registerServiceActions(null)
        super.onDestroy()
    }

    override fun onCallAdded(call: Call) {
        super.onCallAdded(call)
        callBus.onCallAttached(call)

        val number = call.details?.handle?.schemeSpecificPart ?: "Active call"
        val direction = if (call.state == Call.STATE_RINGING) "Incoming" else "Outgoing"

        val callback = object : Call.Callback() {
            override fun onStateChanged(call: Call, state: Int) {
                if (state == Call.STATE_ACTIVE) {
                    DakiniCallForegroundService.start(this@DakiniInCallService, number, direction)
                }
                callBus.onCallStateChanged(call, state)
            }
        }
        activeCallbacks[call] = callback
        call.registerCallback(callback)

        DakiniCallForegroundService.start(this, number, direction)

        val uiIntent = Intent(this, OngoingCallActivity::class.java).apply {
            addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP)
        }
        startActivity(uiIntent)
    }

    override fun onCallRemoved(call: Call) {
        super.onCallRemoved(call)
        activeCallbacks.remove(call)?.let { call.unregisterCallback(it) }
        callBus.onCallDetached(call)
        if (calls.isEmpty()) {
            DakiniCallForegroundService.stop(this)
        }
    }

    @Deprecated("Deprecated in Java")
    override fun onCallAudioStateChanged(audioState: CallAudioState?) {
        super.onCallAudioStateChanged(audioState)
        if (audioState != null) {
            callBus.onAudioStateChanged(audioState.isMuted, audioState.route)
        }
    }
}
