"""
core/config.py  (service version)
───────────────────────────────────
Builds a Config object from a JobRequest submitted by a team.
No settings.yaml needed — everything comes from the API request.
The team provides their own config at runtime.
"""

import os
from pathlib import Path


def load_env():
    """Load server-level .env (only OPENAI_API_KEY and JMETER_BIN live here)."""
    env_file = Path(__file__).parent.parent / ".env"
    if not env_file.exists():
        return
    with open(env_file) as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if "=" in line:
                k, _, v = line.partition("=")
                os.environ.setdefault(k.strip(), v.strip())


class ServiceConfig:
    """
    Config built from a team's JobRequest.
    Used throughout the agent pipeline — replaces the file-based Config
    from the standalone agent.

    The team supplies:
      - base_url, spec, auth credentials
      - SLA thresholds
      - load profile (threads, ramp_up, duration)
      - cert config

    The server supplies (from .env):
      - OPENAI_API_KEY
      - JMETER_BIN
    """

    def __init__(self, request, job_dir: Path):
        load_env()

        from api.models import Profile

        # ── Identity ──────────────────────────────────────────────────────
        self.team         = request.team_name
        self.profile_name = request.profile
        self.job_dir      = job_dir

        # ── API ───────────────────────────────────────────────────────────
        self.base_url  = request.base_url.rstrip("/")
        self.spec_file = job_dir / "spec.yaml"
        self.auth      = {
            "username": request.auth_username or "",
            "password": request.auth_password or "",
        }

        # ── Load profile ──────────────────────────────────────────────────
        # Default values per profile — team can override via load config
        profile_defaults = {
            Profile.baseline: (1,   1,    60),
            Profile.load    : (20,  40,   300),
            Profile.stress  : (50,  100,  300),
            Profile.spike   : (100, 5,    120),
            Profile.soak    : (20,  60,   3600),
        }
        t_default, r_default, d_default = profile_defaults.get(
            request.profile, (20, 40, 300)
        )

        lc = request.load
        self.threads      = lc.threads      or t_default
        self.ramp_up_sec  = lc.ramp_up_sec  or r_default
        self.duration_sec = lc.duration_sec or d_default
        self.description  = f"{request.profile} profile for {request.team_name}"

        # ── SLA thresholds ────────────────────────────────────────────────
        # Golden Rule 3: team sets these — agent never changes them
        sla = request.sla
        self.p95_ms         = sla.p95_ms
        self.p99_ms         = sla.p99_ms
        self.error_rate_pct = sla.error_rate_pct
        self.throughput_min = sla.throughput_min

        # ── Cert config ───────────────────────────────────────────────────
        cert = request.certs
        self.skip_ssl_verify    = cert.skip_ssl_verify
        self.server_ca_enabled  = False   # file upload handled separately
        self.server_ca_file     = job_dir / "server-ca.crt"
        self.client_cert_enabled = False
        self.client_cert_file   = job_dir / "client-cert.p12"
        self.client_cert_password = ""

        # ── AI ────────────────────────────────────────────────────────────
        self.ai_model       = "gpt-4o"
        self.ai_temperature = 0.3
        self.ai_max_tokens  = 2000

        # ── Output ────────────────────────────────────────────────────────
        self.results_dir = job_dir

        # ── Server secrets (from .env — teams never see these) ────────────
        self.openai_api_key = os.environ.get("OPENAI_API_KEY", "")
        self.jmeter_bin     = os.environ.get("JMETER_BIN", "jmeter")

        if not self.openai_api_key:
            raise EnvironmentError(
                "OPENAI_API_KEY not set in server .env file"
            )

    def summary(self) -> str:
        return (
            f"Team      : {self.team}\n"
            f"Profile   : {self.profile_name} — {self.description}\n"
            f"Target    : {self.base_url}\n"
            f"Threads   : {self.threads}  "
            f"Ramp: {self.ramp_up_sec}s  "
            f"Duration: {self.duration_sec}s\n"
            f"SLA       : P95<{self.p95_ms}ms  P99<{self.p99_ms}ms  "
            f"Err<{self.error_rate_pct}%  TPS>{self.throughput_min}"
        )
