from __future__ import annotations

import argparse
import ipaddress
import shutil
import signal
import subprocess
import sys
import threading
import time
from collections import Counter


def _run(cmd: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, capture_output=True, text=True, check=False)


def _require_bin(name: str) -> bool:
    if shutil.which(name) is None:
        print(f"{name} missing")
        return False
    return True


def _ip_cidr_for_iface(iface: str) -> str | None:
    proc = _run(["ip", "-o", "-4", "addr", "show", iface])
    if proc.returncode != 0:
        return None
    for token in proc.stdout.split():
        if "/" in token and token.count(".") == 3:
            return token
    return None


def _auto_cidr(iface: str, fallback: str = "192.168.1.0/24") -> str:
    cidr = _ip_cidr_for_iface(iface)
    if not cidr:
        return fallback
    try:
        net = ipaddress.ip_network(cidr, strict=False)
        return f"{net.network_address}/{net.prefixlen}"
    except Exception:
        return fallback


def _nmap_host_lines(output: str) -> list[str]:
    hosts: list[str] = []
    for line in output.splitlines():
        line = line.strip()
        if not line.startswith("Nmap scan report for "):
            continue
        hosts.append(line.replace("Nmap scan report for ", "", 1))
    return hosts


def _nmap_open_port_lines(output: str) -> list[str]:
    results: list[str] = []
    current_host = ""
    for raw in output.splitlines():
        line = raw.strip()
        if line.startswith("Nmap scan report for "):
            current_host = line.replace("Nmap scan report for ", "", 1)
            continue
        if "/tcp" in line and " open " in f" {line} " and current_host:
            results.append(f"{current_host} {line}")
    return results


def _hop_channels(iface: str, stop_event: threading.Event) -> None:
    channels = [1, 6, 11, 3, 9, 13, 36, 44, 149, 157]
    base_iface = iface[:-3] if iface.endswith("mon") and len(iface) > 3 else iface
    idx = 0
    while not stop_event.is_set():
        ch = channels[idx % len(channels)]
        idx += 1
        # Stable behavior: apply channel on base iface first, then fallback to mon iface.
        proc = _run(["/usr/sbin/iw", "dev", base_iface, "set", "channel", str(ch)])
        if proc.returncode != 0 and base_iface != iface:
            _run(["/usr/sbin/iw", "dev", iface, "set", "channel", str(ch)])
        time.sleep(0.35)


def quick_wifi_connect() -> int:
    saved = _run(["nmcli", "-t", "-f", "NAME,TYPE", "connection", "show"])
    if saved.returncode != 0:
        print("nmcli failed for saved profiles")
        return 1
    profiles = []
    for line in saved.stdout.splitlines():
        if ":" not in line:
            continue
        name, ctype = line.split(":", 1)
        if ctype in {"wifi", "802-11-wireless"} and name:
            profiles.append(name)
    if not profiles:
        print("No saved WiFi profiles")
        return 1

    scan = _run(["nmcli", "-t", "-f", "SSID,SIGNAL", "dev", "wifi", "list", "--rescan", "yes"])
    if scan.returncode != 0:
        print("WiFi scan failed")
        return 1
    candidates: list[tuple[str, int]] = []
    for line in scan.stdout.splitlines():
        parts = line.split(":")
        if len(parts) < 2:
            continue
        ssid = parts[0].strip()
        if not ssid or ssid not in profiles:
            continue
        try:
            sig = int(parts[1])
        except ValueError:
            sig = 0
        candidates.append((ssid, sig))
    if not candidates:
        print("No saved SSID in range")
        return 1
    ssid, sig = sorted(candidates, key=lambda x: x[1], reverse=True)[0]
    print(f"Connecting to {ssid} ({sig})")
    con = _run(["nmcli", "dev", "wifi", "connect", ssid])
    print((con.stdout or con.stderr).strip())
    return 0 if con.returncode == 0 else 1


def dns_leaker(iface: str, seconds: int) -> int:
    try:
        from scapy.all import DNS, DNSQR, IP, sniff  # type: ignore
    except Exception:
        print("Scapy missing")
        return 1

    dns_count = 0
    names: Counter[str] = Counter()

    def cb(pkt) -> None:
        nonlocal dns_count
        if pkt.haslayer(DNS) and pkt.haslayer(DNSQR) and pkt.haslayer(IP):
            if getattr(pkt[DNS], "qr", 1) != 0:
                return
            qname = str(pkt[DNSQR].qname).strip(".")
            dns_count += 1
            names[qname] += 1

    print(f"DNS leak sniff on {iface} for {seconds}s")
    try:
        sniff(iface=iface, filter="udp and port 53", prn=cb, store=0, timeout=seconds)
    except PermissionError:
        print("Need root/CAP_NET_RAW")
        return 1
    except Exception as exc:
        print(f"sniff error: {str(exc)[:60]}")
        return 1
    print(f"DNS queries: {dns_count}")
    if names:
        top = ", ".join([f"{k[:10]}:{v}" for k, v in names.most_common(3)])
        print(f"Top: {top}")
    return 0


def deauth_detect(iface: str, seconds: int) -> int:
    try:
        from scapy.all import Dot11, Dot11Deauth, Dot11Disas, sniff  # type: ignore
    except Exception:
        print("Scapy missing")
        return 1

    deauth = 0
    disas = 0
    mgmt = 0
    sources: Counter[str] = Counter()
    running = True
    stop_hopper = threading.Event()

    def cb(pkt) -> None:
        nonlocal deauth, disas, mgmt
        event_seen = False
        if pkt.haslayer(Dot11):
            try:
                if int(pkt[Dot11].type) == 0:
                    mgmt += 1
                    st = int(pkt[Dot11].subtype)
                    if st == 12:  # deauthentication
                        deauth += 1
                        event_seen = True
                    elif st == 10:  # disassociation
                        disas += 1
                        event_seen = True
            except Exception:
                pass
        if pkt.haslayer(Dot11Deauth):
            deauth += 1
            event_seen = True
        if pkt.haslayer(Dot11Disas):
            disas += 1
            event_seen = True
        if pkt.haslayer(Dot11):
            src = str(pkt[Dot11].addr2 or "")
            if src:
                sources[src] += 1
                if event_seen:
                    print(f"event src {src[:17]} d={deauth} x={disas}", flush=True)

    def stop_handler(_signum, _frame) -> None:
        nonlocal running
        running = False

    signal.signal(signal.SIGTERM, stop_handler)
    signal.signal(signal.SIGINT, stop_handler)

    hop_thread = threading.Thread(target=_hop_channels, args=(iface, stop_hopper), daemon=True)
    hop_thread.start()

    if seconds <= 0:
        print(f"Deauth detector on {iface} (continuous)", flush=True)
        print(f"heartbeat d={deauth} x={disas}", flush=True)
        last = time.time()
        try:
            while running:
                sniff(iface=iface, prn=cb, store=0, timeout=1)
                now = time.time()
                if now - last >= 1.0:
                    last = now
                    print(f"heartbeat d={deauth} x={disas} m={mgmt}", flush=True)
        except Exception as exc:
            print(f"sniff error: {str(exc)[:64]}", flush=True)
            stop_hopper.set()
            return 1
    else:
        print(f"Deauth detector on {iface} for {seconds}s", flush=True)
        try:
            sniff(iface=iface, prn=cb, store=0, timeout=seconds)
        except Exception as exc:
            print(f"sniff error: {str(exc)[:64]}", flush=True)
            stop_hopper.set()
            return 1
    stop_hopper.set()
    print(f"Deauth:{deauth} Disassoc:{disas} Mgmt:{mgmt}", flush=True)
    if sources:
        mac, cnt = sources.most_common(1)[0]
        print(f"Top src {mac[:17]} x{cnt}", flush=True)
    return 0


def wardrive_scan(iface: str, seconds: int) -> int:
    try:
        from scapy.all import Dot11, Dot11Beacon, Dot11Elt, sniff  # type: ignore
    except Exception:
        print("Scapy missing")
        return 1

    networks: dict[str, tuple[str, int]] = {}

    def cb(pkt) -> None:
        if not (pkt.haslayer(Dot11Beacon) and pkt.haslayer(Dot11)):
            return
        bssid = str(pkt[Dot11].addr3 or "")
        ssid = ""
        ch = 0
        elt = pkt.getlayer(Dot11Elt)
        while elt is not None:
            if elt.ID == 0:
                try:
                    ssid = bytes(elt.info).decode("utf-8", errors="ignore")
                except Exception:
                    ssid = ""
            elif elt.ID == 3 and len(bytes(elt.info)) > 0:
                ch = int(bytes(elt.info)[0])
            elt = elt.payload if isinstance(elt.payload, Dot11Elt) else None
        if bssid:
            networks[bssid] = (ssid or "<hidden>", ch)

    print(f"Wardrive scan on {iface} for {seconds}s")
    sniff(iface=iface, prn=cb, store=0, timeout=seconds)
    print(f"AP count: {len(networks)}")
    for bssid, (ssid, ch) in list(networks.items())[:3]:
        print(f"{ssid[:10]} ch{ch} {bssid[:17]}")
    return 0


def smb_probe(iface: str) -> int:
    if not _require_bin("nmap"):
        return 1
    cidr = _auto_cidr(iface)
    print(f"SMB probe {cidr}")
    proc = _run(["nmap", "-n", "-p", "445", "--open", cidr])
    if proc.returncode != 0:
        print((proc.stderr or proc.stdout).strip()[:180])
        return 1
    hosts = _nmap_host_lines(proc.stdout)
    print(f"Hosts with 445: {len(hosts)}")
    for host in hosts[:50]:
        print(f"RESULT host {host}")
    return 0


def nmap_scan(iface: str) -> int:
    if not _require_bin("nmap"):
        return 1
    cidr = _auto_cidr(iface)
    print(f"Nmap sweep {cidr}")
    proc = _run(["nmap", "-sn", cidr])
    if proc.returncode != 0:
        print((proc.stderr or proc.stdout).strip()[:180])
        return 1
    alive = _nmap_host_lines(proc.stdout)
    print(f"Alive hosts: {len(alive)}")
    for host in alive[:80]:
        print(f"RESULT host {host}")
    return 0


def device_scout(iface: str) -> int:
    if not _require_bin("nmap"):
        return 1
    cidr = _auto_cidr(iface)
    print(f"Device scout {cidr}")
    proc = _run(["nmap", "-n", "-sn", cidr])
    if proc.returncode != 0:
        print((proc.stderr or proc.stdout).strip()[:180])
        return 1
    hosts = _nmap_host_lines(proc.stdout)
    print(f"Discovered: {len(hosts)}")
    for host in hosts[:80]:
        print(f"RESULT host {host}")
    return 0


def cam_finder(iface: str) -> int:
    if not _require_bin("nmap"):
        return 1
    cidr = _auto_cidr(iface)
    print(f"Cam finder {cidr}")
    proc = _run(["nmap", "-n", "-p", "80,443,554,8554,8080", "--open", cidr])
    if proc.returncode != 0:
        print((proc.stderr or proc.stdout).strip()[:180])
        return 1
    open_lines = _nmap_open_port_lines(proc.stdout)
    host_count = len({line.split(" ", 1)[0] for line in open_lines}) if open_lines else 0
    print(f"Camera-like hosts: {host_count}")
    for line in open_lines[:100]:
        print(f"RESULT {line}")
    return 0


def auto_nmap_scan(iface: str) -> int:
    if not _require_bin("nmap"):
        return 1
    cidr = _auto_cidr(iface)
    print(f"Auto nmap {cidr}")
    proc = _run(["nmap", "-n", "-sV", "--top-ports", "30", cidr])
    if proc.returncode != 0:
        print((proc.stderr or proc.stdout).strip()[:180])
        return 1
    open_lines = _nmap_open_port_lines(proc.stdout)
    print(f"Open service lines: {len(open_lines)}")
    for line in open_lines[:140]:
        print(f"RESULT {line}")
    return 0


def wifi_analyzer(iface: str, seconds: int) -> int:
    try:
        from scapy.all import Dot11, Dot11Beacon, Dot11Elt, sniff  # type: ignore
    except Exception:
        print("Scapy missing")
        return 1
    aps: set[str] = set()
    channels: Counter[int] = Counter()

    def cb(pkt) -> None:
        if not (pkt.haslayer(Dot11Beacon) and pkt.haslayer(Dot11)):
            return
        bssid = str(pkt[Dot11].addr3 or "")
        if bssid:
            aps.add(bssid)
        elt = pkt.getlayer(Dot11Elt)
        while elt is not None:
            if elt.ID == 3 and len(bytes(elt.info)) > 0:
                channels[int(bytes(elt.info)[0])] += 1
                break
            elt = elt.payload if isinstance(elt.payload, Dot11Elt) else None

    print(f"WiFi analyzer on {iface} for {seconds}s")
    sniff(iface=iface, prn=cb, store=0, timeout=seconds)
    print(f"APs seen: {len(aps)}")
    if channels:
        ch, cnt = channels.most_common(1)[0]
        print(f"Top channel: {ch} ({cnt})")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "tool",
        choices=[
            "quick_wifi_connect",
            "dns_leaker",
            "deauth_detect",
            "wardrive_scan",
            "wifi_analyzer",
            "smb_probe",
            "nmap_scan",
            "device_scout",
            "cam_finder",
            "auto_nmap_scan",
        ],
    )
    parser.add_argument("--iface", default="wlan0")
    parser.add_argument("--seconds", type=int, default=30)
    args = parser.parse_args()

    handlers = {
        "quick_wifi_connect": lambda: quick_wifi_connect(),
        "dns_leaker": lambda: dns_leaker(args.iface, args.seconds),
        "deauth_detect": lambda: deauth_detect(args.iface, args.seconds),
        "wardrive_scan": lambda: wardrive_scan(args.iface, args.seconds),
        "wifi_analyzer": lambda: wifi_analyzer(args.iface, args.seconds),
        "smb_probe": lambda: smb_probe(args.iface),
        "nmap_scan": lambda: nmap_scan(args.iface),
        "device_scout": lambda: device_scout(args.iface),
        "cam_finder": lambda: cam_finder(args.iface),
        "auto_nmap_scan": lambda: auto_nmap_scan(args.iface),
    }
    start = time.time()
    rc = handlers[args.tool]()
    print(f"Done rc={rc} t={int(time.time() - start)}s")
    return rc


if __name__ == "__main__":
    raise SystemExit(main())

