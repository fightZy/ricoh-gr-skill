---
name: ricoh-gr
description: Connect and operate Ricoh GR cameras (GR IV / GR III / GR IIIx) from Windows: export photos over USB MTP or BLE-triggered Wi-Fi, pair over Bluetooth LE, read or write Custom 1-3 Image Control recipes, sync camera time, or configure shooting parameters for U1-U3.
---

# Ricoh GR Camera Operations (Windows)

Runbooks and tooling for inspecting, pairing, configuring, and exporting photos from Ricoh GR cameras on Windows. Always verify live hardware state by reading from the device before acting.

## Reference Pointers

Load only the reference matching the active branch:

- **USB MTP detection/export, cable or power issues, firmware upgrades, or `U1–U3` saving**: read [`references/usb-and-firmware.md`](references/usb-and-firmware.md).
- **BLE GATT UUIDs, WLAN AP control, HTTP `/v1/photos` API, capability boundaries, or calibrating an unverified base mode**: read [`references/ble-protocol.md`](references/ble-protocol.md).
- **Designing Image Control recipes, portrait/travel color tuning, or flash settings**: read [`references/recipes.md`](references/recipes.md).

## Branch 1: USB MTP Inspection & Photo Export

Fastest, highest-throughput path (~30+ MB/s) for browsing `Internal Memory` / `microSD` media (`DCIM`) and bulk-exporting original JPG / DNG / MOV files without touching wireless adapters. Ricoh GR exposes zero vendor MTP opcodes over USB; switch to Branch 2 (BLE) for wireless export or camera configuration.

1. Probe connectivity and mounted storages:
   ```powershell
   powershell -NoProfile -ExecutionPolicy Bypass -File "<skill_dir>\scripts\gr_usb_check.ps1" -IncludeHistory
   ```
   If undetected, consult [`references/usb-and-firmware.md`](references/usb-and-firmware.md) to diagnose charging-only state vs USB-C cable handshake issues.
2. List or export photos (read-only copy; auto-relaunches in `-STA` for Shell MTP reliability and verifies every file's exact byte size):
   ```powershell
   powershell -NoProfile -ExecutionPolicy Bypass -STA -File "<skill_dir>\scripts\gr_usb_export.ps1" -ListOnly
   powershell -NoProfile -ExecutionPolicy Bypass -STA -File "<skill_dir>\scripts\gr_usb_export.ps1" -DestDir "<target_dir>"
   ```
   Optional filters: `-Storage`, `-Extensions ".JPG,.DNG"`, `-SkipExisting`, `-PreserveSubfolders`.

**Done when**: `gr_usb_check.ps1` lists storage folders (inspection), `gr_usb_export.ps1` exits `0` with `ALL_FILES_VERIFIED=True` (export), or the exact missing hardware signal is reported with targeted next steps.

## Branch 2: `live-capture` BLE Pairing & Persistent Bridge

Windows 11 drops newly paired BLE links after ~10s and frequently rejects reconnects on stale bonds; establish a held `GattSession` *during* a fresh pairing window and route all BLE reads/writes through `gr_ble_ctl.py` (the daemon holds exclusive WinRT GATT access while active).

1. Prepare the isolated Python environment once:
   ```powershell
   $py = powershell -NoProfile -ExecutionPolicy Bypass -File "<skill_dir>\scripts\ensure_venv.ps1"
   ```
2. Choose a writable `<state_dir>` (e.g., conversation scratch folder) and clear stale Windows bonds:
   ```powershell
   & $py "<skill_dir>\scripts\gr_ble_bridge.py" unpair
   ```
3. Launch the `live-capture` daemon in the background (`IsDaemon: true`) *before* the user pairs:
   ```powershell
   & $py "<skill_dir>\scripts\gr_ble_bridge.py" daemon --state-dir "<state_dir>"
   ```
4. Instruct the user to:
   - Unplug USB and turn off Bluetooth on nearby paired phones (GR allows only one BLE client).
   - Start pairing on camera: `MENU -> Setup -> Wireless Communication -> Pairing -> Execute Pairing` (clear stale PC entry on camera if needed).
   - Add `GR_xxxxxx` in Windows `Settings -> Bluetooth & devices -> Add device -> Bluetooth` and confirm the **6-digit passkey** on both screens.
5. Verify capture by reading `<state_dir>\bridge.log` and `<state_dir>\snapshot.json`.

**Done when**: `bridge.log` reports `GattSession held` and `snapshot.json` contains `camera.model`, `camera.firmware`, `wlan` (`ssid`, `passphrase`, `network_type`), and current `custom_slots` / `shooting` values.

## Branch 3: Wireless Photo Export (BLE-Triggered Wi-Fi -> HTTP)

Cable-free bit-exact export (~12+ MB/s on GR IV 5 GHz 802.11ax) using BLE to read `wlan.ssid` / `wlan.passphrase` and wake the camera's Wi-Fi AP automatically—no manual camera password lookup required.

1. Check host network uplinks before switching Wi-Fi:
   ```powershell
   & $py "<skill_dir>\scripts\gr_wifi_export.py" net-check
   ```
   If `wifi_only_warning` is `true` (no wired Ethernet / secondary uplink), warn the user that joining the camera AP will temporarily drop PC internet access, or offer Branch 1 (USB).
2. With an active Branch 2 BLE bridge, turn on the camera's Wi-Fi AP:
   ```powershell
   & $py "<skill_dir>\scripts\gr_ble_ctl.py" --state-dir "<state_dir>" wlan --mode on
   ```
3. Connect Windows Wi-Fi (reads credentials from `snapshot.json`, auto-detects interface locale name and WPA3/WPA2 security, installs a `manual`-mode profile, and verifies `http://192.168.0.1/v1/ping` bypassing system proxies):
   ```powershell
   & $py "<skill_dir>\scripts\gr_wifi_export.py" connect --state-dir "<state_dir>"
   ```
   *(If the user turned on camera Wi-Fi manually without BLE, pass `--ssid` and `--passphrase` instead.)*
4. Inspect storages/files and export:
   ```powershell
   & $py "<skill_dir>\scripts\gr_wifi_export.py" info
   & $py "<skill_dir>\scripts\gr_wifi_export.py" list
   & $py "<skill_dir>\scripts\gr_wifi_export.py" export --dest "<target_dir>"
   ```
   Run `--help` on `export` for optional `--storage`, `--ext`, `--since`/`--until`, `--skip-existing`, `--limit`, and `--dry-run`.
5. Disconnect Windows Wi-Fi, turn camera AP off to save battery, and finish with Teardown:
   ```powershell
   & $py "<skill_dir>\scripts\gr_wifi_export.py" disconnect
   & $py "<skill_dir>\scripts\gr_ble_ctl.py" --state-dir "<state_dir>" wlan --mode off
   ```

**Done when**: `gr_wifi_export.py export` exits `0` with `ALL_VERIFIED=True`, Windows Wi-Fi is disconnected, camera `wlan.network_type` reads `OFF`, and BLE teardown completes cleanly.

## Branch 4: Read / Write `Custom 1–3` Recipes (GR IV)

Requires an active Branch 2 bridge and GR IV firmware v1.04+ (verify `camera.firmware` in `snapshot.json`).

1. Inspect current slots via `snapshot.json` or:
   ```powershell
   & $py "<skill_dir>\scripts\gr_ble_ctl.py" --state-dir "<state_dir>" read
   ```
2. **Enforce `calibrate-first`**: `standard` (`0`), `positive` (`6`), `negative` (`13`), and `cinema_yellow` (`14`) are hardware-verified. Before writing any other base mode (e.g., `Cinema (Green)`, `Hard Monochrome`), run the read-only calibration step in [`references/ble-protocol.md`](references/ble-protocol.md) to capture its real `base_id` and parameter pairs—never guess unknown base IDs or parameter IDs.
3. Write slot name and/or parameters:
   ```powershell
   & $py "<skill_dir>\scripts\gr_ble_ctl.py" --state-dir "<state_dir>" set-custom `
     --slot 2 --name "Silk Port" --base standard `
     --param saturation=-1 --param hue=-1 --param high_low_key=2 `
     --param contrast=-2 --param contrast_highlight=-3 --param contrast_shadow=2 `
     --param sharpness=-1 --param shading=0 --param clarity=-3
   ```
   Use `--grain off|on` for `positive`, `negative`, and `cinema_yellow` slots.

**Done when**: the command exits `0` with `ALL_VERIFIED=True` (byte-for-byte read-back verified against the camera).

## Branch 5: Remote Shooting Setup (`U1–U3` Workflow) & Time Sync

Because BLE cannot trigger `Save Settings` into `U1–U3` or write WB fine shift / Snap distance, configure each mode dial slot sequentially while the user stays on **`Av`** or **`M`** (edits made directly on `U1–U3` revert when turning the dial):

1. Confirm the user's mode dial is on the target base mode (`Av` or `M`).
2. Push shooting parameters (omit `--ev` in `M` mode, as the camera rejects EV writes in Manual):
   ```powershell
   & $py "<skill_dir>\scripts\gr_ble_ctl.py" --state-dir "<state_dir>" set-shooting `
     --aperture 3.5 --shutter 1/60 --iso auto --metering evaluative --wb daylight
   ```
3. Guide the user to select the matching `Custom` filter, apply optional camera-only tweaks (WB shift, Snap distance, `D-Range Correction`), and run `MENU -> Customize Settings -> Save Settings` into `U1`, `U2`, or `U3`.
4. To sync the camera clock to PC time:
   ```powershell
   & $py "<skill_dir>\scripts\gr_ble_ctl.py" --state-dir "<state_dir>" sync-time
   ```

**Done when**: every requested shooting write returns `SUCCESS`, `snapshot.json` reflects the updated values, and the user confirms `U1–U3` snapshots are saved.

## Teardown (Mandatory After BLE / Wi-Fi Sessions)

Release the camera's single BLE client slot (and ensure camera Wi-Fi AP is off) when finished:

```powershell
& $py "<skill_dir>\scripts\gr_ble_ctl.py" --state-dir "<state_dir>" quit
```

**Done when**: `bridge.log` ends with `BLE bridge exited cleanly.` and the background daemon task has terminated.
