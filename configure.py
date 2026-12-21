"""Generate private settings for a trusted LAN. Run once before either build."""
import argparse
import ipaddress
import os
import secrets
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ip", type=ipaddress.IPv4Address, help="Server IPv4 on the LAN")
    parser.add_argument("mac", nargs="+", help="Board Wi-Fi MAC, one or more")
    parser.add_argument("--tls-host", help="DNS name of an HTTPS/WSS reverse proxy on this host")
    args = parser.parse_args()
    if args.tls_host and not re.fullmatch(r"[a-z0-9][a-z0-9.-]*\.[a-z]{2,}", args.tls_host):
        parser.error("Use a lowercase DNS name without port or path")
    base = f"https://{args.tls_host}" if args.tls_host else f"http://{args.ip}:8013"
    ws = f"wss://{args.tls_host}" if args.tls_host else f"ws://{args.ip}:8010"
    bind = "127.0.0.1" if args.tls_host else str(args.ip)
    key = secrets.token_hex(32)
    if not any(args.ip in ipaddress.ip_network(net) for net in
               ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")):
        parser.error("Use a private LAN address")
    macs = [mac.lower() for mac in args.mac]
    for mac in macs:
        if not re.fullmatch(r"(?:[a-f0-9]{2}:){5}[a-f0-9]{2}", mac) or int(mac[:2], 16) & 1 or mac == "00:00:00:00:00:00":
            parser.error("Expected a unicast Wi-Fi MAC with colon separators")
    files = ("server/.env", "server/data/.config.yaml", "firmware/sdkconfig.lyoha",
             "lyoha.v2/firmware/sdkconfig.lyoha")
    headers = ("firmware/device_auth.h", "lyoha.v2/firmware/device_auth.h")
    os.umask(0o077)
    for name in files + headers:
        dest = ROOT / name
        if dest.exists():
            parser.error(f"{name} already exists. Edit local files or move them to a backup first.")
    for name in files:
        text = (ROOT / (name + ".example")).read_text(encoding="utf-8")
        text = text.replace("http://SERVER_LAN_IP:8013", base).replace("ws://SERVER_LAN_IP:8010", ws)
        text = text.replace("127.0.0.1", bind).replace("GENERATE_DEVICE_KEY", key)
        text = text.replace('      - "BOARD_WIFI_MAC"', '\n'.join(f'      - "{m}"' for m in dict.fromkeys(macs)))
        with (ROOT / name).open("x", encoding="utf-8") as file:
            file.write(text)
    for name in headers:
        with (ROOT / name).open("x", encoding="utf-8") as file:
            file.write(f'#pragma once\nstatic constexpr char kDeviceKey[] = "{key}";\n'
                       f'static constexpr char kVoiceUrl[] = "{ws}/xiaozhi/v1/";\n')
    print("Set OPENAI_API_KEY in server/.env and check model_name in server/data/.config.yaml")


if __name__ == "__main__":
    main()
