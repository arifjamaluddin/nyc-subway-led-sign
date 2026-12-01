// Surf map: one LED per spot, colored by today's surf there.
// Reads the ratings from the surf board (http://surfsign.local:8080/).
// Libraries (Arduino IDE > Library Manager): "Adafruit NeoPixel", "ArduinoJson".
// Board: any ESP32 dev board (ESP32 board package by Espressif).

#include <WiFi.h>
#include <ESPmDNS.h>
#include <HTTPClient.h>
#include <ArduinoJson.h>
#include <Adafruit_NeoPixel.h>
#include <math.h>

// ---------- settings you can change ----------
const char* WIFI_NAME = "your-wifi-name";
const char* WIFI_PASS = "your-wifi-password";
const char* SIGN_HOST = "surfsign";     // the surf board's hostname, without .local
const int   SIGN_PORT = 8080;
const int   DATA_PIN = 13;              // LED string data wire
const int   STRAND_LEN = 50;            // pixels on your string
const float DAY_BRIGHT = 0.5;           // 0-1
const float NIGHT_BRIGHT = 0.12;

// Which pixel (counting from the input end, starting at 0) sits in each hole.
struct Spot { const char* key; int led; };
Spot SPOTS[] = {
  {"alamoana", 2}, {"danapoint", 9}, {"stjoe", 17}, {"rockaway", 21}, {"taghazout", 38},
};
// If colors look wrong (red shows as green), change NEO_RGB to NEO_GRB.
Adafruit_NeoPixel strip(STRAND_LEN, DATA_PIN, NEO_RGB + NEO_KHZ800);
// ----------------------------------------------

const int NSPOTS = sizeof(SPOTS) / sizeof(SPOTS[0]);
const uint8_t RATING_RGB[6][3] = {
  {70, 80, 95}, {230, 60, 40}, {255, 140, 0}, {245, 205, 20}, {60, 200, 90}, {40, 170, 255},
};

int rating[NSPOTS];
float feet[NSPOTS];
String showing = "";
bool night = false;
IPAddress signIp;
unsigned long lastFetch = 0;

void connectWifi() {
  WiFi.mode(WIFI_STA);
  WiFi.begin(WIFI_NAME, WIFI_PASS);
  while (WiFi.status() != WL_CONNECTED) {
    delay(500);
    Serial.print(".");
  }
  Serial.printf("\nWi-Fi connected, IP %s\n", WiFi.localIP().toString().c_str());
  MDNS.begin("surfmap");
}

bool findSign() {
  signIp = MDNS.queryHost(SIGN_HOST, 3000);
  Serial.printf("sign at %s\n", signIp.toString().c_str());
  return signIp != IPAddress(0, 0, 0, 0);
}

void fetchRatings() {
  if (signIp == IPAddress(0, 0, 0, 0) && !findSign()) return;
  HTTPClient http;
  http.setTimeout(4000);
  http.begin(String("http://") + signIp.toString() + ":" + SIGN_PORT + "/");
  int code = http.GET();
  if (code != 200) {
    Serial.printf("sign returned %d\n", code);
    http.end();
    signIp = IPAddress(0, 0, 0, 0);   // look it up again next time
    return;
  }
  JsonDocument doc;
  DeserializationError err = deserializeJson(doc, http.getString());
  http.end();
  if (err) return;
  showing = doc["showing"] | "";
  night = doc["night"] | false;
  for (JsonObject s : doc["spots"].as<JsonArray>()) {
    const char* key = s["key"] | "";
    for (int i = 0; i < NSPOTS; i++) {
      if (strcmp(key, SPOTS[i].key) == 0) {
        rating[i] = s["rating"] | -1;
        feet[i] = s["ft"] | 0.0;
      }
    }
  }
}

void render() {
  float t = millis() / 1000.0;
  float base = night ? NIGHT_BRIGHT : DAY_BRIGHT;
  strip.clear();
  for (int i = 0; i < NSPOTS; i++) {
    int r = rating[i];
    uint8_t rgb[3] = {40, 40, 40};                 // no data yet: dim white
    if (r >= 0 && r <= 5) memcpy(rgb, RATING_RGB[r], 3);
    float level = base * (0.4 + 0.6 * fminf(feet[i] / 6.0, 1.0));   // bigger surf glows brighter
    if (showing == SPOTS[i].key) {
      level = base * (0.55 + 0.45 * sinf(t * 4.0));   // pulse while the sign shows this spot
    }
    strip.setPixelColor(SPOTS[i].led, strip.Color(rgb[0] * level, rgb[1] * level, rgb[2] * level));
  }
  strip.show();
}

void setup() {
  Serial.begin(115200);
  strip.begin();
  strip.show();
  for (int i = 0; i < NSPOTS; i++) { rating[i] = -1; feet[i] = 0; }
  connectWifi();
  findSign();
}

void loop() {
  if (WiFi.status() != WL_CONNECTED) connectWifi();
  if (millis() - lastFetch > 2000) {
    lastFetch = millis();
    fetchRatings();
  }
  render();
  delay(20);
}
