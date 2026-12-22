# USB MTP, Firmware Updates, and U1–U3 Mechanics

## USB Connection & Capabilities

- **Hardware ID**: Ricoh Imaging USB Vendor ID is `0x25FB` (GR IV MTP PID `0x2123`, Windows driver `WUDFWpdMtp`, `USB\Class_06&SubClass_01&Prot_01`).
- **Verified USB Boundary (GR IV)**:
  - Exposes only one WPD functional category (`Storage`), **`0` vendor-extended MTP opcodes**, and only two writable device properties (`DateTime` and MTP host version string).
  - Ricoh's official Camera USB SDK supports Pentax DSLRs only, not the GR line.
  - **Consequence**: Use USB strictly for reading/backing up media (`Internal Memory` ~53 GB or inserted `microSD`, under `DCIM`) and checking connection/firmware metadata. Use BLE (or mobile `GR WORLD`) for Image Control presets.
- **Common USB Troubleshooting**:
  1. **Status lamp on, black screen**: Camera is off in pure charging mode. Power the camera on (or hold Playback) to mount MTP.
  2. **Invisible to Windows / drops after 2s**: Many USB-C to USB-C cables negotiate PD charging only or hit motherboard chipset quirks. Switch to a known data-capable **USB-A to USB-C** cable plugged directly into a rear motherboard port.
  3. **Wireless disabled while plugged in**: Unplug USB before attempting Bluetooth or Wi-Fi connections.
  4. **Storage visibility**: If a microSD card is inserted, USB mounts the card; with no card inserted, it mounts `Internal Memory`.
- **Windows MTP Export Mechanics (`gr_usb_export.ps1`)**:
  - **STA requirement**: `Shell.Application` `CopyHere` over WPD/MTP requires a Single-Threaded Apartment (`-STA`). PowerShell 7 (`pwsh`) defaults to MTA; `gr_usb_export.ps1` automatically relaunches under `powershell.exe -STA` when needed.
  - **Manifest byte-size verification**: MTP virtual items frequently report placeholder `ModifyDate` (`1899-12-30`), whereas `ExtendedProperty("System.Size")` gives exact byte sizes. `gr_usb_export.ps1` runs bulk `CopyHere` (~30–35 MB/s over USB), detects stalls and retries any remaining files individually, auto-preserves DCIM subfolders if filename collisions exist, and strictly verifies every exported file's byte count without touching camera originals.

## Official Firmware Updates

- **Why firmware version matters**: GR IV v1.01 lacks full `GR WORLD` Image Control sync and electronic shutter; v1.04+ unlocks Image Control write/save; v1.11+ adds electronic shutter (up to `1/16000s` on standard GR IV); v1.21 is the stable rollup (Nov 2026). Check `RICOH GR IV` / `HDF` vs `GR IV Monochrome` (separate firmware branch).
- **Two official methods** (USB cannot flash directly, and internal memory cannot flash):
  1. **Mobile OTA (`GR WORLD` app)**: Simplest path when no microSD/reader is available; pushes firmware wirelessly over BLE + Wi-Fi.
  2. **microSD card flash**: Download official `.zip` from Ricoh Imaging, extract `.bin` to root of an in-camera formatted microSD card, power on while holding `MENU`, select `Execute`.
- **Hard guardrails**: Battery must be fully charged before flashing; loss of power mid-update bricks the camera. Firmware cannot be downgraded; back up important photos first.

## `U1 / U2 / U3` vs `Custom 1 / 2 / 3`

- **`Custom 1–3`** live at the bottom of `MENU -> Shooting Menu -> Image Control`. They store *color/rendering parameters only* and auto-save when edited from **`P / Av / Tv / M`**.
- **`U1 / U2 / U3`** on the top mode dial are *read-only snapshots* bundling exposure mode, aperture/shutter/ISO/EV, WB + WB shift, focus/Snap mode, and the selected Image Control.
- **Classic trap**: Edits made while the dial is set to `U1` revert immediately when turning to `U2` and back unless explicitly saved.
- **Correct save sequence**: Turn dial to `Av` or `M` -> configure all parameters and select the desired `Custom` slot -> `MENU -> Customize Settings (C icon) -> Save Settings` -> assign/overwrite `U1`, `U2`, or `U3`.
- **Hidden menu paths**:
  - `Highlight Correction` & `Shadow Correction`: `MENU -> Shooting Menu -> D-Range Correction` (enabling Highlight Correction raises minimum ISO to `200`).
  - `Bluetooth Pairing`: `MENU -> Setup (wrench) -> Wireless Communication -> Pairing -> Execute Pairing`.
