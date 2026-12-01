#include "esp_camera.h"
#include <ArduinoJson.h>
#include <Wire.h>
#include <LiquidCrystal_I2C.h>
#include <WiFi.h>
#include <HTTPClient.h>

// Enter local values here. Never commit real Wi-Fi credentials or shared tokens.
const char *WIFI_SSID = "YOUR_WIFI_SSID";
const char *WIFI_PASSWORD = "YOUR_WIFI_PASSWORD";
const char *SERVER_URL = "http://192.168.18.111:8001/api/inspect";
const char *DEVICE_CODE = "DEVICE-001";
const char *DEVICE_SHARED_TOKEN = "replace-with-the-server-shared-token";

// AI Thinker ESP32-CAM uses GPIO 14/15 for the camera-board SD interface.
// Those pins are used below for I2C; do not use the SD card at the same time.
constexpr int LCD_SDA_PIN = 15;
constexpr int LCD_SCL_PIN = 14;
constexpr int CAPTURE_BUTTON_PIN = 13;
constexpr uint32_t HTTP_TIMEOUT_MS = 180000;
constexpr uint32_t DEBOUNCE_MS = 50;

LiquidCrystal_I2C lcd(0x27, 16, 2);
bool lastRawButtonState = HIGH;
bool stableButtonState = HIGH;
uint32_t lastButtonChange = 0;
uint32_t lastCaptureAt = 0;

void showMessage(const String &line1, const String &line2) {
  lcd.clear();
  lcd.setCursor(0, 0);
  lcd.print(line1.substring(0, 16));
  lcd.setCursor(0, 1);
  lcd.print(line2.substring(0, 16));
}

bool connectWiFi() {
  if (WiFi.status() == WL_CONNECTED) {
    return true;
  }

  showMessage("Connecting WiFi", "");
  WiFi.mode(WIFI_STA);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);

  const uint32_t startedAt = millis();
  while (WiFi.status() != WL_CONNECTED && millis() - startedAt < 20000) {
    delay(250);
  }

  if (WiFi.status() != WL_CONNECTED) {
    showMessage("WiFi failed", "Check settings");
    return false;
  }

  showMessage("WiFi connected", WiFi.localIP().toString());
  delay(1200);
  return true;
}


bool initializeCamera() {
  camera_config_t config = {};

  config.ledc_channel = LEDC_CHANNEL_0;
  config.ledc_timer = LEDC_TIMER_0;

  // AI Thinker ESP32-CAM camera pins
  config.pin_d0 = 5;
  config.pin_d1 = 18;
  config.pin_d2 = 19;
  config.pin_d3 = 21;
  config.pin_d4 = 36;
  config.pin_d5 = 39;
  config.pin_d6 = 34;
  config.pin_d7 = 35;

  config.pin_xclk = 0;
  config.pin_pclk = 22;
  config.pin_vsync = 25;
  config.pin_href = 23;
  config.pin_sccb_sda = 26;
  config.pin_sccb_scl = 27;
  config.pin_pwdn = 32;
  config.pin_reset = -1;

  config.xclk_freq_hz = 20000000;
  config.pixel_format = PIXFORMAT_JPEG;

  if (psramFound()) {
    Serial.println("PSRAM detected");

    config.frame_size = FRAMESIZE_SVGA;
    config.jpeg_quality = 12;
    config.fb_count = 2;
    config.grab_mode = CAMERA_GRAB_LATEST;
    config.fb_location = CAMERA_FB_IN_PSRAM;
  } else {
    Serial.println("PSRAM not detected");

    config.frame_size = FRAMESIZE_VGA;
    config.jpeg_quality = 14;
    config.fb_count = 1;
    config.grab_mode = CAMERA_GRAB_WHEN_EMPTY;
    config.fb_location = CAMERA_FB_IN_DRAM;
  }

  esp_err_t error = esp_camera_init(&config);

  if (error != ESP_OK) {
    Serial.printf(
      "Camera init failed: 0x%x\n",
      error
    );

    return false;
  }

  Serial.println("Camera initialized successfully");

  return true;
}


void captureAndSend() {
  if (!connectWiFi()) {
    return;
  }

  showMessage("Capturing...", "");
  camera_fb_t *frame = esp_camera_fb_get();
  if (frame == nullptr) {
    showMessage("Capture failed", "Try again");
    return;
  }

  showMessage("Sending image", "AI analyzing...");
  HTTPClient http;
  http.setTimeout(HTTP_TIMEOUT_MS);
  http.begin(SERVER_URL);
  http.addHeader("Content-Type", "image/jpeg");
  http.addHeader("Accept", "application/json");
  http.addHeader("X-Device-Token", DEVICE_SHARED_TOKEN);
  http.addHeader("X-Device-Code", DEVICE_CODE);

Serial.println("========== HTTP DEBUG ==========");
Serial.printf("ESP32 IP: %s\n", WiFi.localIP().toString().c_str());
Serial.printf("Server URL: %s\n", SERVER_URL);
Serial.printf("Image size: %u bytes\n", (unsigned)frame->len);
Serial.println("Sending HTTP POST...");

  const int statusCode = http.POST(frame->buf, frame->len);
  const String response = statusCode > 0 ? http.getString() : "";
  http.end();

  Serial.printf("HTTP Status: %d\n", statusCode);

if (statusCode < 0) {
    Serial.printf("HTTP Error: %s\n",
                  http.errorToString(statusCode).c_str());
}
  esp_camera_fb_return(frame);

  if (statusCode < 200 || statusCode >= 300) {
    Serial.printf("Inspection request failed: HTTP %d %s\n", statusCode, response.c_str());
    JsonDocument errorResult;
    const DeserializationError errorParse = deserializeJson(errorResult, response);
    const char *errorCode = errorParse ? "" : (errorResult["error"] | "");
    if (strcmp(errorCode, "AI_QUOTA_EXCEEDED") == 0) {
      showMessage("No AI credits", "Use local model");
    } else if (strcmp(errorCode, "AI_PROVIDER_RATE_LIMITED") == 0) {
      showMessage("AI rate limited", "Wait and retry");
    } else if (strcmp(errorCode, "AI_PROVIDER_AUTH_FAILED") == 0) {
      showMessage("AI auth failed", "Check API key");
    } else {
      showMessage("Analysis failed", errorCode[0] == '\0' ? "HTTP " + String(statusCode) : String(errorCode));
    }
    return;
  }

  JsonDocument result;
  const DeserializationError parseError = deserializeJson(result, response);
  if (parseError) {
    showMessage("Bad response", "Check server");
    Serial.println(response);
    return;
  }

  const char *statusValue = result["status"] | "";
  const int defectCount = result["defect_count"] | -1;
  const char *summaryValue = result["summary"] | "";
  if (statusValue[0] == '\0' || defectCount < 0 || summaryValue[0] == '\0') {
    showMessage("Bad response", "Check server");
    return;
  }

  String resultStatus = statusValue;
  String count = String(defectCount);
  String summary = summaryValue;
  summary.replace('_', ' ');
  showMessage(resultStatus + " defects:" + count, summary);
  Serial.printf("Inspection result: %s (%s) %s\n",
                resultStatus.c_str(), count.c_str(), summary.c_str());
}

void setup() {
  Serial.begin(115200);
  pinMode(CAPTURE_BUTTON_PIN, INPUT_PULLUP);
  Wire.begin(LCD_SDA_PIN, LCD_SCL_PIN);
  lcd.init();
  lcd.backlight();
  showMessage("Garment Check", "Starting...");

  if (!initializeCamera()) {
    showMessage("Camera error", "Check module");
    while (true) {
      delay(1000);
    }
  }

  connectWiFi();
  showMessage("Ready to check", "Press button");
  lastCaptureAt = millis() - 1500;
}

void loop() {
  const bool rawButtonState = digitalRead(CAPTURE_BUTTON_PIN);
  if (rawButtonState != lastRawButtonState) {
    lastRawButtonState = rawButtonState;
    lastButtonChange = millis();
  }

  if (millis() - lastButtonChange > DEBOUNCE_MS && rawButtonState != stableButtonState) {
    stableButtonState = rawButtonState;
    if (stableButtonState == LOW && millis() - lastCaptureAt > 1500) {
      lastCaptureAt = millis();
      captureAndSend();
    }
  }

  delay(10);
}
