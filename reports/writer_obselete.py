"""
reports/writer.py
──────────────────
Writes Markdown and HTML performance reports from metrics + AI analysis.
"""

import re
from datetime import datetime
from pathlib import Path
from core.config import ServiceConfig as Config


def write_markdown(
    metrics: dict,
    violations: dict,
    analysis: str,
    output_dir: Path,
    cfg: Config,
) -> Path:
    """Write ai_analysis.md to output_dir."""
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    overall   = "PASS" if not violations else "FAIL"

    lines = [
        f"# Performance Report — {cfg.profile_name.upper()} [{overall}]",
        f"**Date:** {timestamp}  ",
        f"**Target:** {cfg.base_url}  ",
        f"**Profile:** {cfg.profile_name} — {cfg.description}  ",
        f"**Threads:** {cfg.threads} | "
        f"**Ramp:** {cfg.ramp_up_sec}s | "
        f"**Duration:** {cfg.duration_sec}s | "
        f"**Loop method:** infinite (loops=-1, scheduler=true)  ",
        f"**SLA violations:** {len(violations)} endpoint(s)\n",
        "---\n",
        "## SLA Thresholds\n",
        f"- P95 < {cfg.p95_ms}ms",
        f"- P99 < {cfg.p99_ms}ms",
        f"- Error rate < {cfg.error_rate_pct}%",
        f"- Min TPS > {cfg.throughput_min}\n",
        "---\n",
        "## Metrics by Endpoint\n",
        "| Endpoint | Requests | Mean | P95 | P99 | Err% | TPS | SLA |",
        "|---|---:|---:|---:|---:|---:|---:|:---:|",
    ]

    for label, m in metrics.items():
        s = "PASS" if label not in violations else "FAIL"
        lines.append(
            f"| `{label}` | {m['total_requests']} | {m['mean_ms']}ms | "
            f"{m['p95_ms']}ms | {m['p99_ms']}ms | {m['error_rate_pct']}% | "
            f"{m['throughput_rps']} | {s} |"
        )

    if violations:
        lines += ["\n---\n", "## SLA Violations\n"]
        for label, vs in violations.items():
            lines.append(f"**{label}**")
            for v in vs:
                lines.append(f"  - {v}")

    lines += ["\n---\n", "## AI Analysis\n", analysis]

    out = output_dir / "ai_analysis.md"
    out.write_text("\n".join(lines), encoding="utf-8")
    print(f"[report] Markdown : {out}")
    return out


def write_html(
    metrics: dict,
    violations: dict,
    analysis: str,
    output_dir: Path,
    cfg: Config,
) -> Path:
    """Write index.html dashboard to output_dir."""
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    overall   = "PASS" if not violations else "FAIL"
    color     = "#2d9e5f" if overall == "PASS" else "#c0392b"

    rows_html = ""
    for label, m in metrics.items():
        sc = "#2d9e5f" if label not in violations else "#c0392b"
        st = "PASS" if label not in violations else "FAIL"
        rows_html += f"""
        <tr>
          <td style="text-align:left;font-size:12px">{label}</td>
          <td>{m['total_requests']}</td>
          <td>{m['mean_ms']}</td>
          <td>{m['p95_ms']}</td>
          <td>{m['p99_ms']}</td>
          <td>{m['error_rate_pct']}%</td>
          <td>{m['throughput_rps']}</td>
          <td style="color:{sc};font-weight:bold">{st}</td>
        </tr>"""

    viol_html = ""
    if violations:
        for label, vs in violations.items():
            viol_html += f"<li><b>{label}</b><ul>"
            for v in vs:
                viol_html += f"<li style='color:#c0392b'>{v}</li>"
            viol_html += "</ul></li>"
    else:
        viol_html = "<li style='color:#2d9e5f'>All endpoints passed SLA thresholds</li>"

    # Convert markdown analysis to basic HTML
    html_analysis = analysis.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    html_analysis = html_analysis.replace("\n", "<br>")
    html_analysis = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", html_analysis)
    html_analysis = re.sub(
        r"^#{1,3} (.+)$",
        r"<h3 style='margin-top:18px;color:#2c3e50'>\1</h3>",
        html_analysis, flags=re.MULTILINE
    )

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<title>PerfAgentPro — {cfg.profile_name.upper()} Report</title>
<style>
  body{{font-family:Arial,sans-serif;margin:32px;background:#f5f6fa;color:#2c3e50}}
  h1{{color:{color}}} h2{{color:#34495e;border-bottom:2px solid #ddd;padding-bottom:6px}}
  table{{border-collapse:collapse;width:100%;background:#fff;border-radius:8px;
         overflow:hidden;box-shadow:0 1px 4px rgba(0,0,0,.1)}}
  th{{background:#34495e;color:#fff;padding:10px;text-align:center;font-size:13px}}
  td{{padding:9px 12px;text-align:center;border-bottom:1px solid #eee;font-size:13px}}
  tr:hover{{background:#f0f4f8}}
  .card{{background:#fff;border-radius:8px;padding:20px;margin:16px 0;
         box-shadow:0 1px 4px rgba(0,0,0,.1)}}
  .badge{{display:inline-block;padding:4px 14px;border-radius:12px;color:#fff;
          font-weight:bold;background:{color}}}
  .pill{{display:inline-block;padding:3px 10px;border-radius:10px;font-size:12px;
         background:#e8f4fd;color:#1a6fa0;margin:3px}}
  .analysis{{white-space:pre-wrap;font-size:13px;line-height:1.8}}
  .rule{{border-left:4px solid #3498db;padding-left:12px;margin:8px 0;font-size:13px}}
</style>
</head>
<body>
<h1>PerfAgentPro Report &nbsp;<span class="badge">{overall}</span></h1>
<p>
  <b>Date:</b> {timestamp} &nbsp;
  <b>Target:</b> {cfg.base_url} &nbsp;
  <b>Profile:</b> {cfg.profile_name}
</p>
<p>
  <span class="pill">Threads: {cfg.threads}</span>
  <span class="pill">Ramp: {cfg.ramp_up_sec}s</span>
  <span class="pill">Duration: {cfg.duration_sec}s</span>
  <span class="pill">Loops: -1 (infinite)</span>
  <span class="pill">Scheduler: true</span>
</p>

<div class="card">
  <h2>Industry Golden Rules</h2>
  <div class="rule">Rule 1 — Baseline first: run <b>baseline</b> profile before load/stress</div>
  <div class="rule">Rule 2 — This test used <b>loops=-1 with scheduler=true</b> (duration-based, not fixed loops)</div>
  <div class="rule">Rule 3 — SLA thresholds set before testing:
    P95&lt;{cfg.p95_ms}ms | P99&lt;{cfg.p99_ms}ms |
    Err&lt;{cfg.error_rate_pct}% | TPS&gt;{cfg.throughput_min}
  </div>
</div>

<div class="card">
  <h2>Results by Endpoint</h2>
  <table>
    <tr>
      <th>Endpoint</th><th>Requests</th><th>Mean ms</th>
      <th>P95 ms</th><th>P99 ms</th><th>Err %</th><th>TPS</th><th>SLA</th>
    </tr>
    {rows_html}
  </table>
</div>

<div class="card">
  <h2>SLA Violations ({len(violations)})</h2>
  <ul>{viol_html}</ul>
</div>

<div class="card">
  <h2>GPT-4o Analysis</h2>
  <div class="analysis">{html_analysis}</div>
</div>

<div class="card" style="font-size:11px;color:#aaa">
  Generated by PerfAgentPro — Industry Standard Performance Testing Agent
</div>
</body></html>"""

    out = output_dir / "index.html"
    out.write_text(html, encoding="utf-8")
    print(f"[report] HTML     : {out}")
    return out
