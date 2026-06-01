"""
core/ai_analysis.py
────────────────────
Sends JTL metrics and SLA violations to GPT-4o for expert analysis.
Returns a Markdown-formatted analysis report string.
"""

import json
from openai import OpenAI
from core.config import ServiceConfig as Config

client = OpenAI()


def analyze(
    endpoints: list[dict],
    metrics: dict,
    violations: dict,
    cfg: Config,
) -> str:
    """
    Build a structured performance engineering prompt and call GPT-4o.
    Returns Markdown analysis string.
    """

    # ── Build metrics table ───────────────────────────────────────────────
    rows = []
    for label, m in metrics.items():
        status = "FAIL" if label in violations else "PASS"
        rows.append(
            f"| {label[:55]:<55} | {m['total_requests']:>7} | "
            f"{m['mean_ms']:>7} | {m['p95_ms']:>6} | {m['p99_ms']:>6} | "
            f"{m['error_rate_pct']:>8} | {m['throughput_rps']:>7} | {status} |"
        )

    metrics_table = "\n".join([
        "| Endpoint                                                | Requests | Mean ms | P95 ms | P99 ms | Err %    | TPS     | SLA  |",
        "|" + "-" * 117 + "|",
        *rows,
    ])

    violations_text = (
        "\n".join(f"- **{k}**: {', '.join(v)}" for k, v in violations.items())
        if violations else "None — all endpoints within SLA thresholds."
    )

    system_prompt = (
        "You are a senior performance engineering expert specialising in API load "
        "testing with JMeter. You follow industry golden rules: baseline first, "
        "duration-based test runs, SLA thresholds set before testing. "
        "Provide precise, actionable analysis in clear Markdown."
    )

    user_prompt = f"""Analyse the following JMeter load test results.

## Test Configuration
- Target  : {cfg.base_url}
- Profile : {cfg.profile_name.upper()} — {cfg.description}
- Threads : {cfg.threads} virtual users
- Ramp-up : {cfg.ramp_up_sec}s
- Duration: {cfg.duration_sec}s (scheduler=true, loops=-1 — industry standard)
- Loop method: infinite with time duration (NOT fixed loop count)

## SLA Thresholds (set before testing — Rule 3)
- P95 < {cfg.p95_ms}ms
- P99 < {cfg.p99_ms}ms
- Error rate < {cfg.error_rate_pct}%
- Min TPS > {cfg.throughput_min}

## Results

{metrics_table}

## SLA Violations

{violations_text}

## Endpoints Tested
{json.dumps([{"method": e["method"], "path": e["path"], "summary": e["summary"]} for e in endpoints], indent=2)}

## Analysis Tasks

1. **Executive summary** — overall verdict (PASS/FAIL), most critical findings.
2. **Endpoint analysis** — for each failing endpoint: what the numbers indicate.
3. **Root cause hypotheses** — likely causes given the API and load profile.
4. **Specific fix recommendations** — connection pooling, caching, async, scaling.
5. **Next test phase recommendation** — which profile to run next and why:
   - If this was baseline → suggest load test parameters
   - If this was load → suggest stress test parameters
   - If this was stress → suggest spike or soak parameters
6. **Industry compliance check** — did this test follow the 3 golden rules?

Format in Markdown with clear section headers.
"""

    print(f"[ai] Sending {len(metrics)} endpoint metrics to {cfg.ai_model}...")
    response = client.chat.completions.create(
        model       = cfg.ai_model,
        max_tokens  = cfg.ai_max_tokens,
        temperature = cfg.ai_temperature,
        messages    = [
            {"role": "system", "content": system_prompt},
            {"role": "user",   "content": user_prompt},
        ],
    )
    analysis = response.choices[0].message.content
    print("[ai] Analysis complete.")
    return analysis
