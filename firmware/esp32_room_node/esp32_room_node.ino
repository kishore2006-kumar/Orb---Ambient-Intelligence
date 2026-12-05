// ORB room node for ESP32: relays, DHT22 temperature/humidity, PIR motion and a light sensor.
// It talks to the hub through the MQTT broker (see docs/MOSQUITTO.md).
//
// Libraries (Arduino Library Manager): "PubSubClient" by Nick O'Leary, "DHT sensor library" by Adafruit.
// Copy secrets.example.h to secrets.h and fill it in. NEVER commit secrets.h.
//
// SAFETY: use enclosed, ready-made relay modules and never wire mains voltage on a breadboard.
// Test with a 5 V lamp or a small fan first, and ask someone experienced before switching mains.

#include <WiFi.h>
#include <PubSubClient.h>
#include <DHT.h>
#include "secrets.h"  // WIFI_SSID, WIFI_PASS, MQTT_HOST, MQTT_PORT, MQTT_USER, MQTT_PASS, ROOM_ID

#define DHT_PIN 4
#define PIR_PIN 13
#define LDR_PIN 34  // analog input only

const int RELAY_PINS[] = {26, 27, 14, 12};
const int RELAY_COUNT = sizeof(RELAY_PINS) / sizeof(RELAY_PINS[0]);
const bool RELAY_ACTIVE_LOW = true;  // most relay modules switch ON when the pin is LOW

DHT dht(DHT_PIN, DHT22);
WiFiClient net;
PubSubClient mqtt(net);

bool relayOn[8] = {false};
bool lastMotion = false;
unsigned long lastPublish = 0;
String topicSensors, topicRelayFilter;

void applyRelay(int channel, bool on) {
  if (channel < 0 || channel >= RELAY_COUNT) return;
  relayOn[channel] = on;
  digitalWrite(RELAY_PINS[channel], (on != RELAY_ACTIVE_LOW) ? HIGH : LOW);
}

void publishState() {
  float t = dht.readTemperature();
  float h = dht.readHumidity();
  int light = analogRead(LDR_PIN);
  bool motion = digitalRead(PIR_PIN) == HIGH;
  char relays[40] = "";
  for (int i = 0; i < RELAY_COUNT; i++) {
    strcat(relays, relayOn[i] ? "true" : "false");
    if (i < RELAY_COUNT - 1) strcat(relays, ",");
  }
  char json[220];
  // NaN readings (sensor not wired yet) are skipped so the hub never sees invalid numbers
  int n = snprintf(json, sizeof(json), "{");
  if (!isnan(t)) n += snprintf(json + n, sizeof(json) - n, "\"temperature\":%.1f,", t);
  if (!isnan(h)) n += snprintf(json + n, sizeof(json) - n, "\"humidity\":%.1f,", h);
  snprintf(json + n, sizeof(json) - n, "\"light\":%d,\"motion\":%s,\"relays\":[%s]}", light,
           motion ? "true" : "false", relays);
  mqtt.publish(topicSensors.c_str(), json);
  lastPublish = millis();
  lastMotion = motion;
}

// Topic: orb/rooms/<room>/relay/<channel>/set   Payload: {"on": true}
void onMessage(char* topic, byte* payload, unsigned int length) {
  const char* marker = strstr(topic, "/relay/");
  if (marker == nullptr) return;
  int channel = atoi(marker + 7);
  String body;
  for (unsigned int i = 0; i < length; i++) body += (char)payload[i];
  applyRelay(channel, body.indexOf("true") >= 0);
  publishState();
}

void connectWifi() {
  WiFi.mode(WIFI_STA);
  WiFi.begin(WIFI_SSID, WIFI_PASS);
  while (WiFi.status() != WL_CONNECTED) delay(400);
}

void connectMqtt() {
  while (!mqtt.connected()) {
    String id = String("orb-room-") + ROOM_ID;
    if (mqtt.connect(id.c_str(), MQTT_USER, MQTT_PASS)) {
      mqtt.subscribe(topicRelayFilter.c_str());
      publishState();
    } else {
      delay(2000);
    }
  }
}

void setup() {
  for (int i = 0; i < RELAY_COUNT; i++) {  // everything OFF before anything else
    pinMode(RELAY_PINS[i], OUTPUT);
    applyRelay(i, false);
  }
  pinMode(PIR_PIN, INPUT);
  dht.begin();
  topicSensors = String("orb/rooms/") + ROOM_ID + "/sensors";
  topicRelayFilter = String("orb/rooms/") + ROOM_ID + "/relay/+/set";
  connectWifi();
  mqtt.setServer(MQTT_HOST, MQTT_PORT);
  mqtt.setCallback(onMessage);
}

void loop() {
  if (WiFi.status() != WL_CONNECTED) connectWifi();
  if (!mqtt.connected()) connectMqtt();
  mqtt.loop();
  bool motion = digitalRead(PIR_PIN) == HIGH;
  if (millis() - lastPublish > 5000 || motion != lastMotion) publishState();
}
