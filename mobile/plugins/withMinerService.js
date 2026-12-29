const { withAndroidManifest } = require("@expo/config-plugins");

const PERMS = [
  "android.permission.FOREGROUND_SERVICE",
  "android.permission.FOREGROUND_SERVICE_DATA_SYNC",
  "android.permission.FOREGROUND_SERVICE_SPECIAL_USE",
  "android.permission.WAKE_LOCK",
  "android.permission.POST_NOTIFICATIONS",
];

function withMinerService(config) {
  return withAndroidManifest(config, (config) => {
    const manifest = config.modResults;
    manifest.manifest.$ = manifest.manifest.$ || {};
    manifest.manifest.$["xmlns:tools"] = "http://schemas.android.com/tools";
    const perms = manifest.manifest["uses-permission"] || [];
    PERMS.forEach((name) => {
      if (!perms.some((p) => p.$["android:name"] === name)) {
        perms.push({ $: { "android:name": name } });
      }
    });
    manifest.manifest["uses-permission"] = perms;
    const app = manifest.manifest.application[0];
    app.service = app.service || [];
    const name = "com.asterinet.react.bgactions.RNBackgroundActionsTask";
    let svc = app.service.find((s) => s.$["android:name"] === name);
    if (!svc) {
      svc = { $: { "android:name": name } };
      app.service.push(svc);
    }
    svc.$["android:foregroundServiceType"] = "specialUse";
    svc.$["android:exported"] = "false";
    svc.$["tools:replace"] = "android:foregroundServiceType";
    svc.property = [{
      $: {
        "android:name": "android.app.PROPERTY_SPECIAL_USE_FGS_SUBTYPE",
        "android:value": "The user starts a 24-hour mining session. Hashing continues until that session ends or the user taps stop.",
      },
    }];
    return config;
  });
}

module.exports = withMinerService;
