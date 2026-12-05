"""Windows actions for kill_app and shutdown, with the real program calls replaced."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from agent_windows import actions
from agent_windows.actions import WindowsActions, normalize_launch_target, process_image_name


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("chrome", "chrome"),
        ("  notepad  ", "notepad"),
        ("start ms-settings:", "ms-settings:"),
        ("START ms-settings:bluetooth", "ms-settings:bluetooth"),
        ("C:\\Program Files\\x.exe", "C:\\Program Files\\x.exe"),
    ],
)
def test_normalize_launch_target(raw: str, expected: str) -> None:
    assert normalize_launch_target(raw) == expected


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("chrome", "chrome.exe"), ("chrome.exe", "chrome.exe"), ("My App", "My App.exe")],
)
def test_process_image_name(raw: str, expected: str) -> None:
    assert process_image_name(raw) == expected


@pytest.mark.parametrize("raw", ["", "a/b", "a\\b", "x*", "a;b", "a" * 65, "cmd & calc"])
def test_process_image_name_rejects_bad_names(raw: str) -> None:
    with pytest.raises(ValueError, match="invalid_process_name"):
        process_image_name(raw)


class _Recorder:
    def __init__(self, returncode: int = 0, stderr: str = "") -> None:
        self.calls: list[tuple[str, list[str]]] = []
        self.returncode = returncode
        self.stderr = stderr

    def __call__(self, program: str, args: list[str]) -> subprocess.CompletedProcess[str]:
        self.calls.append((program, args))
        return subprocess.CompletedProcess([program, *args], self.returncode, "", self.stderr)


@pytest.fixture
def recorder(monkeypatch: pytest.MonkeyPatch) -> _Recorder:
    rec = _Recorder()
    monkeypatch.setattr(WindowsActions, "_run_tool", staticmethod(rec))
    return rec


def test_kill_app_runs_taskkill_without_a_shell(recorder: _Recorder) -> None:
    WindowsActions().kill_app("chrome")
    program, args = recorder.calls[0]
    assert program.lower().endswith("taskkill.exe")
    assert args == ["/IM", "chrome.exe", "/F"]


@pytest.mark.parametrize("name", ["csrss", "lsass.exe", "WININIT", "winlogon"])
def test_kill_app_refuses_critical_windows_processes(recorder: _Recorder, name: str) -> None:
    with pytest.raises(PermissionError, match="protected_process"):
        WindowsActions().kill_app(name)
    assert recorder.calls == []


def test_kill_app_refuses_to_kill_its_own_python(recorder: _Recorder) -> None:
    with pytest.raises(PermissionError, match="protected_process"):
        WindowsActions().kill_app(Path(sys.executable).name)
    assert recorder.calls == []


def test_kill_app_reports_missing_process(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(WindowsActions, "_run_tool", staticmethod(_Recorder(returncode=128)))
    with pytest.raises(RuntimeError, match="process_not_found"):
        WindowsActions().kill_app("nothing_here")


def test_kill_app_reports_other_failures(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(WindowsActions, "_run_tool", staticmethod(_Recorder(1, "Access denied")))
    with pytest.raises(RuntimeError, match="kill_failed: Access denied"):
        WindowsActions().kill_app("chrome")


def test_shutdown_uses_a_short_delay(recorder: _Recorder) -> None:
    WindowsActions().shutdown()
    program, args = recorder.calls[0]
    assert program.lower().endswith("shutdown.exe")
    assert args == ["/s", "/t", str(actions.SHUTDOWN_DELAY_SECONDS)]


def test_shutdown_failure_is_reported(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(WindowsActions, "_run_tool", staticmethod(_Recorder(1, "denied")))
    with pytest.raises(RuntimeError, match="shutdown_failed"):
        WindowsActions().shutdown()
