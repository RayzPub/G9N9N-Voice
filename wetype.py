"""Observe only WeType capture sessions on VB-CABLE. No keyboard hooks."""

import ctypes
import logging
import os
import threading
import time
from pathlib import Path

active = threading.Event()
ready = threading.Event()


def cable_manager():
    from pycaw.pycaw import AudioUtilities

    return next(
        d
        for d in AudioUtilities.GetAllDevices()
        if (d.FriendlyName or "").startswith("CABLE Output (VB-Audio Virtual")
        and d.state.value == 1
    ).AudioSessionManager


def capturing(manager):
    import psutil
    from pycaw.pycaw import IAudioSessionControl2

    enum = manager.GetSessionEnumerator()
    for i in range(enum.GetCount()):
        ctl = enum.GetSession(i)
        if ctl.GetState() != 1:
            continue
        pid = ctl.QueryInterface(IAudioSessionControl2).GetProcessId()
        if not pid:
            continue
        try:
            path = Path(psutil.Process(pid).exe())
            if path.name.lower().startswith("wetype_") and path.is_relative_to(
                Path(os.environ["ProgramFiles"]) / "Tencent" / "WeType"
            ):
                return True
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    return False


def monitor(stop):
    ctypes.windll.ole32.CoInitializeEx(None, 2)
    try:
        while not stop.is_set():
            try:
                m = cable_manager()
                logging.info("WeType: hold Ctrl+Win, toggle Ctrl+Win+Shift")
                logging.info("WeType monitor ready")
                while not stop.is_set():
                    state = capturing(m)
                    if state != active.is_set():
                        logging.info("WeType capture=%s", state)
                        if state:
                            active.set()
                        else:
                            active.clear()
                    ready.set()
                    stop.wait(0.075)
            except Exception:
                ready.clear()
                logging.exception("WeType monitor")
                stop.wait(3)
    finally:
        ctypes.windll.ole32.CoUninitialize()


def emit_key(u, k, up):
    flags = (1 if k == 0x5B else 0) | (2 if up else 0)
    u.keybd_event(k, u.MapVirtualKeyW(k, 0), flags, 0)


# Modifier-only WeType shortcuts. Release only keys sent by this instance.
class Keys:
    def __init__(self):
        self.down = []
        self.owned = False
        self.seen = False
        self.ignore_until = 0

    def chord(self, hold):
        u = ctypes.windll.user32
        if any(u.GetAsyncKeyState(k) & 0x8000 for k in (16, 17, 18, 91, 92)):
            logging.info("WeType shortcut skipped: physical modifier active")
            return False
        keys = (0xA2, 0x5B) if hold else (0xA2, 0x5B, 0xA0)
        for k in keys:
            emit_key(u, k, False)
            self.down.append(k)
        if not hold:
            time.sleep(0.045)
            self.release()
        return True

    def release(self):
        u = ctypes.windll.user32
        while self.down:
            k = self.down.pop()
            emit_key(u, k, True)

    def begin(self, held):
        if not ready.is_set() or active.is_set() or self.owned:
            return
        if self.chord(held):
            self.owned = True
            self.seen = False
            logging.info("WeType shortcut %s", "hold" if held else "toggle")

    def finish(self):
        if not self.owned:
            return
        if self.down:
            self.release()
        elif active.is_set() and ready.is_set():
            self.chord(False)
        self.owned = self.seen = False
        self.ignore_until = time.monotonic() + 0.55
        logging.info("WeType shortcut finished")
