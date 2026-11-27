package com.dakini.caller.core.database

import androidx.room.Database
import androidx.room.RoomDatabase
import com.dakini.caller.core.database.dao.CallLogDao
import com.dakini.caller.core.database.dao.ContactDao
import com.dakini.caller.core.database.dao.PendingSyncDao
import com.dakini.caller.core.database.dao.RecordingMetadataDao
import com.dakini.caller.core.database.dao.RegisteredDeviceDao
import com.dakini.caller.core.database.dao.TranscriptMetadataDao
import com.dakini.caller.core.database.entity.CallLogEntity
import com.dakini.caller.core.database.entity.ContactEntity
import com.dakini.caller.core.database.entity.PendingSyncEntity
import com.dakini.caller.core.database.entity.RecordingMetadataEntity
import com.dakini.caller.core.database.entity.RegisteredDeviceEntity
import com.dakini.caller.core.database.entity.TranscriptMetadataEntity

@Database(
    entities = [
        CallLogEntity::class,
        ContactEntity::class,
        RecordingMetadataEntity::class,
        TranscriptMetadataEntity::class,
        PendingSyncEntity::class,
        RegisteredDeviceEntity::class,
    ],
    version = 1,
    exportSchema = false,
)
abstract class DakiniDatabase : RoomDatabase() {
    abstract fun callLogDao(): CallLogDao
    abstract fun contactDao(): ContactDao
    abstract fun recordingMetadataDao(): RecordingMetadataDao
    abstract fun transcriptMetadataDao(): TranscriptMetadataDao
    abstract fun pendingSyncDao(): PendingSyncDao
    abstract fun registeredDeviceDao(): RegisteredDeviceDao
}
