"""
api/models.py
──────────────
Request and response models for the Performance Agent Service API.
Teams submit a JobRequest. The service returns a JobResponse.
Teams never see agent internals — only these models.
"""

from pydantic import BaseModel, Field
from typing import Optional
from enum import Enum


class Profile(str, Enum):
    baseline = "baseline"
    load     = "load"
    stress   = "stress"
    spike    = "spike"
    soak     = "soak"


class SLAConfig(BaseModel):
    """SLA thresholds — team sets these before testing (Golden Rule 3)."""
    p95_ms         : int   = Field(800,  description="P95 response time limit in ms")
    p99_ms         : int   = Field(1500, description="P99 response time limit in ms")
    error_rate_pct : float = Field(1.0,  description="Max acceptable error percentage")
    throughput_min : float = Field(5.0,  description="Minimum requests per second")


class LoadConfig(BaseModel):
    """Load profile overrides — optional, agent uses profile defaults if not set."""
    threads      : Optional[int] = Field(None, description="Number of virtual users")
    ramp_up_sec  : Optional[int] = Field(None, description="Ramp-up period in seconds")
    duration_sec : Optional[int] = Field(None, description="Test duration in seconds")


class CertConfig(BaseModel):
    """Certificate configuration — all optional."""
    skip_ssl_verify : bool = Field(False, description="Disable SSL verification (dev only)")
    # For server CA and client certs, teams upload files via multipart
    # and reference them by filename here


class JobRequest(BaseModel):
    """
    What a team submits to start a performance test.
    The team provides their API details and desired test config.
    The agent handles everything else.
    """
    # Required
    team_name  : str     = Field(..., description="Your team name e.g. 'payments'")
    base_url   : str     = Field(..., description="Your API base URL e.g. 'https://api.yourservice.com'")
    profile    : Profile = Field(Profile.load, description="Load profile: baseline/load/stress/spike/soak")

    # API spec — either inline YAML content or a public URL
    spec_content : Optional[str] = Field(None, description="OpenAPI YAML content as string")
    spec_url     : Optional[str] = Field(None, description="Public URL to your OpenAPI YAML")

    # Auth credentials for the API under test
    auth_username : Optional[str] = Field(None, description="API username for auth endpoint")
    auth_password : Optional[str] = Field(None, description="API password for auth endpoint")

    # Optional overrides
    sla        : SLAConfig  = Field(default_factory=SLAConfig)
    load       : LoadConfig = Field(default_factory=LoadConfig)
    certs      : CertConfig = Field(default_factory=CertConfig)

    # Notification (optional)
    webhook_url : Optional[str] = Field(None, description="POST report results here when done")
    notify_email: Optional[str] = Field(None, description="Email report to this address when done")

    # Pipeline control flags
    regenerate_jmx : bool = Field(
        True,
        description=(
            "True = regenerate JMX from spec (when spec changed). "
            "False = reuse cached JMX (when only code changed, spec unchanged). "
            "pipeline_runner.py sets this automatically via spec hash comparison."
        )
    )
    dry_run : bool = Field(False, description="Skip JMeter — use simulated metrics")


class JobStatus(str, Enum):
    queued     = "queued"
    running    = "running"
    completed  = "completed"
    failed     = "failed"


class JobResponse(BaseModel):
    """What the team gets back immediately after submitting."""
    job_id     : str
    status     : JobStatus
    team_name  : str
    profile    : str
    message    : str
    status_url : str    # poll this to check progress
    report_url : str    # download report once completed


class JobStatusResponse(BaseModel):
    """What the team gets when polling for status."""
    job_id     : str
    status     : JobStatus
    team_name  : str
    profile    : str
    started_at : Optional[str]
    completed_at: Optional[str]
    overall    : Optional[str]        # PASS or FAIL
    violations : Optional[int]        # number of SLA violations
    report_url : Optional[str]
    error      : Optional[str]
