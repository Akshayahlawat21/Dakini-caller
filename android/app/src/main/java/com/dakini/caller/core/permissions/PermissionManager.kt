package com.dakini.caller.core.permissions

import android.Manifest
import android.app.role.RoleManager
import android.content.Context
import android.content.pm.PackageManager
import android.os.Build
import androidx.core.content.ContextCompat
import dagger.hilt.android.qualifiers.ApplicationContext
import javax.inject.Inject
import javax.inject.Singleton

data class AppPermissionSnapshot(
    val contactsGranted: Boolean,
    val callPhoneGranted: Boolean,
    val phoneStateGranted: Boolean,
    val notificationsGranted: Boolean,
    val isDefaultDialerRoleHeld: Boolean,
    val recordAudioGranted: Boolean = false,
)

interface PermissionChecker {
    fun currentSnapshot(): AppPermissionSnapshot
    fun requiredPermissionsForDialing(): List<String>
    fun requiredPermissionForContacts(): String
    fun requiredPermissionForRecording(): String = Manifest.permission.RECORD_AUDIO
}

@Singleton
class AndroidPermissionChecker @Inject constructor(
    @ApplicationContext private val context: Context,
) : PermissionChecker {

    private fun isGranted(permission: String): Boolean {
        return ContextCompat.checkSelfPermission(context, permission) ==
            PackageManager.PERMISSION_GRANTED
    }

    override fun currentSnapshot(): AppPermissionSnapshot {
        val notificationsOk = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            isGranted(Manifest.permission.POST_NOTIFICATIONS)
        } else {
            true
        }

        val roleHeld = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            val roleManager = context.getSystemService(RoleManager::class.java)
            roleManager?.isRoleHeld(RoleManager.ROLE_DIALER) ?: false
        } else {
            false
        }

        return AppPermissionSnapshot(
            contactsGranted = isGranted(Manifest.permission.READ_CONTACTS),
            callPhoneGranted = isGranted(Manifest.permission.CALL_PHONE),
            phoneStateGranted = isGranted(Manifest.permission.READ_PHONE_STATE),
            notificationsGranted = notificationsOk,
            isDefaultDialerRoleHeld = roleHeld,
            recordAudioGranted = isGranted(Manifest.permission.RECORD_AUDIO),
        )
    }

    override fun requiredPermissionsForDialing(): List<String> = listOf(
        Manifest.permission.CALL_PHONE,
        Manifest.permission.READ_PHONE_STATE,
    )

    override fun requiredPermissionForContacts(): String = Manifest.permission.READ_CONTACTS

    override fun requiredPermissionForRecording(): String = Manifest.permission.RECORD_AUDIO
}
