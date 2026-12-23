"""The extension's side of the brain without a browser: its port, and its version."""

import json
import os
import socket
import time
from types import SimpleNamespace

import pytest

from sentientmilk_framework import __version__, browser, desktops, extension
from sentientmilk_framework.toolkits import ToolError


def test_the_extension_is_sentientmilk_s_version():  # it reloads itself when SentientMilk is newer than it
    assert json.loads((extension.FOLDER / "manifest.json").read_text(encoding="utf-8"))["version"] == __version__


def test_a_taken_port_is_tried_again_until_it_is_free(tmp_path, monkeypatch):
    monkeypatch.setattr(extension, "RETRY", 0.2)
    holder = socket.socket()
    holder.bind(("127.0.0.1", 0))
    holder.listen()
    port = holder.getsockname()[1]
    bridge = extension.Bridge(SimpleNamespace(folder=tmp_path), port)
    try:
        bridge.start()
        assert "is taken by another program" in bridge.error and bridge.code() == ""
        holder.close()
        deadline = time.monotonic() + 10
        while bridge.port is None:
            assert time.monotonic() < deadline, "it never listened"
            time.sleep(0.05)
        assert bridge.port == port and not bridge.error and bridge.code().startswith(f"{port}-")
        assert json.loads((tmp_path / "extension.json").read_text(encoding="utf-8"))["token"] == bridge.token
    finally:
        bridge.close()
        holder.close()


def chrome_profiles(folder, last, entries):
    """Chrome's own files: ``entries`` (profile: the extension's entry there, or None)."""
    data = folder / "Google" / "Chrome" / "User Data"
    for name, entry in entries.items():
        (data / name).mkdir(parents=True, exist_ok=True)
        (data / name / "Secure Preferences").write_text(json.dumps(
            {"extensions": {"settings": {extension.EXTENSION_ID: entry} if entry is not None else {}}}), encoding="utf-8")
    (data / "Local State").write_text(json.dumps({"profile": {
        "last_used": last, "info_cache": {name: {"active_time": at} for at, name in enumerate(entries)}}}), encoding="utf-8")


@pytest.mark.skipif(os.name != "nt", reason="Windows' folders")
def test_chrome_opens_in_the_profile_that_has_the_extension(tmp_path, monkeypatch):
    """The extension was in one profile and the user last used another: her page opened there, "blocked by Chrome",
    twice, and she waited 30 s for each (2026-12-23)."""
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    having = lambda: browser.profiles_with_extension(r"C:\Chrome\chrome.exe")  # noqa: E731
    assert having() is None  # no such files: it opens as Chrome likes
    chrome_profiles(tmp_path, "Profile 1", {"Default": {"location": 4}, "Profile 1": None})
    assert having() == ["Default"]
    chrome_profiles(tmp_path, "Profile 1", {"Default": {"location": 4}, "Profile 1": {"location": 4}})
    assert having() == ["Profile 1", "Default"]
    assert browser.profiles_with_extension(r"C:\Other\brave.exe") is None

    opened = []
    monkeypatch.setattr(desktops, "start", lambda args, **kw: opened.append(args))
    monkeypatch.setattr(browser, "CONNECT_WAIT", 0.1)
    monkeypatch.setattr(browser, "find_browser", lambda configured="": r"C:\Chrome\chrome.exe")
    config = SimpleNamespace(values=lambda: {"browser_command": "", "browser_extension_port": 0})
    hers = browser.Browser(SimpleNamespace(home=tmp_path, config=config))
    hers.bridge.start()
    try:
        with pytest.raises(ToolError, match="did not connect"):
            hers._reach()
        assert opened == [[r"C:\Chrome\chrome.exe", "--profile-directory=Profile 1", hers.bridge.connect_url()]]
        for entry in (None, {"disable_reasons": [1]}):  # in none, or turned off: nothing to wait for
            chrome_profiles(tmp_path, "Default", {"Default": entry, "Profile 1": None})
            with pytest.raises(ToolError, match="none of its profiles"):
                hers._reach()
        assert len(opened) == 1
    finally:
        hers.bridge.close()
