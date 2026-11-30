package com.dakini.caller.features.auth

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.dakini.caller.domain.models.AuthSessionState
import com.dakini.caller.domain.repositories.AuthRepository
import dagger.hilt.android.lifecycle.HiltViewModel
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import javax.inject.Inject

object LoginValidator {
    private val emailRegex = Regex("^[A-Za-z0-9+_.-]+@[A-Za-z0-9.-]+\\.[A-Za-z]{2,}$")

    fun validate(email: String, password: String): String? {
        val trimmedEmail = email.trim()
        if (!emailRegex.matches(trimmedEmail)) {
            return "Enter a valid company email address."
        }
        if (password.length < 6) {
            return "Password must be at least 6 characters."
        }
        return null
    }
}

data class LoginUiState(
    val email: String = "",
    val password: String = "",
    val devBearerToken: String = "",
    val validationError: String? = null,
    val isSubmitting: Boolean = false,
    val isSignUpMode: Boolean = false,
)

@HiltViewModel
class LoginViewModel @Inject constructor(
    private val authRepository: AuthRepository,
) : ViewModel() {

    val sessionState: StateFlow<AuthSessionState> = authRepository.sessionState
    val isSupabaseConfigured: Boolean get() = authRepository.isSupabaseConfigured
    val isDevAuthModeEnabled: Boolean get() = authRepository.isDevAuthModeEnabled

    private val _uiState = MutableStateFlow(LoginUiState())
    val uiState: StateFlow<LoginUiState> = _uiState.asStateFlow()

    fun onEmailChanged(value: String) {
        _uiState.update { it.copy(email = value, validationError = null) }
    }

    fun onPasswordChanged(value: String) {
        _uiState.update { it.copy(password = value, validationError = null) }
    }

    fun onDevTokenChanged(value: String) {
        _uiState.update { it.copy(devBearerToken = value, validationError = null) }
    }

    fun toggleAuthMode() {
        _uiState.update { it.copy(isSignUpMode = !it.isSignUpMode, validationError = null) }
    }

    fun submitEmailLogin() = submitEmailAuth()

    fun submitEmailAuth() {
        val snapshot = _uiState.value
        val error = LoginValidator.validate(snapshot.email, snapshot.password)
        if (error != null) {
            _uiState.update { it.copy(validationError = error) }
            return
        }
        viewModelScope.launch {
            _uiState.update { it.copy(isSubmitting = true, validationError = null) }
            if (snapshot.isSignUpMode) {
                authRepository.signUpWithEmailPassword(snapshot.email, snapshot.password)
            } else {
                authRepository.signInWithEmailPassword(snapshot.email, snapshot.password)
            }
            _uiState.update { it.copy(isSubmitting = false) }
        }
    }

    fun submitDevBearerToken() {
        val token = _uiState.value.devBearerToken.trim()
        if (token.isBlank()) {
            _uiState.update { it.copy(validationError = "Paste a valid JWT token for dev login.") }
            return
        }
        viewModelScope.launch {
            _uiState.update { it.copy(isSubmitting = true, validationError = null) }
            authRepository.signInWithDevBearerToken(token)
            _uiState.update { it.copy(isSubmitting = false) }
        }
    }
}
