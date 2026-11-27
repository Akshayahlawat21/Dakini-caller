package com.dakini.caller.core.network

import com.dakini.caller.core.network.dto.AuthMeResponseDto
import com.dakini.caller.core.network.dto.BootstrapConfigResponseDto
import com.dakini.caller.core.network.dto.CallLogOutDto
import com.dakini.caller.core.network.dto.CallStartedRequestDto
import com.dakini.caller.core.network.dto.CallSyncRequestDto
import com.dakini.caller.core.network.dto.CallSyncResponseDto
import com.dakini.caller.core.network.dto.CampaignAttemptRequestDto
import com.dakini.caller.core.network.dto.CampaignContactOutDto
import com.dakini.caller.core.network.dto.CampaignOutDto
import com.dakini.caller.core.network.dto.ConsentCreateDto
import com.dakini.caller.core.network.dto.ConsentOutDto
import com.dakini.caller.core.network.dto.CustomerCreateDto
import com.dakini.caller.core.network.dto.CustomerOutDto
import com.dakini.caller.core.network.dto.DeviceOutDto
import com.dakini.caller.core.network.dto.DeviceRegisterRequestDto
import com.dakini.caller.core.network.dto.EmployeeOutDto
import com.dakini.caller.core.network.dto.LogoutResponseDto
import com.dakini.caller.core.network.dto.PlaybackUrlOutDto
import com.dakini.caller.core.network.dto.RecordingCompleteRequestDto
import com.dakini.caller.core.network.dto.RecordingInitRequestDto
import com.dakini.caller.core.network.dto.RecordingInitResponseDto
import com.dakini.caller.core.network.dto.RecordingOutDto
import com.dakini.caller.core.network.dto.SessionStatusResponseDto
import com.dakini.caller.core.network.dto.TranscriptOutDto
import okhttp3.RequestBody
import retrofit2.http.Body
import retrofit2.http.GET
import retrofit2.http.PATCH
import retrofit2.http.POST
import retrofit2.http.PUT
import retrofit2.http.Path
import retrofit2.http.Query

interface DakiniApiService {
    @GET("auth/me")
    suspend fun getMe(): AuthMeResponseDto

    @GET("auth/session-status")
    suspend fun getSessionStatus(): SessionStatusResponseDto

    @POST("auth/logout")
    suspend fun logout(): LogoutResponseDto

    @GET("config/bootstrap")
    suspend fun getBootstrapConfig(): BootstrapConfigResponseDto

    @POST("devices/register")
    suspend fun registerDevice(@Body request: DeviceRegisterRequestDto): DeviceOutDto

    @GET("devices/{deviceId}")
    suspend fun getDevice(@Path("deviceId") deviceId: String): DeviceOutDto

    @PATCH("devices/{deviceId}/heartbeat")
    suspend fun heartbeatDevice(@Path("deviceId") deviceId: String): DeviceOutDto

    @GET("employees/{employeeId}")
    suspend fun getEmployee(@Path("employeeId") employeeId: String): EmployeeOutDto

    @POST("calls/sync")
    suspend fun syncCalls(@Body request: CallSyncRequestDto): CallSyncResponseDto

    @POST("calls/events/started")
    suspend fun reportCallStarted(@Body request: CallStartedRequestDto): CallLogOutDto

    @GET("calls")
    suspend fun listCalls(@Query("limit") limit: Int = 50): List<CallLogOutDto>

    @GET("customers/lookup")
    suspend fun lookupCustomer(@Query("phone") phoneE164: String): CustomerOutDto

    @POST("customers")
    suspend fun upsertCustomer(@Body request: CustomerCreateDto): CustomerOutDto

    @POST("customers/consent")
    suspend fun recordConsent(@Body request: ConsentCreateDto): ConsentOutDto

    @POST("recordings/init-upload")
    suspend fun initRecordingUpload(@Body request: RecordingInitRequestDto): RecordingInitResponseDto

    @PUT("recordings/{recordingId}/upload")
    suspend fun uploadRecordingBytes(
        @Path("recordingId") recordingId: String,
        @Body body: RequestBody,
    ): RecordingOutDto

    @POST("recordings/{recordingId}/complete")
    suspend fun completeRecordingUpload(
        @Path("recordingId") recordingId: String,
        @Body request: RecordingCompleteRequestDto,
    ): RecordingOutDto

    @GET("recordings")
    suspend fun listRecordings(@Query("limit") limit: Int = 50): List<RecordingOutDto>

    @GET("recordings/{recordingId}/playback-url")
    suspend fun getPlaybackUrl(@Path("recordingId") recordingId: String): PlaybackUrlOutDto

    @GET("transcripts")
    suspend fun listTranscripts(
        @Query("q") query: String? = null,
        @Query("call_id") callId: String? = null,
        @Query("limit") limit: Int = 50,
    ): List<TranscriptOutDto>

    @GET("campaigns")
    suspend fun listCampaigns(@Query("status") status: String? = "active"): List<CampaignOutDto>

    @GET("campaigns/{campaignId}/next-contact")
    suspend fun getNextCampaignContact(@Path("campaignId") campaignId: String): CampaignContactOutDto

    @POST("campaigns/{campaignId}/contacts/{contactId}/attempt")
    suspend fun recordCampaignAttempt(
        @Path("campaignId") campaignId: String,
        @Path("contactId") contactId: String,
        @Body request: CampaignAttemptRequestDto,
    ): CampaignContactOutDto
}
