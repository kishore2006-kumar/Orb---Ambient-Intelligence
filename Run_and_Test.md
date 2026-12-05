# ORB: How to Run and Test

This guide shows how to start ORB on your laptop and check that everything works.
All paths assume the project is in `K:\ORB-Project\`. Change them if yours is elsewhere.

Related files: `README.md` (setup), `docs/MOSQUITTO.md` (broker), `docs/DEVICE_CHECKLIST.md` (hardware checks), `docs/TESTING_LATER.md` (what is still untested).

---

## 1. The windows you will use

You need several PowerShell windows. Each one has one job. Open them one by one and **do not close them** while ORB is running.

| Window | What runs in it | Do you type in it? |
|---|---|---|
| **A** | Mosquitto (the message broker) | No, leave it alone |
| **B** | The hub (the ORB server) | No, but watch it: it prints one line per request |
| **C** | The laptop agent | No, after the start-up commands |
| **D** | Your test window | **Yes, all test commands go here** |
| **Browser** | `http://127.0.0.1:8000/` (the ORB interface) | Yes |

---

## 2. Start everything (in this order)

### Window A: Mosquitto

Open PowerShell **as Administrator** (right-click, Run as administrator):

```powershell

Stop-Service -Name "mosquitto" -ErrorAction SilentlyContinue
cd "C:\Program Files\Mosquitto"
.\mosquitto.exe -c C:\mosquitto\orb.conf -v

```

Leave it open. (If a Windows service already runs Mosquitto with the right settings, you can skip this window.)

### Window B: the hub

```powershell

cd K:\ORB-Project
.\.venv\Scripts\Activate.ps1
uvicorn hub.main:create_app --factory --host 127.0.0.1 --port 8000

```

**Important:** `--factory` is required. Without it the hub does not start.
You should see `Application startup complete.` Leave it open.

### Window D, then Window C: pair the laptop agent (first time only)

1. In **window D** (any folder), ask the hub for a pairing code. Replace `<your HUB_API_TOKEN>` with the value in `K:\ORB-Project\.env`:

   ```powershell

   Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/devices/pair/start -Headers @{ "X-Hub-Token" = "<your HUB_API_TOKEN>" } -ContentType "application/json" -Body '{"device_type":"laptop","os":"windows"}'

   ```

   It prints a `code`. The code works **once** and expires in **5 minutes**, so use it at once.

2. In **window C**:

   ```powershell

   cd K:\ORB-Project
   .\.venv\Scripts\Activate.ps1
   python -m agent_windows.main pair --code <THE_CODE>


   python -m agent_windows.main run

   ```

   Leave it open. After the first time you only need the last line (`python -m agent_windows.main run`).
   **You should see:** `INFO:__main__:MQTT connected: Success.`

---

## 3. The easy way: the ORB web interface

1. In your browser open `http://127.0.0.1:8000/`.
2. A **Settings** window asks for your hub token. Paste the `HUB_API_TOKEN` value and click **Save token**. (It is stored only in this browser.)
3. You should see the orb, a **Connected devices** panel, and your laptop marked **ONLINE**.
4. Try these:
   - Click **Mute** on the laptop card, then **Unmute**.
   - Type `lock my laptop` in the box at the top and press Enter. (Your laptop locks, so save work first.)
   - Click the microphone and say `mute my laptop` (Chrome or Edge).
   - Click **+ Add device** to add a phone, tablet or test device.
   - Click **✋ Gestures** and show an open palm (dashboard appears) or a closed fist (it hides). The camera runs inside your browser only.

If something looks wrong, use the PowerShell steps below to see exactly what the hub says.

---

## 4. Testing with PowerShell (window D)

### Step 1: put your token in the window

Open `K:\ORB-Project\.env` in Notepad, find `HUB_API_TOKEN=...`, copy everything **after** the `=`. Then paste this in window D, replacing `<your token>` (keep the quote marks, remove the `< >`):

```powershell

$token = "<your token>"
$base  = "http://127.0.0.1:8000"
$h     = @{ "X-Hub-Token" = $token }

```

Then paste this helper. It sends one command and prints a short result:

```powershell

function Send-Cmd($id, $action, $params = '{}') {
  $body = '{"device_id":"' + $id + '","action":"' + $action + '","params":' + $params + ',"source":"api"}'
  try {
    Invoke-RestMethod -Method Post -Uri "$base/commands" -Headers $h -ContentType "application/json" -Body $body |
      Select-Object action, status, risk, error
  } catch { $_.ErrorDetails.Message }

}
```

These settings live **only in this window**. If you close it, repeat Step 1.

### Step 2: health and security

```powershell

Invoke-RestMethod "$base/health"
try { Invoke-RestMethod "$base/devices" } catch { $_.Exception.Response.StatusCode.value__ }

```

**You should see:** `status ok`, `version 0.1.0`, then `401` (the hub refuses requests without the token).

### Step 3: a virtual device and all twelve actions

A virtual device is a pretend device, so nothing real is touched.

```powershell

$v = Invoke-RestMethod -Method Post -Uri "$base/devices/virtual" -Headers $h -ContentType "application/json" -Body '{"name":"Manual Tablet","type":"tablet","os":"android"}'
$v | Select-Object id, name, type, driver
foreach ($a in "status","wake","mute","unmute","volume_up","volume_down","lock","unlock","sleep","shutdown") { Send-Cmd $v.id $a }
Send-Cmd $v.id "launch_app" '{"app":"notepad"}'
Send-Cmd $v.id "kill_app" '{"app":"notepad"}'

```

**You should see:** every row `status = acked`. The `risk` column shows `safe` for status, wake, mute, unmute and volume; `medium` for lock and sleep; `high` for unlock, shutdown, launch_app and kill_app.

### Step 4: things that must be rejected

```powershell

Send-Cmd $v.id "reboot"
Send-Cmd $v.id "volume"
Send-Cmd $v.id "launch_app"
Send-Cmd $v.id "volume_up" '{"x":1}'
Send-Cmd $v.id "unlock" '{"pin":"12"}'
Send-Cmd "no-such-id" "status"

```

**You should see these codes, in order:** `unknown_action`, `unknown_action`, `invalid_params`, `invalid_params`, `invalid_params`, `device_not_found`.

### Step 5: the bulk rule

A bulk command that is not `safe` must be confirmed.

```powershell

$b1 = '{"device_ids":["' + $v.id + '"],"action":"lock","params":{},"source":"api"}'
try { Invoke-RestMethod -Method Post -Uri "$base/commands/bulk" -Headers $h -ContentType "application/json" -Body $b1 } catch { $_.ErrorDetails.Message }
$b2 = '{"device_ids":["' + $v.id + '"],"action":"lock","params":{},"source":"api","confirm":true}'
Invoke-RestMethod -Method Post -Uri "$base/commands/bulk" -Headers $h -ContentType "application/json" -Body $b2 | ConvertTo-Json -Depth 5

```

**You should see:** first an error with `confirmation_required`, then a result block.

### Step 6: history

```powershell

Invoke-RestMethod "$base/commands?limit=5" -Headers $h | Select-Object action, status, risk, created_at

```

**You should see:** at most 5 rows, newest first.

### Step 7: live WebSocket (in the browser)

1. Open `http://127.0.0.1:8000/docs` and press **F12**, then open the **Console** tab. (If Chrome blocks pasting, type `allow pasting` and press Enter.)
2. Paste this with your token and press Enter: `ws = new WebSocket("ws://127.0.0.1:8000/ws/ui?token=<your token>"); ws.onmessage = e => console.log(e.data)`
3. In window D run `Send-Cmd $v.id "status"`.
4. **You should see** a `command_update` message appear in the console at once.

### Step 8: your real laptop

Windows A, B and C must be running.

```powershell

$devs = Invoke-RestMethod "$base/devices" -Headers $h
$devs | Select-Object id, name, driver, status, battery
$lap = @($devs | Where-Object { $_.driver -eq "windows_agent" })[0]

```

The laptop should say `online` within 30 seconds. Run these **one at a time** and watch the laptop:

```powershell

Send-Cmd $lap.id "status"
Send-Cmd $lap.id "volume_up"
Send-Cmd $lap.id "volume_down"
Send-Cmd $lap.id "mute"
Send-Cmd $lap.id "unmute"
Send-Cmd $lap.id "launch_app" '{"app":"notepad"}'

```

**You should see:** each row `acked`, volume moving about 10 points each time, and Notepad opening.
Do `lock` and `sleep` **last**, because they lock and sleep the laptop that also runs the hub. Save your work first. You unlock the laptop yourself (see section 5 for why).

### Step 9: clean up

```powershell

Invoke-RestMethod -Method Delete -Uri "$base/devices/$($v.id)" -Headers $h

```

---

## 5. Power commands: open, close, shut down, unlock

These are the **high risk** actions. They can start any program, stop programs, power a device off or unlock it. Anyone who has your hub token can use them, so keep the token secret and keep the hub on `127.0.0.1`.

### Open any program (`launch_app`)

Windows opens it the same way the **Run box (Win + R)** does, so anything you can type there works.

```powershell

Send-Cmd $lap.id "launch_app" '{"app":"chrome"}'

```

Common names (replace `chrome` above):

| To open | Type | Notes |
|---|---|---|
| Google Chrome | `chrome` | |
| Microsoft Edge | `msedge` | |
| Notepad | `notepad` | |
| Paint | `mspaint` | |
| Calculator | `calc` | |
| Snipping Tool | `snippingtool` | |
| Command Prompt | `cmd` | opens a new window |
| PowerShell | `powershell` | opens a new window |
| Task Manager | `taskmgr` | |
| Control Panel | `control` | |
| Windows Settings | `ms-settings:` | `start ms-settings:` also works |
| Bluetooth settings | `ms-settings:bluetooth` | |
| A website | `https://example.com` | opens in your default browser |
| Any file or program | `C:\Path\to\file.exe` | full path |

If Windows cannot find it, the command comes back `failed` with a "cannot find the file" message. On an Android phone use the package name, for example `com.android.chrome` (`chrome`, `youtube` and `settings` also work).

### Close a program (`kill_app`)

Use the **process name** shown on the Details tab of Task Manager. `.exe` is added for you.

```powershell

Send-Cmd $lap.id "kill_app" '{"app":"chrome"}'

```

| To close | Type |
|---|---|
| Chrome | `chrome` |
| Edge | `msedge` |
| Notepad | `notepad` |
| Paint | `mspaint` |
| Calculator (Windows 11) | `CalculatorApp` |

All windows of that program close, and unsaved work in them is lost. Critical Windows processes (such as `csrss` and `winlogon`) and ORB's own Python cannot be closed: they return `protected_process`.

### Turn the laptop off (`shutdown`)

```powershell

Send-Cmd $lap.id "shutdown"

```

The laptop shuts down after **5 seconds**. To cancel, run `shutdown /a` in any PowerShell window within those 5 seconds. Save your work first.

### Unlock (`unlock`)

- **Android phones and tablets (over ADB):** supported.

  ```powershell

  Send-Cmd $ph.id "unlock"
  Send-Cmd $ph.id "unlock" '{"pin":"1234"}'
  
  ```

  Before you try it: the phone must be paired and online (`/devices/adb/pair`), and you should test on a spare phone first, because lock screens differ between makers. The screen wakes, the lock screen is dismissed and, if you gave a PIN, the PIN is typed and Enter pressed. The PIN must be digits only, is never saved (the history shows `***`), and only **3 attempts per 5 minutes** are allowed to avoid locking the phone.
  Note that your PIN is visible in your PowerShell window and its history; use a test phone, or use the web interface prompt.

- **Windows laptops and PCs:** not possible. A normal program cannot type into the Windows lock screen, so the agent does not offer `unlock`. Unlock the laptop yourself (PIN, fingerprint or face).

---

## 6. Test the assistant (sentences)

Type these in the web interface (or say them). The orb changes to match the emotion and ORB replies.

| You say | What should happen |
|---|---|
| `lock my laptop` | Laptop locks, reply "Locking the laptop." |
| `mute the phone and tablet` | Both muted |
| `volume up on the laptop` | Volume rises |
| `open chrome on the laptop` | Chrome opens |
| `close chrome on the laptop` | ORB asks you to confirm; say `yes` and it closes |
| `shut down the laptop` | ORB asks you to confirm; say `no` and it cancels |
| `how is the battery on the phone` | Reports the phone's status and battery |
| `I am so happy today` | Orb switches to Dionysus (joy) |
| `blah blah` | "I did not understand that..." and the orb looks confused |

Spoken confirmation applies to the actions listed in `CONFIRM_ACTIONS` in `.env` (default: `shutdown,kill_app,unlock`). Leave it empty to turn confirmation off.

---

## 7. If something goes wrong

| What you see | Meaning | Fix |
|---|---|---|
| Hub window says `TypeError` or does not start | `--factory` is missing | Use the command in section 2, window B |
| `Unable to connect to the remote server` | The hub is not running | Start window B |
| `The term 'Send-Cmd' is not recognized` | Step 1 was not run in this window | Repeat Step 1 |
| `401` on every call, or the web page keeps asking for the token | Wrong or empty token | Copy the value after `=` in `.env`, without `< >` |
| The laptop stays `unknown`, or commands say `timeout` | The agent is not running or cannot reach the broker | Check windows A and C |
| `device_offline` | The agent stopped | Restart window C |
| `unsupported_capability` | That device cannot do that action (for example unlock on Windows) | Use a device that supports it |
| `adb_not_found` | `adb` is not installed or not on PATH | Install Android platform-tools, or set `ADB_PATH` in `.env` |
| `secret_key_missing` when saving a key in Settings | `HUB_SECRET_KEY` is empty | See README, then restart the hub |
| `too_many_attempts` | Too many unlock tries | Wait 5 minutes |

---

## 8. All actions at a glance

| Action | Params | Risk | Works on |
|---|---|---|---|
| status | `{}` | safe | all |
| wake | `{}` | safe | Android, virtual |
| mute / unmute | `{}` | safe | Windows, Android, virtual |
| volume_up / volume_down | `{}` | safe | Windows, Android, virtual |
| lock | `{}` | medium | Windows, Android, virtual |
| sleep | `{}` | medium | Windows, Android, virtual |
| launch_app | `{"app":"chrome"}` | **high** | Windows, Android, virtual |
| kill_app | `{"app":"chrome"}` | **high** | Windows, Android, virtual |
| shutdown | `{}` | **high** | Windows, virtual |
| unlock | `{}` or `{"pin":"1234"}` | **high** | Android, virtual |
