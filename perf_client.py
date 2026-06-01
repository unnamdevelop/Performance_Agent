"""
perf_client.py
──────────────
Drop this file into your team's repo.
It reads your perf-config.yaml and calls the Performance Agent Service.

Usage:
  python perf_client.py                        # uses perf-config.yaml
  python perf_client.py --profile stress       # override profile
  python perf_client.py --config my-config.yaml

Your secrets (API keys, cert password) come from environment variables
set in your CI/CD pipeline — never hardcoded here.

Environment variables your pipeline must set:
  PERF_AGENT_URL        URL of the performance agent service
  API_AUTH_USERNAME     your API's test username (if needed)
  API_AUTH_PASSWORD     your API's test password (if needed)
  CLIENT_CERT_PASSWORD  your client cert password (if using mTLS)
"""

import argparse
import base64
import json
import os
import sys
import time
from pathlib import Path

import requests
import yaml


# ─── Load config ─────────────────────────────────────────────────────────────

def load_config(config_file: str = "perf-config.yaml") -> dict:
    path = Path(config_file)
    if not path.exists():
        print(f"[client] ERROR: config file not found: {config_file}")
        print("[client] Create perf-config.yaml in your repo root.")
        sys.exit(1)
    with open(path) as f:
        return yaml.safe_load(f)


# ─── Read cert file as base64 if provided ────────────────────────────────────

def read_cert(cert_path: str) -> str | None:
    p = Path(cert_path)
    if not p.exists():
        print(f"[client] WARNING: cert file not found: {cert_path}")
        return None
    return base64.b64encode(p.read_bytes()).decode()


# ─── Build the job request payload ───────────────────────────────────────────

def build_payload(cfg: dict, profile_override: str = None) -> dict:
    """
    Assembles the JobRequest payload from:
      - perf-config.yaml   (team's config file in their repo)
      - environment vars   (secrets from CI/CD pipeline)
    """
    profile = profile_override or cfg.get("profile", "load")

    payload = {
        "team_name"    : cfg["team"].get("name", "unknown-team"),
        "base_url"     : cfg["api"]["base_url"],
        "profile"      : profile,

        # Spec — prefer inline content for reliability,
        # fall back to URL if no local file
        "spec_content" : _read_spec(cfg["api"].get("spec_file")),
        "spec_url"     : cfg["api"].get("spec_url"),

        # Auth credentials — from environment, never from config file
        "auth_username": os.environ.get("API_AUTH_USERNAME",
                         cfg.get("api", {}).get("auth_username", "")),
        "auth_password": os.environ.get("API_AUTH_PASSWORD", ""),

        # SLA thresholds
        "sla": {
            "p95_ms"         : cfg["sla"]["p95_ms"],
            "p99_ms"         : cfg["sla"]["p99_ms"],
            "error_rate_pct" : cfg["sla"]["error_rate_pct"],
            "throughput_min" : cfg["sla"]["throughput_min"],
        },

        # Load profile
        "load": {
            "threads"     : cfg["load"].get("threads"),
            "ramp_up_sec" : cfg["load"].get("ramp_up_sec"),
            "duration_sec": cfg["load"].get("duration_sec"),
        },

        # Cert config
        "certs": {
            "skip_ssl_verify": cfg.get("certs", {}).get("skip_ssl_verify", False),
        },

        # Optional notifications
        "webhook_url" : cfg.get("notify", {}).get("webhook_url"),
        "notify_email": cfg.get("notify", {}).get("email"),
    }

    # Attach cert files as base64 if configured
    certs_cfg = cfg.get("certs", {})
    if certs_cfg.get("server_ca_cert"):
        payload["certs"]["server_ca_b64"] = read_cert(certs_cfg["server_ca_cert"])
    if certs_cfg.get("client_cert"):
        payload["certs"]["client_cert_b64"] = read_cert(certs_cfg["client_cert"])
        payload["certs"]["client_cert_password"] = os.environ.get(
            "CLIENT_CERT_PASSWORD", ""
        )

    return payload


def _read_spec(spec_file: str | None) -> str | None:
    if not spec_file:
        return None
    p = Path(spec_file)
    if not p.exists():
        print(f"[client] spec_file not found locally: {spec_file} — will use spec_url")
        return None
    return p.read_text(encoding="utf-8")


# ─── Submit job ───────────────────────────────────────────────────────────────

def submit_job(service_url: str, payload: dict) -> str:
    print(f"[client] Submitting job to {service_url}/jobs/submit")
    print(f"[client] Team: {payload['team_name']} | "
          f"Profile: {payload['profile']} | "
          f"Target: {payload['base_url']}")

    r = requests.post(
        f"{service_url}/jobs/submit",
        json=payload,
        timeout=30,
    )
    if r.status_code != 200:
        print(f"[client] ERROR: {r.status_code} — {r.text}")
        sys.exit(1)

    data   = r.json()
    job_id = data["job_id"]
    print(f"[client] Job submitted — ID: {job_id}")
    print(f"[client] Status URL : {data['status_url']}")
    print(f"[client] Report URL : {data['report_url']}")
    return job_id


# ─── Poll for completion ──────────────────────────────────────────────────────

def wait_for_completion(
    service_url: str,
    job_id: str,
    poll_interval: int = 30,
    max_wait_min: int  = 30,
) -> dict:
    """
    Poll /jobs/{job_id}/status every poll_interval seconds.
    Returns the final status dict when completed or failed.
    """
    max_polls = (max_wait_min * 60) // poll_interval
    print(f"\n[client] Waiting for job {job_id} "
          f"(polling every {poll_interval}s, max {max_wait_min}min)...")

    for attempt in range(max_polls):
        time.sleep(poll_interval)
        r = requests.get(
            f"{service_url}/jobs/{job_id}/status",
            timeout=15,
        )
        if r.status_code != 200:
            print(f"[client] Status check failed: {r.status_code}")
            continue

        state  = r.json()
        status = state["status"]
        print(f"[client] [{attempt+1}/{max_polls}] Status: {status}")

        if status == "completed":
            print(f"[client] Overall: {state.get('overall')} | "
                  f"Violations: {state.get('violations')}")
            return state

        if status == "failed":
            print(f"[client] Job failed: {state.get('error')}")
            return state

    print(f"[client] Timed out after {max_wait_min} minutes")
    return {"status": "timeout", "overall": "UNKNOWN"}


# ─── Download report ──────────────────────────────────────────────────────────

def download_report(
    service_url: str,
    job_id: str,
    output_dir: str = "perf-results",
):
    """Download HTML and Markdown reports to local output_dir."""
    Path(output_dir).mkdir(parents=True, exist_ok=True)

    for fmt, url_suffix, filename in [
        ("HTML",     "/report",          f"perf_report_{job_id}.html"),
        ("Markdown", "/report/markdown", f"perf_report_{job_id}.md"),
    ]:
        r = requests.get(
            f"{service_url}/jobs/{job_id}{url_suffix}",
            timeout=30,
        )
        if r.status_code == 200:
            out = Path(output_dir) / filename
            out.write_bytes(r.content)
            print(f"[client] {fmt} report saved: {out}")
        else:
            print(f"[client] WARNING: could not download {fmt} report "
                  f"({r.status_code})")


# ─── Main ─────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description="Performance Agent Client — calls the shared perf agent service"
    )
    parser.add_argument("--config",  default="perf-config.yaml",
                        help="Path to perf-config.yaml (default: perf-config.yaml)")
    parser.add_argument("--profile", default=None,
                        help="Override load profile: baseline/load/stress/spike/soak")
    parser.add_argument("--output",  default="perf-results",
                        help="Directory to save downloaded reports (default: perf-results)")
    parser.add_argument("--no-wait", action="store_true",
                        help="Submit job and exit immediately (don't wait for report)")
    args = parser.parse_args()

    # Load config
    cfg = load_config(args.config)

    # Service URL from env (CI secret) or config
    service_url = os.environ.get(
        "PERF_AGENT_URL",
        cfg.get("service_url", "http://localhost:8000")
    ).rstrip("/")

    # Build and submit
    payload = build_payload(cfg, profile_override=args.profile)
    job_id  = submit_job(service_url, payload)

    if args.no_wait:
        print(f"\n[client] Job submitted. Check status later:")
        print(f"  curl {service_url}/jobs/{job_id}/status")
        print(f"  curl {service_url}/jobs/{job_id}/report > report.html")
        return

    # Wait for completion
    max_wait = cfg.get("load", {}).get("duration_sec", 300) // 60 + 10
    state = wait_for_completion(service_url, job_id,
                                poll_interval=30,
                                max_wait_min=max_wait)

    # Download reports
    if state.get("status") == "completed":
        download_report(service_url, job_id, output_dir=args.output)

    # Exit with error code if SLA failed — lets CI pipeline fail the build
    overall = state.get("overall", "UNKNOWN")
    print(f"\n[client] Final result: {overall}")
    sys.exit(0 if overall == "PASS" else 1)


if __name__ == "__main__":
    main()
