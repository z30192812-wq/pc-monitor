/*
 * PC monitor: ESP32-S3 + OLED 128x64, statistics over USB (Serial/JTAG).
 *
 * Display pins: SDA = GPIO 10, SCL = GPIO 11.
 * PC script: monitor_usb.py (sends a JSON line; 0.5 s interval by default).
 */

#include <Arduino.h>
#include <ArduinoJson.h>
#include <U8g2lib.h>
#include <Wire.h>

#define OLED_SDA 10
#define OLED_SCL 11

// SSD1306 0.96" — default.
// Constructor parameters: rotation, reset, clock (SCL), data (SDA).
U8G2_SSD1306_128X64_NONAME_F_HW_I2C u8g2(U8G2_R0, U8X8_PIN_NONE, OLED_SCL, OLED_SDA);

// SH1106 1.3" — uncomment the line below and comment out the SSD1306 constructor:
// U8G2_SH1106_128X64_NONAME_F_HW_I2C u8g2(U8G2_R0, U8X8_PIN_NONE, OLED_SCL, OLED_SDA);

struct PcStats {
  int cpu;
  int ram;
  int gpu;
  int gput;
  int cput;
};

PcStats stats = {0, 0, 0, 0, 0};

const unsigned long STALE_MS = 3000;
const size_t LINE_MAX = 256;

char lineBuf[LINE_MAX];
size_t lineLen = 0;
unsigned long lastRx = 0;
bool haveData = false;
bool staleShown = false;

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

  u8g2.drawStr(0, 63, "USB: OK");
  u8g2.sendBuffer();
}

void parseLine() {
  lineBuf[lineLen] = '\0';
  lineLen = 0;

#if ARDUINOJSON_VERSION_MAJOR >= 7
  JsonDocument doc;
#else
  StaticJsonDocument<512> doc;
#endif

  DeserializationError error = deserializeJson(doc, lineBuf);
  if (error) {
    return;
  }
  if (doc["cpu"].isNull() || doc["ram"].isNull()) {
    return;
  }

  stats.cpu = constrain(doc["cpu"] | 0, 0, 100);
  stats.ram = constrain(doc["ram"] | 0, 0, 100);
  stats.gpu = constrain(doc["gpu"] | 0, 0, 100);
  stats.gput = constrain(doc["gput"] | 0, 0, 150);
  stats.cput = constrain(doc["cput"] | 0, 0, 150);

  lastRx = millis();
  haveData = true;
  staleShown = false;
  drawStats();
}

void setup() {
  // If the display uses address 0x3D instead of 0x3C, uncomment before u8g2.begin():
  // u8g2.setI2CAddress(0x3D << 1);
  u8g2.begin();

  Serial.begin(115200);
  Serial.println();
  Serial.println("PC Monitor USB ready");

  drawMessage("PC Monitor", "Waiting USB data");
}

void loop() {
  while (Serial.available() > 0) {
    int c = Serial.read();
    if (c < 0) {
      break;
    }

    if (c == '\n' || c == '\r') {
      if (lineLen > 0) {
        parseLine();
      }
      continue;
    }

    if (lineLen < LINE_MAX - 1) {
      lineBuf[lineLen++] = static_cast<char>(c);
    } else {
      // The line is too long; reset and wait for the next one.
      lineLen = 0;
    }
  }

  if (haveData && !staleShown && millis() - lastRx > STALE_MS) {
    staleShown = true;
    drawMessage("No data from PC", "Start monitor_usb.py");
  }
}
