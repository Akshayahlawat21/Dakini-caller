package com.dakini.caller.features.auth

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.Block
import androidx.compose.material.icons.outlined.Code
import androidx.compose.material.icons.outlined.ErrorOutline
import androidx.compose.material.icons.outlined.Key
import androidx.compose.material.icons.outlined.Lock
import androidx.compose.material.icons.outlined.Visibility
import androidx.compose.material.icons.outlined.VisibilityOff
import androidx.compose.material3.Button
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.input.VisualTransformation
import androidx.compose.ui.unit.dp
import androidx.hilt.navigation.compose.hiltViewModel
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.dakini.caller.core.designsystem.DakiniNoticeBanner
import com.dakini.caller.core.designsystem.DakiniSectionCard
import com.dakini.caller.core.designsystem.NoticeTone
import com.dakini.caller.domain.models.AuthSessionState

@Composable
fun LoginScreen(
    viewModel: LoginViewModel = hiltViewModel(),
) {
    val uiState by viewModel.uiState.collectAsStateWithLifecycle()
    val sessionState by viewModel.sessionState.collectAsStateWithLifecycle()
    LoginScreenContent(
        uiState = uiState,
        sessionState = sessionState,
        isSupabaseConfigured = viewModel.isSupabaseConfigured,
        isDevAuthModeEnabled = viewModel.isDevAuthModeEnabled,
        onEmailChange = viewModel::onEmailChanged,
        onPasswordChange = viewModel::onPasswordChanged,
        onDevTokenChange = viewModel::onDevTokenChanged,
        onToggleAuthMode = viewModel::toggleAuthMode,
        onSubmitEmail = viewModel::submitEmailLogin,
        onSubmitDevToken = viewModel::submitDevBearerToken,
    )
}

@Composable
fun LoginScreenContent(
    uiState: LoginUiState,
    sessionState: AuthSessionState,
    isSupabaseConfigured: Boolean,
    isDevAuthModeEnabled: Boolean,
    onEmailChange: (String) -> Unit,
    onPasswordChange: (String) -> Unit,
    onDevTokenChange: (String) -> Unit,
    onToggleAuthMode: () -> Unit = {},
    onSubmitEmail: () -> Unit,
    onSubmitDevToken: () -> Unit,
) {
    var passwordVisible by remember { mutableStateOf(false) }
    var showDevSection by remember { mutableStateOf(false) }

    Scaffold { padding ->
        Column(
            modifier = Modifier
                .fillMaxSize()
                .padding(padding)
                .verticalScroll(rememberScrollState())
                .padding(20.dp),
            verticalArrangement = Arrangement.spacedBy(16.dp),
        ) {
            Spacer(modifier = Modifier.height(12.dp))
            Text(
                text = "Dakini Caller",
                style = MaterialTheme.typography.headlineMedium,
                color = MaterialTheme.colorScheme.onBackground,
            )
            Text(
                text = "Sign in with your company-authorised account. Cellular calling uses your phone's physical SIM.",
                style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )

            if (!isSupabaseConfigured) {
                DakiniNoticeBanner(
                    title = "Supabase Publishable Key Pending",
                    message = "Live email/password login requires DAKINI_SUPABASE_PUBLISHABLE_KEY in android/local.properties.",
                    tone = NoticeTone.WARNING,
                    icon = Icons.Outlined.Key,
                )
            }

            when (sessionState) {
                is AuthSessionState.AccountDisabled -> DakiniNoticeBanner(
                    title = "Account Disabled",
                    message = sessionState.message,
                    tone = NoticeTone.ERROR,
                    icon = Icons.Outlined.Block,
                )
                is AuthSessionState.OrganisationDisabled -> DakiniNoticeBanner(
                    title = "Organisation Inactive",
                    message = sessionState.message,
                    tone = NoticeTone.ERROR,
                    icon = Icons.Outlined.Block,
                )
                is AuthSessionState.DeviceRevoked -> DakiniNoticeBanner(
                    title = "Device Access Revoked",
                    message = sessionState.message,
                    tone = NoticeTone.ERROR,
                    icon = Icons.Outlined.Block,
                )
                is AuthSessionState.ConfigurationPending -> DakiniNoticeBanner(
                    title = "Configuration Pending",
                    message = sessionState.message,
                    tone = NoticeTone.WARNING,
                    icon = Icons.Outlined.Key,
                )
                is AuthSessionState.Unauthenticated -> {
                    sessionState.notice?.let { notice ->
                        DakiniNoticeBanner(
                            title = "Session Notice",
                            message = notice,
                            tone = NoticeTone.WARNING,
                            icon = Icons.Outlined.ErrorOutline,
                        )
                    }
                }
                is AuthSessionState.Error -> DakiniNoticeBanner(
                    title = "Sign In Failed",
                    message = sessionState.message,
                    tone = NoticeTone.ERROR,
                    icon = Icons.Outlined.ErrorOutline,
                )
                else -> Unit
            }

            uiState.validationError?.let { error ->
                DakiniNoticeBanner(
                    title = "Validation Error",
                    message = error,
                    tone = NoticeTone.ERROR,
                    icon = Icons.Outlined.ErrorOutline,
                )
            }

            DakiniSectionCard(
                title = if (uiState.isSignUpMode) "Create Company Account" else "Company Sign In",
                subtitle = if (uiState.isSignUpMode) "Register directly with your company email" else "Verified via Company Supabase Auth",
            ) {
                OutlinedTextField(
                    value = uiState.email,
                    onValueChange = onEmailChange,
                    label = { Text("Company Email") },
                    singleLine = true,
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Email),
                    modifier = Modifier.fillMaxWidth(),
                )
                Spacer(modifier = Modifier.height(12.dp))
                OutlinedTextField(
                    value = uiState.password,
                    onValueChange = onPasswordChange,
                    label = { Text("Password") },
                    singleLine = true,
                    visualTransformation = if (passwordVisible) {
                        VisualTransformation.None
                    } else {
                        PasswordVisualTransformation()
                    },
                    trailingIcon = {
                        IconButton(onClick = { passwordVisible = !passwordVisible }) {
                            Icon(
                                imageVector = if (passwordVisible) {
                                    Icons.Outlined.VisibilityOff
                                } else {
                                    Icons.Outlined.Visibility
                                },
                                contentDescription = "Toggle password visibility",
                            )
                        }
                    },
                    modifier = Modifier.fillMaxWidth(),
                )
                Spacer(modifier = Modifier.height(16.dp))
                Button(
                    onClick = onSubmitEmail,
                    enabled = isSupabaseConfigured && !uiState.isSubmitting,
                    modifier = Modifier
                        .fillMaxWidth()
                        .height(50.dp),
                ) {
                    Icon(Icons.Outlined.Lock, contentDescription = null)
                    Spacer(modifier = Modifier.padding(4.dp))
                    Text(
                        if (uiState.isSubmitting) "Verifying..."
                        else if (uiState.isSignUpMode) "Create Account & Sign In"
                        else "Sign In",
                    )
                }
                Spacer(modifier = Modifier.height(8.dp))
                TextButton(
                    onClick = onToggleAuthMode,
                    modifier = Modifier.fillMaxWidth(),
                ) {
                    Text(
                        if (uiState.isSignUpMode) "Already have an account? Sign In"
                        else "New user? Create Account",
                    )
                }
            }

            if (isDevAuthModeEnabled) {
                TextButton(onClick = { showDevSection = !showDevSection }) {
                    Icon(Icons.Outlined.Code, contentDescription = null)
                    Spacer(modifier = Modifier.padding(4.dp))
                    Text(
                        if (showDevSection) "Hide Development Auth Mode" else "Development Auth Mode (Debug Only)",
                    )
                }
                if (showDevSection) {
                    DakiniSectionCard(
                        title = "Development Token Sign-In (Debug Builds Only)",
                        subtitle = "Disabled in release APKs. Sends JWT to Dakini Backend /api/v1/auth/me for real verification.",
                    ) {
                        OutlinedTextField(
                            value = uiState.devBearerToken,
                            onValueChange = onDevTokenChange,
                            label = { Text("Backend JWT Access Token") },
                            minLines = 2,
                            maxLines = 4,
                            modifier = Modifier.fillMaxWidth(),
                        )
                        Spacer(modifier = Modifier.height(12.dp))
                        OutlinedButton(
                            onClick = onSubmitDevToken,
                            enabled = !uiState.isSubmitting,
                            modifier = Modifier
                                .fillMaxWidth()
                                .height(48.dp),
                        ) {
                            Text("Verify Dev Token with Backend")
                        }
                    }
                }
            }
        }
    }
}
