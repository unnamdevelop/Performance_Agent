"""
reports/writer.py
──────────────────
Writes Markdown and HTML performance reports with full charts and visuals.
"""

import re
import json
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
    """Write index.html dashboard with full charts to output_dir."""
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    overall   = "PASS" if not violations else "FAIL"
    color     = "#2d9e5f" if overall == "PASS" else "#c0392b"

    # ── Prepare chart data ────────────────────────────────────────────────
    labels       = [k[:35] for k in metrics.keys()]
    mean_data    = [m["mean_ms"]        for m in metrics.values()]
    p95_data     = [m["p95_ms"]         for m in metrics.values()]
    p99_data     = [m["p99_ms"]         for m in metrics.values()]
    err_data     = [m["error_rate_pct"] for m in metrics.values()]
    tps_data     = [m["throughput_rps"] for m in metrics.values()]
    req_data     = [m["total_requests"] for m in metrics.values()]

    labels_js    = json.dumps(labels)
    mean_js      = json.dumps(mean_data)
    p95_js       = json.dumps(p95_data)
    p99_js       = json.dumps(p99_data)
    err_js       = json.dumps(err_data)
    tps_js       = json.dumps(tps_data)
    req_js       = json.dumps(req_data)

    p95_sla_js   = json.dumps([cfg.p95_ms]  * len(labels))
    p99_sla_js   = json.dumps([cfg.p99_ms]  * len(labels))
    err_sla_js   = json.dumps([cfg.error_rate_pct] * len(labels))
    tps_sla_js   = json.dumps([cfg.throughput_min] * len(labels))

    # ── Metrics table rows ────────────────────────────────────────────────
    rows_html = ""
    for label, m in metrics.items():
        sc = "#2d9e5f" if label not in violations else "#c0392b"
        st = "PASS"   if label not in violations else "FAIL"
        rows_html += f"""
        <tr>
          <td style="text-align:left;font-size:12px">{label}</td>
          <td>{m['total_requests']}</td>
          <td>{m['mean_ms']}ms</td>
          <td>{m['p95_ms']}ms</td>
          <td>{m['p99_ms']}ms</td>
          <td>{m['error_rate_pct']}%</td>
          <td>{m['throughput_rps']}</td>
          <td style="color:{sc};font-weight:bold">{st}</td>
        </tr>"""

    # ── Violations ────────────────────────────────────────────────────────
    viol_html = ""
    if violations:
        for label, vs in violations.items():
            viol_html += f"<li><b>{label}</b><ul>"
            for v in vs:
                viol_html += f"<li style='color:#c0392b'>{v}</li>"
            viol_html += "</ul></li>"
    else:
        viol_html = "<li style='color:#2d9e5f'>All endpoints passed SLA thresholds</li>"

    # ── AI analysis to HTML ───────────────────────────────────────────────
    html_analysis = analysis.replace("&","&amp;").replace("<","&lt;").replace(">","&gt;")
    html_analysis = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", html_analysis)
    html_analysis = re.sub(r"^#{1,3} (.+)$",
        r"<h3 style='margin-top:18px;color:#2c3e50'>\1</h3>",
        html_analysis, flags=re.MULTILINE)
    html_analysis = html_analysis.replace("\n", "<br>")

    # ── Summary cards ─────────────────────────────────────────────────────
    total_reqs = sum(m["total_requests"] for m in metrics.values())
    avg_mean   = round(sum(mean_data) / len(mean_data), 1) if mean_data else 0
    avg_p95    = round(sum(p95_data)  / len(p95_data),  1) if p95_data  else 0
    avg_tps    = round(sum(tps_data)  / len(tps_data),  1) if tps_data  else 0
    avg_err    = round(sum(err_data)  / len(err_data),  1) if err_data  else 0

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<title>Performance Report — {cfg.profile_name.upper()}</title>
<script src="https://cdnjs.cloudflare.com/ajax/libs/Chart.js/4.4.1/chart.umd.js"></script>
<style>
  * {{ box-sizing:border-box; margin:0; padding:0 }}
  body {{ font-family:Arial,sans-serif; background:#f0f2f5; color:#2c3e50 }}
  .header {{ background:linear-gradient(135deg,#2c3e50,#34495e);
             color:#fff; padding:24px 32px }}
  .header h1 {{ font-size:22px; margin-bottom:6px }}
  .header p  {{ font-size:13px; opacity:0.8 }}
  .badge {{ display:inline-block; padding:4px 16px; border-radius:20px;
            font-weight:bold; font-size:14px; background:{color};
            color:#fff; margin-left:10px }}
  .container {{ max-width:1200px; margin:0 auto; padding:24px }}
  .cards {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(160px,1fr));
            gap:16px; margin-bottom:24px }}
  .card {{ background:#fff; border-radius:10px; padding:16px 20px;
           box-shadow:0 2px 8px rgba(0,0,0,.08); text-align:center }}
  .card .val {{ font-size:28px; font-weight:700; margin:6px 0 }}
  .card .lbl {{ font-size:12px; color:#7f8c8d }}
  .card .sub {{ font-size:11px; color:#95a5a6; margin-top:4px }}
  .section {{ background:#fff; border-radius:10px; padding:20px 24px;
              margin-bottom:20px; box-shadow:0 2px 8px rgba(0,0,0,.08) }}
  .section h2 {{ font-size:16px; font-weight:600; margin-bottom:16px;
                 color:#2c3e50; border-bottom:2px solid #eee; padding-bottom:8px }}
  .charts-grid {{ display:grid; grid-template-columns:1fr 1fr;
                  gap:20px; margin-bottom:20px }}
  .chart-box {{ background:#fff; border-radius:10px; padding:20px;
                box-shadow:0 2px 8px rgba(0,0,0,.08) }}
  .chart-box h3 {{ font-size:14px; font-weight:600; margin-bottom:14px; color:#34495e }}
  .chart-wrap {{ position:relative; height:220px }}
  table {{ width:100%; border-collapse:collapse; font-size:13px }}
  th {{ background:#34495e; color:#fff; padding:10px 12px; text-align:center; font-size:12px }}
  td {{ padding:9px 12px; text-align:center; border-bottom:1px solid #eee }}
  td:first-child {{ text-align:left }}
  tr:hover {{ background:#f8f9fa }}
  .pass {{ color:#2d9e5f; font-weight:bold }}
  .fail {{ color:#c0392b; font-weight:bold }}
  .analysis {{ font-size:13px; line-height:1.8 }}
  .rule {{ border-left:4px solid #3498db; padding:8px 12px; margin:6px 0;
           background:#f0f7ff; border-radius:0 6px 6px 0; font-size:12px }}
  .sla-grid {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(180px,1fr));
               gap:12px; margin-bottom:16px }}
  .sla-card {{ border-radius:8px; padding:12px 16px; text-align:center }}
  .sla-pass {{ background:#f0faf4; border:1px solid #2d9e5f }}
  .sla-fail {{ background:#fef0f0; border:1px solid #c0392b }}
  @media(max-width:600px) {{ .charts-grid {{ grid-template-columns:1fr }} }}
</style>
</head>
<body>

<!-- ── Header ─────────────────────────────────────────────────────── -->
<div class="header">
  <h1>Performance Test Report
    <span class="badge">{overall}</span>
  </h1>
  <p>{cfg.base_url} &nbsp;|&nbsp; Profile: <b>{cfg.profile_name}</b>
     &nbsp;|&nbsp; {timestamp}</p>
  <p style="margin-top:6px;font-size:12px">
    Threads: {cfg.threads} &nbsp;|&nbsp;
    Ramp: {cfg.ramp_up_sec}s &nbsp;|&nbsp;
    Duration: {cfg.duration_sec}s &nbsp;|&nbsp;
    Loops: -1 (infinite) &nbsp;|&nbsp;
    Scheduler: true
  </p>
</div>

<div class="container">

  <!-- ── Summary cards ─────────────────────────────────────────────── -->
  <div class="cards">
    <div class="card">
      <div class="lbl">Total Requests</div>
      <div class="val" style="color:#3498db">{total_reqs}</div>
      <div class="sub">across all endpoints</div>
    </div>
    <div class="card">
      <div class="lbl">Avg Mean</div>
      <div class="val" style="color:#9b59b6">{avg_mean}ms</div>
      <div class="sub">response time</div>
    </div>
    <div class="card">
      <div class="lbl">Avg P95</div>
      <div class="val" style="color:#e67e22">{avg_p95}ms</div>
      <div class="sub">95th percentile</div>
    </div>
    <div class="card">
      <div class="lbl">Avg TPS</div>
      <div class="val" style="color:#1abc9c">{avg_tps}</div>
      <div class="sub">requests/second</div>
    </div>
    <div class="card">
      <div class="lbl">Avg Error %</div>
      <div class="val" style="color:{'#c0392b' if avg_err > 0 else '#2d9e5f'}">{avg_err}%</div>
      <div class="sub">error rate</div>
    </div>
    <div class="card">
      <div class="lbl">SLA Violations</div>
      <div class="val" style="color:{'#c0392b' if violations else '#2d9e5f'}">{len(violations)}</div>
      <div class="sub">of {len(metrics)} endpoints</div>
    </div>
  </div>

  <!-- ── Industry Rules ────────────────────────────────────────────── -->
  <div class="section">
    <h2>Industry Golden Rules Applied</h2>
    <div class="rule">Rule 1 — Baseline first: always run baseline profile before load/stress</div>
    <div class="rule">Rule 2 — loops=-1 with scheduler=true (duration-based, not fixed loop count)</div>
    <div class="rule">Rule 3 — SLA thresholds set BEFORE testing:
      P95&lt;{cfg.p95_ms}ms | P99&lt;{cfg.p99_ms}ms |
      Err&lt;{cfg.error_rate_pct}% | TPS&gt;{cfg.throughput_min}
    </div>
  </div>

  <!-- ── Charts ────────────────────────────────────────────────────── -->
  <div class="charts-grid">

    <!-- Chart 1: Response Time Comparison -->
    <div class="chart-box">
      <h3>Response Time per Endpoint (ms)</h3>
      <div class="chart-wrap">
        <canvas id="chartRT" role="img"
          aria-label="Bar chart comparing Mean, P95 and P99 response times per endpoint">
        </canvas>
      </div>
    </div>

    <!-- Chart 2: TPS per endpoint -->
    <div class="chart-box">
      <h3>Throughput — TPS per Endpoint</h3>
      <div class="chart-wrap">
        <canvas id="chartTPS" role="img"
          aria-label="Bar chart showing requests per second per endpoint with SLA line">
        </canvas>
      </div>
    </div>

    <!-- Chart 3: Error Rate -->
    <div class="chart-box">
      <h3>Error Rate % per Endpoint</h3>
      <div class="chart-wrap">
        <canvas id="chartErr" role="img"
          aria-label="Bar chart showing error percentage per endpoint with SLA threshold line">
        </canvas>
      </div>
    </div>

    <!-- Chart 4: Requests count -->
    <div class="chart-box">
      <h3>Total Requests per Endpoint</h3>
      <div class="chart-wrap">
        <canvas id="chartReq" role="img"
          aria-label="Bar chart showing total number of requests fired per endpoint">
        </canvas>
      </div>
    </div>

  </div>

  <!-- ── P95 vs P99 Comparison ──────────────────────────────────────── -->
  <div class="section">
    <h2>P95 vs P99 vs SLA Threshold</h2>
    <div style="position:relative;height:260px">
      <canvas id="chartSLA" role="img"
        aria-label="Line chart comparing P95 and P99 against SLA thresholds per endpoint">
      </canvas>
    </div>
  </div>

  <!-- ── Metrics Table ─────────────────────────────────────────────── -->
  <div class="section">
    <h2>Detailed Metrics by Endpoint</h2>
    <table>
      <tr>
        <th>Endpoint</th>
        <th>Requests</th>
        <th>Mean</th>
        <th>P95</th>
        <th>P99</th>
        <th>Err %</th>
        <th>TPS</th>
        <th>SLA</th>
      </tr>
      {rows_html}
    </table>
  </div>

  <!-- ── SLA Summary ────────────────────────────────────────────────── -->
  <div class="section">
    <h2>SLA Violations ({len(violations)})</h2>
    <ul style="padding-left:20px;line-height:2">{viol_html}</ul>
  </div>

  <!-- ── AI Analysis ───────────────────────────────────────────────── -->
  <div class="section">
    <h2>GPT-4o Analysis</h2>
    <div class="analysis">{html_analysis}</div>
  </div>

  <div style="text-align:center;color:#aaa;font-size:11px;padding:16px 0">
    Generated by PerfAgentPro — Industry Standard Performance Testing Agent
  </div>

</div>

<!-- ── Chart.js scripts ──────────────────────────────────────────────── -->
<script>
const labels  = {labels_js};
const short   = labels.map(l => l.length > 20 ? l.substring(0,20)+'…' : l);

// Colour helpers
const BLUE    = 'rgba(52,152,219,0.8)';
const ORANGE  = 'rgba(230,126,34,0.8)';
const RED     = 'rgba(192,57,43,0.8)';
const GREEN   = 'rgba(39,174,96,0.8)';
const PURPLE  = 'rgba(155,89,182,0.8)';
const TEAL    = 'rgba(26,188,156,0.8)';
const SLA_RED = 'rgba(192,57,43,0.6)';
const SLA_GRN = 'rgba(39,174,96,0.6)';

const defOpts = (yLabel) => ({{
  responsive:true, maintainAspectRatio:false,
  plugins:{{ legend:{{ position:'top', labels:{{ font:{{size:11}} }} }},
             tooltip:{{ callbacks:{{ label: ctx => ctx.dataset.label+': '+ctx.raw }} }} }},
  scales:{{
    x:{{ ticks:{{ font:{{size:10}}, maxRotation:30 }} }},
    y:{{ title:{{display:true, text:yLabel, font:{{size:11}} }},
         beginAtZero:true,
         ticks:{{ font:{{size:10}} }},
         grid:{{ color:'rgba(0,0,0,0.05)' }} }}
  }}
}});

// Chart 1 — Response Time
new Chart(document.getElementById('chartRT'), {{
  type:'bar',
  data:{{
    labels: short,
    datasets:[
      {{ label:'Mean ms',  data:{mean_js}, backgroundColor:BLUE   }},
      {{ label:'P95 ms',   data:{p95_js},  backgroundColor:ORANGE }},
      {{ label:'P99 ms',   data:{p99_js},  backgroundColor:RED    }}
    ]
  }},
  options: defOpts('Response Time (ms)')
}});

// Chart 2 — TPS
new Chart(document.getElementById('chartTPS'), {{
  type:'bar',
  data:{{
    labels: short,
    datasets:[
      {{ label:'TPS',         data:{tps_js},    backgroundColor:TEAL,
         order:2 }},
      {{ label:'SLA Min TPS', data:{tps_sla_js}, borderColor:SLA_RED,
         backgroundColor:'transparent', type:'line',
         borderWidth:2, borderDash:[6,3], pointRadius:0, order:1 }}
    ]
  }},
  options: defOpts('Requests / Second')
}});

// Chart 3 — Error Rate
new Chart(document.getElementById('chartErr'), {{
  type:'bar',
  data:{{
    labels: short,
    datasets:[
      {{ label:'Error %',     data:{err_js},    backgroundColor:RED,   order:2 }},
      {{ label:'SLA Max Err', data:{err_sla_js}, borderColor:SLA_RED,
         backgroundColor:'transparent', type:'line',
         borderWidth:2, borderDash:[6,3], pointRadius:0, order:1 }}
    ]
  }},
  options: defOpts('Error Rate (%)')
}});

// Chart 4 — Requests
new Chart(document.getElementById('chartReq'), {{
  type:'bar',
  data:{{
    labels: short,
    datasets:[
      {{ label:'Requests', data:{req_js}, backgroundColor:PURPLE }}
    ]
  }},
  options: defOpts('Total Requests')
}});

// Chart 5 — P95 vs P99 vs SLA line chart
new Chart(document.getElementById('chartSLA'), {{
  type:'line',
  data:{{
    labels: short,
    datasets:[
      {{ label:'P95 ms',       data:{p95_js},    borderColor:'rgba(230,126,34,1)',
         backgroundColor:'rgba(230,126,34,0.1)', fill:true,
         tension:0.3, pointRadius:5, borderWidth:2 }},
      {{ label:'P99 ms',       data:{p99_js},    borderColor:'rgba(192,57,43,1)',
         backgroundColor:'rgba(192,57,43,0.05)', fill:true,
         tension:0.3, pointRadius:5, borderWidth:2 }},
      {{ label:'P95 SLA limit', data:{p95_sla_js}, borderColor:'rgba(230,126,34,0.5)',
         backgroundColor:'transparent', borderDash:[8,4],
         pointRadius:0, borderWidth:1.5 }},
      {{ label:'P99 SLA limit', data:{p99_sla_js}, borderColor:'rgba(192,57,43,0.5)',
         backgroundColor:'transparent', borderDash:[8,4],
         pointRadius:0, borderWidth:1.5 }}
    ]
  }},
  options:{{
    responsive:true, maintainAspectRatio:false,
    plugins:{{ legend:{{ position:'top', labels:{{font:{{size:11}}}} }} }},
    scales:{{
      x:{{ ticks:{{font:{{size:10}}, maxRotation:30}} }},
      y:{{ title:{{display:true,text:'Response Time (ms)',font:{{size:11}}}},
           beginAtZero:true,
           ticks:{{font:{{size:10}}}},
           grid:{{color:'rgba(0,0,0,0.05)'}} }}
    }}
  }}
}});
</script>

</body></html>"""

    out = output_dir / "index.html"
    out.write_text(html, encoding="utf-8")
    print(f"[report] HTML     : {out}")
    return out
