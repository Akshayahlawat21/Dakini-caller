package com.dakini.caller.core.network

import com.dakini.caller.core.network.dto.ApiErrorEnvelopeDto
import kotlinx.serialization.json.Json
import retrofit2.HttpException
import java.io.IOException

class DakiniApiException(
    val httpStatus: Int,
    val code: String,
    override val message: String,
    val requestId: String? = null,
) : Exception(message)

object ApiErrorParser {
    private val defaultJson = Json {
        ignoreUnknownKeys = true
        explicitNulls = false
    }

    fun toUserMessage(
        throwable: Throwable,
        json: Json = defaultJson,
    ): String = toApiException(throwable, json).message

    fun toApiException(throwable: Throwable, json: Json): DakiniApiException {
        if (throwable is DakiniApiException) return throwable
        if (throwable is HttpException) {
            val status = throwable.code()
            val errorBody = throwable.response()?.errorBody()?.string()
            val parsed = errorBody?.let {
                runCatching { json.decodeFromString<ApiErrorEnvelopeDto>(it) }.getOrNull()
            }
            if (parsed != null) {
                return DakiniApiException(
                    httpStatus = status,
                    code = parsed.error.code,
                    message = parsed.error.message,
                    requestId = parsed.error.requestId,
                )
            }
            return DakiniApiException(
                httpStatus = status,
                code = "HTTP_$status",
                message = "Backend request failed with HTTP $status.",
            )
        }
        if (throwable is IOException) {
            return DakiniApiException(
                httpStatus = 0,
                code = "NETWORK_ERROR",
                message = "Unable to connect to Dakini Backend. Changes remain queued locally.",
            )
        }
        return DakiniApiException(
            httpStatus = 0,
            code = "UNEXPECTED_ERROR",
            message = throwable.message ?: "Unexpected network failure.",
        )
    }
}
