"""Bridge loop: waits for the controller, mirrors it on a virtual Xbox 360 pad, reconnects automatically."""
import threading
import time
from enum import Enum
from typing import Callable

import hid
import vgamepad as vg

from padbridge import controller

RETRY_SECONDS = 2.0
PRESENCE_CHECK_SECONDS = 2.0
READ_TIMEOUT_MS = 250


class State(Enum):
    WAITING = "Waiting for the controller…"
    CONNECTED = "Controller connected"
    STOPPED = "Stopped"


class Bridge(threading.Thread):
    def __init__(self, on_state: Callable[[State], None] | None = None, debug: bool = False):
        super().__init__(name="PadBridge", daemon=True)
        self._on_state = on_state or (lambda _s: None)
        self._debug = debug
        self._stop = threading.Event()
        self.state = State.STOPPED

    def stop(self) -> None:
        self._stop.set()

    def _set_state(self, state: State) -> None:
        if state != self.state:
            self.state = state
            if self._debug:
                print(f"[{time.strftime('%H:%M:%S')}] {state.value}", flush=True)
            self._on_state(state)

    def run(self) -> None:
        while not self._stop.is_set():
            path = controller.find_controller_path()
            if path is None:
                self._set_state(State.WAITING)
                self._stop.wait(RETRY_SECONDS)
                continue
            try:
                self._serve(path)
            except OSError:
                pass  # disconnected or not openable yet: wait and retry
            if not self._stop.is_set():
                self._set_state(State.WAITING)
                self._stop.wait(RETRY_SECONDS)
        self._set_state(State.STOPPED)

    def _serve(self, path: bytes) -> None:
        h = controller.open_controller(path)
        pad = vg.VX360Gamepad()
        self._set_state(State.CONNECTED)
        next_check = time.monotonic() + PRESENCE_CHECK_SECONDS
        try:
            while not self._stop.is_set():
                r = h.read(64, timeout_ms=READ_TIMEOUT_MS)  # raises OSError when the device goes away
                if r and controller.is_input_report(r):
                    pressed = controller.apply_report(pad, r)
                    if self._debug:
                        print(controller.describe(r, pressed), flush=True)
                if time.monotonic() >= next_check:
                    # A Bluetooth LE controller can switch off without a read error: check it is still enumerated
                    if path not in (d["path"] for d in hid.enumerate(controller.VID, controller.PID)):
                        return
                    next_check = time.monotonic() + PRESENCE_CHECK_SECONDS
        finally:
            pad.reset()
            pad.update()
            del pad  # removes the virtual controller from ViGEmBus
            h.close()
