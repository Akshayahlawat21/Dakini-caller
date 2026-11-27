package com.dakini.caller.data.contacts

import android.Manifest
import android.content.Context
import android.content.pm.PackageManager
import android.provider.ContactsContract
import androidx.core.content.ContextCompat
import com.dakini.caller.core.common.AppDispatchers
import com.dakini.caller.core.database.dao.ContactDao
import com.dakini.caller.core.database.entity.ContactEntity
import com.dakini.caller.domain.repositories.ContactsRepository
import dagger.hilt.android.qualifiers.ApplicationContext
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.withContext
import java.util.UUID
import javax.inject.Inject
import javax.inject.Singleton

@Singleton
class ContactsRepositoryImpl @Inject constructor(
    @ApplicationContext private val context: Context,
    private val contactDao: ContactDao,
    private val dispatchers: AppDispatchers,
) : ContactsRepository {

    override fun observeContacts(query: String): Flow<List<ContactEntity>> =
        contactDao.observeSearch(query.trim())

    override suspend fun syncDeviceContactsFromProvider(): Int = withContext(dispatchers.io) {
        val granted = ContextCompat.checkSelfPermission(
            context,
            Manifest.permission.READ_CONTACTS,
        ) == PackageManager.PERMISSION_GRANTED
        if (!granted) return@withContext 0

        val now = System.currentTimeMillis()
        val results = LinkedHashMap<String, ContactEntity>()
        val projection = arrayOf(
            ContactsContract.CommonDataKinds.Phone.DISPLAY_NAME,
            ContactsContract.CommonDataKinds.Phone.NUMBER,
        )
        context.contentResolver.query(
            ContactsContract.CommonDataKinds.Phone.CONTENT_URI,
            projection,
            null,
            null,
            "${ContactsContract.CommonDataKinds.Phone.DISPLAY_NAME} ASC",
        )?.use { cursor ->
            val nameIdx = cursor.getColumnIndex(ContactsContract.CommonDataKinds.Phone.DISPLAY_NAME)
            val numIdx = cursor.getColumnIndex(ContactsContract.CommonDataKinds.Phone.NUMBER)
            while (cursor.moveToNext()) {
                val rawNum = if (numIdx >= 0) cursor.getString(numIdx).orEmpty() else ""
                val normalized = normalizePhone(rawNum)
                if (normalized.isBlank()) continue
                val displayName = if (nameIdx >= 0) {
                    cursor.getString(nameIdx)?.takeIf { it.isNotBlank() } ?: rawNum
                } else {
                    rawNum
                }
                if (!results.containsKey(normalized)) {
                    results[normalized] = ContactEntity(
                        id = UUID.nameUUIDFromBytes(normalized.toByteArray()).toString(),
                        displayName = displayName,
                        phoneNumber = rawNum,
                        phoneNormalized = normalized,
                        createdAtEpochMs = now,
                        updatedAtEpochMs = now,
                    )
                }
            }
        }
        if (results.isNotEmpty()) {
            contactDao.upsertAll(results.values.toList())
        }
        results.size
    }

    companion object {
        fun normalizePhone(raw: String): String {
            return raw.filter { it.isDigit() || it == '+' }
        }
    }
}
