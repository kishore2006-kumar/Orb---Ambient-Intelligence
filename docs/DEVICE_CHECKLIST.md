# Device checklist (run by a human on real hardware)

Tick PASS or FAIL for each row and note anything odd. Run the hub first (see README).

## Windows laptop (agent)

| # | Step | Expected | Result |
|---|---|---|---|
| 1 | Call `POST /devices/pair/start`, then run `python -m agent_windows.main pair --code <CODE>` | Agent prints "Paired successfully" and no token | PASS / FAIL |
| 2 | Run `python -m agent_windows.main run` | Device shows `online` in `GET /devices` within 30 s | PASS / FAIL |
| 3 | Command `status` | `acked`, battery value present (or null on a desktop) | PASS / FAIL |
| 4 | Command `volume_up`, then `volume_down` | System volume changes by about 10 points each time | PASS / FAIL |
| 5 | Command `mute`, then `unmute` | Audio mutes and unmutes | PASS / FAIL |
| 6 | Command `launch_app` with `{"app":"notepad"}` | Notepad opens | PASS / FAIL |
| 7 | Command `launch_app` with `{"app":"not_a_real_program"}` | `failed` with a Windows 'cannot find the file' message | PASS / FAIL |
| 7a | Command `launch_app` with `chrome`, then `start ms-settings:` | Chrome and Windows Settings open | PASS / FAIL |
| 7b | Command `kill_app` with `chrome` | Chrome closes | PASS / FAIL |
| 7c | Command `kill_app` with `csrss` | `failed`, `protected_process` (nothing is killed) | PASS / FAIL |
| 8 | Command `sleep` | Laptop sleeps (note: it may hibernate if hibernation is enabled) | PASS / FAIL |
| 9 | Command `lock` | Windows lock screen appears | PASS / FAIL |
| 10a | With the PC **unmuted**, send `mute`; then with it **muted**, send `mute` again, then `unmute` | `mute` always ends muted, `unmute` always ends unmuted, whatever the starting state. The agent window shows which method was used (Windows audio API or volume-key toggle) | PASS / FAIL |
| 10b | Send `lock`, unlock the PC, then `volume_up` | Volume rises (note: it may do nothing while the screen is locked) | PASS / FAIL |
| 10 | Stop the agent | Device becomes `offline` | PASS / FAIL |

## Android phone (ADB)

Enable Developer options and Wireless debugging on the phone (Android 11 or newer).

| # | Step | Expected | Result |
|---|---|---|---|
| 11 | `POST /devices/adb/pair` with the pairing address and 6-digit code | 201 with a device | PASS / FAIL |
| 12 | Command `status` | `acked`, battery matches the phone | PASS / FAIL |
| 13 | Command `volume_up`, `volume_down` | Media volume changes | PASS / FAIL |
| 14 | Command `launch_app` with `{"app":"chrome"}` | Chrome opens | PASS / FAIL |
| 15 | Command `sleep` | Screen turns off | PASS / FAIL |
| 16 | Command `wake` | Screen turns on | PASS / FAIL |
| 17 | Command `mute` twice | Android mute is a **toggle**: the second command restores sound. Record what you observe | PASS / FAIL |
| 18 | Android: `launch_app` `{"app":"com.android.chrome"}`, then `kill_app` | Chrome opens, then stops | PASS / FAIL |
| 19 | Android: lock the screen, then `unlock` with `{}` (swipe lock) or `{"pin":"<test phone PIN>"}` | Screen wakes and unlocks. **Use a test phone; lock screens differ by maker** | PASS / FAIL |
| 20 | Laptop: `shutdown` (last test of all). Cancel within 5 seconds with `shutdown /a` if you change your mind | Laptop powers off after about 5 seconds | PASS / FAIL |
