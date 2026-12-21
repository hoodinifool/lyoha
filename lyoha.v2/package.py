"""Check the LCDWiki build and produce separate USB and OTA images."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent
WORK = ROOT / "work"
BUILD = WORK / "build"
DIST = ROOT / "dist"
sys.path.insert(0, str(WORK / "scripts"))
from build_default_assets import read_assets_entries


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def package():
    info = json.loads((BUILD / "project_description.json").read_text())
    version = info["project_version"]
    flash = json.loads((BUILD / "flasher_args.json").read_text())
    cfg = (WORK / "sdkconfig").read_text().splitlines()
    for setting in (ROOT / "firmware/sdkconfig.lyoha").read_text().splitlines():
        if setting.startswith("CONFIG_") and not setting.endswith("=n"):
            require(setting in cfg, "Build configuration differs for " + setting.split("=")[0])
    require(info["target"] == "esp32s3" and flash["flash_settings"]["flash_size"] == "16MB",
            "Wrong target or flash size")
    require("CONFIG_SPIRAM_MODE_OCT=y" in cfg, "Octal PSRAM is required")
    app = (BUILD / flash["app"]["file"]).read_bytes()
    require(b"lyoha-v2" in app and app[48:80].split(b"\0")[0].decode() == version,
            "Unexpected board or application version")
    require(len(app) <= 0x3f0000 and flash["app"]["offset"] == "0x20000", "Wrong app layout")
    assets = BUILD / flash["assets"]["file"]
    require(assets.stat().st_size <= 0x800000 and flash["assets"]["offset"] == "0x800000",
            "Wrong assets layout")
    files = read_assets_entries(assets)
    index = json.loads(files["index.json"][0])
    require(files[index["srmodels"]][0], "Speech models missing")
    commands = index["multinet_model"]["commands"]
    require([c["command"] for c in commands] == ["lie ha", "liao ha", "liu ha"] and
            all(c["text"] == "Лёха" and c["action"] == "wake" for c in commands),
            "Wrong wake phrases")
    faces = {item["file"] for item in index["emoji_collection"]}
    require(len(faces) == 21, "Expected 21 emotions")
    for face in (ROOT / "firmware/emoji").glob("*.png"):
        require(face.name in faces and files[face.name][0] == face.read_bytes(),
                f"Asset mismatch for {face.name}")

    DIST.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=DIST) as stage:
        usb = Path(stage) / f"lyoha-v2-es3c28p-{version}-usb.bin"
        ota = Path(stage) / f"lyoha-v2_{version}.bin"
        subprocess.run([sys.executable, "-m", "esptool", "--chip", "esp32s3",
                        "merge-bin", "-o", str(usb), "@flash_args"], cwd=BUILD, check=True)
        merged = usb.read_bytes()
        for addr, filename in flash["flash_files"].items():
            offset = int(addr, 16)
            part = (BUILD / filename).read_bytes()
            require(merged[offset:offset + len(part)] == part, f"USB image differs at {addr}")
        ota.write_bytes(app)
        sums = Path(stage) / "SHA256SUMS"
        sums.write_text("".join(f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}\n"
                                for p in (usb, ota)))
        for output in (usb, ota, sums):
            print(output.replace(DIST / output.name))


if __name__ == "__main__":
    package()
