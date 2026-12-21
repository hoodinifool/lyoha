"""Generate a local build seed, or pair with a known device using its OTA log on stdin."""
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import sys

ROOT = Path(__file__).resolve().parents[1]
SEED = ROOT / "firmware/board/panel_seed.h"
PAIR = ROOT / "server/pair.local.json"


def main():
    os.umask(0o077)
    if not SEED.exists():
        if sys.argv[1:] != ["--build"]:
            raise SystemExit("Restore the original panel_seed.h from the firmware build")
        if PAIR.exists():
            raise SystemExit("Restore panel_seed.h before building for this paired device")
        SEED.write_text('static constexpr char kPanelSeed[] = "' + secrets.token_hex(32) + '";\n')
    if sys.argv[1:] == ["--build"]:
        return
    if len(sys.argv) != 2:
        raise SystemExit("Expected Wi-Fi MAC")
    mac = sys.argv[1].lower()
    if not re.fullmatch(r"(?:[a-f0-9]{2}:){5}[a-f0-9]{2}", mac):
        raise SystemExit("Expected Wi-Fi MAC")
    registrations = re.findall(r"OTA请求设备ID: " + mac + r"[^\n]*\n[^\n]*OTA请求ClientID: ([0-9a-f-]{36})", sys.stdin.read())
    if not registrations:
        raise SystemExit("No registration found")
    uid = registrations[-1]
    seed = SEED.read_text().split('"')[1]
    data = {"mac": mac, "client": hashlib.sha256(uid.encode()).hexdigest(),
            "key": hashlib.sha256((seed + uid).encode()).hexdigest()}
    with PAIR.open("x") as f:
        json.dump(data, f)
    print("Paired with the latest registration")


if __name__ == "__main__":
    main()
