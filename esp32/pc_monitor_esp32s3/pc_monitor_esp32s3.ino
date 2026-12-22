/*
 * PC monitor: ESP32-S3 + OLED 128x64 (I2C)
 *
 * Arduino IDE libraries:
 *   - U8g2 (oliver)
 *   - ArduinoJson (Benoit Blanchon), v6 or v7
 *
 * Display pins: SDA = GPIO 10, SCL = GPIO 11.
 * If the display does not respond, swap SDA and SCL.
 */

#include <WiFi.h>
#include <HTTPClient.h>
#include <ArduinoJson.h>
#include <U8g2lib.h>
#include <Wire.h>

// ======================= SETTINGS =======================
const char *WIFI_SSID = "YOUR_WIFI";
const char *WIFI_PASS = "YOUR_PASSWORD";

// IP of the PC running monitor.py
const char *STATS_URL = "http://192.168.1.100:5000/stats";

// Display I2C pins
#define OLED_SDA 10
#define OLED_SCL 11

// SSD1306 (0.96") — default.
// Parameters: rotation, reset, clock (SCL), data (SDA).
U8G2_SSD1306_128X64_NONAME_F_HW_I2C u8g2(U8G2_R0, U8X8_PIN_NONE, OLED_SCL, OLED_SDA);

// SH1106 (1.3") — uncomment these two lines and comment out the SSD1306 constructor above:
// U8G2_SH1106_128X64_NONAME_F_HW_I2C u8g2(U8G2_R0, U8X8_PIN_NONE, OLED_SCL, OLED_SDA);
// =======================================================

const unsigned long UPDATE_INTERVAL_MS = 1000;
const unsigned long WIFI_RETRY_MS = 5000;

struct PcStats {
  int cpu;
  int ram;
  int gpu;
  int gput;
  int cput;
};

PcStats stats = {0, 0, 0, 0, 0};
bool firstFetch = true;
unsigned long lastFetch = 0;
unsigned long lastWifiTry = 0;
unsigned long lastStatusDraw = 0;

void drawBar(int x, int y, int w, int h, int value) {
  u8g2.drawFrame(x, y, w, h);
  int fill = map(constrain(value, 0, 100), 0, 100, 0, w - 2);
  if (fill > 0) {
    u8g2.drawBox(x + 1, y + 1, fill, h - 2);
  }
}

void drawMessage(const char *line1, const char *line2 = nullptr) {
  u8g2.clearBuffer();
  u8g2.setFont(u8g2_font_6x10_tf);

  int x1 = (128 - u8g2.getStrWidth(line1)) / 2;
  u8g2.drawStr(max(0, x1), 22, line1);

  if (line2 != nullptr) {
    int x2 = (128 - u8g2.getStrWidth(line2)) / 2;
    u8g2.drawStr(max(0, x2), 38, line2);
  }
  u8g2.sendBuffer();
}

void drawStats() {
  char line[24];

  u8g2.clearBuffer();
  u8g2.setFont(u8g2_font_6x10_tf);

  snprintf(line, sizeof(line), "CPU: %3d%% %3dC", stats.cpu, stats.cput);
  u8g2.drawStr(0, 10, line);
  drawBar(0, 12, 128, 6, stats.cpu);

  snprintf(line, sizeof(line), "RAM: %3d%%", stats.ram);
  u8g2.drawStr(0, 29, line);
  drawBar(0, 31, 128, 6, stats.ram);

  snprintf(line, sizeof(line), "GPU: %3d%% %3dC", stats.gpu, stats.gput);
  u8g2.drawStr(0, 48, line);
  drawBar(0, 50, 128, 6, stats.gpu);

  snprintf(line, sizeof(line), "WiFi: %d dBm", WiFi.RSSI());
  u8g2.drawStr(0, 63, line);

  u8g2.sendBuffer();
}

void fetchStats() {
  HTTPClient http;
  http.setConnectTimeout(800);
  http.setTimeout(1200);

  if (!http.begin(STATS_URL)) {
    drawMessage("Bad URL", "Check STATS_URL");
    return;
  }

  int code = http.GET();
  if (code != 200) {
    char reason[24];
    snprintf(reason, sizeof(reason), "HTTP code %d", code);
    http.end();
    drawMessage("No connection", reason);
    return;
  }

#if ARDUINOJSON_VERSION_MAJOR >= 7
  JsonDocument doc;
#else
  StaticJsonDocument<512> doc;
#endif

  DeserializationError error = deserializeJson(doc, http.getStream());
  http.end();

  if (error) {
    drawMessage("Bad JSON", error.c_str());
    return;
  }

  stats.cpu = constrain(doc["cpu"] | 0, 0, 100);
  stats.ram = constrain(doc["ram"] | 0, 0, 100);
  stats.gpu = constrain(doc["gpu"] | 0, 0, 100);
  stats.gput = constrain(doc["gput"] | 0, 0, 150);
  stats.cput = constrain(doc["cput"] | 0, 0, 150);

  drawStats();
}

void setup() {
  Serial.begin(115200);
  Serial.println();
  Serial.println("PC Monitor starting...");

  // If the display uses address 0x3D instead of 0x3C, uncomment the line below
  // BEFORE u8g2.begin().
  // u8g2.setI2CAddress(0x3D << 1);

  u8g2.begin();

  drawMessage("PC Monitor", "WiFi connecting");

  WiFi.mode(WIFI_STA);
  WiFi.setSleep(false);
  WiFi.begin(WIFI_SSID, WIFI_PASS);
  lastWifiTry = millis();
}

void loop() {
  unsigned long now = millis();

  if (WiFi.status() != WL_CONNECTED) {
    if (now - lastWifiTry >= WIFI_RETRY_MS) {
      lastWifiTry = now;
      Serial.println("WiFi reconnect...");
      WiFi.disconnect();
      WiFi.begin(WIFI_SSID, WIFI_PASS);
    }

    if (now - lastStatusDraw >= 1000) {
      lastStatusDraw = now;
      drawMessage("WiFi connecting", WIFI_SSID);
    }
    return;
  }

  if (firstFetch || now - lastFetch >= UPDATE_INTERVAL_MS) {
    firstFetch = false;
    lastFetch = now;
    fetchStats();
  }
}
