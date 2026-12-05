# ORB room node (ESP32)

Reads temperature, humidity, motion and light, and switches up to four relays, all through the hub's MQTT broker. The hub shows it as the **Room** panel in the web interface and at `GET /room`.

| Part | ESP32 pin |
|---|---|
| DHT22 data | GPIO 4 |
| PIR motion sensor | GPIO 13 |
| Light sensor (LDR divider) | GPIO 34 |
| Relays 1 to 4 | GPIO 26, 27, 14, 12 |

Steps (in the Arduino IDE, with the ESP32 board package installed):

1. Install the libraries **PubSubClient** and **DHT sensor library**.
2. Copy `secrets.example.h` to `secrets.h`, fill it in, and add the `orb_room` user to Mosquitto.
3. Because the broker must be reachable from the ESP32, change its listener from `127.0.0.1` to the laptop's Wi-Fi address (see `docs/MOSQUITTO.md`) and allow port 1883 on the private network only.
4. Upload `esp32_room_node.ino`.

**Safety:** use enclosed relay modules. Do not wire mains voltage on a breadboard. Test with a 5 V lamp first.
