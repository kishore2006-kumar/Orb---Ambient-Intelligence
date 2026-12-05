# ORB Phase 1 — Architecture

## Components

| Component | Where it runs | Job |
|---|---|---|
| Room Hub (`hub/`) | The laptop that acts as the hub | REST + WebSocket API, safety layer, device registry in MySQL |
| MySQL | Hub laptop | Tables: profiles, devices, device_capabilities, commands, pairing_codes, events |
| Mosquitto (MQTT broker) | Hub laptop | Message transport between hub and Windows agents |
| Windows agent (`agent_windows/`) | Each Windows laptop or PC | Executes lock, sleep, volume, mute, launch_app, status |
| ADB driver | Inside the hub | Controls Android phones and tablets over Wi-Fi with `adb` |

## Drivers

| Driver | Device types | Capabilities |
|---|---|---|
| `windows_agent` | laptop, pc | those declared at pairing (lock, sleep, mute, unmute, volume_up, volume_down, launch_app, status) |
| `adb` | phone, tablet (Android) | all actions except shutdown (mute/unmute is a toggle; unlock wakes the screen and types the PIN) |
| `ios_stub` | phone, tablet (iOS, iPadOS) | `status` only (Apple blocks remote control) |
| `virtual` | any | all twelve; in-memory simulation for development and tests |

## Command flow

1. A client calls `POST /commands` with `X-Hub-Token`.
2. The hub checks, in order: the action exists, the device exists, the device has the capability, and the params are valid.
3. The hub stores a `pending` command, picks the driver, and executes the action.
4. For a Windows agent the hub publishes to `orb/devices/{id}/cmd` and waits for `orb/devices/{id}/ack` (timeout from `COMMAND_TIMEOUT_SECONDS`).
5. The command becomes `acked`, `failed` or `timeout`; new state is merged into the device and pushed over `WS /ws/ui`.

Bulk commands (`POST /commands/bulk`) run the same steps per device. Any bulk request containing a medium or high risk action needs `"confirm": true`.

## Pairing flow (Windows agents)

1. Owner calls `POST /devices/pair/start` (hub token required) and receives an 8-character code valid for 5 minutes.
2. On the Windows machine: `python -m agent_windows.main pair --code <CODE>`. The agent calls `POST /devices/pair/confirm` (no hub token; the one-time code protects it).
3. The hub creates the device, returns a device token **once**, and stores only its SHA-256 hash. The agent saves the token in `agent_windows/config.json` (git-ignored).
4. Every agent message carries the token; the hub drops messages whose token hash does not match.

## Security rules

Twelve fixed actions exist and every request is checked against them. Each action has a risk tier: **safe** (status, wake, mute, unmute, volume), **medium** (lock, sleep) and **high** (launch_app, kill_app, shutdown, unlock). High risk actions can start any program, stop programs, power a device off or unlock it, so the hub token is effectively the key to every device: keep it long and secret, and keep the hub on 127.0.0.1. No `shell=True` anywhere; programs start without a shell. Critical Windows processes cannot be killed, a PIN is never stored, logged or sent to outside services, and unlock is limited to 3 attempts per device in 5 minutes. Secrets live in `.env` and `agent_windows/config.json`, both git-ignored.

## Assistant, web interface and room node (version 0.2)

| Part | Where | Job |
|---|---|---|
| Web interface | `hub/web/`, served at `/ui/` | Orb, dashboard with add-device, conversation, command log, room panel, voice input, hand gestures, settings |
| Assistant | `hub/assistant/` | Understands a sentence (built-in rules first, optional language model second), runs the commands, picks the orb emotion, asks for a spoken yes before risky actions |
| Providers | `hub/providers/` | Saves language model and voice settings; API keys are stored encrypted with `HUB_SECRET_KEY` |
| Habits | `hub/assistant/habits.py` | Finds actions repeated at the same hour on several days and suggests routines |
| Room node | `firmware/esp32_room_node/` | ESP32 with sensors and relays, talking over MQTT topics `orb/rooms/<room>/sensors` and `orb/rooms/<room>/relay/<n>/set` |

A spoken sentence flows: browser speech recognition, `POST /assistant/utterance`, understanding, safety checks and the normal command pipeline, then a reply that the browser speaks (or ElevenLabs if configured) and an emotion that sets the orb. Hand gestures run entirely in the browser with MediaPipe (open palm shows the dashboard, closed fist hides it).
