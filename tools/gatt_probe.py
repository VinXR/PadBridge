"""PadBridge — GATT diagnostics (direct Bluetooth LE access, outside the HID stack).

Used to look for the buttons that never arrive over HID (Home, Back, Microphone, gamepad button).
Windows denies access to the HID service (0x1812), but the other GATT services are readable.
It uses the WinRT APIs directly because the controller, once connected, stops advertising
(bleak looks for the device with a scan and does not find it).

Usage:
  python tools/gatt_probe.py list  [ADDR]   list services and characteristics (with readable values)
  python tools/gatt_probe.py watch [ADDR]   subscribe to every notify/indicate characteristic and print the data
  python tools/gatt_probe.py atv   [ADDR]   like watch, but first introduce itself as an Android TV host
                                            (GET_CAPS on the voice service) to unlock the microphone button

ADDR (e.g. AA:BB:CC:DD:EE:FF) is optional: without it, the controller is looked up among paired devices.
"""
import asyncio
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

from winrt.windows.devices.bluetooth import BluetoothCacheMode, BluetoothLEDevice
from winrt.windows.devices.bluetooth.genericattributeprofile import (
    GattCharacteristicProperties as Props,
    GattClientCharacteristicConfigurationDescriptorValue as Cccd,
    GattCommunicationStatus,
)

CONTROLLER_NAMES = ("GC 5000", "5000GC", "HBG BLE RC")  # controller Bluetooth name (partial match)
DOCS = Path(__file__).resolve().parent.parent / "docs"

# Known names, only to make the output readable
KNOWN = {
    "00001812": "HID (protected by Windows)",
    "0000180f": "Battery",
    "0000180a": "Device Information",
    "ab5e0001": "Android TV Voice",
    "ab5e0002": "ATV Voice TX (write)",
    "ab5e0003": "ATV Voice RX (audio)",
    "ab5e0004": "ATV Voice CTL (events)",
}

PROP_NAMES = [
    (Props.READ, "read"),
    (Props.WRITE_WITHOUT_RESPONSE, "write-nr"),
    (Props.WRITE, "write"),
    (Props.NOTIFY, "notify"),
    (Props.INDICATE, "indicate"),
]


def name(uuid) -> str:
    s = str(uuid)
    return KNOWN.get(s[:8], "")


def props_str(p: int) -> str:
    return ",".join(n for flag, n in PROP_NAMES if p & flag)


def buf_bytes(buf) -> bytes:
    return bytes(memoryview(buf))


async def find_controller_address() -> str:
    """Find the paired BLE device whose name matches the controller."""
    from winrt.windows.devices.enumeration import DeviceInformation

    selector = BluetoothLEDevice.get_device_selector_from_pairing_state(True)
    for info in await DeviceInformation.find_all_async_aqs_filter(selector):
        if any(n.lower() in (info.name or "").lower() for n in CONTROLLER_NAMES):
            dev = await BluetoothLEDevice.from_id_async(info.id)
            if dev is not None:
                a = f"{dev.bluetooth_address:012X}"
                dev.close()
                return ":".join(a[i:i + 2] for i in range(0, 12, 2))
    sys.exit("Controller not found among paired Bluetooth devices: pair it or pass its address.")


async def open_device(addr: str | None) -> BluetoothLEDevice:
    if addr is None:
        addr = await find_controller_address()
        print(f"Controller found: {addr}")
    dev = await BluetoothLEDevice.from_bluetooth_address_async(int(addr.replace(":", ""), 16))
    if dev is None:
        sys.exit(f"Device {addr} not found among paired devices.")
    return dev


async def characteristics(dev: BluetoothLEDevice):
    res = await dev.get_gatt_services_async(BluetoothCacheMode.UNCACHED)
    if res.status != GattCommunicationStatus.SUCCESS:
        sys.exit(f"Reading services failed: status {res.status}")
    for svc in res.services:
        cr = await svc.get_characteristics_async(BluetoothCacheMode.UNCACHED)
        yield svc, cr.status, list(cr.characteristics) if cr.status == GattCommunicationStatus.SUCCESS else []


def addr_of(dev: BluetoothLEDevice) -> str:
    a = f"{dev.bluetooth_address:012X}"
    return ":".join(a[i:i + 2] for i in range(0, 12, 2))


async def cmd_list(addr: str | None) -> None:
    dev = await open_device(addr)
    print(f"{dev.name} ({addr_of(dev)}), connection_status={dev.connection_status}\n")
    async for svc, status, chars in characteristics(dev):
        denied = "" if status == GattCommunicationStatus.SUCCESS else f"  [access denied, status {status}]"
        print(f"SERVICE {svc.uuid}  {name(svc.uuid)}{denied}")
        for ch in chars:
            p = int(ch.characteristic_properties)
            value = ""
            if p & Props.READ:
                rr = await ch.read_value_async(BluetoothCacheMode.UNCACHED)
                if rr.status == GattCommunicationStatus.SUCCESS:
                    raw = buf_bytes(rr.value)
                    text = raw.decode("ascii") if raw and all(32 <= b < 127 for b in raw) else ""
                    value = f" = {raw.hex(' ')}" + (f"  '{text}'" if text else "")
                else:
                    value = f" (read status {rr.status})"
            print(f"  CHAR {ch.uuid} [{props_str(p)}] {name(ch.uuid)}{value}")


# Google "Voice over BLE" (Android TV Voice): host → remote commands on ab5e0002
ATV_TX, ATV_CTL = "ab5e0002", "ab5e0004"
ATV_GET_CAPS = {
    "v0.4": bytes([0x0A, 0x00, 0x04, 0x00, 0x03]),  # version 0.4, ADPCM 8k+16k codecs
    "v1.0": bytes([0x0A, 0x01, 0x00, 0x00, 0x03, 0x03]),  # version 1.0, + interaction models
}
# Remote → host messages on ab5e0004
ATV_CTL_NAMES = {
    0x00: "AUDIO_STOP",
    0x04: "AUDIO_START",
    0x08: "START_SEARCH (microphone button)",
    0x0A: "AUDIO_SYNC",
    0x0B: "CAPS_RESP",
    0x0C: "MIC_OPEN_ERROR",
}


def to_ibuffer(data: bytes):
    from winrt.windows.storage.streams import DataWriter

    w = DataWriter()
    w.write_bytes(data)
    return w.detach_buffer()


async def cmd_watch(addr: str | None, atv: bool = False) -> None:
    """Listen to every notification. With atv=True, first introduce itself as an Android TV host (GET_CAPS)."""
    dev = await open_device(addr)
    caps_seen = threading.Event()
    tx_char = None
    DOCS.mkdir(exist_ok=True)
    log_path = DOCS / f"gatt_{addr_of(dev).replace(':', '')}_{datetime.now():%Y%m%d_%H%M%S}.log"
    lock = threading.Lock()
    t0 = time.perf_counter()
    log = log_path.open("w", encoding="utf-8")
    keep = []  # keep characteristics and tokens referenced, otherwise WinRT stops notifying

    def handler_for(uuid: str):
        def on_change(_sender, args) -> None:
            data = buf_bytes(args.characteristic_value)
            line = f"{time.perf_counter() - t0:.3f} {uuid} {data.hex(' ')}"
            extra = ""
            if uuid.startswith(ATV_CTL) and data:
                extra = " → " + ATV_CTL_NAMES.get(data[0], f"unknown 0x{data[0]:02X}")
                if data[0] == 0x0B:
                    caps_seen.set()
            with lock:
                print(f"{line}  {name(uuid)}{extra}")
                log.write(line + "\n")
                log.flush()

        return on_change

    try:
        async for svc, _status, chars in characteristics(dev):
            for ch in chars:
                p = int(ch.characteristic_properties)
                if str(ch.uuid).startswith(ATV_TX):
                    tx_char = ch
                if not p & (Props.NOTIFY | Props.INDICATE):
                    continue
                mode = Cccd.NOTIFY if p & Props.NOTIFY else Cccd.INDICATE
                try:
                    st = await ch.write_client_characteristic_configuration_descriptor_async(mode)
                except OSError as e:  # e.g. Service Changed / Battery owned by Windows
                    print(f"cannot subscribe to {ch.uuid} {name(ch.uuid)} ({e.strerror or e})")
                    continue
                if st != GattCommunicationStatus.SUCCESS:
                    print(f"cannot subscribe to {ch.uuid} (status {st})")
                    continue
                token = ch.add_value_changed(handler_for(str(ch.uuid)))
                keep.append((ch, token))
                print(f"subscribed to {ch.uuid} {name(ch.uuid)}  (service {svc.uuid})")
        if not keep:
            print("No accessible notify/indicate characteristic.")
            return
        if atv:
            if tx_char is None:
                sys.exit("ATV Voice TX characteristic (ab5e0002) not found.")
            for version, cmd in ATV_GET_CAPS.items():
                print(f"\n→ GET_CAPS {version}: {cmd.hex(' ')}")
                st = await tx_char.write_value_async(to_ibuffer(cmd))
                print(f"  write: status {st}")
                for _ in range(20):
                    if caps_seen.is_set():
                        break
                    await asyncio.sleep(0.1)
                if caps_seen.is_set():
                    print(f"  the controller answered: it believes it is connected to an Android TV host ({version})")
                    break
            else:
                print("  no CAPS_RESP from the controller")
        print(f"\nLog: {log_path}\nPress buttons one at a time. Ctrl+C to quit.\n")
        while True:
            await asyncio.sleep(0.5)
    finally:
        for ch, token in keep:
            ch.remove_value_changed(token)
        log.close()
        dev.close()


def main() -> None:
    if len(sys.argv) < 2 or sys.argv[1] not in ("list", "watch", "atv"):
        print(__doc__)
        return
    cmd = sys.argv[1]
    addr = sys.argv[2] if len(sys.argv) > 2 else None
    try:
        asyncio.run(cmd_list(addr) if cmd == "list" else cmd_watch(addr, atv=cmd == "atv"))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
