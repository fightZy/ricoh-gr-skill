"""
Generalized Windows WinRT BLE bridge for Ricoh GR cameras (GR IV / GR III / GR IIIx).

Modes:
  scan    -- Scan advertising Ricoh GR cameras & list paired GR devices.
  unpair  -- Remove stale Windows BLE bonds for Ricoh GR devices (fixes Win11 0.3s drop).
  daemon  -- Watch for a newly paired & connected GR camera, hold GattSession alive,
             register PC name, capture snapshot, and process JSON commands from cmd.json.
"""

import argparse
import asyncio
import datetime
import json
import struct
import sys
import time
from pathlib import Path

from bleak import BleakScanner
from winrt.windows.devices.bluetooth import BluetoothCacheMode, BluetoothLEDevice
from winrt.windows.devices.bluetooth.genericattributeprofile import (
    GattCommunicationStatus,
    GattSession,
)
from winrt.windows.devices.enumeration import DeviceInformation
from winrt.windows.storage.streams import DataReader, DataWriter

# Ricoh BLE Service UUIDs
CAM_INFO_SVC = "9a5ed1c5-74cc-4c50-b5b6-66a48e7ccff1"
SHOOTING_SVC = "9f00f387-8345-4bbc-8b92-b87b52e3091a"
CAM_SVC = "4b445988-caa0-4dd3-941d-37b4f52aca86"
WLAN_SVC = "f37f568f-9071-445d-a938-5441f2e82399"
BT_CTRL_SVC = "0f291746-0c80-4726-87a7-3c501fd3b4b6"

# Characteristic UUIDs
CHARS = {
    # Camera Information
    "manufacturer": "f5666a48-6a74-40ae-a817-3c9b3efb59a6",
    "model": "35fe6272-6aa5-44d9-88e1-f09427f51a71",
    "serial": "0d2fc4d5-5cb3-4cde-b519-445e599957d8",
    "firmware": "b4eb8905-7411-40a6-a367-2834c2157ea7",
    # Camera
    "battery": "875fc41d-4980-434c-a653-fd4a4d4410c4",
    "date_time": "fa46bbdd-8a8f-4796-8cf3-aa58949b130a",
    "camera_name": "ef437870-180a-44ae-affd-99dbd85ade43",
    # Shooting
    "shutter_speed": "d3ce2aed-10fa-4648-833d-cd74c6f35905",
    "aperture": "3911f22d-9771-479d-b2b9-f729d9baf9dc",
    "iso": "206bd02c-78b2-42c4-820a-cf30e0963909",
    "ev": "30bcc8eb-725d-4048-a832-e76ae26a57e9",
    "wb": "2361f4ff-2c7e-4fc5-876b-f9b0efbc06fd",
    "metering": "ed58217e-1839-43b2-bcd7-dc48c36ac0de",
    "shooting_mode": "a3c51525-de3e-4777-a1c2-699e28736fcf",
    # GR IV Custom Image Control slots
    "custom1_name": "30adb439-1bc0-4b8e-9c8b-2bd1892ad6b0",
    "custom2_name": "e799198f-cf3f-4650-9373-b15dda1b618c",
    "custom3_name": "df77dd09-0a48-44aa-9664-2116d03b6fd7",
    "custom1_params": "3e0673e0-1c7b-4f97-8ca6-5c2c8bc56680",
    "custom2_params": "0936b04c-7269-4cef-9f34-07217d40cc55",
    "custom3_params": "cd879e7a-ab9f-4c58-90ed-689bae67ef8e",
    # WLAN
    "wlan_network_type": "9111cdd0-9f01-45c4-a2d4-e09e8fb0424d",
    "wlan_ssid": "90638e5a-e77d-409d-b550-78f7e1ca5ab4",
    "wlan_passphrase": "0f38279c-fe9e-461b-8596-81287e8c9a81",
    # BT Control
    "paired_device_name": "fe3a32f8-a189-42de-a391-bc81ae4daa76",
}

WLAN_MODE_MAP = {"off": 0, "on": 1, "ap": 1}
WLAN_MODE_REV = {0: "OFF", 1: "AP"}

# Verified GR IV Base Image Control IDs
BASE_ID_MAP = {
    "standard": 0,
    "positive": 6,
    "positive_film": 6,
    "negative": 13,
    "negative_film": 13,
    "cinema_yellow": 14,
}
BASE_NAME_MAP = {0: "Standard", 6: "Positive Film", 13: "Negative Film", 14: "Cinema (Yellow)"}

PARAM_NAME_MAP = {
    0: "saturation",
    1: "hue",
    2: "high_low_key",
    3: "contrast",
    4: "contrast_highlight",
    5: "contrast_shadow",
    6: "sharpness",
    8: "cinema_tone",
    19: "shading",
    20: "clarity",
    21: "grain_effect",
    22: "grain_param_22",
    23: "grain_param_23",
}
PARAM_ID_MAP = {v: k for k, v in PARAM_NAME_MAP.items()}

APERTURE_MAP = {
    "auto": 0,
    "2.8": 10, "3.2": 11, "3.5": 12, "4": 13, "4.0": 13, "4.5": 14, "5": 15, "5.0": 15,
    "5.6": 16, "6.3": 17, "7.1": 18, "8": 19, "8.0": 19, "9": 20, "9.0": 20,
    "10": 21, "11": 22, "13": 23, "14": 24, "16": 25,
}
APERTURE_REV = {10: "F2.8", 11: "F3.2", 12: "F3.5", 13: "F4.0", 14: "F4.5", 15: "F5.0",
                16: "F5.6", 17: "F6.3", 18: "F7.1", 19: "F8.0", 20: "F9.0", 21: "F10",
                22: "F11", 23: "F13", 24: "F14", 25: "F16", 0: "AUTO"}

SHUTTER_MAP = {
    "auto": 0, "1/4000": 9, "1/3200": 10, "1/2500": 11, "1/2000": 12, "1/1600": 13,
    "1/1250": 14, "1/1000": 15, "1/800": 16, "1/640": 17, "1/500": 18, "1/400": 19,
    "1/320": 20, "1/250": 21, "1/200": 22, "1/160": 23, "1/125": 24, "1/100": 25,
    "1/80": 26, "1/60": 27, "1/50": 28, "1/40": 29, "1/30": 30, "1/25": 31,
    "1/20": 32, "1/15": 33, "1/13": 34, "1/10": 35, "1/8": 36, "1/6": 37,
    "1/5": 38, "1/4": 39, "1/3": 40, "1/2": 42, "1": 45, "2": 48, "4": 51,
}
SHUTTER_REV = {v: k for k, v in SHUTTER_MAP.items()}

METERING_MAP = {"spot": 0, "center": 1, "evaluative": 2, "multi": 2, "highlight": 3}
METERING_REV = {0: "Spot", 1: "Center-weighted", 2: "Evaluative", 3: "Highlight-weighted"}

WB_MAP = {
    "auto": 0, "daylight": 1, "shade": 2, "cloudy": 3, "incandescent": 4,
    "fluorescent_d": 6, "fluorescent_n": 7, "fluorescent_w": 8, "fluorescent_l": 9,
    "ct": 10, "manual": 13, "cte": 16, "multi_auto": 17,
}
WB_REV = {
    0: "Auto", 1: "Daylight", 2: "Shade", 3: "Cloudy", 4: "Incandescent",
    6: "Fluorescent D", 7: "Fluorescent N", 8: "Fluorescent W", 9: "Fluorescent L",
    10: "CT", 13: "Manual", 16: "CTE", 17: "Multi-P Auto",
}


def s8(b: int) -> int:
    return b - 256 if b >= 128 else b


def u8(v: int) -> int:
    return int(v) & 0xFF


def matches_camera(name: str | None, dev_id: str, filter_name: str | None, filter_addr: str | None) -> bool:
    n = (name or "").upper()
    did = dev_id.lower()
    if filter_addr:
        clean = filter_addr.lower().replace(":", "").replace("-", "")
        return clean in did.replace(":", "").replace("-", "")
    if filter_name:
        return filter_name.upper() in n
    return n.startswith("GR_") or "RICOH" in n


def decode_custom_params(data: bytes) -> dict:
    if len(data) < 4:
        return {"raw_hex": data.hex()}
    ver, res, base_id, cnt = data[0], data[1], data[2], data[3]
    pairs = {}
    raw_pairs = []
    for i in range(min(cnt, (len(data) - 4) // 2)):
        k = data[4 + 2 * i]
        v = data[5 + 2 * i]
        val = s8(v) if k <= 6 or k in (19, 20) else v
        pairs[PARAM_NAME_MAP.get(k, f"id_{k}")] = val
        raw_pairs.append([k, val])
    return {
        "version": ver,
        "base_id": base_id,
        "base_name": BASE_NAME_MAP.get(base_id, f"Unknown({base_id})"),
        "count": cnt,
        "params": pairs,
        "raw_pairs": raw_pairs,
        "hex": data.hex(),
    }


def encode_custom_name(name: str) -> bytes:
    raw = name.encode("utf-8")[:31]
    return raw + b"\x00" * (32 - len(raw))


def encode_custom_params(base_id: int, pairs: list[tuple[int, int]]) -> bytes:
    if len(pairs) > 26:
        raise ValueError("Too many parameter pairs (max 26)")
    buf = bytearray(56)
    buf[0] = 1
    buf[1] = 0
    buf[2] = u8(base_id)
    buf[3] = len(pairs)
    for i, (k, v) in enumerate(pairs):
        buf[4 + 2 * i] = u8(k)
        buf[5 + 2 * i] = u8(v)
    return bytes(buf)


def decode_datetime(data: bytes) -> str:
    if len(data) < 7:
        return data.hex()
    year = struct.unpack_from("<H", data, 0)[0]
    return f"{year:04d}-{data[2]:02d}-{data[3]:02d} {data[4]:02d}:{data[5]:02d}:{data[6]:02d}"


def encode_datetime(dt: datetime.datetime) -> bytes:
    return struct.pack("<HBBBBB", dt.year, dt.month, dt.day, dt.hour, dt.minute, dt.second)


async def read_char(ch) -> tuple[bytes | None, str | None]:
    rr = await ch.read_value_async(BluetoothCacheMode.UNCACHED)
    if rr.status == GattCommunicationStatus.SUCCESS and rr.value is not None:
        r = DataReader.from_buffer(rr.value)
        return bytes([r.read_byte() for _ in range(rr.value.length)]), None
    return None, f"{rr.status.name}(prot={rr.protocol_error})"


async def write_char(ch, data: bytes) -> str:
    w = DataWriter()
    w.write_bytes(data)
    res = await ch.write_value_async(w.detach_buffer())
    return res.name


async def cmd_scan(args):
    print("=== Advertising BLE Devices (Ricoh GR) ===")
    devs = await BleakScanner.discover(timeout=args.timeout, return_adv=True)
    found = 0
    for d, adv in sorted(devs.values(), key=lambda x: x[1].rssi, reverse=True):
        uuids = [u.lower() for u in adv.service_uuids]
        if CAM_INFO_SVC in uuids or matches_camera(d.name, d.address, args.name, args.address):
            found += 1
            print(f"  {d.address} | RSSI={adv.rssi} | Name={d.name!r} | UUIDs={adv.service_uuids}")
    if not found:
        print("  (No advertising Ricoh GR cameras found)")

    print("\n=== Paired Windows BLE Ricoh GR Devices ===")
    aqs = BluetoothLEDevice.get_device_selector_from_pairing_state(True)
    pdevs = await DeviceInformation.find_all_async_aqs_filter(aqs)
    pfound = 0
    for d in pdevs:
        if matches_camera(d.name, d.id, args.name, args.address):
            pfound += 1
            ble = await BluetoothLEDevice.from_id_async(d.id)
            status = ble.connection_status.name if ble else "UNKNOWN"
            if ble:
                ble.close()
            print(f"  Name={d.name!r} | Status={status} | ID={d.id}")
    if not pfound:
        print("  (No paired Ricoh GR devices in Windows)")


async def cmd_unpair(args):
    aqs = BluetoothLEDevice.get_device_selector_from_pairing_state(True)
    pdevs = await DeviceInformation.find_all_async_aqs_filter(aqs)
    count = 0
    for d in pdevs:
        if matches_camera(d.name, d.id, args.name, args.address):
            res = await d.pairing.unpair_async()
            print(f"Unpaired {d.name!r} ({d.id}) -> {res.status.name}")
            count += 1
    if count == 0:
        print("No matching paired Ricoh GR devices found to unpair.")


async def cmd_daemon(args):
    state_dir = Path(args.state_dir)
    state_dir.mkdir(parents=True, exist_ok=True)
    log_file = state_dir / "bridge.log"
    snap_file = state_dir / "snapshot.json"
    cmd_file = state_dir / "cmd.json"
    resp_file = state_dir / "resp.json"

    for f in (cmd_file, resp_file, snap_file):
        f.unlink(missing_ok=True)

    def log(msg: str):
        line = f"[{time.strftime('%H:%M:%S')}] {msg}"
        print(line, flush=True)
        with open(log_file, "a", encoding="utf-8") as fp:
            fp.write(line + "\n")

    log(f"BLE bridge waiting for paired & connected Ricoh GR (state_dir={state_dir})...")
    aqs = BluetoothLEDevice.get_device_selector_from_pairing_state(True)

    ble = None
    while True:
        try:
            devs = await DeviceInformation.find_all_async_aqs_filter(aqs)
            for d in devs:
                if not matches_camera(d.name, d.id, args.name, args.address):
                    continue
                tmp = await BluetoothLEDevice.from_id_async(d.id)
                if not tmp:
                    continue
                di = await DeviceInformation.create_from_id_async(tmp.device_information.id)
                if di.pairing.is_paired and tmp.connection_status.name == "CONNECTED":
                    log(
                        f"CAUGHT LIVE PAIRED SESSION: name={d.name!r} id={d.id} "
                        f"level={di.pairing.protection_level.name}"
                    )
                    ble = tmp
                    break
                tmp.close()
            if ble:
                break
        except Exception as e:
            log(f"Watch error: {e}")
        await asyncio.sleep(0.4)

    await asyncio.sleep(0.8)
    sess = await GattSession.from_device_id_async(ble.bluetooth_device_id)
    sess.maintain_connection = True
    log(f"GattSession held: maintain_connection=True, status={sess.session_status.name}")
    ble.add_connection_status_changed(lambda s, _a: log(f"ConnectionStatus -> {s.connection_status.name}"))

    chars = {}
    svc_res = await ble.get_gatt_services_async(BluetoothCacheMode.UNCACHED)
    log(f"GetServices: {svc_res.status.name}, count={svc_res.services.size}")
    wanted_svcs = {CAM_INFO_SVC, SHOOTING_SVC, CAM_SVC, WLAN_SVC, BT_CTRL_SVC}
    for svc in svc_res.services:
        if str(svc.uuid).lower() in wanted_svcs:
            ch_res = await svc.get_characteristics_async(BluetoothCacheMode.UNCACHED)
            if ch_res.status == GattCommunicationStatus.SUCCESS:
                for ch in ch_res.characteristics:
                    chars[str(ch.uuid).lower()] = ch
    log(f"Cached {len(chars)} Ricoh GATT characteristics.")

    # Register PC name so camera records this host cleanly
    pn_uuid = CHARS["paired_device_name"]
    if pn_uuid in chars:
        try:
            wr = await write_char(chars[pn_uuid], args.pc_name.encode("utf-8")[:31] + b"\x00")
            log(f"Registered Paired Device Name ({args.pc_name!r}) -> {wr}")
        except Exception as e:
            log(f"Register Paired Device Name error: {e}")

    async def capture_snapshot() -> dict:
        snap = {
            "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
            "connected": ble.connection_status.name,
            "camera": {},
            "wlan": {},
            "shooting": {},
            "custom_slots": {},
        }
        # Camera info
        for k in ("manufacturer", "model", "serial", "firmware", "camera_name"):
            u = CHARS[k]
            if u in chars:
                d, err = await read_char(chars[u])
                snap["camera"][k] = d.rstrip(b"\x00").decode("utf-8", errors="replace") if d else f"ERR:{err}"
        if CHARS["date_time"] in chars:
            d, err = await read_char(chars[CHARS["date_time"]])
            snap["camera"]["date_time"] = decode_datetime(d) if d else f"ERR:{err}"
        if CHARS["battery"] in chars:
            d, err = await read_char(chars[CHARS["battery"]])
            snap["camera"]["battery_byte0"] = d[0] if d else f"ERR:{err}"

        # WLAN credentials & AP state
        if CHARS["wlan_network_type"] in chars:
            d, err = await read_char(chars[CHARS["wlan_network_type"]])
            if d is not None and len(d) >= 1:
                snap["wlan"]["network_type"] = WLAN_MODE_REV.get(d[0], f"raw({d[0]})")
                snap["wlan"]["network_type_hex"] = d.hex()
            else:
                snap["wlan"]["network_type"] = f"ERR:{err}"
        for k, out_k in (("wlan_ssid", "ssid"), ("wlan_passphrase", "passphrase")):
            u = CHARS[k]
            if u in chars:
                d, err = await read_char(chars[u])
                snap["wlan"][out_k] = d.rstrip(b"\x00").decode("utf-8", errors="replace") if d is not None else f"ERR:{err}"

        # Shooting params
        for k in ("aperture", "shutter_speed", "iso", "ev", "metering", "wb", "shooting_mode"):
            u = CHARS[k]
            if u not in chars:
                continue
            d, err = await read_char(chars[u])
            if d is None:
                snap["shooting"][k] = f"ERR:{err}"
            elif k == "aperture":
                snap["shooting"][k] = APERTURE_REV.get(s8(d[0]), f"raw({d[0]})")
            elif k == "shutter_speed":
                snap["shooting"][k] = SHUTTER_REV.get(s8(d[0]), f"raw({d[0]})")
            elif k == "iso":
                val = struct.unpack_from("<i", d, 0)[0]
                snap["shooting"][k] = "AUTO" if val == 0 else val
            elif k == "ev":
                v = s8(d[0])
                snap["shooting"][k] = f"{v / 3:+.1f}"
            elif k == "metering":
                snap["shooting"][k] = METERING_REV.get(d[0], f"raw({d[0]})")
            elif k == "wb":
                snap["shooting"][k] = WB_REV.get(s8(d[0]), f"raw({s8(d[0])})")
            else:
                snap["shooting"][k] = d.hex()

        # Custom 1-3 slots (GR IV+)
        for idx in (1, 2, 3):
            nu, pu = CHARS[f"custom{idx}_name"], CHARS[f"custom{idx}_params"]
            if nu in chars or pu in chars:
                slot = {}
                if nu in chars:
                    d, err = await read_char(chars[nu])
                    slot["name"] = d.rstrip(b"\x00").decode("utf-8", errors="replace") if d else f"ERR:{err}"
                    if d:
                        slot["name_hex"] = d.hex()
                if pu in chars:
                    d, err = await read_char(chars[pu])
                    slot["params"] = decode_custom_params(d) if d else {"error": err}
                snap["custom_slots"][f"custom{idx}"] = slot

        snap_file.write_text(json.dumps(snap, indent=2, ensure_ascii=False), encoding="utf-8")
        log(f"Snapshot saved ({snap['camera'].get('model')} fw={snap['camera'].get('firmware')})")
        return snap

    await capture_snapshot()

    last_hb = time.time()
    while True:
        if cmd_file.exists():
            try:
                cmd = json.loads(cmd_file.read_text(encoding="utf-8"))
                cmd_file.unlink(missing_ok=True)
                action = cmd.get("action")
                log(f"Command: {action}")
                result = {"action": action, "ok": True, "details": []}

                if action == "quit":
                    resp_file.write_text(json.dumps(result, indent=2), encoding="utf-8")
                    break

                if action == "read":
                    result["snapshot"] = await capture_snapshot()

                elif action == "read_uuids":
                    req_uuids = [u.lower() for u in cmd.get("uuids", [])]
                    if not req_uuids:
                        req_uuids = sorted(chars.keys())
                    for u in req_uuids:
                        if u not in chars:
                            result["ok"] = False
                            result["details"].append({"uuid": u, "error": "uuid_not_found"})
                            continue
                        d, err = await read_char(chars[u])
                        if d is not None:
                            result["details"].append({
                                "uuid": u,
                                "len": len(d),
                                "hex": d.hex(),
                                "text": d.rstrip(b"\x00").decode("utf-8", errors="replace"),
                            })
                        else:
                            result["ok"] = False
                            result["details"].append({"uuid": u, "error": err})

                elif action == "sync_time":
                    now = datetime.datetime.now()
                    raw = encode_datetime(now)
                    wr = await write_char(chars[CHARS["date_time"]], raw)
                    result["details"].append({"label": "date_time", "target": now.strftime("%Y-%m-%d %H:%M:%S"), "status": wr})
                    await asyncio.sleep(0.2)
                    result["snapshot"] = await capture_snapshot()

                elif action == "write":
                    # Execute each write independently so one rejected char (e.g. EV in M mode) never aborts others
                    for item in cmd.get("writes", []):
                        u = item["uuid"].lower()
                        label = item.get("label", u)
                        raw = bytes.fromhex(item["hex"])
                        if u not in chars:
                            result["ok"] = False
                            result["details"].append({"label": label, "uuid": u, "error": "uuid_not_found"})
                            continue
                        try:
                            wr = await write_char(chars[u], raw)
                            log(f"  WRITE {label} ({len(raw)}B) -> {wr}")
                            entry = {"label": label, "uuid": u, "status": wr, "expected_hex": raw.hex()}
                            if wr != "SUCCESS":
                                result["ok"] = False
                            result["details"].append(entry)
                        except Exception as we:
                            log(f"  WRITE {label} FAILED: {we}")
                            result["ok"] = False
                            result["details"].append({"label": label, "uuid": u, "error": str(we)})
                    await asyncio.sleep(0.3)
                    result["snapshot"] = await capture_snapshot()
                    # Verify readback for custom slots and WLAN network type if written
                    for entry in result["details"]:
                        if entry["uuid"] == CHARS["wlan_network_type"]:
                            entry["verified"] = (
                                result["snapshot"].get("wlan", {}).get("network_type_hex")
                                == entry.get("expected_hex")
                            )
                        for idx in (1, 2, 3):
                            slot_data = result["snapshot"]["custom_slots"].get(f"custom{idx}", {})
                            if entry["uuid"] == CHARS[f"custom{idx}_name"]:
                                entry["verified"] = (slot_data.get("name_hex") == entry.get("expected_hex"))
                            elif entry["uuid"] == CHARS[f"custom{idx}_params"]:
                                entry["verified"] = (slot_data.get("params", {}).get("hex") == entry.get("expected_hex"))

                else:
                    result["ok"] = False
                    result["error"] = f"Unknown action: {action}"

                resp_file.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
            except Exception as e:
                log(f"Command error: {e}")
                resp_file.write_text(json.dumps({"ok": False, "error": str(e)}, indent=2), encoding="utf-8")

        if time.time() - last_hb > 6.0:
            last_hb = time.time()
            if CHARS["model"] in chars:
                try:
                    _d, err = await read_char(chars[CHARS["model"]])
                    if err:
                        log(f"Heartbeat warning: {err}")
                except Exception as e:
                    log(f"Heartbeat exception: {e}")
        await asyncio.sleep(0.25)

    sess.close()
    ble.close()
    log("BLE bridge exited cleanly.")


def main():
    p = argparse.ArgumentParser(description="Ricoh GR Windows WinRT BLE bridge")
    p.add_argument("--name", help="Filter camera BLE name substring (default: GR_ / RICOH)")
    p.add_argument("--address", help="Filter camera BLE MAC address")
    sub = p.add_subparsers(dest="cmd", required=True)

    ps = sub.add_parser("scan")
    ps.add_argument("--timeout", type=float, default=6.0)

    sub.add_parser("unpair")

    pd = sub.add_parser("daemon")
    pd.add_argument("--state-dir", required=True, help="Directory for bridge.log, snapshot.json, cmd.json, resp.json")
    pd.add_argument("--pc-name", default="GR-PC", help="Device name written to Paired Device Name characteristic")

    args = p.parse_args()
    if args.cmd == "scan":
        asyncio.run(cmd_scan(args))
    elif args.cmd == "unpair":
        asyncio.run(cmd_unpair(args))
    elif args.cmd == "daemon":
        asyncio.run(cmd_daemon(args))


if __name__ == "__main__":
    main()
