"""Nokia 5000GC HID input report → Xbox 360 (XUSB) state.

Report layout (Report ID 0x04, 11 bytes as returned by hidapi) — see docs/report-map.md:
  [0] report id 0x04   [1] constant padding (0x67)   [2] hat   [3] buttons A   [4] buttons B
  [5] LX  [6] LY  [7] RX  [8] RY   [9] RT analog   [10] LT analog
"""
import math

import hid
import vgamepad as vg

VID, PID = 0x1D5A, 0x1802
REPORT_ID = 0x04
REPORT_LEN = 11

HAT, BTN_A, BTN_B = 2, 3, 4
LX, LY, RX, RY = 5, 6, 7, 8
RT_ANALOG, LT_ANALOG = 9, 10

DEADZONE = 0.15  # radial, fraction of full travel; absorbs stick slack and the nudge when clicking L3/R3

XB = vg.XUSB_BUTTON

BUTTONS_A = {
    0x01: XB.XUSB_GAMEPAD_A,
    0x02: XB.XUSB_GAMEPAD_B,
    0x08: XB.XUSB_GAMEPAD_X,
    0x10: XB.XUSB_GAMEPAD_Y,
    0x40: XB.XUSB_GAMEPAD_LEFT_SHOULDER,
    0x80: XB.XUSB_GAMEPAD_RIGHT_SHOULDER,
}
# 0x01 / 0x02 are the digital LT / RT bits: ignored, the analog bytes are used instead
VIEW_BIT, MENU_BIT = 0x04, 0x08  # the "…" and "≡" buttons
BUTTONS_B = {
    VIEW_BIT: XB.XUSB_GAMEPAD_BACK,
    MENU_BIT: XB.XUSB_GAMEPAD_START,
    0x20: XB.XUSB_GAMEPAD_LEFT_THUMB,
    0x40: XB.XUSB_GAMEPAD_RIGHT_THUMB,
}

UP, DOWN, LEFT, RIGHT = (
    XB.XUSB_GAMEPAD_DPAD_UP,
    XB.XUSB_GAMEPAD_DPAD_DOWN,
    XB.XUSB_GAMEPAD_DPAD_LEFT,
    XB.XUSB_GAMEPAD_DPAD_RIGHT,
)
# hat 0..7 = N, NE, E, SE, S, SW, W, NW; anything else (0xFF) = released
HAT_DIRS = [(UP,), (UP, RIGHT), (RIGHT,), (DOWN, RIGHT), (DOWN,), (DOWN, LEFT), (LEFT,), (UP, LEFT)]

ALL_BUTTONS = list(BUTTONS_A.values()) + list(BUTTONS_B.values()) + [UP, DOWN, LEFT, RIGHT, XB.XUSB_GAMEPAD_GUIDE]


def stick(raw_x: int, raw_y: int) -> tuple[int, int]:
    """0..255 (center 128, Y pointing down) → -32768..32767 (Y pointing up), with radial deadzone."""
    x = (raw_x - 128) / 127.0
    y = (128 - raw_y) / 127.0
    mag = math.hypot(x, y)
    if mag < DEADZONE:
        return 0, 0
    scale = min(1.0, (mag - DEADZONE) / (1.0 - DEADZONE)) / mag
    x, y = x * scale, y * scale
    return int(max(-32768, min(32767, x * 32767))), int(max(-32768, min(32767, y * 32767)))


def find_controller_path() -> bytes | None:
    """HID path of the controller's gamepad collection, or None if it is not connected."""
    for d in hid.enumerate(VID, PID):
        if d.get("usage_page") == 0x01 and d.get("usage") == 0x05:
            return d["path"]
    return None


def open_controller(path: bytes) -> hid.device:
    h = hid.device()
    h.open_path(path)
    return h


def is_input_report(r: list[int]) -> bool:
    return len(r) >= REPORT_LEN and r[0] == REPORT_ID


def apply_report(pad: vg.VX360Gamepad, r: list[int]) -> set:
    """Translate one input report into the virtual pad state and send it. Returns the pressed XUSB buttons."""
    pressed = {xb for bit, xb in BUTTONS_A.items() if r[BTN_A] & bit}
    pressed |= {xb for bit, xb in BUTTONS_B.items() if r[BTN_B] & bit}
    # The controller has no Guide button reachable from Windows: "…" + "≡" together act as Guide
    if r[BTN_B] & VIEW_BIT and r[BTN_B] & MENU_BIT:
        pressed -= {XB.XUSB_GAMEPAD_BACK, XB.XUSB_GAMEPAD_START}
        pressed.add(XB.XUSB_GAMEPAD_GUIDE)
    if r[HAT] < len(HAT_DIRS):
        pressed |= set(HAT_DIRS[r[HAT]])

    for b in ALL_BUTTONS:
        (pad.press_button if b in pressed else pad.release_button)(button=b)

    pad.left_joystick(*stick(r[LX], r[LY]))
    pad.right_joystick(*stick(r[RX], r[RY]))
    pad.left_trigger(value=r[LT_ANALOG])
    pad.right_trigger(value=r[RT_ANALOG])
    pad.update()
    return pressed


def describe(r: list[int], pressed: set) -> str:
    names = sorted(b.name.removeprefix("XUSB_GAMEPAD_") for b in pressed)
    return (f"L{stick(r[LX], r[LY])} R{stick(r[RX], r[RY])} "
            f"LT={r[LT_ANALOG]:3} RT={r[RT_ANALOG]:3} {' '.join(names)}")
