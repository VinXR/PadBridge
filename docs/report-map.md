# Nokia GC 5000 — HID report map and findings

Device: Bluetooth LE, Realtek `HBG_BLE_RC`, VID `1D5A` PID `1802`, gamepad collection `Col03` (usage 01:05).
Raw descriptor as Windows exposes it: `descriptor_1D5A_1802.bin` (113 bytes).

## Why joy.cpl does not see it
Every axis is declared with `Logical Maximum = 25 FF`, which is **−1** as a signed 1-byte value
(`26 FF 00` would have meant 255). A logical range of 0..−1 is invalid, so DirectInput/joy.cpl reject the
device, while Chrome is more tolerant and reads the bytes anyway.
The physical collections of the sticks also use usage `00` (Undefined).

## Gamepad input report, Report ID 0x04 (11 bytes as read by hidapi)

| Byte | Field | Values |
|------|-------|--------|
| 0 | Report ID | `04` |
| 1 | Padding | always `67` (8 constant bits declared in the original Report Map) |
| 2 | Hat (d-pad) | `FF` released, `00`=up `02`=right `04`=down `06`=left (odd values = diagonals) |
| 3 | Buttons | `01`=A `02`=B `08`=X `10`=Y `40`=LB `80`=RB |
| 4 | Buttons | `01`=LT `02`=RT `04`=`…` (Select) `08`=`≡` (Start) `20`=L3 `40`=R3 |
| 5, 6 | Left stick X, Y | center `80` |
| 7, 8 | Right stick X, Y | center `80` |
| 9 | RT analog | `00`–`FF` (Simulation page 0x02/0xC4, Accelerator) |
| 10 | LT analog | `00`–`FF` (Simulation page 0x02/0xC5, Brake) |

This is the standard Android button layout (A, B, C, X, Y, Z, L1, R1, L2, R2, Select, Start, Mode, L3, R3).
- LT/RT send both a digital bit and an analog value: PadBridge uses the analog one.
- Pressing L3/R3 moves the stick by about 10/128 (physical wobble), so a deadzone is needed.

## Other collections over Bluetooth
- `[0]` Consumer Control, Report ID `02`: array of 2 × 16-bit usages, range 0x000–0x29C
  (includes AC Search 0x221, AC Home 0x223, AC Back 0x224).
- `[1]` Vendor FF00, Report ID `1E`: 255 bytes (probably legacy voice audio). No reports seen.
- No collection declares output or feature reports, so the vibration motor cannot be driven from Windows.

## Home, Back and the gamepad button — root cause (HCI capture on Android)
On a stock Android phone (no Nokia app installed) Home and Back work, so the controller does send them.
A btsnoop capture shows why Windows loses them. The original Report Map (150 bytes, handle `0x0037`)
declares Consumer Report ID `02` as 2 usages × 16 bits = **4 bytes**, but the controller sends **2**:

| Button | Report ID 02 | Consumer usage |
|--------|--------------|----------------|
| Home | `23 02` | 0x0223 AC Home |
| Back | `24 02` | 0x0224 AC Back |
| Gamepad | `63 00` | 0x0063 (VCR/TV) |
| release | `00 00` | — |

Android pads short reports and accepts them; the Windows HID driver drops any report whose length differs
from the declared one. This cannot be worked around from user mode, because Windows denies access to the
HID GATT service (0x1812). It would take a separate BLE stack (a dedicated USB Bluetooth dongle + Bumble)
or a filter driver.

The original Report Map also shows:
- the gamepad report (ID 04) starts with 8 constant padding bits (the `67` byte above);
- the HID service exposes Report ID 04 Output/Feature and Report ID 01 Input/Output characteristics that
  are not described in the Report Map.

### ETW tracing (Microsoft-Windows-BTH-BTHPORT {8A1F9517-3A8C-4A9E-A018-4F17A200F277})
- A real-time session works without admin rights and records the HCI packets.
- Windows **zeroes HID payloads** in the trace (also as admin): gamepad reports (handle `0x0029`) show up
  as `00 00 00 00 00` even while moving the sticks.
- An event on handle `0x0047` tells *when* Home/Back/gamepad was pressed and released, but not *which* one.
  With a forced flush every 10 ms (`tools/etw_probe.py`) the delay is 12–24 ms.
- The microphone button also produces a 0–1 ms pulse on `0x0047`, together with `08` on `0x0070`
  (ATV Voice CTL, not HID, so its values are not masked).

## Microphone button — Android TV Voice handshake
The controller implements Google's "Voice over BLE" service (`ab5e0001`), which Windows leaves accessible.
- The host writes `GET_CAPS` v0.4 `0A 00 04 00 03` to `ab5e0002`; the controller answers on `ab5e0004` with
  `0B 00 04 00 02 00 86 00 14` (CAPS_RESP: v0.4, ADPCM 16 kHz, 134 bytes/frame, 20 bytes/packet).
- From then on every press of the microphone button sends `08` (START_SEARCH) on `ab5e0004`.
  There is no release event, so the button can only be used as a tap.
- If the host does not reply with MIC_OPEN, `0C 0F 02` (MIC_OPEN_ERROR) arrives after about 3 s. It is harmless.
- Home, Back and the gamepad button stay silent on every GATT channel, with or without the handshake.

## Button combinations from the manual
Mic 4 s = power on, Mic 10 s = reset, Back + Home 3 s = pairing mode.

## USB connection
Over a USB cable the controller shows up as a composite device with the same VID/PID:
keyboard, Consumer Control, gamepad, mouse and a 64-byte vendor channel.
- The gamepad uses Report ID `06` with the same invalid `25 FF` axis ranges.
- The Consumer collection uses Report ID `03` with a single 16-bit usage, matching what the controller sends,
  so Home/Back should reach Windows over USB (not tested).
- No rumble output is declared over USB either. The vendor channel (and the Realtek `d0ff` GATT service over
  Bluetooth) is undocumented and likely used for configuration/firmware updates: do not write to it blindly.
