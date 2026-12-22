# Ricoh GR Skill (`ricoh-gr`)

**English** | [简体中文](./README.zh-CN.md)

[![Platform](https://img.shields.io/badge/Platform-Windows%2010%2F11-0078D6?logo=windows)](https://github.com/fightZy/ricoh-gr-skill)
[![Cameras](https://img.shields.io/badge/Cameras-Ricoh%20GR%20IV%20%7C%20GR%20III%20%7C%20GR%20IIIx-111111)](https://github.com/fightZy/ricoh-gr-skill)
[![Agent Skill](https://img.shields.io/badge/Agent%20Skill-Antigravity%20%7C%20Claude%20Code%20%7C%20Codex-6E40C9)](https://skills.sh/)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](./LICENSE)

An open **AI Agent Skill** and Windows automation toolkit for connecting to and operating **Ricoh GR cameras (GR IV / GR III / GR IIIx)** directly from Windows:

- **Cable-free wireless photo export** (BLE auto-reads Wi-Fi SSID/passphrase -> wakes camera 5 GHz / 2.4 GHz AP -> connects Windows Wi-Fi -> downloads originals over HTTP `192.168.0.1/v1/photos`)
- **High-speed USB MTP photo export** with `-STA` relaunch, manifest byte-size verification, and read-only safety
- **Windows 11 `live-capture` BLE GATT bridge** that eliminates Win11's ~10s idle drop and 0.3s `ERROR_CANCELLED` reconnect bug
- **Custom 1–3 Image Control recipe read/write** (GR IV firmware v1.04+) with byte-for-byte read-back verification
- **Remote shooting configuration (`U1–U3` workflow)** and **camera clock sync**

---

## Why This Skill Exists

Operating Ricoh GR cameras from Windows has several notorious edge cases that this skill solves out of the box:

| Pain Point | How `ricoh-gr` Solves It |
| :--- | :--- |
| **Windows 11 drops BLE after ~10s** and rejects reconnects (`ERROR_CANCELLED`) | `live-capture` workflow clears stale bonds, waits in background, and locks `GattSession.maintain_connection = True` during the fresh L3 pairing window. |
| **Can't find GR IV Wi-Fi password in camera menus** | BLE bridge automatically reads `wlan_ssid` and `wlan_passphrase` directly from GATT `WLAN_SVC` and toggles the camera's Wi-Fi AP on/off remotely. |
| **Local proxy (Clash / v2ray) breaks `192.168.0.1`** | `gr_wifi_export.py` explicitly bypasses Windows system HTTP proxies (`ProxyHandler({})`). |
| **Dual-NIC vs Wi-Fi-only internet drop** | `net-check` inspects the active `0.0.0.0/0` default route first. Wired-Ethernet PCs stay 100% online while exporting over the idle Wi-Fi card; Wi-Fi-only laptops get an upfront warning. |
| **Locale & WPA3/WPA2 mismatches** | Auto-detects Windows Wi-Fi interface name (`Wi-Fi` / `WLAN`) and scans the camera's advertised security (`WPA3-Personal` on GR IV vs `WPA2-Personal` on GR III/IIIx), installing a `manual`-mode profile so Windows never hijacks Wi-Fi later. |
| **PowerShell 7 MTA breaks Shell MTP copy** | `gr_usb_export.ps1` auto-relaunches in `powershell.exe -STA`, verifies every exported file against MTP `System.Size`, retries stalls per-file, and never modifies camera originals. |

---

## Hardware-Verified Capabilities

Verified end-to-end on **RICOH GR IV (firmware v1.21)** over Windows 11; USB MTP, standard BLE Shooting/WLAN/Clock, and HTTP `/v1/*` transfer also apply to **GR III / GR IIIx**:

- **USB MTP Export (`gr_usb_export.ps1`)**: ~30–35 MB/s bulk copy (245 files / 3.15 GB exported & byte-verified in 92s).
- **Wireless BLE-to-Wi-Fi Export (`gr_wifi_export.py`)**: ~12.8 MB/s over GR IV 5 GHz Wi-Fi 6 (`802.11ax`, `WPA3-Personal`, 600 Mbps link), **SHA-256 bit-identical** to USB MTP originals; supports dual storage (`in` internal memory + `sd1` microSD), EXIF `/info` date filtering, and automatic AP shutdown on exit.
- **Custom 1–3 Recipes (`gr_ble_ctl.py set-custom`)**: Verified 56-byte TLV schemas for `Standard (0)`, `Positive Film (6)`, `Negative Film (13)`, and `Cinema (Yellow) (14)`, plus a `calibrate-first` workflow for unverified base modes.

---

## Installation

### Option 1: Install with `skills` CLI (Recommended)

```bash
npx skills add fightZy/ricoh-gr-skill
```

### Option 2: Clone Directly Into Your Agent's Skills Directory

- **Antigravity / Gemini CLI**:
  ```powershell
  git clone https://github.com/fightZy/ricoh-gr-skill.git "$env:USERPROFILE\.gemini\config\skills\ricoh-gr"
  ```
- **Claude Code**:
  ```powershell
  git clone https://github.com/fightZy/ricoh-gr-skill.git "$env:USERPROFILE\.claude\skills\ricoh-gr"
  ```
- **Codex / Generic `.agents` skills**:
  ```powershell
  git clone https://github.com/fightZy/ricoh-gr-skill.git "$env:USERPROFILE\.agents\skills\ricoh-gr"
  ```

### Requirements

- **OS**: Windows 10 / 11 (x64) with PowerShell and Python 3.10+
- **Dependencies**: Automatically bootstrapped into an isolated venv (`%LOCALAPPDATA%\ricoh-gr-skill\venv`) by `scripts/ensure_venv.ps1` (`bleak` + Windows WinRT bindings). `gr_wifi_export.py` and `gr_usb_*.ps1` require no extra packages.

---

## Usage Examples (With Your AI Agent)

Once installed, simply invoke `/ricoh-gr` or ask your agent naturally:

- `"Connect my Ricoh GR and export all photos to D:\Photos\2026-12-22"`
- `"Wirelessly export today's JPGs from my GR IV over Bluetooth + Wi-Fi"`
- `"Read my GR IV Custom 1-3 recipes and write a soft portrait recipe into Custom 2"`
- `"Sync my Ricoh GR camera clock to PC time"`
- `"Configure U1/U2/U3 shooting parameters for street, portrait, and night flash"`

---

## CLI Quick Reference

All scripts live under [`scripts/`](./scripts):

```powershell
# 1. USB MTP inspection & verified read-only photo export
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\gr_usb_check.ps1 -IncludeHistory
powershell -NoProfile -ExecutionPolicy Bypass -STA -File .\scripts\gr_usb_export.ps1 -ListOnly
powershell -NoProfile -ExecutionPolicy Bypass -STA -File .\scripts\gr_usb_export.ps1 -DestDir "D:\Photos\GR"

# 2. Bootstrap Python venv & run BLE live-capture bridge
$py = powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\ensure_venv.ps1
& $py .\scripts\gr_ble_bridge.py unpair
& $py .\scripts\gr_ble_bridge.py daemon --state-dir ".\state"

# 3. Wireless BLE-triggered Wi-Fi photo export (after pairing)
& $py .\scripts\gr_wifi_export.py net-check
& $py .\scripts\gr_ble_ctl.py --state-dir ".\state" wlan --mode on
& $py .\scripts\gr_wifi_export.py connect --state-dir ".\state"
& $py .\scripts\gr_wifi_export.py info
& $py .\scripts\gr_wifi_export.py export --dest "D:\Photos\GR" --ext .jpg,.dng --skip-existing
& $py .\scripts\gr_wifi_export.py disconnect
& $py .\scripts\gr_ble_ctl.py --state-dir ".\state" wlan --mode off

# 4. Read/write GR IV Custom 1-3 recipes & sync clock
& $py .\scripts\gr_ble_ctl.py --state-dir ".\state" read
& $py .\scripts\gr_ble_ctl.py --state-dir ".\state" sync-time

# 5. Mandatory BLE teardown (releases camera's single BLE client slot)
& $py .\scripts\gr_ble_ctl.py --state-dir ".\state" quit
```

---

## Repository Structure

```text
ricoh-gr-skill/
├── SKILL.md                       # Agent skill entrypoint & branch runbooks
├── README.md                      # English documentation
├── README.zh-CN.md                # Simplified Chinese documentation
├── LICENSE                        # MIT License
├── references/
│   ├── ble-protocol.md            # BLE GATT UUIDs, 56B TLV format, WLAN & HTTP /v1 API
│   ├── usb-and-firmware.md        # USB MTP mechanics, firmware updates, U1-U3 vs Custom 1-3
│   └── recipes.md                 # GR IV color science, flash tuning & verified recipe pack
└── scripts/
    ├── ensure_venv.ps1            # Isolated Python venv bootstrapper (bleak + WinRT)
    ├── gr_usb_check.ps1           # Read-only USB MTP / WPD / PnP hardware probe
    ├── gr_usb_export.ps1          # STA-safe USB MTP bulk photo/video exporter with verification
    ├── gr_ble_bridge.py           # Windows WinRT BLE live-capture daemon (scan/unpair/daemon)
    ├── gr_ble_ctl.py              # CLI controller (read/wlan/read-uuid/set-custom/set-shooting/sync-time/quit)
    └── gr_wifi_export.py          # Proxy-free Wi-Fi connector & HTTP media exporter
```

---

## Keywords

Ricoh GR, Ricoh GR IV, Ricoh GR III, Ricoh GR IIIx, GR WORLD, Ricoh GR Windows photo transfer, Ricoh GR Wi-Fi HTTP API, `/v1/photos`, Ricoh GR Bluetooth LE GATT, BLE WLAN wake-up, USB MTP export, GR IV Custom Image Control recipes, Positive Film, Negative Film, Cinema Yellow, U1 U2 U3 presets, AI Agent Skill, Antigravity Skill, Claude Code Skill, Codex Skill, `npx skills`.

## License

[MIT](./LICENSE)
