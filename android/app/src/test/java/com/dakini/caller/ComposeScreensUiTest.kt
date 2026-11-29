package com.dakini.caller

import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.assertIsNotEnabled
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import com.dakini.caller.core.designsystem.DakiniCallerTheme
import com.dakini.caller.domain.models.AuthSessionState
import com.dakini.caller.features.auth.LoginScreenContent
import com.dakini.caller.features.auth.LoginUiState
import com.dakini.caller.features.dialer.DialerScreenContent
import com.dakini.caller.features.dialer.DialerUiState
import com.dakini.caller.telecom.CallUiState
import com.dakini.caller.telecom.OngoingCallScreenContent
import com.dakini.caller.telecom.SimSlotInfo
import org.junit.Assert.assertEquals
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
class ComposeScreensUiTest {

    @get:Rule
    val composeRule = createComposeRule()

    @Test
    fun `login screen disables live sign in when publishable key is pending and renders error banners`() {
        composeRule.setContent {
            DakiniCallerTheme {
                LoginScreenContent(
                    uiState = LoginUiState(validationError = "Enter a valid company email address."),
                    sessionState = AuthSessionState.DeviceRevoked("Device revoked by admin."),
                    isSupabaseConfigured = false,
                    isDevAuthModeEnabled = true,
                    onEmailChange = {},
                    onPasswordChange = {},
                    onDevTokenChange = {},
                    onSubmitEmail = {},
                    onSubmitDevToken = {},
                )
            }
        }

        composeRule.onNodeWithText("Supabase Publishable Key Pending").performScrollTo().assertIsDisplayed()
        composeRule.onNodeWithText("Device Access Revoked").performScrollTo().assertIsDisplayed()
        composeRule.onNodeWithText("Enter a valid company email address.").performScrollTo().assertIsDisplayed()
        composeRule.onNodeWithText("Sign In").performScrollTo().assertIsNotEnabled()
    }

    @Test
    fun `dialer keypad emits digits, switches SIM, and displays active telecom banner`() {
        var clickedDigits = ""
        var selectedSimSlot = 1
        var callPressed = false

        composeRule.setContent {
            DakiniCallerTheme {
                DialerScreenContent(
                    uiState = DialerUiState(
                        phoneNumber = "987",
                        hasCallingPermissions = true,
                        isDefaultDialer = true,
                    ),
                    sims = listOf(
                        SimSlotInfo(1, 1, "SIM 1", "Airtel", null),
                        SimSlotInfo(2, 2, "SIM 2", "Jio", null),
                    ),
                    selectedSim = selectedSimSlot,
                    callState = CallUiState.Preparing("987", 1),
                    matchingContacts = emptyList(),
                    onDigitClick = { clickedDigits += it },
                    onBackspace = {},
                    onClear = {},
                    onSelectSim = { selectedSimSlot = it },
                    onSelectContact = {},
                    onRequestPermissions = {},
                    onCallClick = { callPressed = true },
                )
            }
        }

        composeRule.onNodeWithText("987").performScrollTo().assertIsDisplayed()
        composeRule.onNodeWithText("Native Cellular Call Active").performScrollTo().assertIsDisplayed()
        composeRule.onNodeWithText("5").performScrollTo().performClick()
        assertEquals("5", clickedDigits)

        composeRule.onNodeWithText("SIM 2: Jio").performScrollTo().performClick()
        assertEquals(2, selectedSimSlot)

        composeRule.onNodeWithContentDescription("Place cellular call").performScrollTo().performClick()
        assertEquals(true, callPressed)
    }

    @Test
    fun `dialer screen displays mic permission and recording consent prompts when org policy is enabled`() {
        var requestedMic = false
        composeRule.setContent {
            DakiniCallerTheme {
                DialerScreenContent(
                    uiState = DialerUiState(
                        phoneNumber = "",
                        hasCallingPermissions = true,
                        isDefaultDialer = true,
                        recordingPolicyEnabled = true,
                        recordAudioGranted = false,
                        recordingConsentAccepted = false,
                    ),
                    sims = emptyList(),
                    selectedSim = 1,
                    callState = CallUiState.Idle,
                    matchingContacts = emptyList(),
                    onDigitClick = {},
                    onBackspace = {},
                    onClear = {},
                    onSelectSim = {},
                    onSelectContact = {},
                    onRequestPermissions = {},
                    onRequestMicPermission = { requestedMic = true },
                    onCallClick = {},
                )
            }
        }

        composeRule.onNodeWithText("Microphone Permission Needed for Recording").performScrollTo().assertIsDisplayed()
        composeRule.onNodeWithText("Allow Microphone Recording").performScrollTo().performClick()
        assertEquals(true, requestedMic)
    }

    @Test
    fun `ongoing call screen renders incoming answer and reject actions`() {
        var answered = false
        var rejected = false

        composeRule.setContent {
            DakiniCallerTheme {
                OngoingCallScreenContent(
                    callState = CallUiState.Ringing(
                        callId = "c-1",
                        phoneNumber = "+919876543210",
                        contactName = "Aarav Mehta",
                        direction = "inbound",
                        simSlot = 1,
                    ),
                    recordingStatusLabel = "Recording: unsupported",
                    onAnswer = { answered = true },
                    onRejectOrEnd = { rejected = true },
                    onToggleMute = {},
                    onToggleSpeaker = {},
                    onToggleHold = {},
                    onDtmfDigit = {},
                )
            }
        }

        composeRule.onNodeWithText("Aarav Mehta").assertIsDisplayed()
        composeRule.onNodeWithContentDescription("Answer call").performClick()
        assertEquals(true, answered)
        composeRule.onNodeWithContentDescription("Reject call").performClick()
        assertEquals(true, rejected)
    }
}
