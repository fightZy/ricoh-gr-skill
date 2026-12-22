"""
Generalized Windows Wi-Fi connector & HTTP media exporter for Ricoh GR cameras
(GR IV / GR III / GR IIIx) over the camera's local Wi-Fi AP (http://192.168.0.1).

Subcommands:
  net-check  -- Inspect active Windows network adapters and warn if Wi-Fi is the sole internet link.
  connect    -- Auto-detect Windows Wi-Fi interface & camera security (WPA3/WPA2), connect, and verify /v1/ping.
  disconnect -- Disconnect the Windows Wi-Fi interface (optionally deleting the saved profile).
  info       -- Query camera /v1/props (model, firmware, battery, storages in/sd1, photo/movie counts).
  list       -- List DCIM directories and files (optionally with EXIF/size via /info).
  export     -- Stream-download photos/videos with proxy bypass, optional date/ext filter, and byte verification.
"""

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from xml.sax.saxutils import escape as xml_escape

DEFAULT_BASE_URL = "http://192.168.0.1"


def make_opener():
    # Always bypass Windows system HTTP proxies (e.g. Clash/v2ray) for local camera AP 192.168.0.1
    return urllib.request.build_opener(urllib.request.ProxyHandler({}))


def http_get_json(base_url: str, path: str, timeout: float = 10.0) -> dict:
    url = f"{base_url.rstrip('/')}{path}"
    req = urllib.request.Request(url, headers={"User-Agent": "RicohGR-Skill"})
    with make_opener().open(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", errors="replace"))


def run_netsh(args: list[str]) -> tuple[int, str]:
    cp = subprocess.run(
        ["netsh"] + args,
        capture_output=True,
        text=True,
        errors="replace",
    )
    out = (cp.stdout or "") + ("\n" + cp.stderr if cp.stderr else "")
    return cp.returncode, out.strip()


def detect_wlan_interface(explicit: str | None = None) -> str:
    if explicit:
        return explicit
    rc, out = run_netsh(["wlan", "show", "interfaces"])
    if rc == 0:
        # Works across English ("Name : Wi-Fi") and Chinese ("名称 : WLAN") Windows locales
        for line in out.splitlines():
            m = re.match(r"^\s*(?:Name|名称)\s*:\s*(.+?)\s*$", line)
            if m:
                return m.group(1)
    raise RuntimeError("No Windows Wi-Fi interface detected via `netsh wlan show interfaces`.")


def detect_ssid_security(interface: str, ssid: str, scan_timeout: float = 15.0) -> tuple[str, str]:
    """
    Poll visible Wi-Fi networks and return (auth_xml, enc_xml) matching the camera's broadcast:
      WPA3-Personal -> ('WPA3SAE', 'AES')
      WPA2-Personal -> ('WPA2PSK', 'AES')
      Open          -> ('open', 'none')
    """
    deadline = time.time() + scan_timeout
    while time.time() < deadline:
        rc, out = run_netsh(["wlan", "show", "networks", f"interface={interface}"])
        if rc == 0:
            lines = out.splitlines()
            for i, line in enumerate(lines):
                m = re.match(r"^\s*SSID\s+\d+\s*:\s*(.*)$", line)
                if m and m.group(1).strip() == ssid:
                    block = "\n".join(lines[i : i + 6]).upper()
                    if "WPA3" in block:
                        return ("WPA3SAE", "AES")
                    if "WPA2" in block:
                        return ("WPA2PSK", "AES")
                    if "OPEN" in block or "开放" in block:
                        return ("open", "none")
                    return ("WPA2PSK", "AES")
        time.sleep(1.5)
    raise TimeoutError(
        f"SSID {ssid!r} not visible on interface {interface!r} after {scan_timeout:.0f}s. "
        "Ensure camera Wi-Fi AP is turned on."
    )


def build_wlan_profile_xml(ssid: str, passphrase: str, auth: str, enc: str) -> str:
    s_esc = xml_escape(ssid)
    p_esc = xml_escape(passphrase)
    transition = ""
    if auth == "WPA3SAE":
        transition = '\n\t\t\t\t<transitionMode xmlns="http://www.microsoft.com/networking/WLAN/profile/v4">true</transitionMode>'
    shared_key = ""
    if auth != "open":
        shared_key = f"""
\t\t\t<sharedKey>
\t\t\t\t<keyType>passPhrase</keyType>
\t\t\t\t<protected>false</protected>
\t\t\t\t<keyMaterial>{p_esc}</keyMaterial>
\t\t\t</sharedKey>"""
    return f"""<?xml version="1.0"?>
<WLANProfile xmlns="http://www.microsoft.com/networking/WLAN/profile/v1">
\t<name>{s_esc}</name>
\t<SSIDConfig>
\t\t<SSID>
\t\t\t<name>{s_esc}</name>
\t\t</SSID>
\t</SSIDConfig>
\t<connectionType>ESS</connectionType>
\t<connectionMode>manual</connectionMode>
\t<MSM>
\t\t<security>
\t\t\t<authEncryption>
\t\t\t\t<authentication>{auth}</authentication>
\t\t\t\t<encryption>{enc}</encryption>
\t\t\t\t<useOneX>false</useOneX>{transition}
\t\t\t</authEncryption>{shared_key}
\t\t</security>
\t</MSM>
</WLANProfile>
"""


def cmd_net_check(args):
    ps = (
        "$routes = @(Get-NetRoute -DestinationPrefix '0.0.0.0/0' -ErrorAction SilentlyContinue | "
        "Sort-Object RouteMetric | Select-Object InterfaceAlias, NextHop, RouteMetric); "
        "$adapters = @(Get-NetAdapter | Where-Object Status -eq 'Up' | "
        "Select-Object Name, InterfaceDescription, MediaType, LinkSpeed); "
        "@{routes=$routes; adapters=$adapters} | ConvertTo-Json -Depth 4 -Compress"
    )
    cp = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True, errors="replace")
    routes = []
    adapters = []
    if cp.returncode == 0 and cp.stdout.strip():
        parsed = json.loads(cp.stdout)
        r_raw = parsed.get("routes") or []
        a_raw = parsed.get("adapters") or []
        routes = r_raw if isinstance(r_raw, list) else [r_raw]
        adapters = a_raw if isinstance(a_raw, list) else [a_raw]

    wlan_iface = None
    wlan_state = "unknown"
    wlan_ssid = None
    try:
        wlan_iface = detect_wlan_interface(args.interface)
        _, out = run_netsh(["wlan", "show", "interfaces"])
        for line in out.splitlines():
            ms = re.match(r"^\s*(?:State|状态)\s*:\s*(.+?)\s*$", line)
            if ms:
                wlan_state = ms.group(1)
            mn = re.match(r"^\s*SSID\s*:\s*(.+?)\s*$", line)
            if mn:
                wlan_ssid = mn.group(1)
    except Exception:
        pass

    non_wlan_routes = [r for r in routes if r.get("InterfaceAlias") != wlan_iface]
    has_non_wifi_uplink = len(non_wlan_routes) > 0
    wifi_only = (not has_non_wifi_uplink) and (wlan_iface is not None)
    print(
        json.dumps(
            {
                "wlan_interface": wlan_iface,
                "wlan_state": wlan_state,
                "wlan_ssid": wlan_ssid,
                "default_routes": routes,
                "active_adapters": adapters,
                "has_non_wifi_uplink": has_non_wifi_uplink,
                "wifi_only_warning": wifi_only,
            },
            indent=2,
            ensure_ascii=False,
        )
    )


def cmd_connect(args):
    ssid = args.ssid
    passphrase = args.passphrase
    if args.state_dir:
        snap_path = Path(args.state_dir) / "snapshot.json"
        if not snap_path.exists():
            raise SystemExit(f"snapshot.json not found in {args.state_dir}")
        snap = json.loads(snap_path.read_text(encoding="utf-8"))
        wlan = snap.get("wlan", {})
        ssid = ssid or wlan.get("ssid")
        passphrase = passphrase or wlan.get("passphrase")
    if not ssid:
        raise SystemExit("Provide --ssid (or --state-dir with snapshot.json containing wlan.ssid).")

    iface = detect_wlan_interface(args.interface)
    auth, enc = detect_ssid_security(iface, ssid, scan_timeout=args.scan_timeout)
    if auth != "open" and not passphrase:
        raise SystemExit(f"Network {ssid!r} requires {auth}; provide --passphrase or --state-dir.")

    xml_text = build_wlan_profile_xml(ssid, passphrase or "", auth, enc)
    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile("w", suffix=".xml", delete=False, encoding="utf-8") as tf:
            tf.write(xml_text)
            tmp_path = tf.name
        rc, out = run_netsh(["wlan", "add", "profile", f"filename={tmp_path}", f"interface={iface}"])
        if rc != 0:
            raise RuntimeError(f"netsh add profile failed: {out}")
    finally:
        if tmp_path and os.path.exists(tmp_path):
            os.unlink(tmp_path)

    rc, out = run_netsh(["wlan", "connect", f"name={ssid}", f"interface={iface}"])
    if rc != 0:
        raise RuntimeError(f"netsh connect failed: {out}")

    # Wait for HTTP /v1/ping to respond
    deadline = time.time() + args.connect_timeout
    last_err = None
    ping_data = None
    while time.time() < deadline:
        try:
            ping_data = http_get_json(args.base_url, "/v1/ping", timeout=3.0)
            if ping_data.get("errCode") == 200:
                break
        except Exception as e:
            last_err = str(e)
        time.sleep(1.0)

    if not ping_data or ping_data.get("errCode") != 200:
        raise SystemExit(
            f"Connected Wi-Fi profile {ssid!r} on {iface!r}, but {args.base_url}/v1/ping did not respond: {last_err}"
        )

    print(
        json.dumps(
            {
                "ok": True,
                "interface": iface,
                "ssid": ssid,
                "auth": auth,
                "encryption": enc,
                "base_url": args.base_url,
                "ping": ping_data,
            },
            indent=2,
            ensure_ascii=False,
        )
    )


def cmd_disconnect(args):
    iface = detect_wlan_interface(args.interface)
    rc, out = run_netsh(["wlan", "disconnect", f"interface={iface}"])
    res = {"ok": rc == 0, "interface": iface, "disconnect_output": out}
    if args.delete_profile:
        rc2, out2 = run_netsh(["wlan", "delete", "profile", f"name={args.delete_profile}", f"interface={iface}"])
        res["delete_profile"] = {"ok": rc2 == 0, "output": out2}
    print(json.dumps(res, indent=2, ensure_ascii=False))
    sys.exit(0 if res["ok"] else 1)


def get_target_storages(base_url: str, requested_storage: str | None) -> list[str | None]:
    if requested_storage:
        return [requested_storage]
    try:
        props = http_get_json(base_url, "/v1/props", timeout=8.0)
        storages = props.get("storages") or []
        equipped = [s["name"] for s in storages if s.get("equipped") and s.get("available")]
        if equipped:
            return equipped
    except Exception:
        pass
    return [None]


def list_media_entries(
    base_url: str,
    requested_storage: str | None,
    ext_filter: set[str],
) -> list[dict]:
    storages = get_target_storages(base_url, requested_storage)
    entries = []
    seen = set()
    for st in storages:
        ep = f"/v1/photos?storage={urllib.parse.quote(st)}" if st else "/v1/photos"
        try:
            data = http_get_json(base_url, ep, timeout=15.0)
        except urllib.error.HTTPError:
            if st is not None:
                data = http_get_json(base_url, "/v1/photos", timeout=15.0)
            else:
                raise
        for d in data.get("dirs", []):
            dname = d.get("name", "")
            for fname in d.get("files", []):
                ext = Path(fname).suffix.upper()
                if ext_filter and ext not in ext_filter:
                    continue
                key = (st or "", dname, fname)
                if key in seen:
                    continue
                seen.add(key)
                entries.append({"storage": st, "dir": dname, "file": fname, "ext": ext})
    return entries


def fetch_photo_info(base_url: str, entry: dict) -> dict | None:
    q = f"?storage={urllib.parse.quote(entry['storage'])}" if entry.get("storage") else ""
    ep = f"/v1/photos/{urllib.parse.quote(entry['dir'])}/{urllib.parse.quote(entry['file'])}/info{q}"
    try:
        return http_get_json(base_url, ep, timeout=8.0)
    except Exception:
        return None


def cmd_info(args):
    props = http_get_json(args.base_url, "/v1/props", timeout=10.0)
    summary = {
        "model": props.get("model"),
        "firmware": props.get("firmwareVersion"),
        "serial": props.get("serialNo"),
        "macAddress": props.get("macAddress"),
        "battery": props.get("battery"),
        "hot": props.get("hot"),
        "storages": props.get("storages", []),
    }
    print(json.dumps(summary, indent=2, ensure_ascii=False))


def parse_ext_filter(raw: str | None) -> set[str]:
    if not raw:
        return set()
    out = set()
    for part in raw.split(","):
        p = part.strip().upper()
        if not p:
            continue
        out.add(p if p.startswith(".") else f".{p}")
    return out


def cmd_list(args):
    ext_filter = parse_ext_filter(args.ext)
    entries = list_media_entries(args.base_url, args.storage, ext_filter)
    if args.with_info:
        for e in entries:
            info = fetch_photo_info(args.base_url, e)
            if info:
                e["size"] = info.get("size")
                e["datetime"] = info.get("datetime")
                e["resolution"] = info.get("resolution")
    by_ext = {}
    for e in entries:
        by_ext[e["ext"]] = by_ext.get(e["ext"], 0) + 1
    out = {
        "count": len(entries),
        "by_ext": by_ext,
        "entries": entries if args.verbose or len(entries) <= 30 else entries[:10] + [{"...": f"{len(entries)-20} omitted"}] + entries[-10:],
    }
    print(json.dumps(out, indent=2, ensure_ascii=False))


def download_file(opener, url: str, target_path: Path, expected_size: int | None = None, retries: int = 2) -> int:
    part_path = target_path.with_suffix(target_path.suffix + ".part")
    last_err = None
    for attempt in range(retries + 1):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "RicohGR-Skill"})
            with opener.open(req, timeout=60) as resp:
                cl_hdr = resp.headers.get("Content-Length")
                cl = int(cl_hdr) if cl_hdr and cl_hdr.isdigit() else None
                written = 0
                with open(part_path, "wb") as fp:
                    while True:
                        chunk = resp.read(262144)
                        if not chunk:
                            break
                        fp.write(chunk)
                        written += len(chunk)
                if cl is not None and written != cl:
                    raise IOError(f"Short read: got {written}B, Content-Length={cl}B")
                if expected_size is not None and written != expected_size:
                    raise IOError(f"Size mismatch: got {written}B, expected {expected_size}B")
                os.replace(part_path, target_path)
                return written
        except Exception as e:
            last_err = e
            if part_path.exists():
                part_path.unlink(missing_ok=True)
            if attempt < retries:
                time.sleep(1.0)
    raise RuntimeError(f"Failed downloading {url}: {last_err}")


def cmd_export(args):
    dest = Path(args.dest)
    ext_filter = parse_ext_filter(args.ext)
    entries = list_media_entries(args.base_url, args.storage, ext_filter)

    need_info = bool(args.since or args.until or args.skip_existing)
    filtered = []
    for e in entries:
        info = fetch_photo_info(args.base_url, e) if need_info else None
        dt_str = (info or {}).get("datetime", "")
        size_val = (info or {}).get("size")
        if args.since and dt_str and dt_str[:10] < args.since:
            continue
        if args.until and dt_str and dt_str[:10] > args.until:
            continue
        e["size"] = size_val
        e["datetime"] = dt_str
        filtered.append(e)

    if args.limit and args.limit > 0:
        filtered = filtered[: args.limit]

    # Auto-preserve subfolders if duplicate filenames exist
    names = [e["file"] for e in filtered]
    preserve = args.preserve_subfolders or (len(names) != len(set(names)))
    if preserve and not args.preserve_subfolders:
        print("Detected duplicate filenames across directories; preserving DCIM subfolders.", flush=True)

    print(f"Matched {len(filtered)} file(s) for export -> {dest}", flush=True)
    if args.dry_run or not filtered:
        for e in filtered[:20]:
            print(f"  [DRY-RUN] {e['dir']}/{e['file']} size={e.get('size')} dt={e.get('datetime')}")
        if len(filtered) > 20:
            print(f"  ... ({len(filtered) - 20} more)")
        if not filtered:
            print("ALL_VERIFIED=True")
        return

    dest.mkdir(parents=True, exist_ok=True)
    opener = make_opener()
    t0 = time.perf_counter()
    downloaded = 0
    skipped = 0
    total_bytes = 0
    failed = []

    for idx, e in enumerate(filtered, 1):
        tdir = (dest / e["dir"]) if preserve else dest
        tdir.mkdir(parents=True, exist_ok=True)
        tpath = tdir / e["file"]

        if args.skip_existing and tpath.exists():
            local_sz = tpath.stat().st_size
            if e.get("size") is None or local_sz == e["size"]:
                skipped += 1
                total_bytes += local_sz
                continue

        q = f"?storage={urllib.parse.quote(e['storage'])}" if e.get("storage") else ""
        url = f"{args.base_url.rstrip('/')}/v1/photos/{urllib.parse.quote(e['dir'])}/{urllib.parse.quote(e['file'])}{q}"
        try:
            nbytes = download_file(opener, url, tpath, expected_size=e.get("size"))
            downloaded += 1
            total_bytes += nbytes
        except Exception as err:
            failed.append(f"{e['dir']}/{e['file']}: {err}")

        if idx % 10 == 0 or idx == len(filtered):
            dt = max(time.perf_counter() - t0, 0.001)
            print(
                f"Progress: {idx}/{len(filtered)} (downloaded={downloaded}, skipped={skipped}, "
                f"{total_bytes/1048576:.1f} MB, {total_bytes/1048576/dt:.1f} MB/s)",
                flush=True,
            )

    elapsed = max(time.perf_counter() - t0, 0.001)
    print("=== FINAL VERIFICATION ===")
    print(f"Verified : {downloaded + skipped}/{len(filtered)} (downloaded={downloaded}, skipped={skipped})")
    print(f"TotalSize: {total_bytes / 1048576:.2f} MB in {elapsed:.1f}s (~{total_bytes/1048576/elapsed:.1f} MB/s)")
    if failed:
        print(f"FAILED ({len(failed)}):")
        for f in failed[:20]:
            print(f"  - {f}")
        print("ALL_VERIFIED=False")
        sys.exit(2)
    print("ALL_VERIFIED=True")


def main():
    p = argparse.ArgumentParser(description="Ricoh GR Windows Wi-Fi connector and HTTP media exporter")
    p.add_argument("--base-url", default=DEFAULT_BASE_URL, help="Camera HTTP base URL (default: http://192.168.0.1)")
    sub = p.add_subparsers(dest="cmd", required=True)

    pn = sub.add_parser("net-check", help="Check active network adapters and Wi-Fi-only warning")
    pn.add_argument("--interface", help="Explicit Windows Wi-Fi interface name")

    pc = sub.add_parser("connect", help="Connect Windows Wi-Fi to camera AP and verify /v1/ping")
    pc.add_argument("--state-dir", help="BLE bridge state dir containing snapshot.json with wlan credentials")
    pc.add_argument("--ssid", help="Camera Wi-Fi SSID (overrides snapshot.json)")
    pc.add_argument("--passphrase", help="Camera Wi-Fi passphrase (overrides snapshot.json)")
    pc.add_argument("--interface", help="Explicit Windows Wi-Fi interface name (auto-detected if omitted)")
    pc.add_argument("--scan-timeout", type=float, default=15.0)
    pc.add_argument("--connect-timeout", type=float, default=15.0)

    pd = sub.add_parser("disconnect", help="Disconnect Windows Wi-Fi interface from camera AP")
    pd.add_argument("--interface", help="Explicit Windows Wi-Fi interface name (auto-detected if omitted)")
    pd.add_argument("--delete-profile", help="Optional Wi-Fi profile name to delete after disconnect")

    sub.add_parser("info", help="Query camera /v1/props and storage counts")

    pl = sub.add_parser("list", help="List photos/videos on camera")
    pl.add_argument("--storage", help="Storage name (e.g. in, sd1; omit to auto-detect equipped storages)")
    pl.add_argument("--ext", help="Comma-separated extensions (e.g. .jpg,.dng,.mov)")
    pl.add_argument("--with-info", action="store_true", help="Fetch /info metadata for each file")
    pl.add_argument("--verbose", action="store_true", help="Print full list even when >30 files")

    pe = sub.add_parser("export", help="Download photos/videos over Wi-Fi with byte verification")
    pe.add_argument("--dest", required=True, help="Destination directory on PC")
    pe.add_argument("--storage", help="Storage name (e.g. in, sd1; omit to auto-detect)")
    pe.add_argument("--ext", help="Comma-separated extensions (e.g. .jpg,.dng)")
    pe.add_argument("--since", help="Only export files with EXIF date >= YYYY-MM-DD")
    pe.add_argument("--until", help="Only export files with EXIF date <= YYYY-MM-DD")
    pe.add_argument("--skip-existing", action="store_true", help="Skip files already present with matching size")
    pe.add_argument("--preserve-subfolders", action="store_true", help="Keep DCIM subfolder names under --dest")
    pe.add_argument("--limit", type=int, default=0, help="Max files to export (0 = unlimited)")
    pe.add_argument("--dry-run", action="store_true", help="Show matched files without downloading")

    args = p.parse_args()
    if args.cmd == "net-check":
        cmd_net_check(args)
    elif args.cmd == "connect":
        cmd_connect(args)
    elif args.cmd == "disconnect":
        cmd_disconnect(args)
    elif args.cmd == "info":
        cmd_info(args)
    elif args.cmd == "list":
        cmd_list(args)
    elif args.cmd == "export":
        cmd_export(args)


if __name__ == "__main__":
    main()
