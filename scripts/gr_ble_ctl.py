"""
CLI client for sending structured commands to a running `gr_ble_bridge.py daemon`.

Subcommands:
  read          -- Read full camera info, WLAN credentials/state, shooting params, and Custom 1-3 slots.
  wlan          -- Read WLAN credentials/state or toggle camera Wi-Fi AP (status|on|off).
  read-uuid     -- Read one or more cached GATT characteristic UUIDs (empty = list/read all).
  set-custom    -- Write name and/or Image Control params to Custom 1, 2, or 3 with readback check.
  set-shooting  -- Set aperture, shutter, ISO, EV, metering, and/or WB.
  sync-time     -- Sync camera clock to local system time.
  quit          -- Gracefully close the live BLE session and exit daemon.
"""

import argparse
import json
import struct
import sys
import time
from pathlib import Path

from gr_ble_bridge import (
    APERTURE_MAP,
    BASE_ID_MAP,
    CHARS,
    METERING_MAP,
    PARAM_ID_MAP,
    SHUTTER_MAP,
    WB_MAP,
    WLAN_MODE_MAP,
    encode_custom_name,
    encode_custom_params,
    u8,
)


def send_cmd(state_dir: Path, payload: dict, timeout: float = 15.0) -> dict:
    cmd_file = state_dir / "cmd.json"
    resp_file = state_dir / "resp.json"
    resp_file.unlink(missing_ok=True)
    cmd_file.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    deadline = time.time() + timeout
    while time.time() < deadline:
        if resp_file.exists():
            return json.loads(resp_file.read_text(encoding="utf-8"))
        time.sleep(0.2)
    raise TimeoutError(f"No response from bridge in {state_dir} after {timeout}s")


def parse_base_id(val: str) -> int:
    key = val.strip().lower().replace(" ", "_")
    if key in BASE_ID_MAP:
        return BASE_ID_MAP[key]
    return int(val, 0)


def parse_pair(item: str) -> tuple[int, int]:
    if "=" not in item:
        raise ValueError(f"Expected key=value, got {item!r}")
    k_str, v_str = item.split("=", 1)
    k_key = k_str.strip().lower()
    if k_key in PARAM_ID_MAP:
        k = PARAM_ID_MAP[k_key]
    else:
        k = int(k_key, 0)
    v = int(v_str.strip(), 0)
    return (k, v)


def build_default_pairs(base_id: int, overrides: dict[int, int]) -> list[tuple[int, int]]:
    # Verified GR IV schemas:
    # Standard (0): 9 pairs (0..6, 19, 20)
    # Positive (6) / Negative (13): 12 pairs (0..6, 19, 20, 21, 22, 23)
    # Cinema Yellow (14): 13 pairs (0..6, 8=1, 19, 20, 21, 22, 23)
    if base_id == 0:
        template = [(0, 0), (1, 0), (2, 0), (3, 0), (4, 0), (5, 0), (6, 0), (19, 0), (20, 0)]
    elif base_id in (6, 13):
        template = [
            (0, 0), (1, 0), (2, 0), (3, 0), (4, 0), (5, 0), (6, 0),
            (19, 0), (20, 0), (21, 0), (22, 1), (23, 1),
        ]
    elif base_id == 14:
        template = [
            (0, 0), (1, 0), (2, 0), (3, 0), (4, 0), (5, 0), (6, 0),
            (8, 1), (19, 0), (20, 0), (21, 0), (22, 1), (23, 1),
        ]
    else:
        # Unknown/calibrated base: require caller to pass explicit ordered pairs
        return sorted(overrides.items())

    out = []
    seen = set()
    for k, default_v in template:
        out.append((k, overrides.get(k, default_v)))
        seen.add(k)
    for k, v in overrides.items():
        if k not in seen:
            out.append((k, v))
    out.sort(key=lambda kv: kv[0])
    return out


def main():
    p = argparse.ArgumentParser(description="Control a running Ricoh GR BLE bridge daemon")
    p.add_argument("--state-dir", required=True)
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("read")
    sub.add_parser("sync-time")
    sub.add_parser("quit")

    pw = sub.add_parser("wlan", help="Inspect WLAN credentials or toggle camera Wi-Fi AP")
    pw.add_argument("--mode", choices=["status", "on", "off"], default="status")

    pru = sub.add_parser("read-uuid", help="Read specific cached GATT characteristic UUID(s)")
    pru.add_argument("uuids", nargs="*", help="Characteristic UUIDs to read (omit to read all cached)")

    pc = sub.add_parser("set-custom")
    pc.add_argument("--slot", type=int, choices=[1, 2, 3], required=True)
    pc.add_argument("--name", help="Custom slot name (ASCII/UTF-8, max 31 bytes)")
    pc.add_argument("--base", help="Base Image Control (standard|positive|negative|cinema_yellow|<int>)")
    pc.add_argument(
        "--param",
        action="append",
        default=[],
        help="Parameter override as name=val or id=val (repeatable, e.g. --param saturation=2 --param contrast_highlight=-3)",
    )
    pc.add_argument("--grain", choices=["off", "on"], help="Shorthand for verified grain bytes (off=0/1/1, on=1/2/1)")

    ps = sub.add_parser("set-shooting")
    ps.add_argument("--aperture", help="e.g. 2.8, 3.5, 4.0, 5.6, 8, auto")
    ps.add_argument("--shutter", help="e.g. 1/60, 1/125, 1/250, 1/1000, auto")
    ps.add_argument("--iso", help="e.g. auto, 100, 200, 400, 800, 1600")
    ps.add_argument("--ev", type=float, help="EV compensation in 1/3 steps (e.g. +0.3, -0.7; Av/Tv/P only)")
    ps.add_argument("--metering", choices=sorted(METERING_MAP.keys()))
    ps.add_argument("--wb", choices=sorted(WB_MAP.keys()))

    args = p.parse_args()
    state_dir = Path(args.state_dir)

    if args.cmd in ("read", "sync-time", "quit"):
        action = args.cmd.replace("-", "_")
        resp = send_cmd(state_dir, {"action": action})
        print(json.dumps(resp, indent=2, ensure_ascii=False))
        sys.exit(0 if resp.get("ok") else 1)

    if args.cmd == "wlan":
        if args.mode == "status":
            resp = send_cmd(state_dir, {"action": "read"})
            wlan = resp.get("snapshot", {}).get("wlan", {})
            print(json.dumps({"ok": resp.get("ok"), "wlan": wlan}, indent=2, ensure_ascii=False))
            sys.exit(0 if resp.get("ok") else 1)
        val = WLAN_MODE_MAP[args.mode]
        resp = send_cmd(
            state_dir,
            {
                "action": "write",
                "writes": [
                    {
                        "label": f"WLAN_NetworkType({args.mode.upper()})",
                        "uuid": CHARS["wlan_network_type"],
                        "hex": bytes([u8(val)]).hex(),
                    }
                ],
            },
        )
        out = {
            "ok": resp.get("ok"),
            "details": resp.get("details", []),
            "wlan": resp.get("snapshot", {}).get("wlan", {}),
        }
        print(json.dumps(out, indent=2, ensure_ascii=False))
        all_verified = all(d.get("verified", True) and d.get("status") == "SUCCESS" for d in resp.get("details", []))
        print(f"ALL_VERIFIED={all_verified}")
        sys.exit(0 if (resp.get("ok") and all_verified) else 1)

    if args.cmd == "read-uuid":
        resp = send_cmd(state_dir, {"action": "read_uuids", "uuids": args.uuids})
        print(json.dumps(resp, indent=2, ensure_ascii=False))
        sys.exit(0 if resp.get("ok") else 1)

    if args.cmd == "set-custom":
        writes = []
        if args.name is not None:
            writes.append({
                "label": f"Custom{args.slot}_Name",
                "uuid": CHARS[f"custom{args.slot}_name"],
                "hex": encode_custom_name(args.name).hex(),
            })
        if args.base is not None:
            base_id = parse_base_id(args.base)
            overrides = {}
            if args.grain == "off":
                overrides.update({21: 0, 22: 1, 23: 1})
            elif args.grain == "on":
                overrides.update({21: 1, 22: 2, 23: 1})
            for item in args.param:
                k, v = parse_pair(item)
                overrides[k] = v
            pairs = build_default_pairs(base_id, overrides)
            writes.append({
                "label": f"Custom{args.slot}_Params",
                "uuid": CHARS[f"custom{args.slot}_params"],
                "hex": encode_custom_params(base_id, pairs).hex(),
            })
        if not writes:
            raise SystemExit("Provide --name and/or --base.")
        resp = send_cmd(state_dir, {"action": "write", "writes": writes})
        print(json.dumps(resp, indent=2, ensure_ascii=False))
        all_verified = all(d.get("verified", True) and d.get("status") == "SUCCESS" for d in resp.get("details", []))
        print(f"ALL_VERIFIED={all_verified}")
        sys.exit(0 if (resp.get("ok") and all_verified) else 1)

    if args.cmd == "set-shooting":
        writes = []
        if args.aperture is not None:
            key = args.aperture.lower().lstrip("f")
            if key not in APERTURE_MAP:
                raise SystemExit(f"Unsupported aperture: {args.aperture}")
            writes.append({"label": f"Aperture({args.aperture})", "uuid": CHARS["aperture"], "hex": bytes([u8(APERTURE_MAP[key])]).hex()})
        if args.shutter is not None:
            key = args.shutter.lower().rstrip("s")
            if key not in SHUTTER_MAP:
                raise SystemExit(f"Unsupported shutter: {args.shutter}")
            writes.append({"label": f"Shutter({args.shutter})", "uuid": CHARS["shutter_speed"], "hex": bytes([u8(SHUTTER_MAP[key])]).hex()})
        if args.iso is not None:
            val = 0 if args.iso.lower() == "auto" else int(args.iso)
            writes.append({"label": f"ISO({args.iso})", "uuid": CHARS["iso"], "hex": struct.pack("<i", val).hex()})
        if args.ev is not None:
            steps = round(args.ev * 3)
            writes.append({"label": f"EV({args.ev:+.1f})", "uuid": CHARS["ev"], "hex": bytes([u8(steps)]).hex()})
        if args.metering is not None:
            writes.append({"label": f"Metering({args.metering})", "uuid": CHARS["metering"], "hex": bytes([METERING_MAP[args.metering]]).hex()})
        if args.wb is not None:
            writes.append({"label": f"WB({args.wb})", "uuid": CHARS["wb"], "hex": bytes([u8(WB_MAP[args.wb])]).hex()})
        if not writes:
            raise SystemExit("Provide at least one shooting option.")
        resp = send_cmd(state_dir, {"action": "write", "writes": writes})
        print(json.dumps(resp, indent=2, ensure_ascii=False))
        sys.exit(0 if resp.get("ok") else 1)


if __name__ == "__main__":
    main()
