"""ADB driver — Android device control via Android Debug Bridge."""

from __future__ import annotations

import re
import subprocess
import time
from dataclasses import dataclass
from typing import Any, Protocol

from hub.config import ANDROID_APP_ALIASES, Settings, get_settings
from hub.drivers.base import DeviceDriver, DriverResult

ADB_CAPABILITIES: list[str] = [
    "lock",
    "sleep",
    "wake",
    "mute",
    "unmute",
    "volume_up",
    "volume_down",
    "launch_app",
    "kill_app",
    "unlock",
    "status",
]

# Android package name, for example com.android.chrome
_PACKAGE_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z0-9_]+)+$")
# Pause between the steps of an unlock so the screen can react
_UNLOCK_STEP_DELAY = 0.6

# Address must be host:port; port must be numeric and ≤ 65535
_ADDRESS_RE = re.compile(r"^[0-9A-Za-z.\-]+:\d{2,5}$")
# Pairing code must be exactly 6 digits
_PAIRING_CODE_RE = re.compile(r"^\d{6}$")


@dataclass
class RunResult:
    """Result of running an ADB sub-process."""

    returncode: int
    stdout: str
    stderr: str


class AdbRunner(Protocol):
    """Protocol for running ADB commands (injectable for tests)."""

    def run(self, args: list[str], timeout: float) -> RunResult:
        """Run an ADB command and return the result."""
        ...


class SubprocessAdbRunner:
    """Real ADB runner using subprocess."""

    def __init__(self, adb_path: str = "adb") -> None:
        self._adb_path = adb_path

    def run(self, args: list[str], timeout: float) -> RunResult:
        try:
            result = subprocess.run(  # noqa: S603
                args,
                capture_output=True,
                text=True,
                timeout=timeout,
                shell=False,
                check=False,
            )
            return RunResult(
                returncode=result.returncode,
                stdout=result.stdout,
                stderr=result.stderr,
            )
        except subprocess.TimeoutExpired:
            return RunResult(returncode=-1, stdout="", stderr="adb_timeout")
        except FileNotFoundError:
            return RunResult(returncode=127, stdout="", stderr="adb_not_found")
        except OSError as exc:
            return RunResult(returncode=-1, stdout="", stderr=f"adb_error: {exc}"[:200])


def _validate_address(address: str) -> str | None:
    """Return None if valid, error string if invalid."""
    if not _ADDRESS_RE.match(address):
        return "invalid_address"
    # extract port and validate
    port_str = address.rsplit(":", 1)[-1]
    try:
        port = int(port_str)
    except ValueError:
        return "invalid_address"
    if port > 65535:
        return "invalid_address"
    return None


def connect_failure_reason(result: RunResult) -> str | None:
    """Return an error code if an `adb connect` / `adb pair` result means failure, else None.

    Some adb versions print "failed to connect" but still exit with code 0, so the output
    is checked as well as the exit code.
    """
    if result.stderr in ("invalid_address", "invalid_pairing_code", "adb_not_found"):
        return result.stderr
    output = result.stdout.lower()
    failed_text = ("failed to connect", "cannot connect", "unable to connect", "failed:")
    if result.returncode != 0 or any(text in output for text in failed_text):
        return "failed"
    return None


class AdbDriver(DeviceDriver):
    """Drives Android devices via ADB."""

    def __init__(self, runner: AdbRunner, settings: Settings | None = None) -> None:
        self._runner = runner
        self._settings = settings or get_settings()
        # Per-device muted state tracking (best-effort)
        self._muted: dict[str, bool] = {}
        # Replaceable in tests so unlock steps do not really wait
        self._sleep = time.sleep

    def _run(self, base: list[str], extra: list[str]) -> RunResult:
        timeout = self._settings.command_timeout_seconds
        return self._runner.run(base + extra, timeout=timeout)

    def _error_result(self, result: RunResult) -> DriverResult:
        if result.stderr == "adb_timeout":
            return DriverResult(ok=False, error="adb_timeout", state={})
        if result.stderr == "adb_not_found":
            return DriverResult(ok=False, error="adb_not_found", state={})
        truncated = result.stderr[:200]
        return DriverResult(ok=False, error=f"adb_failed: {truncated}", state={})

    def connect(self, address: str) -> RunResult:
        """Connect to an ADB device by address."""
        bad_address = _validate_address(address)
        if bad_address:
            return RunResult(returncode=-1, stdout="", stderr=bad_address)
        adb_path = self._settings.adb_path
        return self._runner.run(
            [adb_path, "connect", address],
            timeout=self._settings.command_timeout_seconds,
        )

    def pair(self, address: str, code: str) -> RunResult:
        """Pair with an ADB device using a 6-digit code."""
        bad_address = _validate_address(address)
        if bad_address:
            return RunResult(returncode=-1, stdout="", stderr=bad_address)
        if not _PAIRING_CODE_RE.match(code):
            return RunResult(returncode=-1, stdout="", stderr="invalid_pairing_code")
        adb_path = self._settings.adb_path
        return self._runner.run(
            [adb_path, "pair", address, code],
            timeout=self._settings.command_timeout_seconds,
        )

    def execute(
        self,
        device: Any,
        action: str,
        params: dict[str, Any],
    ) -> DriverResult:
        address: str = device.address or ""
        err = _validate_address(address)
        if err:
            return DriverResult(ok=False, error=err, state={})

        adb_path = self._settings.adb_path
        base = [adb_path, "-s", address]

        if action in ("lock", "sleep"):
            result = self._run(base, ["shell", "input", "keyevent", "KEYCODE_SLEEP"])
        elif action == "wake":
            result = self._run(base, ["shell", "input", "keyevent", "KEYCODE_WAKEUP"])
        elif action == "volume_up":
            result = self._run(base, ["shell", "input", "keyevent", "KEYCODE_VOLUME_UP"])
        elif action == "volume_down":
            result = self._run(base, ["shell", "input", "keyevent", "KEYCODE_VOLUME_DOWN"])
        elif action in ("mute", "unmute"):
            # Toggle key — track state best-effort
            result = self._run(base, ["shell", "input", "keyevent", "KEYCODE_VOLUME_MUTE"])
            if result.returncode == 0:
                self._muted[device.id] = action == "mute"
        elif action in ("launch_app", "kill_app"):
            name = str(params.get("app", ""))
            package = ANDROID_APP_ALIASES.get(name.lower(), name)
            if not _PACKAGE_RE.match(package):
                return DriverResult(ok=False, error="invalid_package", state={})
            if action == "launch_app":
                command = [
                    "shell",
                    "monkey",
                    "-p",
                    package,
                    "-c",
                    "android.intent.category.LAUNCHER",
                    "1",
                ]
            else:
                command = ["shell", "am", "force-stop", package]
            result = self._run(base, command)
        elif action == "unlock":
            return self._unlock(base, params)
        elif action == "status":
            result = self._run(base, ["shell", "dumpsys", "battery"])
            if result.returncode != 0:
                return self._error_result(result)
            battery = self._parse_battery(result.stdout)
            return DriverResult(ok=True, error=None, state={}, battery=battery)
        else:
            return DriverResult(ok=False, error=f"unknown_action: {action}", state={})

        if result.returncode != 0 or result.stderr == "adb_timeout":
            return self._error_result(result)

        state: dict[str, Any] = {}
        if action in ("lock", "sleep"):
            state["locked"] = True
        if action in ("mute", "unmute"):
            state["muted"] = self._muted.get(device.id, action == "mute")

        return DriverResult(ok=True, error=None, state=state, battery=None)

    def _unlock(self, base: list[str], params: dict[str, Any]) -> DriverResult:
        """Wake the screen, dismiss the lock screen and type the PIN if one was given.

        Best effort: lock screens differ between phone makers. The PIN is digits only (checked
        earlier) and is never written to any log or error message.
        """
        wake = self._run(base, ["shell", "input", "keyevent", "KEYCODE_WAKEUP"])
        if wake.returncode != 0 or wake.stderr in ("adb_timeout", "adb_not_found"):
            return self._error_result(wake)
        # Older Android versions lack this command; its failure is not fatal
        self._run(base, ["shell", "wm", "dismiss-keyguard"])
        self._sleep(_UNLOCK_STEP_DELAY)
        pin = params.get("pin")
        if pin:
            typed = self._run(base, ["shell", "input", "text", str(pin)])
            self._sleep(_UNLOCK_STEP_DELAY / 2)
            enter = self._run(base, ["shell", "input", "keyevent", "KEYCODE_ENTER"])
            if typed.returncode != 0 or enter.returncode != 0:
                return DriverResult(ok=False, error="unlock_failed", state={})
        return DriverResult(ok=True, error=None, state={"locked": False, "asleep": False})

    @staticmethod
    def _parse_battery(dumpsys_output: str) -> int | None:
        """Parse battery level from dumpsys battery output."""
        for line in dumpsys_output.splitlines():
            line = line.strip()
            if line.startswith("level:"):
                parts = line.split(":", 1)
                if len(parts) == 2:
                    try:
                        return int(parts[1].strip())
                    except ValueError:
                        return None
        return None
