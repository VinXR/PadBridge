# PadBridge

**Unofficial Windows bridge for the Nokia 5000GC (Nokia GC 5000) Bluetooth game controller.**
It makes the controller show up as a standard **Xbox 360 controller**, so it works in games, Steam and
anything that supports XInput.

## Why this exists

The Nokia 5000GC pairs with Windows over Bluetooth LE, but it never shows up as a usable gamepad: it is
missing from *Set up USB game controllers* (`joy.cpl`) and games ignore it. Browser gamepad testers still
detect it as an "Unknown Gamepad".

The cause is the controller's firmware. Its HID report descriptor declares every axis with
`Logical Maximum = 0xFF` encoded as a *signed* byte, which means −1 instead of 255. That makes the range
invalid, and DirectInput rejects the device. PadBridge reads the raw reports itself and forwards them to a
virtual Xbox 360 controller created with the [ViGEmBus](https://github.com/nefarius/ViGEmBus) driver.

## Features

- All gamepad inputs work: sticks (with deadzone), analog triggers, d-pad, A/B/X/Y, LB/RB, L3/R3, View, Menu.
- **Guide** button: press `…` + `≡` together.
- Automatic reconnection: switch the controller off and on and PadBridge picks it up again.
- Runs in the system tray. The icon is green when connected and grey while waiting. Optional **Start with Windows**.
- Single portable `.exe`, no Python needed.

## Requirements

- Windows 10 or 11 (64-bit) with Bluetooth LE
- The **ViGEmBus** driver: download and install the latest release from
  [github.com/nefarius/ViGEmBus/releases](https://github.com/nefarius/ViGEmBus/releases)

## Installation

1. Install **ViGEmBus** and reboot if the installer asks you to.
2. Pair the controller with Windows: switch it on (hold the microphone button for 4 s), enter pairing mode
   (hold **Back + Home** for 3 s), then open *Settings → Bluetooth & devices → Add device → Bluetooth* and
   pick **Nokia GC 5000**.
3. Download `PadBridge.exe` from the [Releases](../../releases) page and run it.
   Windows SmartScreen may warn you because the exe is not code-signed. Choose *More info → Run anyway*.
4. A gamepad icon appears in the system tray. When it turns green, Windows sees an
   *Xbox 360 Controller for Windows*. You can check it in `joy.cpl`.

Right-click the tray icon to enable **Start with Windows** or to **Quit**.

## Button mapping

| Nokia 5000GC | Xbox 360 |
|---|---|
| A, B, X, Y | A, B, X, Y |
| LB, RB | LB, RB |
| LT, RT (analog) | LT, RT |
| Left / right stick, L3 / R3 | Left / right stick, LS / RS |
| D-pad | D-pad |
| `…` | View (Back) |
| `≡` | Menu (Start) |
| `…` + `≡` together | Guide |

## Known limitations

**Home, Back, the gamepad-icon button and the microphone button are not available on Windows.**
The controller sends Home, Back and the gamepad-icon button as HID *Consumer* reports of 2 bytes, while its
own descriptor declares 4 bytes. Android pads the short reports and accepts them, but Windows silently drops
them inside its HID driver, before any application can read them. The microphone button only reports
through the Android TV voice service, as a momentary event without press/release.

Recovering them would need either a separate USB Bluetooth adapter driven by a user-space Bluetooth stack,
or a signed filter driver. Both are outside the scope of this release. The full investigation, including
packet captures and descriptor dumps, is in [`docs/report-map.md`](docs/report-map.md) (in Italian).

## Troubleshooting

- **The icon stays grey**: the controller is off or not paired. Check *Settings → Bluetooth & devices*.
  The controller must show as *Connected*.
- **"The ViGEmBus driver is not installed"**: install ViGEmBus (see Requirements) and start PadBridge again.
- **"PadBridge is already running"**: only one instance can run. Look for the icon in the tray
  (it may be in the hidden-icons area).
- **A game sees two controllers**: some apps, such as Chrome, also read the raw controller. Most games only
  use the virtual Xbox controller.

## Running from source

Python 3.10+ is required (tested with 3.14).

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
.\.venv\Scripts\python -m padbridge            # tray mode
.\.venv\Scripts\python -m padbridge --debug    # console mode, prints the state sent to the virtual pad
```

Build the exe (output in `dist\PadBridge.exe`):

```powershell
.\build.ps1
```

## Research tools

The `tools/` folder contains the scripts used to reverse-engineer the controller (comments in Italian):

| Script | Purpose |
|---|---|
| `hid_probe.py` | List HID collections and dump raw reports / descriptors |
| `gatt_probe.py` | Read the non-HID GATT services over WinRT, including the Android TV voice handshake |
| `btsnoop_parse.py` | Parse an Android Bluetooth HCI snoop log (GATT database, report map, notifications) |
| `etw_probe.py` | Watch Windows' Bluetooth ETW trace in real time |

`gatt_probe.py` needs the extra packages in `requirements-tools.txt`.

## Credits

- [ViGEmBus / ViGEmClient](https://github.com/nefarius/ViGEmBus) by Nefarius Software Solutions: virtual gamepad driver
- [vgamepad](https://github.com/yannbouteiller/vgamepad): Python bindings for ViGEmClient
- [hidapi / cython-hidapi](https://github.com/trezor/cython-hidapi): HID access
- [pystray](https://github.com/moses-palmer/pystray) and [Pillow](https://python-pillow.org/): tray icon

The release exe bundles these libraries. Each one keeps its own license.

## License

[MIT](LICENSE)

---

*Disclaimer: This is an unofficial, community-driven project and is not affiliated with, endorsed by, or
associated with Nokia or HMD Global. "Nokia" is a trademark of its respective owner and is used here only to
identify the compatible hardware.*
