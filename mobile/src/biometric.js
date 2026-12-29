// biometric.js — Biometric authentication (fingerprint/face)
import * as LocalAuthentication from "expo-local-authentication";
import { Alert } from "react-native";

export async function isBiometricAvailable() {
  const compatible = await LocalAuthentication.hasHardwareAsync();
  const enrolled = await LocalAuthentication.isEnrolledAsync();
  return compatible && enrolled;
}

export async function authenticate(reason = "Authenticate to continue") {
  try {
    const result = await LocalAuthentication.authenticateAsync({
      promptMessage: reason,
      fallbackLabel: "Use passcode",
      cancelLabel: "Cancel",
    });
    return result.success;
  } catch (e) {
    console.log("Biometric auth failed:", e);
    return false;
  }
}

export async function requestBiometric() {
  const available = await isBiometricAvailable();
  if (!available) {
    Alert.alert("Biometric not available", "Your device does not support biometric authentication or no fingerprint/face is enrolled.");
    return false;
  }
  return new Promise((resolve) => {
    Alert.alert(
      "Enable biometric?",
      "Use fingerprint or face recognition to unlock the wallet and authorize transactions?",
      [
        { text: "Cancel", style: "cancel", onPress: () => resolve(false) },
        { text: "Enable", onPress: () => resolve(true) },
      ],
      { cancelable: true, onDismiss: () => resolve(false) }
    );
  });
}
