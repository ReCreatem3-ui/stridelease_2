import type { CapacitorConfig } from "@capacitor/cli";

const appUrl = process.env.STRIDELEASE_APP_URL?.trim();

if (!appUrl || !appUrl.startsWith("https://")) {
  throw new Error("Set STRIDELEASE_APP_URL to the deployed HTTPS StrideLease address before building the Android APK.");
}

const config: CapacitorConfig = {
  appId: "com.stridelease.mobile",
  appName: "StrideLease",
  webDir: "www",
  server: {
    url: appUrl,
    cleartext: false,
    allowNavigation: [new URL(appUrl).hostname]
  },
  android: {
    allowMixedContent: false
  }
};

export default config;
