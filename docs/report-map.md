# Nokia GC 5000 — mappa report HID

Device: BLE, Realtek `HBG_BLE_RC`, VID `1D5A` PID `1802`, collezione gamepad `Col03` (usage 01:05).
Descrittore grezzo: `descriptor_1D5A_1802.bin` (113 byte).

## Report input, Report ID 0x04 (10 byte)

| Byte | Campo | Range | Note |
|------|-------|-------|------|
| 0 | Report ID | `04` | |
| 1 | Hat (d-pad) | 0–7, fuori range = rilasciato | 0=N, poi senso orario a passi di 45° |
| 2 | Pulsanti 1–8 | bit 0..7 | ordine fisico da verificare con `watch` |
| 3 | Pulsanti 9–16 | bit 0..7 | idem |
| 4 | X (stick sx) | 0–255 | |
| 5 | Y (stick sx) | 0–255 | |
| 6 | Z (stick dx X) | 0–255 | |
| 7 | Rz (stick dx Y) | 0–255 | |
| 8 | Accelerator (grilletto dx?) | 0–255 | Simulation page 0x02/0xC4 |
| 9 | Brake (grilletto sx?) | 0–255 | Simulation page 0x02/0xC5 |

## Perché joy.cpl non lo vede (ipotesi forte)
Tutti gli assi sono dichiarati con `Logical Maximum = 25 FF`, cioè **−1** su 1 byte con segno
(sarebbe servito `26 FF 00` per dire 255). Il range logico 0..−1 non è valido: DirectInput/joy.cpl
scartano il device, mentre Chrome è più tollerante e legge comunque i byte.
Inoltre le collezioni fisiche degli stick usano l'usage `00` (Undefined).

## Layout reale osservato (watch del 2026-12-06) — 11 byte
hidapi su Windows ricostruisce il descrittore, che non mostra un byte: il report reale ha un byte in più dopo l'ID.

| Byte | Campo | Osservato |
|------|-------|-----------|
| 0 | Report ID | `04` |
| 1 | ? | sempre `67` (costante, forse batteria) |
| 2 | Hat (d-pad) | `FF` riposo, `00`=su `02`=destra `04`=giù `06`=sinistra (dispari = diagonali) |
| 3 | Pulsanti | `01`=A `02`=B `08`=X `10`=Y `40`=LB `80`=RB |
| 4 | Pulsanti | `01`=LT `02`=RT `04`=Select `08`=Start `20`=L3 `40`=R3 |
| 5,6 | Stick sx X,Y | centro `80` |
| 7,8 | Stick dx X,Y | centro `80` |
| 9 | RT analogico | 00–FF |
| 10 | LT analogico | 00–FF |

È il layout pulsanti standard Android (A,B,C,X,Y,Z,L1,R1,L2,R2,Select,Start,Mode,L3,R3).
- LT/RT mandano sia bit digitale sia valore analogico: in uscita useremo l'analogico.
- Premendo L3/R3 lo stick si sposta di ~10/128 (oscillazione fisica): serve una deadzone.
- Home, Back, Microfono e tasto "gamepad" non producono report su nessuna delle tre collezioni HID
  (`watch 0 1 2`, 2026-12-06). Ipotesi: il firmware li manda con un report ID non dichiarato nel
  descrittore (Windows li scarta nel driver) oppure su un servizio GATT non-HID (tipico del microfono
  sui telecomandi Android TV).

## Collezioni non-gamepad (descrittori ricostruiti)
- `[0]` Consumer Control, Report ID `02`: array di 2 usage a 16 bit, range 0x000–0x29C
  (include AC Search 0x221, AC Home 0x223, AC Back 0x224). Dichiarato, ma nessun report ricevuto.
- `[1]` Vendor FF00, Report ID `1E`: 255 byte (probabilmente audio voce legacy). Nessun report.
- GATT diretto (`gatt_probe.py watch`, 2026-12-06): ATV Voice CTL/RX, vendor `a001`, `6487`: nessuna
  notifica premendo Home, Back, Microfono, tasto gamepad. Unico evento: batteria.
→ In questa modalità il firmware non trasmette quei 4 tasti a Windows.
- Il manuale non prevede modalità alternative: solo Mic 4s = accensione, Mic 10s = reset,
  Back+Home 3s = pairing, 3s = spegnimento. Quei 4 tasti restano inutilizzabili su Windows.
- Nomi fisici: "Select" (byte 4 `04`) = tasto `…`, "Start" (byte 4 `08`) = tasto `≡`.

## Tasto microfono — sbloccato con handshake Android TV (2026-12-06)
- Host scrive `GET_CAPS` v0.4 `0A 00 04 00 03` su `ab5e0002` → il controller risponde su `ab5e0004`
  `0B 00 04 00 02 00 86 00 14` (CAPS_RESP: v0.4, ADPCM 16 kHz, 134 byte/frame, 20 byte/pacchetto).
- Da quel momento ogni pressione del microfono manda `08` (START_SEARCH) su `ab5e0004`. Nessun evento di rilascio.
- Se l'host non risponde con MIC_OPEN, dopo ~3 s arriva `0C 0F 02` (MIC_OPEN_ERROR): innocuo.
- Home, Back e tasto gamepad: nessun evento sui canali GATT dopo l'handshake, ma il canale HID Consumer
  Control `[0]` (dove Home/Back di Android dovrebbero arrivare come AC Home/AC Back) non è ancora stato
  ascoltato con l'handshake attivo.
  → Verificato poi con handshake attivo: nessun report su `[0]`/`[1]`/`[2]`; Back non fa nemmeno "indietro" nel browser.
- Su smartphone Android stock (nessuna app Nokia) Home e Back funzionano: il controller li trasmette,
  è Windows a scartarli. Ipotesi: report Consumer con lunghezza diversa da quella dichiarata (4 byte):
  Linux/Android completa i report corti, il driver HID di Windows li butta.

## Cattura HCI da Android (btsnoop, 2026-12-06) — causa confermata
Il Report Map originale (150 byte, `0x0037`) dichiara il Consumer Report ID `02` come 2 usage × 16 bit = **4 byte**,
ma il controller ne manda **2**:

| Tasto | Report ID 02 | Usage Consumer |
|-------|--------------|----------------|
| Home | `23 02` | 0x0223 AC Home |
| Back | `24 02` | 0x0224 AC Back |
| Gamepad | `63 00` | 0x0063 (VCR/TV) |
| rilascio | `00 00` | — |

Windows scarta i report di lunghezza diversa da quella dichiarata; Android li completa e li accetta.
Non si aggira da user mode su Windows (servizio HID 0x1812 protetto): servono uno stack BLE proprio
(chiavetta USB dedicata + Bumble) o un driver filtro.

### Tentativo ETW (Microsoft-Windows-BTH-BTHPORT {8A1F9517-3A8C-4A9E-A018-4F17A200F277}) — chiuso
- `logman ... -ets` funziona anche senza admin e registra i pacchetti HCI (Nokia = connessione 0x801).
- Ma Windows **azzera i dati HID** nel tracciamento: i report gamepad (handle 0x0029) compaiono come
  `00 00 00 00 00` anche muovendo gli stick; Home tenuto 3 s = due notifiche `00 00` (pressione e rilascio).
- Si vede *quando* arriva un evento su 0x0047, non *quale* tasto: inutilizzabile per distinguere Home/Back/gamepad.

### Sonda ETW in tempo reale (`tools/etw_probe.py`, 2026-12-06) — usabile come "tasto extra"
- Sessione real-time senza admin, flush forzato ogni 10 ms: **ritardo 12–24 ms**.
- Home/Back/gamepad: su 0x0047 pressione → rilascio dopo il tempo reale di pressione (100–210 ms).
- **Anche il microfono passa da 0x0047**, ma come impulso (rilascio dopo 0–1 ms) accompagnato da `08`
  su 0x0070 (ATV Voice CTL) nello stesso istante. 0x0070 non è HID: in ETW i valori sono in chiaro.
- Regola: pressione su 0x0047 → attendere ~30 ms; se arriva `08` su 0x0070 è il microfono, altrimenti
  è uno fra Home/Back/gamepad (indistinguibili fra loro).

Altri dettagli dal Report Map originale:
- Il report gamepad (ID 04) inizia con 8 bit costanti di padding: è il byte `67` visto da hidapi.
- Il servizio HID espone anche Report ID 04 Output/Feature e Report ID 01 Input/Output non presenti nel Report Map.

## Da verificare con `watch`
- [ ] Nome fisico di ogni bit dei pulsanti (A/B/X/Y, LB/RB, Select/Start, Home, L3/R3...)
- [ ] Valori dell'hat a riposo (atteso 0x08 o 0x0F)
- [ ] Direzione degli assi Y (alto = 0 o 255?) e centro degli stick
- [ ] Quale dei due grilletti è Accelerator e quale Brake; se i grilletti sono anche pulsanti digitali
