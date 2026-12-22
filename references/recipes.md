# Ricoh GR IV Color Science, Recipes & Flash Tuning

## GR IV Color Mechanics (Easy-to-Invert Gotchas)

- **Hue Slider Direction** (color-wheel rotation, *not* simple green-magenta):
  - **Negative Hue (`-1`, `-2`)**: Pulls aggressive orange/yellow cast toward clean natural/rosy skin — use for **portraits**.
  - **Positive Hue (`+1`, `+2`)**: Rotates reds toward orange/yellow and blues/greens toward crisp cyan/teal — use for **skies, sea, and travel landscapes**; avoid on portraits unless aiming for a yellow tint.
- **Avoid "Samey" Slots**: Positive Film flattened with negative contrast looks almost identical to Negative Film. Differentiate slots clearly by contrast curve, clarity, and base engine:
  - **Travel / Landscape**: `Positive Film` with positive contrast (`+1`) and positive clarity (`+2`).
  - **Natural High-End Portrait**: `Standard` (cleanest, zero yellow/green cast, no coarse grain) with slight desaturation (`-1`), high-key lift (`+2`), soft contrast (`-2`), highlight protection (`-3`), shadow lift (`+2`), and soft clarity (`-3`, subtle black-mist feel).
  - **Sunset / Vintage / Night**: `Cinema (Yellow)` (warm) or `Cinema (Green)` (cool teal shadows), protecting highlights at `-3`.
- **14 Built-in Presets Are Editable Too**: Beyond the 3 BLE-writable `Custom 1–3` slots, every factory preset (`Cinema (Green)`, `Hard Monochrome`, etc.) retains its own manual slider tweaks in-camera.

## Flash Photography Principles (GR IV Leaf Shutter)

- **Leaf Shutter Sync Advantage**: Mechanical leaf shutter syncs flash across full speed range (up to ~`1/2500s` at `F2.8`, `1/4000s` stopped down) — ideal for daytime backlit fill flash. Keep **mechanical shutter** active when using flash (electronic shutter added in v1.11+ does not sync flash).
- **Direct Flash Anti-Clipping Formula**: Direct on-camera flash makes skin look shiny/blown-out unless `Contrast (Highlight)` is pulled to **`-3`**, `Clarity` is softened (`-1` to `-2`), and `WB` is set to `Daylight`/`Flash` with a slight warm-rosy shift (`A2 / M1`).
- **Dark Background Trap in `M` Mode**: Locking `M` + `F5.6` + `1/125s` + fixed `ISO 400` yields black backgrounds indoors or without flash. For bright, balanced night + flash shooting, use **`M` + `ISO AUTO`** (`F3.5`, `1/60s`, leveraging GR IV IBIS) plus lifted shadows (`+2`) and `Shading = 0`; tighten to `F5.6` / `1/125s` / fixed `ISO 400` only for deliberate dark-background paparazzi flash with a manual strobe.

## Verified Reference Starting Pack (`Custom 1–3` + `U1–U3`)

| Slot / Dial | Name | Base (`base_id`) | Key Params | Dial & Exposure Pairing |
| :--- | :--- | :--- | :--- | :--- |
| `Custom 1` / `U1` | `Travel Pos` | `Positive Film` (`6`) | Sat `+2`, Hue `+1`, Key `0`, Con `+1`, Hi `-1`, Shd `+1`, Shp `+1`, Vign `-1`, Cla `+2`, Grain Off | `Av`, `F5.6`, `EV +0.3`, `ISO AUTO`, `Evaluative`, `Daylight` (`B1/M1`) |
| `Custom 2` / `U2` | `Silk Port` | `Standard` (`0`) | Sat `-1`, Hue `-1`, Key `+2`, Con `-2`, Hi `-3`, Shd `+2`, Shp `-1`, Vign `0`, Cla `-3` | `Av`, `F2.8`, `EV +0.3`, `ISO AUTO`, `Evaluative`, `Auto WB` (`M1–M2`), Face/Eye AF |
| `Custom 3` / `U3` | `Sunset CinY` | `Cinema (Yellow)` (`14`) | Sat `+1`, Hue `0`, Key `+1`, Con `-1`, Hi `-3`, Shd `+2`, Shp `0`, Tone `1`, Vign `0`, Cla `-1`, Grain On | `M`, `F3.5`, `1/60s`, `ISO AUTO`, `Evaluative`, `Daylight` (`A2/M1`), `D-Range Correction` on |
