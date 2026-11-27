// =============================================================
// DOOBIT FIRMWARE V2.1  (V2.0 + optional WPA2-Enterprise / uni Wi-Fi)
// Waveshare ESP32-S3-Matrix (8x8 WS2812) + Doobit server.
//
// WHAT'S NEW IN 2.1.0 (everything else is identical to 2.0.0)
//   The Wi-Fi setup page now has an optional "University / work Wi-Fi"
//   section (username + password) for WPA2-Enterprise networks such as
//   eduroam. Leave it blank and the board behaves exactly like 2.0.0.
//   * enterprise login is kept in the board's flash (like the normal
//     Wi-Fi password), is NEVER sent to the Doobit server and NEVER
//     printed to Serial
//   * it is only saved after the board has really connected with it
//   * a factory reset (BOOT 10 s) erases it too
//   * submitting the setup page with the username BLANK switches the board
//     back to normal Wi-Fi and forgets the enterprise login
//   * works on ESP32 Arduino core 2.x and 3.x (the enterprise API was
//     renamed in 3.x; see enterpriseEnable below)
//   * the network's certificate is NOT verified (PEAP without a CA), so a
//     fake access point with the same name could capture the login. Do not
//     use your real uni password on a board you don't trust the area of.
//
// Speaks Poll Protocol v2 (see POLL_PROTOCOL.md, Part 2):
//   POST /v2/enroll   once, when this board has no token yet
//   GET  /v2/frame    {"v":1,"b":20,"poll":15,"f":"<384 hex>"}  + X-Doobit-Token
//   POST /v2/signin   hold BOOT ~3 s: the server draws a one-time
//                     sign-in code on this board's matrix
// The board has NO sport or canvas baked in. The server decides what it
// shows; the owner changes that from the website.
//
// BUTTON (BOOT, GPIO0), only while the board is powered and running
//   hold about 3 s, then let go ... ask for a sign-in code
//                                   (counts if released between 2.5 and 6 s)
//   hold 10 s ..................... factory reset: erases Wi-Fi, the setup
//                                   password, the enterprise login AND the
//                                   device token (the board becomes a
//                                   brand-new, unowned device).
//                                   The screen turns solid red at 10 s: let go.
//   Do NOT hold BOOT while plugging in: that is the chip's own download mode.
//
// SETUP PASSWORD (changed in 2.1.0: 8 colours, pink instead of magenta)
//   The setup network is "Doobit-Setup-XXXX". Its password is random per
//   board, kept in flash and shown ONLY while the portal is open, in the
//   SAME format as the board's sign-in code: 8 colour blocks, 4 across and
//   2 down, each block 2 pixels wide and 4 tall (board the same way up as
//   the logo, read left to right then top to bottom). Type one UPPERCASE
//   letter per block as the Wi-Fi password:
//        R red   G green   B blue   Y yellow   C cyan   P pink
//   (8 symbols of 6 colours is about 20.7 bits: easy to read and type, but
//   not strong against someone who records the connection handshake while
//   the setup network is open. That trade-off is deliberate.)
//
// USING A UNI / ENTERPRISE NETWORK (setup page, after joining Doobit-Setup-XXXX)
//   1. Tap the network (e.g. eduroam) in the list, leave the password blank
//   2. Scroll down to "University / work Wi-Fi"
//   3. Network name: type it again (eduroam)
//      Username: the full login, e.g. z1234567@ad.unsw.edu.au
//      Password: your network password
//   4. Save. The board connects (up to 30 s), turns on the green Wi-Fi
//      symbol and the login is stored.
//
// THREATS HANDLED (as 2.0.0)
//   * fixed setup password        -> random per board, shown on the LEDs
//   * server impersonation        -> certificate checked (CA bundle or ROOT_CA_PEM)
//   * hostile brightness values   -> clamped to MAX_BRIGHTNESS
//   * oversized replies           -> capped at MAX_PAYLOAD_BYTES
//   * stolen/forgotten identity   -> factory reset re-enrols as a new device
//   * server DB reset             -> 3 x 401 makes the board enrol again
//   * token or password in logs   -> never printed to Serial
//
// Libraries: Adafruit GFX, Adafruit NeoMatrix, Adafruit NeoPixel,
//            ArduinoJson 7.x, WiFiManager (tzapu)
// Board settings: USB CDC On Boot = Enabled (serial monitor).
// =============================================================

#include <Arduino.h>
#include <WiFi.h>
#include <WiFiClientSecure.h>
#include <HTTPClient.h>
#include <ArduinoJson.h>
#include <WiFiManager.h>
#include <Preferences.h>
#include <time.h>
#include <vector>
#include <Adafruit_GFX.h>
#include <Adafruit_NeoMatrix.h>
#include <Adafruit_NeoPixel.h>

// WPA2-Enterprise: the API changed names in ESP32 Arduino core 3.x
#if ESP_ARDUINO_VERSION_MAJOR >= 3
#include "esp_eap_client.h"
#else
#include "esp_wpa2.h"
#endif

#define RGB_Control_PIN 14
#define BOOT_BUTTON_PIN 0     // the BOOT button on the Waveshare board

#define FW_VERSION "2.1.0"

// =============================================================
// SERVER
// =============================================================
const char* API_BASE    = "https://led.thedoobitproject.com";
const char* PATH_ENROLL = "/v2/enroll";
const char* PATH_FRAME  = "/v2/frame";
const char* PATH_SIGNIN = "/v2/signin";

// =============================================================
// TLS (server identity)
// =============================================================
// 1 = verify the server certificate (recommended, needs ROOT_CA_PEM below)
// 0 = accepts ANY certificate (test builds only: the device token would
//     be exposed to anyone who can intercept the connection)
#define VERIFY_TLS 1

// Only matters when VERIFY_TLS is 1:
// 1 = trust the ESP32 core's built-in bundle of public CA roots (about 130).
//     Nothing to paste, and it keeps working when Cloudflare changes which
//     CA signs the site. Needs a core that links the bundle (see the notes
//     in prepareTls); if the build or the first request fails, use 0.
// 0 = trust ONLY the roots pasted into ROOT_CA_PEM below (stricter).
#define USE_CA_BUNDLE 1

// Only used when USE_CA_BUNDLE is 0. Paste the ROOT certificate(s) that sign
// led.thedoobitproject.com, in PEM,
// one quoted line per line of the certificate, e.g.
//   "-----BEGIN CERTIFICATE-----\n"
//   "MIIF...\n"
//   "-----END CERTIFICATE-----\n"
// Several can follow one another (Cloudflare can change authority).
// To see the chain:  openssl s_client -showcerts -connect led.thedoobitproject.com:443
// (or in Chrome: padlock > Certificate > the TOP certificate > Export as PEM).
static const char ROOT_CA_PEM[] =
  ""
;

static_assert(!VERIFY_TLS || USE_CA_BUNDLE || sizeof(ROOT_CA_PEM) > 200,
              "USE_CA_BUNDLE is 0 but ROOT_CA_PEM is empty: paste the root certificate(s), or set USE_CA_BUNDLE 1");

// =============================================================
// PROTOCOL / POLLING SETTINGS
// =============================================================
const int PROTOCOL_VERSION = 1;        // version of the frame BODY
const int FRAME_HEX_LEN    = 64 * 6;   // 8x8 pixels, 6 hex chars each
const int TOKEN_HEX_LEN    = 64;       // 32 random bytes as hex

const int DEFAULT_POLL_S = 15;   // used until the server says otherwise
const int MIN_POLL_S     = 5;    // clamp: a bad value must not hammer the server
const int MAX_POLL_S     = 600;  // clamp: ...or leave the device asleep for hours
const int RETRY_BASE_S   = 10;   // network failure backoff: 10, 20, 40, 80, 120...
const int RETRY_MAX_S    = 120;

const int MAX_BRIGHTNESS    = 45;    // device-side ceiling, whatever the server asks for
const int MAX_PAYLOAD_BYTES = 2048;  // a real reply is ~420 bytes

const int HTTP_UNAUTHORISED = 401;
const int MAX_UNAUTHORISED  = 3;     // this many 401s in a row = enrol again

// Results of a server poll
const int FETCH_FAILED    = 0;   // keep showing the last frame
const int FETCH_UPDATED   = 1;   // new frame in pixels[][]
const int FETCH_UNCHANGED = 2;   // 304, nothing to redraw
const int FETCH_SLEEPING  = 3;   // server asked for a blank display

// =============================================================
// BUTTON TIMING
// =============================================================
const unsigned long RESET_HOLD_MS       = 10000;  // held this long = factory reset
const unsigned long SIGNIN_HOLD_MIN_MS  = 2500;   // released after this long ...
const unsigned long SIGNIN_HOLD_MAX_MS  = 6000;   // ... but before this = sign-in request
const unsigned long SIGNIN_MIN_GAP_MS   = 10000;  // ignore sign-in requests closer than this

// =============================================================
// SETUP PORTAL (colour-pattern password)
// =============================================================
// 8 symbols (the shortest a WPA2 password can be), drawn like the sign-in code:
// 4 blocks across x 2 down, each block 2 pixels wide x 4 tall.
const int PORTAL_PW_LEN = 8;
const int PORTAL_BLOCKS_ACROSS = 4;
const int PORTAL_BLOCK_W = 2;
const int PORTAL_BLOCK_H = 4;
const int PORTAL_ALPHABET_LEN = 6;
const char PORTAL_ALPHABET[PORTAL_ALPHABET_LEN + 1] = "RGBYCP";
// Same order as PORTAL_ALPHABET. Tune on a real board (yellow vs red is the
// pair most likely to look alike through the diffuser).
const uint32_t PORTAL_PALETTE[PORTAL_ALPHABET_LEN] = {
  0xFF0000,  // R
  0x00FF00,  // G
  0x0000FF,  // B
  0xFFB000,  // Y
  0x00FFFF,  // C
  0xFF69B4   // P (pink: light, so it does not look like red or purple)
};
const int PORTAL_BRIGHTNESS = 30;             // bright enough to tell colours apart
const unsigned long PORTAL_TIMEOUT_MS = 180000UL;   // one portal session before it is restarted

String portalPassword = "";                   // filled just before the portal opens

// =============================================================
// ENTERPRISE (UNI) WI-FI SETTINGS
// =============================================================
const int ENT_NET_MAX  = 32;    // an SSID is at most 32 bytes
const int ENT_USER_MAX = 64;
const int ENT_PASS_MAX = 64;

const int ENT_SAVED_ATTEMPTS  = 800;   // 800 * 50 ms = 40 s, saved enterprise login at boot
const int ENT_SUBMIT_ATTEMPTS = 600;   // 600 * 50 ms = 30 s, login just typed into the portal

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

// Optional enterprise section of the setup page. These objects must live
// as long as the portal, so they are globals.
WiFiManagerParameter entHeadingParam(
  "<p style='margin-top:18px'><b>University / work Wi-Fi</b> (WPA2-Enterprise, e.g. eduroam)"
  "<br>Only fill this in for those networks. Leave the username BLANK for normal home Wi-Fi.</p>");
WiFiManagerParameter entNetParam ("entnet",  "Network name (type it again, e.g. eduroam)", "", ENT_NET_MAX,
                                  "autocapitalize=\"none\" autocorrect=\"off\"");
WiFiManagerParameter entUserParam("entuser", "Username (full login)", "", ENT_USER_MAX,
                                  "autocapitalize=\"none\" autocorrect=\"off\"");
WiFiManagerParameter entPassParam("entpass", "Password", "", ENT_PASS_MAX,
                                  "type=\"password\" autocomplete=\"off\"");

// Filled by the setup page's save callback, used by the portal loop.
bool   enterprisePending = false;
String pendingNet  = "";
String pendingUser = "";
String pendingPass = "";

bool enterpriseActive = false;   // is the enterprise mode switched on in the Wi-Fi driver

// Identity
String deviceToken = "";           // empty = not enrolled yet
int consecutiveUnauthorised = 0;

// Poll state
String frameETag = "";             // ETag of the frame currently on screen
int serverPollSeconds = 0;         // set by the last response, 0 = none given
int consecutiveFailures = 0;
int currentBrightness = -1;        // -1 = not yet set by the server
unsigned long nextFetchMs = 0;
bool clockStarted = false;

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

void fillPixels(uint32_t colour) {

  for (int y = 0; y < 8; y++) {
    for (int x = 0; x < 8; x++) {
      pixels[y][x] = colour;
    }
  }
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

// Quick red flash, then put the previous picture back.
void flashFailure() {

  uint32_t saved[8][8];

  memcpy(saved, pixels, sizeof(saved));

  fillPixels(0xFF0000);
  renderPixels();
  delay(250);

  memcpy(pixels, saved, sizeof(saved));
  renderPixels();
}

// =============================================================
// HEX HELPERS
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

// =============================================================
// DEVICE TOKEN (stored in flash, never printed)
// =============================================================
bool tokenIsValid(const String& token) {

  if ((int)token.length() != TOKEN_HEX_LEN) {
    return false;
  }

  for (int i = 0; i < TOKEN_HEX_LEN; i++) {
    if (hexVal(token[i]) < 0) {
      return false;
    }
  }

  return true;
}

String loadToken() {

  Preferences prefs;
  prefs.begin("doobit", false);

  String token = prefs.getString("tok", "");

  prefs.end();

  if (!tokenIsValid(token)) {
    return "";
  }

  return token;
}

void saveToken(const String& token) {

  Preferences prefs;
  prefs.begin("doobit", false);
  prefs.putString("tok", token);
  prefs.end();
}

void forgetToken() {

  Preferences prefs;
  prefs.begin("doobit", false);
  prefs.remove("tok");
  prefs.end();

  deviceToken = "";
  frameETag = "";
}

// =============================================================
// SETUP PASSWORD: CREATE, STORE, DISPLAY
// =============================================================
int alphabetIndex(char c) {
  for (int i = 0; i < PORTAL_ALPHABET_LEN; i++) {
    if (PORTAL_ALPHABET[i] == c) {
      return i;
    }
  }
  return -1;
}

bool portalPasswordIsValid(const String& pw) {

  if ((int)pw.length() != PORTAL_PW_LEN) {
    return false;
  }

  for (int i = 0; i < PORTAL_PW_LEN; i++) {
    if (alphabetIndex(pw[i]) < 0) {
      return false;
    }
  }

  return true;
}

// Random symbols from the hardware RNG. Call with the radio already on
// (connectWiFi() sets WiFi.mode first) so esp_random() is true entropy.
// Bytes >= 252 are discarded so every colour is equally likely.
String generatePortalPassword() {

  String pw;
  pw.reserve(PORTAL_PW_LEN);

  while ((int)pw.length() < PORTAL_PW_LEN) {

    uint32_t r = esp_random();

    for (int i = 0; i < 4 && (int)pw.length() < PORTAL_PW_LEN; i++) {

      uint8_t value = (r >> (8 * i)) & 0xFF;

      if (value < 252) {
        pw += PORTAL_ALPHABET[value % PORTAL_ALPHABET_LEN];
      }
    }
  }

  return pw;
}

// Same password every time the portal opens, until a factory reset.
// A longer password saved by 2.0.0 fails the length check, so a board updated
// from 2.0.0 simply gets a new 8-colour one (forget the old Doobit-Setup
// network on your phone once).
String loadOrCreatePortalPassword() {

  Preferences prefs;
  prefs.begin("doobit", false);

  String pw = prefs.getString("psk", "");

  if (!portalPasswordIsValid(pw)) {
    pw = generatePortalPassword();
    prefs.putString("psk", pw);
  }

  prefs.end();

  return pw;
}

void forgetPortalPassword() {

  Preferences prefs;
  prefs.begin("doobit", false);
  prefs.remove("psk");
  prefs.end();
}

// 8 symbols as 4 blocks across x 2 down, each block 2 wide x 4 tall,
// left to right then top to bottom (the same layout as the sign-in code).
void showPortalPattern() {

  for (int i = 0; i < PORTAL_PW_LEN; i++) {

    int idx = alphabetIndex(portalPassword[i]);
    uint32_t colour = (idx >= 0) ? PORTAL_PALETTE[idx] : 0x000000;

    int row = (i / PORTAL_BLOCKS_ACROSS) * PORTAL_BLOCK_H;
    int col = (i % PORTAL_BLOCKS_ACROSS) * PORTAL_BLOCK_W;

    for (int dy = 0; dy < PORTAL_BLOCK_H; dy++) {
      for (int dx = 0; dx < PORTAL_BLOCK_W; dx++) {
        pixels[row + dy][col + dx] = colour;
      }
    }
  }

  Matrix.setBrightness(PORTAL_BRIGHTNESS);
  currentBrightness = -1;   // let the next server frame set brightness again

  renderPixels();
}

// "Doobit-Setup-A1B2": last two bytes of the MAC. Only a label to tell
// boards apart; it is NOT secret and the password does not depend on it.
String portalSsid() {

  String mac = WiFi.macAddress();
  mac.replace(":", "");

  return "Doobit-Setup-" + mac.substring(mac.length() - 4);
}

// =============================================================
// ENTERPRISE (UNI) WI-FI: STORAGE
// Stored in flash only. Never sent to the server, never printed.
// =============================================================
bool enterpriseSaved() {

  Preferences prefs;
  prefs.begin("doobit", true);

  bool saved = prefs.getString("ent_ssid", "").length() > 0 &&
               prefs.getString("ent_user", "").length() > 0;

  prefs.end();

  return saved;
}

void saveEnterprise(const String& net, const String& user, const String& pass) {

  Preferences prefs;
  prefs.begin("doobit", false);
  prefs.putString("ent_ssid", net);
  prefs.putString("ent_user", user);
  prefs.putString("ent_pass", pass);
  prefs.end();
}

void forgetEnterprise() {

  Preferences prefs;
  prefs.begin("doobit", false);
  prefs.remove("ent_ssid");
  prefs.remove("ent_user");
  prefs.remove("ent_pass");
  prefs.end();
}

// =============================================================
// ENTERPRISE (UNI) WI-FI: DRIVER
// =============================================================
// Switch the Wi-Fi driver into WPA2-Enterprise (PEAP / MSCHAPv2) mode.
// The identity is the same as the username, which is what eduroam-style
// networks expect from a plain PEAP login.
void enterpriseEnable(const String& user, const String& pass) {

#if ESP_ARDUINO_VERSION_MAJOR >= 3
  esp_eap_client_set_identity((const uint8_t*)user.c_str(), user.length());
  esp_eap_client_set_username((const uint8_t*)user.c_str(), user.length());
  esp_eap_client_set_password((const uint8_t*)pass.c_str(), pass.length());
  esp_wifi_sta_enterprise_enable();
#else
  esp_wifi_sta_wpa2_ent_set_identity((uint8_t*)user.c_str(), user.length());
  esp_wifi_sta_wpa2_ent_set_username((uint8_t*)user.c_str(), user.length());
  esp_wifi_sta_wpa2_ent_set_password((uint8_t*)pass.c_str(), pass.length());
  esp_wifi_sta_wpa2_ent_enable();
#endif

  enterpriseActive = true;
}

// Back to ordinary (home) Wi-Fi.
void enterpriseDisable() {

  if (!enterpriseActive) {
    return;
  }

#if ESP_ARDUINO_VERSION_MAJOR >= 3
  esp_wifi_sta_enterprise_disable();
#else
  esp_wifi_sta_wpa2_ent_disable();
#endif

  enterpriseActive = false;
}

// Shared wait loop: running-lights animation while connecting, and the
// 10 s BOOT hold still resets the board if it is stuck here.
bool waitForConnection(int maxAttempts) {

  unsigned long animationStartTime = millis();
  int attempts = 0;

  while (WiFi.status() != WL_CONNECTED && attempts < maxAttempts) {

    animateDoobitLogoRunningLights(millis() - animationStartTime);

    watchResetHold();

    delay(50);

    Serial.print(".");

    attempts++;
  }

  return WiFi.status() == WL_CONNECTED;
}

// Connect to an enterprise network with the given login.
bool connectEnterprise(const String& net, const String& user, const String& pass, int maxAttempts) {

  Serial.print("Connecting to enterprise network: ");
  Serial.println(net);

  WiFi.disconnect(true);
  delay(100);
  WiFi.mode(WIFI_STA);

  enterpriseEnable(user, pass);

  // Enterprise mode takes only the network name
  WiFi.begin(net.c_str());

  return waitForConnection(maxAttempts);
}

// Connect with the login kept in flash.
bool connectSavedEnterprise() {

  Preferences prefs;
  prefs.begin("doobit", true);

  String net  = prefs.getString("ent_ssid", "");
  String user = prefs.getString("ent_user", "");
  String pass = prefs.getString("ent_pass", "");

  prefs.end();

  if (net.length() == 0 || user.length() == 0) {
    return false;
  }

  return connectEnterprise(net, user, pass, ENT_SAVED_ATTEMPTS);
}

// Called by WiFiManager when the setup page is submitted. It only records
// what was typed; the portal loop does the connecting (a callback must stay quick).
void onSaveParams() {

  String user = String(entUserParam.getValue());
  user.trim();

  if (user.length() == 0) {

    // Username blank = ordinary Wi-Fi: forget any enterprise login
    forgetEnterprise();
    enterprisePending = false;

    return;
  }

  pendingUser = user;
  pendingPass = String(entPassParam.getValue());   // spaces can be part of a password

  pendingNet = String(entNetParam.getValue());
  pendingNet.trim();

  enterprisePending = true;

  // Do not leave the typed password in the setup page's memory
  entPassParam.setValue("", ENT_PASS_MAX);
}

// The setup page asked for an enterprise login: stop the portal, try it,
// and keep it only if the board really connected.
bool tryPendingEnterprise() {

  enterprisePending = false;

  if (wifiManager.getConfigPortalActive()) {
    wifiManager.stopConfigPortal();
  }

  String net = pendingNet;

  // Name box left empty: use the network picked in the list above it
  if (net.length() == 0) {
    net = wifiManager.getWiFiSSID(true);
  }

  if (net.length() == 0) {
    net = WiFi.SSID();
  }

  bool ok = false;

  if (net.length() > 0) {
    ok = connectEnterprise(net, pendingUser, pendingPass, ENT_SUBMIT_ATTEMPTS);
  } else {
    Serial.println("Enterprise login given without a network name");
  }

  if (ok) {
    saveEnterprise(net, pendingUser, pendingPass);
    Serial.println("Enterprise login saved");
  } else {
    flashFailure();
  }

  pendingUser = "";
  pendingPass = "";
  pendingNet  = "";

  return ok;
}

// =============================================================
// FACTORY RESET
// =============================================================
// Call this often from EVERY long-running loop (connecting, setup portal,
// main loop), so a 10 s hold of BOOT works wherever the board is stuck.
void watchResetHold() {

  static bool isDown = false;
  static unsigned long downSince = 0;

  if (digitalRead(BOOT_BUTTON_PIN) != LOW) {
    isDown = false;
    return;
  }

  if (!isDown) {
    isDown = true;
    downSince = millis();
    return;
  }

  if (millis() - downSince >= RESET_HOLD_MS) {
    doFactoryReset();   // restarts, does not return
  }
}

void doFactoryReset() {

  Serial.println("--- FACTORY RESET: erasing Wi-Fi, setup password, enterprise login and device token ---");

  forgetPortalPassword();
  forgetEnterprise();
  forgetToken();

  WiFi.mode(WIFI_STA);
  wifiManager.resetSettings();

  // Solid red: the signal to let go of the button
  fillPixels(0xFF0000);
  renderPixels();

  // Restarting while BOOT is still held would drop the chip into its
  // download mode, so wait for the button to be released first.
  while (digitalRead(BOOT_BUTTON_PIN) == LOW) {
    delay(10);
  }

  delay(300);

  ESP.restart();
}

// =============================================================
// WIFI MANAGER PORTAL
// Loops until configured (was recursive; same behaviour, no stack growth)
// =============================================================
// One portal session of up to PORTAL_TIMEOUT_MS. The portal runs in the
// library's non-blocking mode so this loop can keep watching the BOOT
// button (a 10 s hold must still reset a board stuck at the portal).
// Returns true once the board is connected to Wi-Fi.
bool runPortalOnce(const String& ssid) {

  enterprisePending = false;

  // Starts the setup network (the colour pattern is drawn by the callback).
  // If the saved network happens to work after all, it returns true.
  wifiManager.autoConnect(ssid.c_str(), portalPassword.c_str());

  unsigned long started = millis();

  while (millis() - started < PORTAL_TIMEOUT_MS) {

    wifiManager.process();
    watchResetHold();

    if (WiFi.status() == WL_CONNECTED) {
      break;
    }

    if (enterprisePending) {

      if (tryPendingEnterprise()) {
        break;
      }

      // Wrong login or out of range: reopen the portal so it can be retyped
      return false;
    }

    delay(10);
  }

  bool connected = (WiFi.status() == WL_CONNECTED);

  if (wifiManager.getConfigPortalActive()) {
    wifiManager.stopConfigPortal();
  }

  return connected;
}

void setupWiFiManager() {

  // Created once, kept in flash. Never printed to Serial.
  portalPassword = loadOrCreatePortalPassword();

  String ssid = portalSsid();

  // Library debug text can leak details; keep it quiet.
  wifiManager.setDebugOutput(false);

  // Non-blocking portal (see runPortalOnce); give the saved network only a
  // short second try each time the portal restarts.
  wifiManager.setConfigPortalBlocking(false);
  wifiManager.setBreakAfterConfig(true);
  wifiManager.setConnectTimeout(10);

  // Offer only the Wi-Fi page (no info / exit / restart pages).
  static std::vector<const char*> menu = {"wifi"};
  wifiManager.setMenu(menu);

  // Optional university / work Wi-Fi section on that same page.
  // (setupWiFiManager can run more than once, but the fields are added once.)
  static bool paramsAdded = false;

  if (!paramsAdded) {
    wifiManager.addParameter(&entHeadingParam);
    wifiManager.addParameter(&entNetParam);
    wifiManager.addParameter(&entUserParam);
    wifiManager.addParameter(&entPassParam);
    paramsAdded = true;
  }

  wifiManager.setSaveParamsCallback(onSaveParams);

  // Draw the colour password the moment the setup network actually starts.
  wifiManager.setAPCallback([](WiFiManager* wm) {
    showPortalPattern();
  });

  int round = 0;

  while (true) {

    // A board that was on uni Wi-Fi and is now somewhere else: every time the
    // portal restarts, give the saved enterprise login another go first.
    if (round > 0 && enterpriseSaved()) {

      if (connectSavedEnterprise()) {
        portalPassword = "";
        return;
      }
    }

    round++;

    Serial.println("\n--- Saved WiFi Failed ---");
    Serial.print("Starting WiFiManager Portal: ");
    Serial.println(ssid);

    // Blue Captive portal activation pulse
    showPortalPulse();

    // Runs until Wi-Fi is configured or PORTAL_TIMEOUT_MS passes.
    // The colour pattern is on the matrix for as long as the portal is up.
    bool connected = runPortalOnce(ssid);

    // Check if actually connected
    if (connected && WiFi.status() == WL_CONNECTED) {
      Serial.println("✓ WiFi Configured via Portal!");
      Serial.print("IP Address: ");
      Serial.println(WiFi.localIP());

      portalPassword = "";   // do not keep it in RAM longer than needed
      return; // SUCCESS - exit function
    }

    // TIMEOUT OCCURRED - go round again (shows the pulse and retries)
    Serial.println("\n✗ Portal closed - not connected");
    Serial.println("Retrying WiFi Setup...\n");
  }
}

// =============================================================
// CLOCK (needed to check certificate dates)
// =============================================================
bool clockIsSet() {
  return time(nullptr) > 1700000000;   // anything after Nov 2023 means NTP worked
}

void startClockSync() {

  if (!clockStarted) {
    configTime(0, 0, "pool.ntp.org", "time.google.com", "time.cloudflare.com");
    clockStarted = true;
  }
}

bool waitForClock(int seconds) {

  startClockSync();

  for (int i = 0; i < seconds * 10 && !clockIsSet(); i++) {
    delay(100);
  }

  return clockIsSet();
}

// =============================================================
// CONNECT WIFI
// =============================================================
void connectWiFi() {

  Serial.println("\nAttempting Saved WiFi Connection...");

  WiFi.mode(WIFI_STA);

  bool connected = false;

  // =========================
  // TRY SAVED WIFI
  // =========================
  if (enterpriseSaved()) {

    // Saved uni / work login
    connected = connectSavedEnterprise();

  } else {

    // Ordinary saved network (make sure enterprise mode is off)
    enterpriseDisable();

    WiFi.begin();

    connected = waitForConnection(800);   // 800 * 50ms = 40 seconds
  }

  // =========================
  // SAVED WIFI SUCCESS
  // =========================
  if (connected) {

    Serial.println("\n✓ Connected Using Saved WiFi!");
    Serial.print("IP Address: ");
    Serial.println(WiFi.localIP());

    startClockSync();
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

  startClockSync();
  showWifiConnectedPulse();
}

// =============================================================
// HTTPS HELPERS
// =============================================================
#if VERIFY_TLS && USE_CA_BUNDLE
// The bundle the ESP32 core was built with (ESP-IDF's list of public roots).
// If the sketch fails to LINK with "undefined reference to
// _binary_x509_crt_bundle_start", this core does not include the bundle:
// update the ESP32 core in Boards Manager, or set USE_CA_BUNDLE 0.
extern const uint8_t x509_crt_bundle_start[] asm("_binary_x509_crt_bundle_start");
#endif

// Prepare a TLS client: verify the server (needs a correct clock).
bool prepareTls(WiFiClientSecure& client) {

#if VERIFY_TLS
  if (!clockIsSet() && !waitForClock(5)) {
    Serial.println("Clock not set yet; skipping request");
    return false;
  }
#if USE_CA_BUNDLE
  client.setCACertBundle(x509_crt_bundle_start);
#else
  client.setCACert(ROOT_CA_PEM);
#endif
#else
  client.setInsecure();   // TEST BUILDS ONLY
#endif

  return true;
}

// Read the reply body, refusing anything bigger than MAX_PAYLOAD_BYTES.
bool readBody(HTTPClient& https, String& out) {

  int declared = https.getSize();   // -1 when the reply is chunked

  if (declared > MAX_PAYLOAD_BYTES) {
    Serial.printf("Reply too large (%d bytes), ignored\n", declared);
    return false;
  }

  out = https.getString();

  if ((int)out.length() > MAX_PAYLOAD_BYTES) {
    Serial.println("Reply too large, ignored");
    return false;
  }

  return true;
}

// =============================================================
// V2: ENROL (once, when there is no token)
// =============================================================
bool enrollDevice() {

  if (WiFi.status() != WL_CONNECTED) {
    return false;
  }

  WiFiClientSecure client;

  if (!prepareTls(client)) {
    return false;
  }

  HTTPClient https;

  String url = String(API_BASE) + PATH_ENROLL;

  if (!https.begin(client, url)) {
    Serial.println("HTTPS Begin Failed");
    return false;
  }

  https.setTimeout(5000);
  https.addHeader("Content-Type", "application/json");
  https.addHeader("X-Doobit-Fw", FW_VERSION);

  int code = https.POST("{}");

  String body = "";
  bool ok = (code == HTTP_CODE_CREATED || code == HTTP_CODE_OK) && readBody(https, body);

  https.end();

  if (!ok) {
    Serial.printf("Enrol failed: HTTP %d\n", code);
    return false;
  }

  JsonDocument doc;

  if (deserializeJson(doc, body.c_str())) {
    Serial.println("Enrol reply was not JSON");
    return false;
  }

  String token = doc["tok"] | "";

  if (!tokenIsValid(token)) {
    Serial.println("Enrol reply had no valid token");
    return false;
  }

  saveToken(token);
  deviceToken = token;
  frameETag = "";
  consecutiveUnauthorised = 0;

  Serial.println("Enrolled as a new device");

  return true;
}

// =============================================================
// V2: SIGN-IN REQUEST (hold BOOT about 3 s)
// =============================================================
// The server draws the one-time code as ordinary frames, so all the
// board does is ask, then poll again straight away.
void requestSignIn() {

  static bool askedBefore = false;
  static unsigned long lastAsk = 0;

  if (askedBefore && millis() - lastAsk < SIGNIN_MIN_GAP_MS) {
    return;
  }

  askedBefore = true;
  lastAsk = millis();

  if (deviceToken.length() == 0 || WiFi.status() != WL_CONNECTED) {
    flashFailure();
    return;
  }

  WiFiClientSecure client;

  if (!prepareTls(client)) {
    flashFailure();
    return;
  }

  HTTPClient https;

  String url = String(API_BASE) + PATH_SIGNIN;

  if (!https.begin(client, url)) {
    flashFailure();
    return;
  }

  https.setTimeout(5000);
  https.addHeader("X-Doobit-Token", deviceToken);
  https.addHeader("X-Doobit-Fw", FW_VERSION);

  int code = https.POST("");

  https.end();

  if (code != HTTP_CODE_ACCEPTED && code != HTTP_CODE_OK) {
    Serial.printf("Sign-in request refused: HTTP %d\n", code);
    flashFailure();
    return;
  }

  Serial.println("Sign-in code requested");

  // Fetch a full frame (the code) right away
  frameETag = "";
  nextFetchMs = millis() + 700;
}

// =============================================================
// V2: FRAME PARSING
// =============================================================
// One 384-char string, row-major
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

// Whatever the server asks for, never exceed MAX_BRIGHTNESS.
void applyBrightness(int b) {

  b = constrain(b, 0, MAX_BRIGHTNESS);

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

  // Missing or unknown body version: ignore it and keep the last frame
  if (!doc["v"].is<int>() || doc["v"].as<int>() != PROTOCOL_VERSION) {

    Serial.println("Unsupported or missing protocol version");

    return FETCH_FAILED;
  }

  int poll = doc["poll"] | 0;

  if (poll > 0) {
    serverPollSeconds = poll;
  }

  int b = doc["b"] | -1;

  if (b >= 0) {
    applyBrightness(b);
  }

  if (doc["sl"].as<bool>()) {

    Matrix.fillScreen(0);
    Matrix.show();

    return FETCH_SLEEPING;
  }

  // Parse into a scratch buffer so a bad frame never half-overwrites pixels[][]
  uint32_t next[8][8];

  if (!parseFrameString(doc["f"].as<const char*>(), next)) {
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
// V2: FETCH FRAME
// =============================================================
int fetchFrame() {

  if (WiFi.status() != WL_CONNECTED) {
    Serial.println("WiFi Not Connected");
    return FETCH_FAILED;
  }

  // First run (or after a reset): get an identity before anything else
  if (deviceToken.length() == 0 && !enrollDevice()) {
    return FETCH_FAILED;
  }

  WiFiClientSecure client;

  if (!prepareTls(client)) {
    return FETCH_FAILED;
  }

  HTTPClient https;

  String url = String(API_BASE) + PATH_FRAME;

  if (!https.begin(client, url)) {
    Serial.println("HTTPS Begin Failed");
    return FETCH_FAILED;
  }

  https.setTimeout(5000);

  // Headers we need back: the new ETag, and the poll interval on 304/503/429
  const char* wantedHeaders[] = {"ETag", "X-Doobit-Poll", "Retry-After"};
  https.collectHeaders(wantedHeaders, 3);

  https.addHeader("X-Doobit-Token", deviceToken);
  https.addHeader("X-Doobit-Fw", FW_VERSION);

  if (frameETag.length() > 0) {
    https.addHeader("If-None-Match", frameETag);
  }

  int code = https.GET();

  String etag = https.header("ETag");
  int headerPoll = https.header("X-Doobit-Poll").toInt();
  int retryAfter = https.header("Retry-After").toInt();

  String payload = "";
  bool bodyOk = true;

  if (code == HTTP_CODE_OK) {
    bodyOk = readBody(https, payload);
  }

  https.end();

  // Token not recognised: keep the picture; after a few in a row, start over
  if (code == HTTP_UNAUTHORISED) {

    consecutiveUnauthorised++;

    Serial.printf("Token not accepted (%d/%d)\n", consecutiveUnauthorised, MAX_UNAUTHORISED);

    if (consecutiveUnauthorised >= MAX_UNAUTHORISED) {
      forgetToken();
      consecutiveUnauthorised = 0;
    }

    return FETCH_FAILED;
  }

  // Nothing changed: keep the frame, just take the new interval
  if (code == HTTP_CODE_NOT_MODIFIED) {

    consecutiveUnauthorised = 0;

    if (headerPoll > 0) {
      serverPollSeconds = headerPoll;
    }

    Serial.println("Not Modified");

    return FETCH_UNCHANGED;
  }

  // No data / slow down: keep the last frame, retry when told
  if (code == HTTP_CODE_SERVICE_UNAVAILABLE || code == HTTP_CODE_TOO_MANY_REQUESTS) {

    if (retryAfter > 0) {
      serverPollSeconds = retryAfter;
    }

    Serial.printf("Server asked us to wait (HTTP %d)\n", code);

    return FETCH_FAILED;
  }

  if (code != HTTP_CODE_OK || !bodyOk) {

    // Negative codes are connection / TLS failures (e.g. certificate rejected)
    Serial.printf("HTTP Error: %d\n", code);

    return FETCH_FAILED;
  }

  consecutiveUnauthorised = 0;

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
// BUTTON (runtime)
// =============================================================
// Hold about 3 s and let go = sign-in code. Hold 10 s = factory reset.
// Quick taps are ignored on purpose so a knock never starts anything.
void handleButton() {

  static bool isDown = false;
  static unsigned long downSince = 0;

  watchResetHold();

  bool pressed = (digitalRead(BOOT_BUTTON_PIN) == LOW);

  if (pressed && !isDown) {
    isDown = true;
    downSince = millis();
    return;
  }

  if (pressed || !isDown) {
    return;
  }

  // Just released
  isDown = false;

  unsigned long held = millis() - downSince;

  if (held >= SIGNIN_HOLD_MIN_MS && held <= SIGNIN_HOLD_MAX_MS) {
    requestSignIn();
  }
}

// =============================================================
// SETUP
// =============================================================
void setup() {

  Serial.begin(115200);

  delay(500);

  Serial.println("\n\n--- DOOBIT MATRIX BOOT (firmware " FW_VERSION ") ---");

  Matrix_Init();

  Matrix.setBrightness(15);

  pinMode(BOOT_BUTTON_PIN, INPUT_PULLUP);

  // =========================
  // BOOT LOGO
  // =========================
  showDoobitLogo();

  delay(2000);

  deviceToken = loadToken();

  // =========================
  // WIFI CONNECTION FLOW
  // =========================
  connectWiFi();

  // =========================
  // ENROL (if needed) + FETCH INITIAL CONTENT
  // =========================
  pollServer();
}

// =============================================================
// MAIN LOOP
// =============================================================
void loop() {

  static unsigned long lastWiFiCheck = 0;

  handleButton();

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

  delay(10);
}
