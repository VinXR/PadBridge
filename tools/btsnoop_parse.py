"""PadBridge — analisi di una cattura Bluetooth HCI (btsnoop) fatta su Android.

Serve a vedere cosa manda davvero il controller per Home/Back quando è collegato ad Android:
quali caratteristiche HID, quali Report ID, quanti byte (ipotesi: lunghezza diversa da quella dichiarata).

Uso:
  python tools/btsnoop_parse.py <btsnoop_hci.log | bugreport.zip> [--all]

  --all   stampa ogni singola notifica invece del riepilogo dei payload distinti

Se la cattura comprende il pairing (consigliato), ricostruisce anche il database GATT, i Report Reference
e il Report Map originale del servizio HID (quello che Windows non lascia leggere).
"""
import io
import struct
import sys
import zipfile
from collections import defaultdict
from pathlib import Path

ATT_CID = 0x0004
UUID16_NAMES = {
    0x1800: "Generic Access", 0x1801: "Generic Attribute", 0x180A: "Device Information",
    0x180F: "Battery", 0x1812: "HID",
    0x2803: "Characteristic", 0x2902: "CCCD", 0x2908: "Report Reference",
    0x2A4A: "HID Information", 0x2A4B: "Report Map", 0x2A4C: "HID Control Point",
    0x2A4D: "Report", 0x2A4E: "Protocol Mode", 0x2A19: "Battery Level",
}
REPORT_TYPES = {1: "Input", 2: "Output", 3: "Feature"}


def uuid_str(raw: bytes) -> str:
    if len(raw) == 2:
        u = struct.unpack("<H", raw)[0]
        return f"0x{u:04X}" + (f" {UUID16_NAMES[u]}" if u in UUID16_NAMES else "")
    h = raw[::-1].hex()
    return f"{h[:8]}-{h[8:12]}-{h[12:16]}-{h[16:20]}-{h[20:]}"


def uuid16(raw: bytes) -> int | None:
    return struct.unpack("<H", raw)[0] if len(raw) == 2 else None


def load(path: Path) -> bytes:
    if path.suffix.lower() == ".zip":
        with zipfile.ZipFile(path) as z:
            cands = [i for i in z.infolist() if "btsnoop" in i.filename.lower() and not i.filename.endswith("/")]
            if not cands:
                sys.exit("Nessun btsnoop nel bugreport: il 'Log di snoop HCI' era attivo (modalità completa)?")
            best = max(cands, key=lambda i: i.file_size)
            print(f"Uso {best.filename} ({best.file_size} byte) dal bugreport")
            data = z.read(best)
            if data[:2] == b"PK":  # alcuni produttori annidano un altro zip
                return load_inner_zip(data)
            return data
    return path.read_bytes()


def load_inner_zip(data: bytes) -> bytes:
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        best = max((i for i in z.infolist() if "btsnoop" in i.filename.lower()), key=lambda i: i.file_size)
        return z.read(best)


def records(data: bytes):
    if data[:8] != b"btsnoop\x00":
        sys.exit("Il file non è in formato btsnoop.")
    _version, datalink = struct.unpack(">II", data[8:16])
    if datalink not in (1001, 1002):
        sys.exit(f"Datalink {datalink} non supportato.")
    off = 16
    t0 = None
    while off + 24 <= len(data):
        _orig, incl, flags, _drops, ts = struct.unpack(">IIIIq", data[off:off + 24])
        pkt = data[off + 24:off + 24 + incl]
        off += 24 + incl
        t0 = ts if t0 is None else t0
        received = bool(flags & 1)
        if datalink == 1002:
            if not pkt:
                continue
            ptype, pkt = pkt[0], pkt[1:]
        else:
            ptype = 0x02 if not flags & 2 else 0x04
        yield (ts - t0) / 1e6, received, ptype, pkt


def att_pdus(data: bytes):
    """Ricompone ACL → L2CAP e restituisce (t, received, conn, att_pdu) per il canale ATT."""
    partial: dict[tuple[int, bool], bytearray] = {}
    expected: dict[tuple[int, bool], int] = {}
    for t, rx, ptype, pkt in records(data):
        if ptype != 0x02 or len(pkt) < 4:
            continue
        hdr, length = struct.unpack("<HH", pkt[:4])
        conn, pb = hdr & 0x0FFF, (hdr >> 12) & 0x3
        payload = pkt[4:4 + length]
        key = (conn, rx)
        if pb in (0b00, 0b10):  # inizio di un pacchetto L2CAP
            if len(payload) < 4:
                continue
            l2_len = struct.unpack("<H", payload[:2])[0]
            partial[key] = bytearray(payload)
            expected[key] = l2_len + 4
        elif pb == 0b01 and key in partial:  # continuazione
            partial[key] += payload
        else:
            continue
        buf = partial[key]
        if len(buf) >= expected[key]:
            l2_len, cid = struct.unpack("<HH", buf[:4])
            if cid == ATT_CID:
                yield t, rx, conn, bytes(buf[4:4 + l2_len])
            del partial[key], expected[key]


def analyze(data: bytes, show_all: bool) -> None:
    chars: dict[int, str] = {}  # value handle → uuid
    char_uuid16: dict[int, int | None] = {}
    desc_uuid16: dict[int, int | None] = {}
    services: list[tuple[int, int, str]] = []
    values: dict[int, bytearray] = {}  # letture (Read + Read Blob)
    pending: dict[tuple[int, bool], tuple[int, int, int]] = {}  # richiesta in attesa: (opcode, handle, offset)
    notifs: list[tuple[float, int, int, bytes]] = []

    for t, rx, conn, pdu in att_pdus(data):
        op = pdu[0]
        req_key = (conn, not rx)  # la risposta viaggia nel verso opposto alla richiesta
        if op == 0x0A and len(pdu) >= 3:  # Read Request
            pending[(conn, rx)] = (op, struct.unpack("<H", pdu[1:3])[0], 0)
        elif op == 0x0C and len(pdu) >= 5:  # Read Blob Request
            h, o = struct.unpack("<HH", pdu[1:5])
            pending[(conn, rx)] = (op, h, o)
        elif op in (0x0B, 0x0D) and req_key in pending:  # Read / Read Blob Response
            _, h, o = pending.pop(req_key)
            v = values.setdefault(h, bytearray())
            del v[o:]
            v += pdu[1:]
        elif op == 0x11 and len(pdu) >= 2:  # Read By Group Type Response (servizi)
            n = pdu[1]
            for i in range(2, len(pdu) - n + 1, n):
                s, e = struct.unpack("<HH", pdu[i:i + 4])
                services.append((s, e, uuid_str(pdu[i + 4:i + n])))
        elif op == 0x09 and len(pdu) >= 2:  # Read By Type Response (dichiarazioni caratteristiche)
            n = pdu[1]
            if n in (7, 21):
                for i in range(2, len(pdu) - n + 1, n):
                    vh = struct.unpack("<H", pdu[i + 3:i + 5])[0]
                    raw = pdu[i + 5:i + n]
                    chars[vh], char_uuid16[vh] = uuid_str(raw), uuid16(raw)
        elif op == 0x05 and len(pdu) >= 2:  # Find Information Response (descrittori)
            step = 4 if pdu[1] == 1 else 18
            for i in range(2, len(pdu) - step + 1, step):
                h = struct.unpack("<H", pdu[i:i + 2])[0]
                desc_uuid16[h] = uuid16(pdu[i + 2:i + step])
        elif op in (0x1B, 0x1D) and len(pdu) >= 3 and rx:  # Notification / Indication dal controller
            notifs.append((t, conn, struct.unpack("<H", pdu[1:3])[0], pdu[3:]))

    # Report Reference: descrittore 0x2908 subito dopo la caratteristica Report a cui appartiene
    report_ref: dict[int, tuple[int, int]] = {}
    for dh, du in desc_uuid16.items():
        if du == 0x2908 and dh in values and len(values[dh]) >= 2:
            owner = max((vh for vh in chars if vh < dh), default=None)
            if owner is not None:
                report_ref[owner] = (values[dh][0], values[dh][1])

    def label(h: int) -> str:
        s = chars.get(h, f"handle 0x{h:04X}")
        if h in report_ref:
            rid, rtype = report_ref[h]
            s += f" [Report ID {rid:#04x} {REPORT_TYPES.get(rtype, rtype)}]"
        return s

    if services:
        print("\n== Servizi")
        for s, e, u in services:
            print(f"  0x{s:04X}-0x{e:04X} {u}")
    if chars:
        print("\n== Caratteristiche (value handle)")
        for vh in sorted(chars):
            print(f"  0x{vh:04X} {label(vh)}")
    for vh, u in char_uuid16.items():
        if u == 0x2A4B and vh in values:
            rm = bytes(values[vh])
            print(f"\n== Report Map originale (0x{vh:04X}, {len(rm)} byte)\n  {rm.hex(' ')}")

    print(f"\n== Notifiche dal controller: {len(notifs)}")
    if show_all:
        for t, conn, h, v in notifs:
            print(f"  {t:9.3f}s conn {conn:#05x} {label(h)}: ({len(v)} B) {v.hex(' ')}")
        return
    by_handle: dict[int, dict[bytes, list[float]]] = defaultdict(dict)
    for t, _conn, h, v in notifs:
        by_handle[h].setdefault(v, []).append(t)
    for h in sorted(by_handle):
        lens = sorted({len(v) for v in by_handle[h]})
        print(f"\n  {label(h)} — {sum(len(x) for x in by_handle[h].values())} notifiche, lunghezze {lens} byte")
        for v, ts in sorted(by_handle[h].items(), key=lambda kv: kv[1][0])[:40]:
            print(f"    x{len(ts):<4} prima a {ts[0]:9.3f}s  ({len(v)} B) {v.hex(' ')}")
        if len(by_handle[h]) > 40:
            print(f"    … altri {len(by_handle[h]) - 40} payload distinti (usa --all)")


def main() -> None:
    args = [a for a in sys.argv[1:] if a != "--all"]
    if not args:
        print(__doc__)
        return
    analyze(load(Path(args[0])), "--all" in sys.argv)


if __name__ == "__main__":
    main()
