# Testing later: what has NOT been tested yet

Version 0.2 was written without running any tests, on purpose, to save time and tokens. Nothing in this list has been run. When you are ready, work through it from top to bottom, and send the failures (copy the red text) so they can be fixed in one batch.

---

## A. Automatic checks (about 10 minutes)

Run from `K:\ORB-Project\` with the venv active:

```powershell
ruff format .
ruff check .
mypy
pytest
```

What to expect:

- The **old tests** (about 273) should pass. The changes to risk, actions and the Windows agent already had their tests updated before this drop, but they were last run before the assistant, providers and web code was added.
- **Coverage will probably fall below 85 %**, so `pytest` and GitHub Actions will report a failure for that reason alone. The files below have **no tests yet**. Either write the tests (list in section B), or, temporarily, lower `--cov-fail-under` in `pyproject.toml` and raise it again afterwards.

| New code without tests | File |
|---|---|
| Emotion detection | `hub/assistant/emotion.py` |
| Rule-based understanding | `hub/assistant/nlu.py` |
| Language model client | `hub/assistant/llm.py` |
| Assistant service and confirmations | `hub/assistant/service.py` |
| Habit suggestions | `hub/assistant/habits.py` |
| Key encryption, provider storage, ElevenLabs | `hub/providers/*.py` |
| Routes | `hub/api/assistant.py`, `providers.py`, `voice.py`, `room.py` |
| Room sensor subscription, web mount | `hub/main.py` |
| Web interface | `hub/web/app.js` (browser only) |
| ESP32 firmware | `firmware/esp32_room_node/` (hardware only) |

---

## B. Tests to write for the new code

| Module | Cases that matter most |
|---|---|
| `emotion` | each of the nine emotions from one sentence; no match gives `(None, 0)`; confidence grows with more matches; emoji only |
| `nlu` | each of the twelve actions; device by name, by type word ("computer" matches laptop and PC), "all"; `open chrome on the phone` gives app `chrome`; `start ms-settings` style names; PIN extraction ("unlock my phone with pin 4 8 2 9 1 3"); missing device and missing app; `yes`/`no` |
| `llm` | Gemini and Ollama calls with `httpx.MockTransport`; bad JSON; unknown device or action dropped; invalid params dropped; numbers of 4 or more digits redacted before sending |
| `service` | command runs and reply text; failure reasons; capability missing; confirmation: pending, `yes`, `no`, expiry after 30 s; `CONFIRM_ACTIONS` empty; PIN not in results; LLM used only when rules fail |
| `habits` | 3 days at the same hour gives a suggestion; 2 days does not; `status` ignored; time zone offset |
| `providers` | `PUT` saves encrypted (check the database value is not the key); `GET` never shows the key; `secret_key_missing` (503); wrong key gives `secret_key_invalid`; `api_key_required`; delete; test endpoint with a mocked model |
| `voice` | 404 when browser voice; audio bytes with a mocked ElevenLabs; 502 on failure |
| `room` | MQTT message becomes `GET /room`; bad room id ignored; relay `POST` publishes the right topic; channel out of range gives 422 |
| `main` | `/` redirects to `/ui/`; `/ui/index.html` loads; MySQL upgrade (see section C) |

---

## C. Manual tests (use `docs/DEVICE_CHECKLIST.md` too)

### Database upgrade (MySQL)
1. Start the hub once with the new code.
2. In the MySQL client: `SHOW COLUMNS FROM commands LIKE 'risk';` should list `enum('safe','medium','high')`.
3. If it still shows two values, the database user lacks the ALTER privilege: run `ALTER TABLE commands MODIFY risk ENUM('safe','medium','high') NOT NULL;` as root.
4. `SHOW TABLES;` should now include `provider_settings`.

### Web interface (open `http://127.0.0.1:8000/`)
| # | Test | Expected |
|---|---|---|
| 1 | Open the page with no token saved | Settings window opens |
| 2 | Save the token | Orb appears, devices listed |
| 3 | Click each of the 10 mode buttons | Orb and colours change |
| 4 | Toggle Random | Random effects every few seconds |
| 5 | Dashboard buttons (Lock, Mute, Vol, Sleep) on the laptop | Command succeeds, card updates, log row appears |
| 6 | Open app and Close app boxes | Program opens or closes |
| 7 | Add device: Windows pairing code | A code and the pair command are shown |
| 8 | Add device: Virtual and iPhone/iPad | Card appears |
| 9 | Remove a device | Card disappears |
| 10 | Type `lock my laptop` | Reply bubble, laptop locks |
| 11 | Microphone, say `mute my laptop` (Chrome or Edge) | Same as typing |
| 12 | Say `shut down the laptop`, then `no` | Cancelled |
| 13 | Gestures: open palm / closed fist (hold about 0.6 s) | Dashboard shows / hides |
| 14 | Devices button | Dashboard toggles |
| 15 | Leave the page open, send a command from PowerShell | Page updates by itself (WebSocket) |

### Settings and outside services
| # | Test | Expected |
|---|---|---|
| 16 | Save a Gemini key **without** `HUB_SECRET_KEY` | Error `secret_key_missing` |
| 17 | Create `HUB_SECRET_KEY` (see README), restart, save the key | Saved; the key never appears in the page |
| 18 | Test button | "Language model works" (needs a valid key and model name) |
| 19 | Sentence the rules do not know, for example `what can you do` | Model reply, or the "did not understand" reply if no model |
| 20 | Save an ElevenLabs key and voice id | Replies are spoken by ElevenLabs; if it fails the browser voice is used |

### Room node (only if you build the hardware)
1. Follow `firmware/esp32_room_node/README.md`.
2. The Room panel should show temperature, humidity, motion and light; relay buttons should switch the relays.

### Habits
Repeat the same command (for example `mute my laptop`) at about the same time on 3 different days. The Suggestions panel should then show a routine idea.

---

## D. Things most likely to break (check these first)

1. **Gemini model name.** The default `gemini-flash-latest` may not exist for your key. Put a model you can use in Settings.
2. **MediaPipe links.** Gestures load version 0.10.14 from jsDelivr and the model from Google storage. They need internet and may need a newer version number in `hub/web/app.js` (`MP` constant).
3. **Microphone and camera permissions** (Chrome asks once per site; the page must be opened as `127.0.0.1` or `localhost`).
4. **Android unlock** differs between phone makers (wake, dismiss keyguard, type PIN, Enter).
5. **ESP32 broker address.** The broker listens on `127.0.0.1` only until you change it.
6. **Python 3.13 on Windows:** `cryptography` and `httpx` already install there; if any package fails, send the error.

---

## E. Evidence for the report (Tables 4 and 5)

The report's Table 4 (voice command test summary) and Table 5 (response time per stage) must contain **numbers you measured**. Do not copy numbers from anywhere else.

What can be measured today:

- **Command dispatch time** (hub to device and back) and **success rate** for each device type: use the script `scripts/benchmark_commands.py`:

  ```powershell
  cd K:\ORB-Project
  .\.venv\Scripts\Activate.ps1
  python scripts\benchmark_commands.py --token <HUB_API_TOKEN> --device-id <device id> --repeat 20
  ```

  Run it once for the laptop, once for the Android phone, and once for a second device type if you have one. It sends only safe commands and prints the mean, median, 95th percentile and success rate.

- **Speech to text, language understanding and voice reply** times: open the browser (F12, Network tab) and read the time of `POST /assistant/utterance` and `POST /voice/speak`. For speech recognition, time the gap between you finishing a sentence and the reply bubble appearing. Repeat at least 20 times per device and write down every result before averaging.

- **Table 4 test cases** (suggested, 10 per device type, say each one aloud): lock, mute, unmute, volume up, volume down, open Chrome, close Chrome, status/battery, sleep, plus "unlock" for Android. Count a command as correct only if the right device did the right thing. Accuracy = correct / tested.

Rows for devices you do not own (tablet, appliance) must say "not tested" instead of invented numbers.
