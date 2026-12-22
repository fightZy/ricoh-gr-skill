# Ricoh GR BLE GATT Protocol Reference

Hardware-verified on **RICOH GR IV (firmware v1.21)** over Windows WinRT BLE; standard Shooting/Camera/WLAN characteristics also apply to GR III / GR IIIx (without the GR IV `Custom 1–3` characteristics).

## Why Windows Needs `live-capture`

1. Ricoh GR requires **L3 authenticated BLE bonding** (6-digit Numeric Comparison passkey confirmed on both camera and Windows). Unauthenticated L2 pairing fails with `Insufficient Authentication (5)`.
2. Windows 11 drops idle newly-paired BLE links within ~10s, and subsequent reconnects frequently fail ~300–400ms after `CONNECTED` with `WinError -2147023673` (`ERROR_CANCELLED`).
3. **Solution**: Clear any stale bond (`unpair`), start `gr_ble_bridge.py daemon` *before* pairing, let the user pair via Windows Bluetooth Settings, and hold `GattSession.maintain_connection = True` plus write `Paired Device Name` (`fe3a32f8-...`) immediately on connect. Keep the bridge running across edits; send `quit` only when all edits finish.

## GR IV Custom Image Control Slots (`Custom 1–3`)

Located inside Shooting Service `9f00f387-8345-4bbc-8b92-b87b52e3091a`:

| Slot | Name UUID (32B null-padded UTF-8) | Params UUID (56B TLV) |
| :--- | :--- | :--- |
| Custom 1 | `30adb439-1bc0-4b8e-9c8b-2bd1892ad6b0` | `3e0673e0-1c7b-4f97-8ca6-5c2c8bc56680` |
| Custom 2 | `e799198f-cf3f-4650-9373-b15dda1b618c` | `0936b04c-7269-4cef-9f34-07217d40cc55` |
| Custom 3 | `df77dd09-0a48-44aa-9664-2116d03b6fd7` | `cd879e7a-ab9f-4c58-90ed-689bae67ef8e` |

### 56-Byte TLV Layout

```text
byte[0]    = 0x01   (format version)
byte[1]    = 0x00   (reserved)
byte[2]    = base_id (Base Image Control enum)
byte[3]    = count  (number of 2-byte pairs that follow)
byte[4..]  = count * (param_id: uint8, value: int8 or uint8)
remaining  = 0x00 padding to exact 56 bytes
```

### Hardware-Verified Base IDs & Parameter IDs

| Base Mode | `base_id` | Pair Count | Extra Required Pairs |
| :--- | :---: | :---: | :--- |
| `Standard` | `0` | 9 | None (`0..6, 19, 20`) |
| `Positive Film` | `6` | 12 | Grain (`21, 22, 23`) |
| `Negative Film` | `13` (`0x0D`) | 12 | Grain (`21, 22, 23`) |
| `Cinema (Yellow)` | `14` (`0x0E`) | 13 | `id 8 = 1` + Grain (`21, 22, 23`) |

| `param_id` | Hex | Field | Encoding & Range |
| :---: | :---: | :--- | :--- |
| `0` | `0x00` | Saturation | signed `int8`, `-4..+4` (`-1`=`0xFF` .. `-4`=`0xFC`) |
| `1` | `0x01` | Hue | signed `int8`, `-4..+4` |
| `2` | `0x02` | High/Low Key Adj. | signed `int8`, `-4..+4` |
| `3` | `0x03` | Contrast | signed `int8`, `-4..+4` |
| `4` | `0x04` | Contrast (Highlight) | signed `int8`, `-4..+4` |
| `5` | `0x05` | Contrast (Shadow) | signed `int8`, `-4..+4` |
| `6` | `0x06` | Sharpness | signed `int8`, `-4..+4` |
| `8` | `0x08` | Cinema Tone (Cinema modes) | `uint8`, factory default `1` |
| `19` | `0x13` | Shading (Vignette) | signed `int8`, `-4..+4` |
| `20` | `0x14` | Clarity | signed `int8`, `-4..+4` |
| `21, 22, 23` | `0x15..0x17` | Grain Effect tuple | Verified legal combos: Off=`(0,1,1)`, On=`(1,2,1)` |

### `calibrate-first` Procedure for Unverified Base Modes

For any Base Image Control not listed above (e.g., `Cinema (Green)`, `Hard Monochrome`, `Monotone`, `Vivid`, `Retro`, `Bleach Bypass`):

1. Ask the user to switch the mode dial to `Av`/`P` (never `U1–U3`) and assign that base mode to an unused `Custom` slot on the camera (optionally setting distinct slider values if inspecting new sliders like Toning or Filter Effect).
2. Run `gr_ble_ctl.py --state-dir <dir> read`.
3. Inspect `base_id`, `count`, and `raw_pairs` in the snapshot to record the exact schema before issuing `set-custom`.

## BLE Capability Boundaries

- **Writable via BLE**: `Custom 1–3` names and Image Control TLV parameters (GR IV fw v1.04+, tested v1.21), `wlan_network_type` (toggle camera Wi-Fi AP ON/OFF), `aperture`, `shutter_speed`, `iso` (`0` = AUTO, signed int32 LE), `ev` (`Av`/`Tv`/`P` only — rejected in `M` mode with GATT error `0x80`), `metering`, `wb` base mode, `date_time` (7B: `uint16_le(year), M, D, h, m, s`).
- **Camera-only (no BLE characteristic exists)**: Saving snapshots to mode dial `U1–U3` (`Save Settings`), White Balance `A-B / G-M` fine shift, Snap Focus exact distance, activating a specific `Custom` slot on the live view, D-Range Correction (`Highlight/Shadow Correction`), editing the 14 built-in factory presets.
- **Single-client & WinRT exclusive-lock constraints**:
  - GR cameras allow only one active BLE client. Turn off Bluetooth on nearby paired phones (`GR WORLD` / `GRade`) so they do not silently preempt the PC.
  - Windows WinRT opens GATT services exclusively on first `get_characteristics_async`; external processes get `ACCESS_DENIED` / `SHARING_VIOLATION` while `gr_ble_bridge.py` runs. Route all reads/writes (including `wlan` and `read-uuid`) through `gr_ble_ctl.py`.

## WLAN Control Service & Local HTTP Photo API

Hardware-verified end-to-end on **RICOH GR IV (v1.21)** (~12.8 MB/s over 5 GHz 802.11ax WPA3-Personal, SHA-256 bit-identical to USB MTP).

### WLAN Control Service (`f37f568f-9071-445d-a938-5441f2e82399`)

| Characteristic | UUID | Format & Notes |
| :--- | :--- | :--- |
| `wlan_network_type` | `9111cdd0-9f01-45c4-a2d4-e09e8fb0424d` | `sint8`, R/W/N (`0x00` = OFF, `0x01` = AP ON) |
| `wlan_ssid` | `90638e5a-e77d-409d-b550-78f7e1ca5ab4` | 33B null-padded UTF-8, R/W (e.g., `GR_xxxxxx`) |
| `wlan_passphrase` | `0f38279c-fe9e-461b-8596-81287e8c9a81` | 64B null-padded UTF-8, R/W (read directly via BLE; no manual menu lookup needed) |

*(Manual camera menu fallback when BLE is not used: unplug USB first, then `MENU -> Setup -> Wireless Communication -> Communication Info.` — note GR IV prioritizes BLE handoff over displaying plaintext Wi-Fi passwords.)*

### Local HTTP Endpoints (`http://192.168.0.1`)

Always bypass Windows system HTTP proxies (`urllib.request.ProxyHandler({})`), otherwise local proxy software intercepts `192.168.0.1`.

| Endpoint | Purpose |
| :--- | :--- |
| `GET /v1/ping` | Liveness check (`errCode: 200`) and camera clock |
| `GET /v1/props` | Model, firmware, battery %, `storages[]` (`in` internal memory, `sd1` microSD, photo/movie counts) |
| `GET /v1/photos` / `?storage=in\|sd1` | Lists `dirs[]` and `files[]` per storage volume |
| `GET /v1/photos/{dir}/{file}/info` | Exact byte `size`, `datetime`, EXIF (`av`/`tv`/`sv`/`xv`), resolution |
| `GET /v1/photos/{dir}/{file}` | Full original file stream (JPEG / DNG / MOV); optional `?size=view` or `?size=thumb` |

### Windows Wi-Fi Connection Gotchas (`gr_wifi_export.py`)

- **Locale-dependent interface name**: Windows names the wireless NIC `WLAN` (zh-CN) or `Wi-Fi` (en-US); `gr_wifi_export.py` auto-detects it from `netsh wlan show interfaces`.
- **WPA3 vs WPA2 auto-detection**: GR IV broadcasts `WPA3-Personal` (`WPA3SAE` + transition mode + `AES`), while GR III/IIIx or alternate settings broadcast `WPA2-Personal` (`WPA2PSK` + `AES`). `gr_wifi_export.py connect` inspects `netsh wlan show networks` and builds the matching `<connectionMode>manual</connectionMode>` profile automatically, then deletes the temp XML.
- **Dual-NIC vs Wi-Fi-only hosts**: Camera AP assigns `192.168.0.x/24` with **no default gateway**, so wired-Ethernet PCs keep full internet access while exporting. On Wi-Fi-only laptops, `net-check` flags `wifi_only_warning: true` because joining the camera AP disconnects internet until `disconnect` runs.
