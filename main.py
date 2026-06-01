"""
main.py
────────
Performance Agent Service — FastAPI application.
Teams interact ONLY with these endpoints.
They never see agent internals, other teams' data, or server config.

Endpoints:
  POST /jobs/submit          — submit a new performance test job
  GET  /jobs/{job_id}/status — check job progress
  GET  /jobs/{job_id}/report — download the HTML report
  GET  /jobs/{job_id}/report/markdown — download the Markdown report
  GET  /jobs                 — list your team's jobs (filtered by team_name)
  GET  /health               — service health check
"""

import threading
from pathlib import Path
from fastapi import FastAPI, HTTPException, BackgroundTasks
from fastapi.responses import HTMLResponse, FileResponse, JSONResponse

from api.models   import (JobRequest, JobResponse, JobStatusResponse,
                           JobStatus)
from jobs.manager import create_job, get_state, get_job_dir, list_jobs
from jobs.runner  import execute_job

app = FastAPI(
    title       = "Performance Agent Service",
    description = (
        "Submit your API spec and performance config. "
        "The agent generates a JMeter test plan, runs it, "
        "and returns a GPT-4o analysis report. "
        "Your config and results are isolated per job."
    ),
    version = "1.0.0",
)


# ── Health check ──────────────────────────────────────────────────────────────

@app.get("/health", tags=["Service"])
def health():
    """Service health check — use this to verify the service is running."""
    return {"status": "ok", "service": "Performance Agent Service"}


# ── Submit a job ──────────────────────────────────────────────────────────────

@app.post("/jobs/submit", response_model=JobResponse, tags=["Jobs"])
def submit_job(request: JobRequest, background_tasks: BackgroundTasks):
    """
    Submit a performance test job.

    Provide your:
    - base_url: your API's base URL
    - spec_content or spec_url: your OpenAPI YAML spec
    - profile: baseline / load / stress / spike / soak
    - sla: your P95, P99, error rate, TPS thresholds
    - load: optional thread/duration overrides

    Returns immediately with a job_id.
    Poll /jobs/{job_id}/status to track progress.
    Download report from /jobs/{job_id}/report when done.
    """
    # spec_content and spec_url are both optional —
    # runner will fall back to bundled restful-booker spec if neither provided

    job_id = create_job(request)

    # Run the agent pipeline in a background thread
    # The API returns immediately — team polls for status
    background_tasks.add_task(execute_job, job_id, request)

    base = "http://localhost:8000"
    return JobResponse(
        job_id     = job_id,
        status     = JobStatus.queued,
        team_name  = request.team_name,
        profile    = request.profile,
        message    = (
            f"Job {job_id} queued. "
            f"Poll {base}/jobs/{job_id}/status for progress. "
            f"Download report from {base}/jobs/{job_id}/report when completed."
        ),
        status_url = f"{base}/jobs/{job_id}/status",
        report_url = f"{base}/jobs/{job_id}/report",
    )


# ── Job status ────────────────────────────────────────────────────────────────

@app.get("/jobs/{job_id}/status", response_model=JobStatusResponse, tags=["Jobs"])
def job_status(job_id: str):
    """
    Poll this endpoint to check your job's progress.

    Status values:
    - queued     : waiting to start
    - running    : JMeter is firing requests right now
    - completed  : report is ready — download from /jobs/{job_id}/report
    - failed     : something went wrong — see 'error' field
    """
    state = get_state(job_id)
    if "error" in state and "job_id" not in state:
        raise HTTPException(status_code=404, detail=f"Job {job_id} not found")

    base = "http://localhost:8000"
    return JobStatusResponse(
        job_id       = state["job_id"],
        status       = state["status"],
        team_name    = state["team_name"],
        profile      = state["profile"],
        started_at   = state.get("started_at"),
        completed_at = state.get("completed_at"),
        overall      = state.get("overall"),
        violations   = state.get("violations"),
        report_url   = f"{base}/jobs/{job_id}/report"
                       if state["status"] == JobStatus.completed else None,
        error        = state.get("error"),
    )


# ── Download report ───────────────────────────────────────────────────────────

@app.get("/jobs/{job_id}/report", response_class=HTMLResponse, tags=["Jobs"])
def get_html_report(job_id: str):
    """
    Download the HTML performance report for your job.
    Only available once status = completed.
    """
    state = get_state(job_id)
    if "job_id" not in state:
        raise HTTPException(status_code=404, detail=f"Job {job_id} not found")
    if state["status"] != JobStatus.completed:
        raise HTTPException(
            status_code=202,
            detail=f"Job {job_id} is {state['status']}. "
                   f"Poll /jobs/{job_id}/status and retry when completed."
        )
    report = get_job_dir(job_id) / "index.html"
    if not report.exists():
        raise HTTPException(status_code=404, detail="Report not yet generated")
    return HTMLResponse(content=report.read_text(encoding="utf-8"))


@app.get("/jobs/{job_id}/report/markdown", tags=["Jobs"])
def get_markdown_report(job_id: str):
    """Download the Markdown performance report."""
    state = get_state(job_id)
    if "job_id" not in state:
        raise HTTPException(status_code=404, detail=f"Job {job_id} not found")
    if state["status"] != JobStatus.completed:
        raise HTTPException(status_code=202, detail=f"Job {job_id} is {state['status']}")

    report = get_job_dir(job_id) / "ai_analysis.md"
    if not report.exists():
        raise HTTPException(status_code=404, detail="Markdown report not found")
    return FileResponse(
        path=str(report),
        media_type="text/markdown",
        filename=f"perf_report_{job_id}.md"
    )


# ── List jobs ─────────────────────────────────────────────────────────────────

@app.get("/jobs", tags=["Jobs"])
def list_team_jobs(team_name: str):
    """
    List all jobs submitted by your team.
    Filter by team_name — you only see your own jobs.
    """
    jobs = list_jobs(team_name=team_name)
    return {"team": team_name, "jobs": jobs, "count": len(jobs)}
