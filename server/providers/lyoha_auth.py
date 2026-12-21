"""One private installation key in addition to the Wi-Fi MAC allowlist."""
import hmac
import os
import re


def authorized(headers, devices):
    key = os.environ.get("LYOHA_DEVICE_KEY", "")
    supplied = headers.get("x-lyoha-key", "")
    return (headers.get("device-id") in devices
            and bool(re.fullmatch(r"[a-f0-9]{64}", key))
            and hmac.compare_digest(key.encode(), supplied.encode()))
