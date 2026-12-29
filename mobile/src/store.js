// 12-word seed stays on the phone. Never uploaded.
import AsyncStorage from "@react-native-async-storage/async-storage";

let SecureStore = null;
try { SecureStore = require("expo-secure-store"); } catch (e) { /* fallback */ }

const KEY = "alpha_seed";

async function put(value) {
  let stored = false;
  if (SecureStore) {
    try {
      await SecureStore.setItemAsync(KEY, value);
      stored = true;
    } catch (e) {}
  }
  // Keep a second copy so a SecureStore read failure cannot hide a saved wallet.
  await AsyncStorage.setItem(KEY, value);
  if (!stored && !SecureStore) return;
}
async function get() {
  if (SecureStore) {
    try {
      const v = await SecureStore.getItemAsync(KEY);
      if (v) return v;
    } catch (e) {}
  }
  return await AsyncStorage.getItem(KEY);
}

export async function saveSeed(mnemonic, passphrase) {
  await put(JSON.stringify({ mnemonic, pass: passphrase || "" }));
  try {
    if (SecureStore) await SecureStore.deleteItemAsync("alpha_wif");
    else await AsyncStorage.removeItem("alpha_wif");
  } catch (e) {}
}
export async function loadSeed() {
  const raw = await get();
  if (!raw) return null;
  try {
    const d = JSON.parse(raw);
    if (!d || !d.mnemonic) return null;
    return { mnemonic: d.mnemonic, pass: d.pass || "" };
  } catch (e) { return null; }
}
export async function clearSeed() {
  if (SecureStore) {
    try { await SecureStore.deleteItemAsync(KEY); } catch (e) {}
  }
  await AsyncStorage.removeItem(KEY);
}
