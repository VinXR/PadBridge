"""System tray icon: connection status, "Start with Windows", Quit."""
import sys
import winreg
from pathlib import Path

import pystray
from PIL import Image, ImageDraw

from padbridge import APP_NAME, __version__
from padbridge.bridge import Bridge, State

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
COLORS = {State.CONNECTED: (46, 160, 67), State.WAITING: (128, 128, 128), State.STOPPED: (128, 128, 128)}


def make_icon(color: tuple[int, int, int], size: int = 64) -> Image.Image:
    """A simple gamepad silhouette on a colored disc."""
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.ellipse((0, 0, size - 1, size - 1), fill=color)
    s = size / 64
    white = (255, 255, 255)
    d.rounded_rectangle((12 * s, 22 * s, 52 * s, 42 * s), radius=9 * s, fill=white)  # body
    d.ellipse((10 * s, 30 * s, 26 * s, 50 * s), fill=white)  # left grip
    d.ellipse((38 * s, 30 * s, 54 * s, 50 * s), fill=white)  # right grip
    d.rectangle((19 * s, 29 * s, 21 * s, 37 * s), fill=color)  # d-pad
    d.rectangle((16 * s, 32 * s, 24 * s, 34 * s), fill=color)
    d.ellipse((40 * s, 27 * s, 44 * s, 31 * s), fill=color)  # face buttons
    d.ellipse((44 * s, 32 * s, 48 * s, 36 * s), fill=color)
    return img


def startup_command() -> str:
    if getattr(sys, "frozen", False):  # PyInstaller exe
        return f'"{sys.executable}"'
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    launcher = Path(__file__).resolve().parent.parent / "PadBridge.pyw"
    return f'"{pythonw}" "{launcher}"'


def startup_enabled() -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            winreg.QueryValueEx(k, APP_NAME)
            return True
    except FileNotFoundError:
        return False


def set_startup(enabled: bool) -> None:
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
        if enabled:
            winreg.SetValueEx(k, APP_NAME, 0, winreg.REG_SZ, startup_command())
        else:
            try:
                winreg.DeleteValue(k, APP_NAME)
            except FileNotFoundError:
                pass


def run_tray() -> None:
    icons = {state: make_icon(color) for state, color in COLORS.items()}
    icon = pystray.Icon(APP_NAME, icons[State.WAITING], f"{APP_NAME} — {State.WAITING.value}")

    def on_state(state: State) -> None:
        icon.icon = icons[state]
        icon.title = f"{APP_NAME} — {state.value}"
        icon.update_menu()

    bridge = Bridge(on_state=on_state)

    def toggle_startup(_icon, _item) -> None:
        set_startup(not startup_enabled())

    def quit_app(_icon, _item) -> None:
        bridge.stop()
        bridge.join(timeout=3)
        icon.stop()

    icon.menu = pystray.Menu(
        pystray.MenuItem(lambda _item: f"{APP_NAME} {__version__} — {bridge.state.value}", None, enabled=False),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Start with Windows", toggle_startup, checked=lambda _item: startup_enabled()),
        pystray.MenuItem("Quit", quit_app),
    )

    def setup(ic: pystray.Icon) -> None:
        ic.visible = True
        bridge.start()

    icon.run(setup=setup)
