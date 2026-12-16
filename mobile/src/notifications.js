// notifications.js — Firebase FCM setup

import * as Notifications from "expo-notifications";
import { Platform } from "react-native";
import { expo } from "expo-constants";

// configure notification handler for Android
Notifications.setNotificationHandler({
  handleNotification: async () => ({
    shouldShowAlert: true,
    shouldPlaySound: true,
    shouldSetBadge: false,
  }),
});

export async function registerForPushNotificationsAsync() {
  let token;
  if (Platform.OS === "android") {
    await Notifications.setNotificationChannelAsync("default", {
      name: "default",
      importance: Notifications.AndroidImportance.MAX,
      vibrationPattern: [0, 250, 250, 250],
      lightColor: "#5ee6ff",
    });
  }

  if (Platform.OS === "android") {
    token = await Notifications.getExpoPushTokenAsync();
  } else {
    token = await Notifications.getDevicePushTokenAsync();
  }

  return token;
}

export async function subscribeToTopics() {
  const token = await registerForPushNotificationsAsync();
  // Subscribe to relevant topics
  // Note: For Firebase, topics are managed on the server side
  // Here we just ensure we have the token ready to send to backend
  return token;
}

export async function sendLocalNotification(title, body, data = {}) {
  await Notifications.scheduleNotificationAsync({
    content: {
      title,
      body,
      data,
    },
    trigger: null, // immediate
  });
}
