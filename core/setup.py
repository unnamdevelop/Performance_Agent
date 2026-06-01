"""
core/setup.py
─────────────
Pre-test setup — fetches auth token and creates fresh booking.
Respects all certificate scenarios from config/settings.yaml.
"""

import requests
from core.config import ServiceConfig as Config


def setup_test_data(cfg: Config) -> tuple[str, str]:
    """Fetch token and create fresh booking. Returns (token, booking_id)."""
    token      = "fallback_token"
    booking_id = "1"

    ssl_kwargs = _build_ssl_kwargs(cfg)

    print("[setup] Checking API health...")
    try:
        r = requests.get(f"{cfg.base_url}/ping", timeout=15, **ssl_kwargs)
        print(f"[setup] API health — HTTP {r.status_code}")
    except Exception as e:
        print(f"[setup] Health check failed — {e}")

    print("[setup] Fetching auth token...")
    try:
        r = requests.post(
            f"{cfg.base_url}/auth",
            json={"username": cfg.auth.get("username", "admin"),
                  "password": cfg.auth.get("password", "password123")},
            timeout=15, **ssl_kwargs,
        )
        if r.status_code == 200:
            data = r.json()
            if "token" in data and data["token"] != "Bad credentials":
                token = data["token"]
                print(f"[setup] Token obtained: {token[:12]}...")
            else:
                print(f"[setup] Auth issue: {data}")
        else:
            print(f"[setup] Auth failed HTTP {r.status_code}")
    except Exception as e:
        print(f"[setup] Auth error: {e}")

    print("[setup] Creating fresh test booking...")
    try:
        r = requests.post(
            f"{cfg.base_url}/booking",
            json={"firstname": "PerfAgent", "lastname": "Pro",
                  "totalprice": 100, "depositpaid": True,
                  "bookingdates": {"checkin": "2025-06-01", "checkout": "2025-06-07"},
                  "additionalneeds": "industry standard test"},
            timeout=15, **ssl_kwargs,
        )
        if r.status_code == 200:
            booking_id = str(r.json().get("bookingid", "1"))
            print(f"[setup] Booking created — ID: {booking_id}")
        else:
            print(f"[setup] Booking failed HTTP {r.status_code}")
    except Exception as e:
        print(f"[setup] Booking error: {e}")

    return token, booking_id


def _build_ssl_kwargs(cfg: Config) -> dict:
    """
    Build requests SSL kwargs from certificate config.

    Standard HTTPS    : {}
    Skip SSL verify   : {"verify": False}           — dev only
    Server CA cert    : {"verify": "/path/ca.crt"}  — self-signed server
    Client cert mTLS  : {"cert": "/path/cert.p12"}  — mutual TLS
    """
    if cfg.skip_ssl_verify:
        import urllib3
        urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
        print("[setup] WARNING: SSL verification disabled (dev/test only)")
        return {"verify": False}

    kwargs = {}
    if cfg.server_ca_enabled and cfg.server_ca_file.exists():
        print(f"[setup] Server CA cert: {cfg.server_ca_file.name}")
        kwargs["verify"] = str(cfg.server_ca_file)
    elif cfg.server_ca_enabled:
        print(f"[setup] WARNING: server CA cert not found: {cfg.server_ca_file}")

    if cfg.client_cert_enabled and cfg.client_cert_file.exists():
        print(f"[setup] Client cert (mTLS): {cfg.client_cert_file.name}")
        kwargs["cert"] = str(cfg.client_cert_file)
    elif cfg.client_cert_enabled:
        print(f"[setup] WARNING: client cert not found: {cfg.client_cert_file}")

    return kwargs
