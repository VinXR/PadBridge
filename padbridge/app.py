"""Entry point: single instance, ViGEmBus check, then tray (default) or console (--debug)."""
import ctypes
import sys
import webbrowser

from padbridge import APP_NAME, __version__

VIGEMBUS_URL = "https://github.com/nefarius/ViGEmBus/releases/latest"
MUTEX_NAME = "Local\\PadBridge-single-instance"
ERROR_ALREADY_EXISTS = 183
MB_OK, MB_YESNO, MB_ICONERROR, MB_ICONINFO, IDYES = 0x0, 0x4, 0x10, 0x40, 6


def message_box(text: str, flags: int) -> int:
    return ctypes.windll.user32.MessageBoxW(None, text, APP_NAME, flags)


def acquire_single_instance():
    kernel32 = ctypes.windll.kernel32
    kernel32.CreateMutexW.restype = ctypes.c_void_p
    handle = kernel32.CreateMutexW(None, False, MUTEX_NAME)
    if kernel32.GetLastError() == ERROR_ALREADY_EXISTS:
        return None
    return handle  # keep a reference for the lifetime of the process


def vigembus_available() -> bool:
    try:
        import vgamepad  # noqa: F401  (connects to ViGEmBus on import)
    except RuntimeError:  # VIGEM_ERROR_BUS_NOT_FOUND and similar
        return False
    return True


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    debug = "--debug" in argv

    mutex = acquire_single_instance()
    if mutex is None:
        message_box(f"{APP_NAME} is already running (see the icon in the system tray).", MB_OK | MB_ICONINFO)
        return 1

    if not vigembus_available():
        answer = message_box(
            "The ViGEmBus driver is not installed. PadBridge needs it to create the virtual Xbox controller.\n\n"
            "Open the ViGEmBus download page now?", MB_YESNO | MB_ICONERROR)
        if answer == IDYES:
            webbrowser.open(VIGEMBUS_URL)
        return 2

    if debug:
        from padbridge.bridge import Bridge

        print(f"{APP_NAME} {__version__} (console mode) — Ctrl+C to quit", flush=True)
        bridge = Bridge(debug=True)
        bridge.start()
        try:
            while bridge.is_alive():
                bridge.join(timeout=0.5)
        except KeyboardInterrupt:
            bridge.stop()
            bridge.join(timeout=3)
        return 0

    from padbridge.tray import run_tray

    run_tray()
    return 0
