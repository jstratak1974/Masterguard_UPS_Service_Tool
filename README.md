# Masterguard UPS Service Tool 1.0

An independent Windows desktop utility for legacy Siemens/Masterguard Series A UPS devices (A700, A1000, A2000, A3000 and rack variants), written in Python / PySide6. Not an official Siemens or Masterguard product. Intended for diagnostic and workflow support; **verify before operational use**. Do not rely on this tool for critical equipment, autonomous shutdown, or safety monitoring.

## Quick start (Windows 10/11, 64-bit)

1. Install 64-bit Python 3.11 or 3.12 from https://www.python.org/downloads/windows/ (include the Python launcher). Internet access is needed for dependency installation.
2. Extract the entire ZIP into a writable folder.
3. Run `install.bat` once, then `run.bat`.
4. For an executable, run `build.bat`. It creates an isolated `.venv`, installs dependencies, runs parser tests, and packages the app with PyInstaller.
5. Open `dist\Masterguard_UPS_Service_Tool\Masterguard_UPS_Service_Tool.exe`. Keep the entire output folder together, including `_internal`.

For developers: `python -m pip install -r requirements.txt`, `python main.py`. Run `python -m unittest discover -s tests -v` to test parsers. The build is intentionally a one-directory Windows distribution for easier troubleshooting and Qt plugin loading. Build on Windows; a Linux build is not a Windows EXE.

## Connect safely

- Use the UPS COM3 RS-232 interface with the manufacturer-approved communication cable. A USB-to-RS232 adapter can present a COM port, but it does not replace correct UPS cable wiring. Do not use a standard fully wired null-modem/modem cable. UPS COM3: pin 2 RX, pin 3 TX, pin 5 signal ground, pin 7 **8–10 V DC auxiliary supply; do not connect to PC RTS**. Consult the manufacturer's cable documentation.
- Disconnect the native USB data cable (USB communication disables COM3). Close PPSet/MopUPS and other serial applications; check Windows Device Manager for COM port number.
- Select COM port (enumerated, or enter manually), default 2400 bps, 8N1, no handshake; ASCII carriage-return termination. Default slave address 00. WH auto-detects the reported address/model when supported. No blind scanning or automatic transmission to unrelated serial devices.
- Connect. The software reads WH and polls Q3 by default, falling back to Q1 if extended status is unsupported. Unrecognized or incomplete replies are logged, not interpreted as valid measurements. Q1 legacy flag interpretation is less certain; use Q3 where available.
- Read diagnostics and fault history before service operations. Export a JSON report. Save records before disconnecting/reconnecting: a new connection starts a fresh in-memory session. Measurements and raw traffic are kept in memory until exported. Serial numbers may be present in reports; redact before sharing publicly.

## Views and commands

| Tab | Function |
|---|---|
| Dashboard | Input/output volts, frequency, load, live V/cell, estimated pack voltage, charge, runtime, temperature, status flags and trend. Missing values remain blank. Stale status is labeled. |
| Diagnostics | WH identification and configured voltage, GBS charge/ageing factors, GS settings, GSN serial, DRC maintenance elapsed time, PNV/MSO voltage settings, FLT history. |
| Fault history | Up to five decoded entries with raw value and device elapsed timestamp. A stored fault is not necessarily active. |
| Serial console | Read-only allowlist; timestamped command/reply/error log. |
| Service controls | T quick test, CT cancel test, FON request online, FOFF request bypass, FCLR clear stored fault records. Explicit confirmation and unloaded-UPS acknowledgement required. |
| Help | Connection instructions, interpretation and limitations. |

### Battery voltage

WH's cell-voltage value is a configured/reference value, not necessarily actual voltage. Q3 and GBS expose measured cell voltage. Pack estimate = measured cell voltage × number of cells reported by WH. A700 normally has 12 cells (24 V nominal); A1000 has 18 (36 V nominal); A2000/A3000 have 48 (96 V nominal). At 2.30 V/cell these are 27.6, 41.4 and 110.4 V respectively. Float voltage is not a capacity test. The age factors are reported in per mille, not calendar days. Never infer battery replacement success from voltage alone.

### Service operations

The default is read-only. Control commands require an identified A-series UPS and a checkbox confirming all loads disconnected and authorization, plus typing the exact command. FCLR additionally requires a successful FLT read and saving a JSON report; it erases history, not the underlying fault. T requires a recent valid Q3 status without listed bypass/fault/mains failure/low battery/disconnection flags. Commands are sent once; a timeout is an unknown outcome, not a reason to retry automatically. Re-read Q3 and FLT after service. No changes to charger voltage, firmware, battery age counters, shutdown timers, output voltage or other calibration parameters are implemented. The original battery-age reset protocol was not verified. Native USB HID is not implemented.

For a red alarm in bypass: read FLT and GBS, check ventilation, verify battery condition; do not force the inverter or test under critical load. Consult qualified UPS service personnel. Internal hazardous voltages can remain even when unplugged. This utility does not repair hardware.

## Source and verification

- MASTERGUARD Series A operating manual, 6SU 5493-2AD00: GB-12 (indicators), GB-23 (commissioning), GB-28–33 (tests/interfaces), GB-38–44 (troubleshooting/specifications).
- Network UPS Tools (NUT), Masterguard A/E subdriver, Edgar Fuss, 2020–2021: https://github.com/networkupstools/nut/blob/master/drivers/nutdrv_qx_masterguard.c . Command/response layouts and status/fault mappings were independently implemented in Python based on the publicly documented driver behavior. NUT source is offered under GPL v2 or later or a 2-clause BSD license as described in its header.
- Legacy Masterguard driver, Michael Spanier, 2001: https://github.com/networkupstools/nut/blob/master/drivers/masterguard.c (Q1 fields and serial communication).

Validation: parser unit tests use protocol examples and synthetic malformed replies. Python syntax checked. Actual hardware, GUI runtime and Windows packaging must be validated on the target computer. Not an official manufacturer service replacement. No guarantee that every firmware supports all commands. 

## Project contents

- `main.py` — Qt desktop GUI, serial jobs, chart, guarded controls and exports
- `protocol.py` — parser/command allowlists, model identification and fault decoding
- `transport.py` — pyserial transport with bounded reads, CR framing, no automatic retries
- `tests/test_protocol.py` — unit tests
- `requirements.txt`, `requirements-build.txt`
- `install.bat`, `run.bat`, `build.bat`
