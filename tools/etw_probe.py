"""PadBridge — sonda ETW in tempo reale per Home/Back/tasto gamepad.

Windows scarta i report Consumer del Nokia (2 byte invece di 4) e nel tracciamento Bluetooth ne azzera il
contenuto, ma l'evento arriva comunque: una notifica ATT sul canale 0x0047 = uno fra Home, Back e tasto gamepad
(i tasti normali passano da 0x0029). Questa sonda misura con che ritardo l'evento ci raggiunge.

Uso:
  python tools/etw_probe.py              flush forzato ogni 10 ms (latenza minima)
  python tools/etw_probe.py --no-flush   consegna normale di ETW (per confronto)
"""
import ctypes
import ctypes.wintypes as wt
import sys
import threading
import time

PROVIDER = "{8A1F9517-3A8C-4A9E-A018-4F17A200F277}"  # Microsoft-Windows-BTH-BTHPORT
SESSION = "PadBridgeBthProbe"
NOTIFY_0047 = bytes.fromhex("0500 0400 1b 4700".replace(" ", ""))  # L2CAP len 5, CID ATT, Notification, handle 0x0047
NOTIFY_MIC = bytes.fromhex("0400 1b 7000".replace(" ", ""))  # CID ATT, Notification, handle 0x0070 = ATV Voice CTL
FILETIME_UNIX_EPOCH = 116444736000000000

advapi = ctypes.WinDLL("advapi32")
ole32 = ctypes.WinDLL("ole32")

TRACEHANDLE = ctypes.c_uint64
INVALID_PROCESSTRACE_HANDLE = 0xFFFFFFFFFFFFFFFF
WNODE_FLAG_TRACED_GUID = 0x00020000
EVENT_TRACE_REAL_TIME_MODE = 0x00000100
PROCESS_TRACE_MODE_REAL_TIME = 0x00000100
PROCESS_TRACE_MODE_EVENT_RECORD = 0x10000000
EVENT_TRACE_CONTROL_STOP = 1
EVENT_TRACE_CONTROL_FLUSH = 3
EVENT_CONTROL_CODE_ENABLE_PROVIDER = 1


class GUID(ctypes.Structure):
    _fields_ = [("Data1", wt.DWORD), ("Data2", wt.WORD), ("Data3", wt.WORD), ("Data4", ctypes.c_ubyte * 8)]


def guid(s: str) -> GUID:
    g = GUID()
    ole32.CLSIDFromString(ctypes.c_wchar_p(s), ctypes.byref(g))
    return g


class WNODE_HEADER(ctypes.Structure):
    _fields_ = [
        ("BufferSize", wt.ULONG), ("ProviderId", wt.ULONG), ("HistoricalContext", ctypes.c_uint64),
        ("TimeStamp", ctypes.c_int64), ("Guid", GUID), ("ClientContext", wt.ULONG), ("Flags", wt.ULONG),
    ]


class EVENT_TRACE_PROPERTIES(ctypes.Structure):
    _fields_ = [
        ("Wnode", WNODE_HEADER), ("BufferSize", wt.ULONG), ("MinimumBuffers", wt.ULONG),
        ("MaximumBuffers", wt.ULONG), ("MaximumFileSize", wt.ULONG), ("LogFileMode", wt.ULONG),
        ("FlushTimer", wt.ULONG), ("EnableFlags", wt.ULONG), ("AgeLimit", wt.LONG),
        ("NumberOfBuffers", wt.ULONG), ("FreeBuffers", wt.ULONG), ("EventsLost", wt.ULONG),
        ("BuffersWritten", wt.ULONG), ("LogBuffersLost", wt.ULONG), ("RealTimeBuffersLost", wt.ULONG),
        ("LoggerThreadId", wt.HANDLE), ("LogFileNameOffset", wt.ULONG), ("LoggerNameOffset", wt.ULONG),
    ]


class PropsWithName(ctypes.Structure):
    _fields_ = [("p", EVENT_TRACE_PROPERTIES), ("name", ctypes.c_wchar * 256)]


class EVENT_DESCRIPTOR(ctypes.Structure):
    _fields_ = [
        ("Id", wt.USHORT), ("Version", ctypes.c_ubyte), ("Channel", ctypes.c_ubyte), ("Level", ctypes.c_ubyte),
        ("Opcode", ctypes.c_ubyte), ("Task", wt.USHORT), ("Keyword", ctypes.c_uint64),
    ]


class EVENT_HEADER(ctypes.Structure):
    _fields_ = [
        ("Size", wt.USHORT), ("HeaderType", wt.USHORT), ("Flags", wt.USHORT), ("EventProperty", wt.USHORT),
        ("ThreadId", wt.ULONG), ("ProcessId", wt.ULONG), ("TimeStamp", ctypes.c_int64), ("ProviderId", GUID),
        ("EventDescriptor", EVENT_DESCRIPTOR), ("ProcessorTime", ctypes.c_uint64), ("ActivityId", GUID),
    ]


class EVENT_RECORD(ctypes.Structure):
    _fields_ = [
        ("EventHeader", EVENT_HEADER), ("ProcessorNumber", ctypes.c_ubyte), ("Alignment", ctypes.c_ubyte),
        ("LoggerId", wt.USHORT), ("ExtendedDataCount", wt.USHORT), ("UserDataLength", wt.USHORT),
        ("ExtendedData", ctypes.c_void_p), ("UserData", ctypes.c_void_p), ("UserContext", ctypes.c_void_p),
    ]


class EVENT_TRACE_HEADER(ctypes.Structure):
    _fields_ = [
        ("Size", wt.USHORT), ("FieldTypeFlags", wt.USHORT), ("Version", wt.ULONG), ("ThreadId", wt.ULONG),
        ("ProcessId", wt.ULONG), ("TimeStamp", ctypes.c_int64), ("Guid", GUID), ("ProcessorTime", ctypes.c_uint64),
    ]


class EVENT_TRACE(ctypes.Structure):
    _fields_ = [
        ("Header", EVENT_TRACE_HEADER), ("InstanceId", wt.ULONG), ("ParentInstanceId", wt.ULONG),
        ("ParentGuid", GUID), ("MofData", ctypes.c_void_p), ("MofLength", wt.ULONG), ("ClientContext", wt.ULONG),
    ]


class SYSTEMTIME(ctypes.Structure):
    _fields_ = [(n, wt.WORD) for n in ("wYear", "wMonth", "wDayOfWeek", "wDay", "wHour", "wMinute", "wSecond", "wMs")]


class TIME_ZONE_INFORMATION(ctypes.Structure):
    _fields_ = [
        ("Bias", wt.LONG), ("StandardName", ctypes.c_wchar * 32), ("StandardDate", SYSTEMTIME),
        ("StandardBias", wt.LONG), ("DaylightName", ctypes.c_wchar * 32), ("DaylightDate", SYSTEMTIME),
        ("DaylightBias", wt.LONG),
    ]


class TRACE_LOGFILE_HEADER(ctypes.Structure):
    _fields_ = [
        ("BufferSize", wt.ULONG), ("Version", wt.ULONG), ("ProviderVersion", wt.ULONG),
        ("NumberOfProcessors", wt.ULONG), ("EndTime", ctypes.c_int64), ("TimerResolution", wt.ULONG),
        ("MaximumFileSize", wt.ULONG), ("LogFileMode", wt.ULONG), ("BuffersWritten", wt.ULONG),
        ("LogInstanceGuid", GUID), ("LoggerName", ctypes.c_wchar_p), ("LogFileName", ctypes.c_wchar_p),
        ("TimeZone", TIME_ZONE_INFORMATION), ("BootTime", ctypes.c_int64), ("PerfFreq", ctypes.c_int64),
        ("StartTime", ctypes.c_int64), ("ReservedFlags", wt.ULONG), ("BuffersLost", wt.ULONG),
    ]


EVENT_RECORD_CALLBACK = ctypes.WINFUNCTYPE(None, ctypes.POINTER(EVENT_RECORD))
BUFFER_CALLBACK = ctypes.WINFUNCTYPE(wt.ULONG, ctypes.c_void_p)


class EVENT_TRACE_LOGFILEW(ctypes.Structure):
    _fields_ = [
        ("LogFileName", ctypes.c_wchar_p), ("LoggerName", ctypes.c_wchar_p), ("CurrentTime", ctypes.c_int64),
        ("BuffersRead", wt.ULONG), ("ProcessTraceMode", wt.ULONG), ("CurrentEvent", EVENT_TRACE),
        ("LogfileHeader", TRACE_LOGFILE_HEADER), ("BufferCallback", BUFFER_CALLBACK), ("BufferSize", wt.ULONG),
        ("Filled", wt.ULONG), ("EventsLost", wt.ULONG), ("EventRecordCallback", EVENT_RECORD_CALLBACK),
        ("IsKernelTrace", wt.ULONG), ("Context", ctypes.c_void_p),
    ]


advapi.StartTraceW.argtypes = [ctypes.POINTER(TRACEHANDLE), wt.LPCWSTR, ctypes.c_void_p]
advapi.ControlTraceW.argtypes = [TRACEHANDLE, wt.LPCWSTR, ctypes.c_void_p, wt.ULONG]
advapi.EnableTraceEx2.argtypes = [
    TRACEHANDLE, ctypes.POINTER(GUID), wt.ULONG, ctypes.c_ubyte, ctypes.c_uint64, ctypes.c_uint64, wt.ULONG,
    ctypes.c_void_p,
]
advapi.OpenTraceW.argtypes = [ctypes.POINTER(EVENT_TRACE_LOGFILEW)]
advapi.OpenTraceW.restype = TRACEHANDLE
advapi.ProcessTrace.argtypes = [ctypes.POINTER(TRACEHANDLE), wt.ULONG, ctypes.c_void_p, ctypes.c_void_p]
advapi.CloseTrace.argtypes = [TRACEHANDLE]


def new_props() -> PropsWithName:
    pr = PropsWithName()
    pr.p.Wnode.BufferSize = ctypes.sizeof(PropsWithName)
    pr.p.Wnode.Flags = WNODE_FLAG_TRACED_GUID
    pr.p.Wnode.ClientContext = 1  # timestamp QPC, convertito in FILETIME dal consumer
    pr.p.BufferSize = 4  # KB: buffer piccoli = consegna più frequente
    pr.p.MinimumBuffers = 4
    pr.p.MaximumBuffers = 16
    pr.p.LogFileMode = EVENT_TRACE_REAL_TIME_MODE
    pr.p.FlushTimer = 1
    pr.p.LoggerNameOffset = ctypes.sizeof(EVENT_TRACE_PROPERTIES)
    return pr


def stop_session() -> None:
    pr = new_props()
    advapi.ControlTraceW(0, SESSION, ctypes.byref(pr), EVENT_TRACE_CONTROL_STOP)


def main() -> None:
    use_flush = "--no-flush" not in sys.argv
    stop_session()  # una sessione rimasta aperta da un'esecuzione precedente
    pr = new_props()
    session = TRACEHANDLE()
    err = advapi.StartTraceW(ctypes.byref(session), SESSION, ctypes.byref(pr))
    if err:
        sys.exit(f"StartTrace fallito: errore {err}" + (" (serve amministratore?)" if err == 5 else ""))
    prov = guid(PROVIDER)
    err = advapi.EnableTraceEx2(session, ctypes.byref(prov), EVENT_CONTROL_CODE_ENABLE_PROVIDER, 0xFF,
                                0xFFFFFFFFFFFFFFFF, 0, 0, None)
    if err:
        stop_session()
        sys.exit(f"EnableTraceEx2 fallito: errore {err}")

    state = {"pressed": False, "t_down": 0.0, "events": 0}

    def on_event(rec_p) -> None:
        rec = rec_p.contents
        state["events"] += 1
        n = rec.UserDataLength
        if n < len(NOTIFY_0047) or not rec.UserData:
            return
        data = ctypes.string_at(rec.UserData, n)
        now = time.time()
        t_evt = (rec.EventHeader.TimeStamp - FILETIME_UNIX_EPOCH) / 1e7
        lag_ms = (now - t_evt) * 1000
        i = data.find(NOTIFY_MIC)
        if i != -1:
            l2len = int.from_bytes(data[i - 2:i], "little") if i >= 2 else 0
            value = data[i + 5:i + 2 + l2len] if l2len >= 3 else data[i + 5:i + 9]
            print(f"{time.strftime('%H:%M:%S')}  canale MICROFONO 0x0070: {value.hex(' ')}   ritardo {lag_ms:6.1f} ms",
                  flush=True)
        if NOTIFY_0047 not in data:
            return
        state["pressed"] = not state["pressed"]
        if state["pressed"]:
            state["t_down"] = t_evt
            print(f"{time.strftime('%H:%M:%S')}  PREMUTO  (Home/Back/gamepad)   ritardo {lag_ms:6.1f} ms", flush=True)
        else:
            held = (t_evt - state["t_down"]) * 1000
            print(f"{time.strftime('%H:%M:%S')}  rilascio dopo {held:6.0f} ms           ritardo {lag_ms:6.1f} ms", flush=True)

    callback = EVENT_RECORD_CALLBACK(on_event)
    logfile = EVENT_TRACE_LOGFILEW()
    logfile.LoggerName = SESSION
    logfile.ProcessTraceMode = PROCESS_TRACE_MODE_REAL_TIME | PROCESS_TRACE_MODE_EVENT_RECORD
    logfile.EventRecordCallback = callback
    trace = advapi.OpenTraceW(ctypes.byref(logfile))
    if trace == INVALID_PROCESSTRACE_HANDLE:
        stop_session()
        sys.exit(f"OpenTrace fallito: errore {ctypes.GetLastError()}")

    consumer = threading.Thread(target=lambda: advapi.ProcessTrace(ctypes.byref(TRACEHANDLE(trace)), 1, None, None),
                                daemon=True)
    consumer.start()
    print(f"Sonda attiva ({'flush ogni 10 ms' if use_flush else 'consegna normale ETW'}). "
          "Premi Home/Back/tasto gamepad. Ctrl+C per uscire.", flush=True)
    try:
        last_report = time.time()
        while True:
            if use_flush:
                fp = new_props()
                advapi.ControlTraceW(session, None, ctypes.byref(fp), EVENT_TRACE_CONTROL_FLUSH)
                time.sleep(0.01)
            else:
                time.sleep(0.2)
            if time.time() - last_report > 10:
                print(f"  (eventi BTHPORT ricevuti finora: {state['events']})", flush=True)
                last_report = time.time()
    except KeyboardInterrupt:
        pass
    finally:
        advapi.CloseTrace(trace)
        stop_session()


if __name__ == "__main__":
    main()
