"""PadBridge fase 1 — diagnosi HID.

Uso:
  python tools/hid_probe.py list [--all]     elenca i device HID (default: solo gamepad/joystick e Bluetooth)
  python tools/hid_probe.py watch N          stampa i report grezzi del device N, evidenziando i byte cambiati
  python tools/hid_probe.py descriptor N     salva il report descriptor del device N in docs/

Vedi PLAN.md, fase 1.
"""
import sys
import time
from datetime import datetime
from pathlib import Path

import hid

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"

# Generic Desktop (0x01): Joystick 0x04, Gamepad 0x05, Multi-axis 0x08
GAMEPAD_USAGES = {0x04, 0x05, 0x08}
BT_CLASSIC_HID = "00001124-0000-1000-8000-00805f9b34fb"
BT_LE_HOGP = "00001812-0000-1000-8000-00805f9b34fb"

RED = "\x1b[91m"
RESET = "\x1b[0m"


def bus_of(dev: dict) -> str:
    path = dev["path"].decode(errors="replace").lower()
    if BT_CLASSIC_HID in path:
        return "BT"
    if BT_LE_HOGP in path or "_dev_vid&02" in path:
        return "BLE"
    return {1: "USB", 2: "BT", 3: "I2C", 4: "SPI"}.get(dev.get("bus_type"), "?")


def is_interesting(dev: dict) -> bool:
    gamepad = dev.get("usage_page") == 0x01 and dev.get("usage") in GAMEPAD_USAGES
    return gamepad or bus_of(dev) in ("BT", "BLE")


def devices(show_all: bool) -> list[dict]:
    devs = sorted(hid.enumerate(), key=lambda d: (d["vendor_id"], d["product_id"], d["path"]))
    return devs if show_all else [d for d in devs if is_interesting(d)]


def cmd_list(show_all: bool) -> None:
    devs = devices(show_all)
    if not devs:
        print("Nessun device trovato. Prova con --all, e verifica che il controller sia acceso e connesso.")
        return
    for i, d in enumerate(devs):
        gp = " <-- GAMEPAD" if d.get("usage_page") == 0x01 and d.get("usage") in GAMEPAD_USAGES else ""
        print(
            f"[{i:2}] {bus_of(d):3} VID={d['vendor_id']:04X} PID={d['product_id']:04X} "
            f"usage={d.get('usage_page', 0):04X}:{d.get('usage', 0):04X} "
            f"'{d.get('manufacturer_string') or ''}' '{d.get('product_string') or ''}'{gp}"
        )
        print(f"      {d['path'].decode(errors='replace')}")
    print("\n'list' e 'watch' usano lo stesso filtro: aggiungi --all ad entrambi se l'indice viene da 'list --all'.")


def pick_many(args: list[str]) -> list[tuple[int, dict]]:
    show_all = "--all" in args
    idx = [a for a in args if a != "--all"]
    if not idx:
        sys.exit("Specifica l'indice del device (vedi 'list').")
    devs = devices(show_all)
    picked = []
    for a in idx:
        n = int(a)
        if not 0 <= n < len(devs):
            sys.exit(f"Indice {n} fuori range (0..{len(devs) - 1}).")
        picked.append((n, devs[n]))
    return picked


def pick(args: list[str]) -> dict:
    return pick_many(args)[0][1]


def open_dev(d: dict) -> hid.device:
    h = hid.device()
    h.open_path(d["path"])
    return h


def fmt(report: list[int], prev: list[int] | None) -> str:
    out = []
    for i, b in enumerate(report):
        s = f"{b:02X}"
        if prev is not None and (i >= len(prev) or prev[i] != b):
            s = f"{RED}{s}{RESET}"
        out.append(s)
    return " ".join(out)


def cmd_watch(args: list[str]) -> None:
    """Ascolta uno o più device insieme (es. 'watch 0 1 2' per tutte le collezioni del controller)."""
    picked = pick_many(args)
    handles = []
    for n, d in picked:
        try:
            h = open_dev(d)
        except OSError as e:
            print(f"[{n}] non apribile ({e}) — Windows potrebbe tenerlo in uso esclusivo, lo salto.")
            continue
        h.set_nonblocking(True)
        handles.append((n, d, h))
    if not handles:
        sys.exit("Nessun device apribile.")
    d0 = handles[0][1]
    DOCS.mkdir(exist_ok=True)
    log_path = DOCS / f"watch_{d0['vendor_id']:04X}_{d0['product_id']:04X}_{datetime.now():%Y%m%d_%H%M%S}.log"
    names = ", ".join(f"[{n}] usage {d.get('usage_page', 0):04X}:{d.get('usage', 0):04X}" for n, d, _ in handles)
    print(f"Ascolto {names} — premi i tasti uno alla volta. Ctrl+C per uscire.")
    print(f"Log: {log_path}\n")
    idx_header = " ".join(f"{i:02}" for i in range(32))
    print(f"           dev  {idx_header}")
    prev: dict[int, list[int]] = {}
    t0 = time.perf_counter()
    try:
        with log_path.open("w", encoding="utf-8") as log:
            while True:
                got = False
                for n, _, h in handles:
                    r = h.read(512)
                    if not r:
                        continue
                    got = True
                    if r == prev.get(n):
                        continue
                    t = time.perf_counter() - t0
                    print(f"{t:7.2f}s  [{n:2}] {fmt(r, prev.get(n))}")
                    log.write(f"{t:.3f} [{n}] " + " ".join(f"{b:02X}" for b in r) + "\n")
                    log.flush()
                    prev[n] = r
                if not got:
                    time.sleep(0.002)
    except KeyboardInterrupt:
        pass
    finally:
        for _, _, h in handles:
            h.close()


def cmd_descriptor(args: list[str]) -> None:
    d = pick(args)
    h = open_dev(d)
    try:
        if not hasattr(h, "get_report_descriptor"):
            sys.exit("Questa versione di hidapi non espone get_report_descriptor.")
        desc = bytes(h.get_report_descriptor())
    finally:
        h.close()
    DOCS.mkdir(exist_ok=True)
    out = DOCS / f"descriptor_{d['vendor_id']:04X}_{d['product_id']:04X}.bin"
    out.write_bytes(desc)
    print(f"{len(desc)} byte salvati in {out}")
    print(desc.hex(" "))


def main() -> None:
    if len(sys.argv) < 2 or sys.argv[1] not in ("list", "watch", "descriptor"):
        print(__doc__)
        return
    cmd, rest = sys.argv[1], sys.argv[2:]
    if cmd == "list":
        cmd_list("--all" in rest)
    elif cmd == "watch":
        cmd_watch(rest)
    else:
        cmd_descriptor(rest)


if __name__ == "__main__":
    main()
