// =============================================================
// DOOBIT FIRMWARE
// Waveshare ESP32-S3-Matrix (8x8 WS2812) + Doobit server.
//
// Speaks Poll Protocol v1 (see POLL_PROTOCOL.md):
//   GET /v1/<league>/frame  ->  {"v":1,"b":20,"poll":15,"f":"<384 hex>"}
// and still understands the legacy {"brightness":N,"pixels":[[..]]} reply,
// so the same firmware works against /afl/matchup while migrating.
//
// Libraries: Adafruit GFX, Adafruit NeoMatrix, Adafruit NeoPixel,
//            ArduinoJson 7.x, WiFiManager (tzapu)
// =============================================================

#include <WiFi.h>
#include <WiFiClientSecure.h>
#include <HTTPClient.h>
#include <ArduinoJson.h>
#include <WiFiManager.h>
#include <Adafruit_GFX.h>
#include <Adafruit_NeoMatrix.h>
#include <Adafruit_NeoPixel.h>

#define RGB_Control_PIN 14

const char* pixelsURL = "https://led.thedoobitproject.com/v1/afl/frame";
//const char* pixelsURL = "https://led.thedoobitproject.com/afl/matchup";  // legacy format
//const char* pixelsURL = "https://traillink.pythonanywhere.com/SecretWSControlPanel/getPixels";

// =============================================================
// PROTOCOL / POLLING SETTINGS
// =============================================================
const int PROTOCOL_VERSION = 1;
const int FRAME_HEX_LEN    = 64 * 6;   // 8x8 pixels, 6 hex chars each

const int DEFAULT_POLL_S = 15;   // used until the server says otherwise
const int MIN_POLL_S     = 5;    // clamp: a bad value must not hammer the server
const int MAX_POLL_S     = 600;  // clamp: ...or leave the device asleep for hours
const int RETRY_BASE_S   = 10;   // network failure backoff: 10, 20, 40, 80, 120...
const int RETRY_MAX_S    = 120;

// Results of a server poll
const int FETCH_FAILED    = 0;   // keep showing the last frame
const int FETCH_UPDATED   = 1;   // new frame in pixels[][]
const int FETCH_UNCHANGED = 2;   // 304, nothing to redraw
const int FETCH_SLEEPING  = 3;   // server asked for a blank display

// =============================================================
// MATRIX
// =============================================================
Adafruit_NeoMatrix Matrix = Adafruit_NeoMatrix(
  8, 8, RGB_Control_PIN,
  NEO_MATRIX_TOP + NEO_MATRIX_LEFT +
  NEO_MATRIX_ROWS + NEO_MATRIX_PROGRESSIVE,
  NEO_GRB + NEO_KHZ800
);

void Matrix_Init() {
  Matrix.begin();
  Matrix.setBrightness(5);
  Matrix.fillScreen(0);
  Matrix.show();
}

uint32_t pixels[8][8];

// WiFiManager instance
WiFiManager wifiManager;

// Poll state
String frameETag = "";             // ETag of the frame currently on screen
int serverPollSeconds = 0;         // set by the last response, 0 = none given
int consecutiveFailures = 0;
int currentBrightness = -1;        // -1 = not yet set by the server
unsigned long nextFetchMs = 0;

// =============================================================
// RENDER MATRIX
// =============================================================
void renderPixels() {

  Matrix.fillScreen(0);

  for (int y = 0; y < 8; y++) {

    for (int x = 0; x < 8; x++) {

      uint32_t c = pixels[y][x];

      uint8_t r = (c >> 16) & 0xFF;
      uint8_t g = (c >> 8) & 0xFF;
      uint8_t b = c & 0xFF;

      int rx = 7 - y;
      int ry = x;

      Matrix.drawPixel(rx, ry, Matrix.Color(g, r, b));
    }
  }

  Matrix.show();
}

// =============================================================
// DOOBIT LOGO
// =============================================================
const uint32_t DOOBIT_LOGO[8][8] = {
  {0xFF2020,0xFF2020,0x000000,0x3250FF,0x3250FF,0x3250FF,0x66FF1A,0x66FF1A},
  {0xFF2020,0x000000,0xFF2020,0x3250FF,0x000000,0x3250FF,0x000000,0x66FF1A},
  {0xFF2020,0xFF2020,0x000000,0x3250FF,0x3250FF,0x3250FF,0x66FF1A,0x66FF1A},
  {0xD92CFF,0xD92CFF,0xC7F01A,0xC7F01A,0xC7F01A,0x37D1E0,0x37D1E0,0x37D1E0},
  {0xD92CFF,0x000000,0xD92CFF,0xC7F01A,0x000000,0x000000,0x37D1E0,0x000000},
  {0xD92CFF,0xD92CFF,0x000000,0xC7F01A,0x000000,0x000000,0x37D1E0,0x000000},
  {0xD92CFF,0x000000,0xD92CFF,0xC7F01A,0x000000,0x000000,0x37D1E0,0x000000},
  {0xD92CFF,0xD92CFF,0xC7F01A,0xC7F01A,0xC7F01A,0x000000,0x37D1E0,0x000000}
};

void showDoobitLogo() {
  for (int y = 0; y < 8; y++) {
    for (int x = 0; x < 8; x++) {
      pixels[y][x] = DOOBIT_LOGO[y][x];
    }
  }

  renderPixels();
}

// =============================================================
// RUNNING LIGHTS ANIMATION
// =============================================================
void animateDoobitLogoRunningLights(unsigned long elapsedTime) {
  uint32_t logoColors[8][8];

  for (int y = 0; y < 8; y++) {
    for (int x = 0; x < 8; x++) {
      logoColors[y][x] = DOOBIT_LOGO[y][x];
    }
  }

  int pixelCount = 0;

  for (int y = 0; y < 8; y++) {
    for (int x = 0; x < 8; x++) {
      if (DOOBIT_LOGO[y][x] != 0x000000) {
        pixelCount++;
      }
    }
  }

  int offPixelIndex = (elapsedTime / 92) % pixelCount;
  int currentPixel = 0;

  for (int y = 0; y < 8; y++) {
    for (int x = 0; x < 8; x++) {

      if (logoColors[y][x] != 0x000000) {

        if (currentPixel == offPixelIndex) {
          pixels[y][x] = 0x000000;
        } else {
          pixels[y][x] = logoColors[y][x];
        }

        currentPixel++;

      } else {
        pixels[y][x] = 0x000000;
      }
    }
  }
  renderPixels();
}

// =============================================================
// WIFI GLYPH (BLUE - PORTAL ACTIVE)
// =============================================================
const uint32_t WIFI_GLYPH[8][8] = {
  {0x0000FF,0x0000FF,0x0000FF,0x0000FF,0x000000,0x000000,0x000000,0x000000},
  {0x000000,0x000000,0x000000,0x000000,0x0000FF,0x000000,0x000000,0x000000},
  {0x000000,0x000000,0x000000,0x000000,0x000000,0x0000FF,0x000000,0x000000},
  {0x0000FF,0x0000FF,0x000000,0x000000,0x000000,0x000000,0x0000FF,0x000000},
  {0x000000,0x000000,0x0000FF,0x000000,0x000000,0x000000,0x000000,0x0000FF},
  {0x000000,0x000000,0x000000,0x0000FF,0x000000,0x000000,0x000000,0x0000FF},
  {0x000000,0x000000,0x000000,0x000000,0x0000FF,0x000000,0x000000,0x0000FF},
  {0x0000FF,0x000000,0x000000,0x000000,0x0000FF,0x000000,0x000000,0x0000FF}
};

// =============================================================
// WIFI GLYPH (GREEN - CONNECTED)
// =============================================================
const uint32_t WIFI_GLYPH_GREEN[8][8] = {
  {0x00FF00,0x00FF00,0x00FF00,0x00FF00,0x000000,0x000000,0x000000,0x000000},
  {0x000000,0x000000,0x000000,0x000000,0x00FF00,0x000000,0x000000,0x000000},
  {0x000000,0x000000,0x000000,0x000000,0x000000,0x00FF00,0x000000,0x000000},
  {0x00FF00,0x00FF00,0x000000,0x000000,0x000000,0x000000,0x00FF00,0x000000},
  {0x000000,0x000000,0x00FF00,0x000000,0x000000,0x000000,0x000000,0x00FF00},
  {0x000000,0x000000,0x000000,0x00FF00,0x000000,0x000000,0x000000,0x00FF00},
  {0x000000,0x000000,0x000000,0x000000,0x00FF00,0x000000,0x000000,0x00FF00},
  {0x00FF00,0x000000,0x000000,0x000000,0x00FF00,0x000000,0x000000,0x00FF00}
};

// =============================================================
// BLUE WIFI GLYPH PULSE (PORTAL ACTIVATION)
// =============================================================
void showPortalPulse() {

  Serial.println("\n--- Portal Setup Activated ---");
  for (int i = 0; i < 3; i++) {
    // Show WiFi glyph
    for (int y = 0; y < 8; y++) {
      for (int x = 0; x < 8; x++) {
        pixels[y][x] = WIFI_GLYPH[y][x];
      }
    }
    renderPixels();
    delay(300);

    // Clear screen
    Matrix.fillScreen(0);
    Matrix.show();
    delay(200);
  }
}

// =============================================================
// GREEN WIFI GLYPH PULSE (CONNECTION SUCCESS)
// =============================================================
void showWifiConnectedPulse() {

  Serial.println("--- WiFi Connected - Success Pulse ---");

  for (int i = 0; i < 3; i++) {

    // Show green WiFi glyph
    for (int y = 0; y < 8; y++) {
      for (int x = 0; x < 8; x++) {
        pixels[y][x] = WIFI_GLYPH_GREEN[y][x];
      }
    }
    renderPixels();
    delay(300);

    // Clear screen
    Matrix.fillScreen(0);
    Matrix.show();
    delay(200);
  }
}

// =============================================================
// WIFI MANAGER PORTAL
// Loops until configured (was recursive; same behaviour, no stack growth)
// =============================================================
void setupWiFiManager() {

  while (true) {

    Serial.println("\n--- Saved WiFi Failed ---");
    Serial.println("Starting WiFiManager Portal...");

    // Blue Captive portal activation pulse
    showPortalPulse();

    // OPTIONAL:
    // Uncomment ONLY when manually clearing credentials
    // wifiManager.resetSettings();

    // Portal timeout
    wifiManager.setTimeout(180);

    // Blocks here until:
    // 1. Successful WiFi config
    // 2. Timeout expires
    bool connected = wifiManager.autoConnect("Doobit-Setup", "doobit123");

    // Check if actually connected
    if (connected && WiFi.status() == WL_CONNECTED) {
      Serial.println("✓ WiFi Configured via Portal!");
      Serial.print("IP Address: ");
      Serial.println(WiFi.localIP());
      return; // SUCCESS - exit function
    }

    // TIMEOUT OCCURRED - go round again (shows the pulse and retries)
    Serial.println("\n✗ Portal Timeout - No Configuration Received");
    Serial.println("Retrying WiFi Setup...\n");
  }
}

// =============================================================
// CONNECT WIFI
// =============================================================
void connectWiFi() {

  Serial.println("\nAttempting Saved WiFi Connection...");

  WiFi.mode(WIFI_STA);

  // Begin connection using saved credentials
  WiFi.begin();

  const int MAX_ATTEMPTS = 800; // 800 * 50ms = 40 seconds
  int attempts = 0;

  unsigned long animationStartTime = millis();

  // =========================
  // TRY SAVED WIFI
  // =========================
  while (WiFi.status() != WL_CONNECTED && attempts < MAX_ATTEMPTS) {

    unsigned long elapsedTime = millis() - animationStartTime;

    animateDoobitLogoRunningLights(elapsedTime);

    delay(50);

    Serial.print(".");

    attempts++;
  }

  // =========================
  // SAVED WIFI SUCCESS
  // =========================
  if (WiFi.status() == WL_CONNECTED) {

    Serial.println("\n✓ Connected Using Saved WiFi!");
    Serial.print("IP Address: ");
    Serial.println(WiFi.localIP());

    showWifiConnectedPulse();

    return;
  }

  // =========================
  // SAVED WIFI FAILED
  // =========================
  Serial.println("\nSaved WiFi Connection Failed!");

  // Launch captive portal
  setupWiFiManager();

  // IMPORTANT:
  // setupWiFiManager() only returns AFTER successful connection

  Serial.println("\n✓ Connected Using New WiFi!");
  Serial.print("IP Address: ");
  Serial.println(WiFi.localIP());

  showWifiConnectedPulse();
}

// =============================================================
// POLL PROTOCOL: PARSING
// =============================================================
int hexVal(char c) {
  if (c >= '0' && c <= '9') return c - '0';
  if (c >= 'a' && c <= 'f') return c - 'a' + 10;
  if (c >= 'A' && c <= 'F') return c - 'A' + 10;
  return -1;
}

// Exactly 6 hex digits -> 0xRRGGBB
bool parseHexColour(const char* s, uint32_t* out) {
  uint32_t value = 0;

  for (int i = 0; i < 6; i++) {
    int digit = hexVal(s[i]);

    if (digit < 0) {
      return false;
    }

    value = (value << 4) | (uint32_t)digit;
  }

  *out = value;
  return true;
}

// v1: one 384-char string, row-major
bool parseFrameString(const char* f, uint32_t next[8][8]) {

  if (f == nullptr || strlen(f) != (size_t)FRAME_HEX_LEN) {
    return false;
  }

  for (int i = 0; i < 64; i++) {
    if (!parseHexColour(f + i * 6, &next[i / 8][i % 8])) {
      return false;
    }
  }

  return true;
}

// legacy: 8x8 array of "rrggbb" strings (or ints)
bool parseFrameLegacy(JsonArray rows, uint32_t next[8][8]) {

  if (rows.size() != 8) {
    return false;
  }

  for (int y = 0; y < 8; y++) {

    JsonArray row = rows[y].as<JsonArray>();

    if (row.size() != 8) {
      return false;
    }

    for (int x = 0; x < 8; x++) {

      JsonVariant px = row[x];

      if (px.is<const char*>()) {

        const char* hexStr = px.as<const char*>();

        if (hexStr == nullptr || strlen(hexStr) != 6 ||
            !parseHexColour(hexStr, &next[y][x])) {
          return false;
        }

      } else {

        next[y][x] = px.as<uint32_t>();
      }
    }
  }

  return true;
}

void applyBrightness(int b) {

  b = constrain(b, 0, 255);

  if (b != currentBrightness) {
    Matrix.setBrightness(b);
    currentBrightness = b;
  }
}

int parseResponse(const String& payload) {

  JsonDocument doc;

  DeserializationError error = deserializeJson(doc, payload.c_str());

  if (error) {

    Serial.print("JSON Error: ");
    Serial.println(error.c_str());

    return FETCH_FAILED;
  }

  // Unknown protocol version: ignore it and keep the last frame
  bool hasVersion = doc["v"].is<int>();

  if (hasVersion && doc["v"].as<int>() != PROTOCOL_VERSION) {

    Serial.printf("Unsupported protocol version: %d\n", doc["v"].as<int>());

    return FETCH_FAILED;
  }

  int poll = doc["poll"] | 0;

  if (poll > 0) {
    serverPollSeconds = poll;
  }

  // v1 "b", legacy "brightness"
  int b = doc["b"] | (doc["brightness"] | -1);

  if (b >= 0) {
    applyBrightness(b);
  }

  // v1 "sl", legacy "is_sleeping"
  bool sleeping = doc["sl"].as<bool>() || doc["is_sleeping"].as<bool>();

  if (sleeping) {

    Matrix.fillScreen(0);
    Matrix.show();

    return FETCH_SLEEPING;
  }

  // Parse into a scratch buffer so a bad frame never half-overwrites pixels[][]
  uint32_t next[8][8];
  bool ok;

  if (hasVersion) {
    ok = parseFrameString(doc["f"].as<const char*>(), next);
  } else {
    ok = parseFrameLegacy(doc["pixels"].as<JsonArray>(), next);
  }

  if (!ok) {
    Serial.println("Bad frame data");
    return FETCH_FAILED;
  }

  for (int y = 0; y < 8; y++) {
    for (int x = 0; x < 8; x++) {
      pixels[y][x] = next[y][x];
    }
  }

  return FETCH_UPDATED;
}

// =============================================================
// POLL PROTOCOL: FETCH
// =============================================================
int fetchFrame() {

  if (WiFi.status() != WL_CONNECTED) {
    Serial.println("WiFi Not Connected");
    return FETCH_FAILED;
  }

  WiFiClientSecure client;
  client.setInsecure();

  HTTPClient https;

  if (!https.begin(client, pixelsURL)) {
    Serial.println("HTTPS Begin Failed");
    return FETCH_FAILED;
  }

  https.setTimeout(5000);

  // Headers we need back: the new ETag, and the poll interval on 304/503
  const char* wantedHeaders[] = {"ETag", "X-Doobit-Poll", "Retry-After"};
  https.collectHeaders(wantedHeaders, 3);

  if (frameETag.length() > 0) {
    https.addHeader("If-None-Match", frameETag);
  }

  int code = https.GET();

  String etag = https.header("ETag");
  int headerPoll = https.header("X-Doobit-Poll").toInt();
  int retryAfter = https.header("Retry-After").toInt();

  String payload = "";

  if (code == HTTP_CODE_OK) {
    payload = https.getString();
  }

  https.end();

  // Nothing changed: keep the frame, just take the new interval
  if (code == HTTP_CODE_NOT_MODIFIED) {

    if (headerPoll > 0) {
      serverPollSeconds = headerPoll;
    }

    Serial.println("Not Modified");

    return FETCH_UNCHANGED;
  }

  // No data on the server: keep the last frame, retry when told
  if (code == HTTP_CODE_SERVICE_UNAVAILABLE) {

    if (retryAfter > 0) {
      serverPollSeconds = retryAfter;
    }

    Serial.println("Server has no data");

    return FETCH_FAILED;
  }

  if (code != HTTP_CODE_OK) {

    Serial.printf("HTTP Error: %d\n", code);

    return FETCH_FAILED;
  }

  Serial.printf("Payload Received: %s\n", payload.c_str());

  int result = parseResponse(payload);

  if (serverPollSeconds == 0 && headerPoll > 0) {
    serverPollSeconds = headerPoll;
  }

  // Only remember the ETag for a response we actually applied
  if (result == FETCH_UPDATED || result == FETCH_SLEEPING) {
    frameETag = etag;
  }

  return result;
}

// =============================================================
// POLL SCHEDULING
// =============================================================
void schedulePoll(int seconds) {

  seconds = constrain(seconds, MIN_POLL_S, MAX_POLL_S);

  unsigned long ms = (unsigned long)seconds * 1000UL;

  // +/-10% jitter so a fleet of devices doesn't poll in lockstep
  long jitter = (long)ms * random(-10, 11) / 100;

  nextFetchMs = millis() + (unsigned long)((long)ms + jitter);
}

int backoffSeconds() {

  int shift = consecutiveFailures - 1;

  if (shift < 0) shift = 0;
  if (shift > 4) shift = 4;

  int seconds = RETRY_BASE_S << shift;

  return seconds > RETRY_MAX_S ? RETRY_MAX_S : seconds;
}

// The screen was overwritten by an animation: forget the ETag so the
// next poll returns a full frame instead of a 304 over a blank display.
void invalidateFrame() {
  frameETag = "";
  nextFetchMs = millis();
}

void pollServer() {

  serverPollSeconds = 0;

  int result = fetchFrame();

  if (result == FETCH_UPDATED) {
    renderPixels();
  }

  if (result == FETCH_FAILED) {
    consecutiveFailures++;
    Serial.println("Pixel Fetch Failed");
  } else {
    consecutiveFailures = 0;
  }

  if (serverPollSeconds > 0) {
    schedulePoll(serverPollSeconds);
  } else if (result == FETCH_FAILED) {
    schedulePoll(backoffSeconds());
  } else {
    schedulePoll(DEFAULT_POLL_S);
  }
}

// =============================================================
// SETUP
// =============================================================
void setup() {

  Serial.begin(115200);

  delay(500);

  Serial.println("\n\n--- DOOBIT MATRIX BOOT ---");

  Matrix_Init();

  Matrix.setBrightness(15);

  // =========================
  // BOOT LOGO
  // =========================
  showDoobitLogo();

  delay(2000);

  // =========================
  // WIFI CONNECTION FLOW
  // =========================
  connectWiFi();

  // =========================
  // FETCH INITIAL CONTENT
  // =========================
  pollServer();
}

// =============================================================
// MAIN LOOP
// =============================================================
void loop() {

  static unsigned long lastWiFiCheck = 0;

  // =========================
  // WIFI HEALTH CHECK
  // =========================
  if (millis() - lastWiFiCheck > 10000) {

    lastWiFiCheck = millis();

    if (WiFi.status() != WL_CONNECTED) {

      Serial.println("WiFi Disconnected!");

      connectWiFi();

      invalidateFrame();

      return;
    }
  }

  // =========================
  // POLL WHEN THE SERVER SAID TO
  // =========================
  if ((long)(millis() - nextFetchMs) >= 0) {

    pollServer();
  }
}
