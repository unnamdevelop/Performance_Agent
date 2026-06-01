"""
core/jtl_parser.py
───────────────────
Parses JMeter JTL (CSV) result files into per-endpoint metrics.
Checks metrics against SLA thresholds from config.
"""

import csv
from collections import Counter
from pathlib import Path
from statistics import mean
from core.config import ServiceConfig as Config


def parse_jtl(jtl_file: Path, cfg: Config) -> dict:
    """
    Parse JTL CSV into per-endpoint metrics dict.
    Returns empty dict if file is empty or unreadable.
    """
    with open(jtl_file, newline="", encoding="utf-8", errors="ignore") as f:
        raw = f.read()

    if not raw.strip():
        print("[jtl] File is empty")
        return {}

    lines     = [l for l in raw.splitlines() if l.strip()]
    col_count = len(lines[0].split(","))
    print(f"[jtl] {len(lines)} lines  |  {col_count} columns per row")

    # Auto-detect header
    first_lower = lines[0].lower()
    has_header  = "timestamp" in first_lower or "elapsed" in first_lower

    if has_header:
        reader = csv.DictReader(lines)
        rows   = list(reader)
        print(f"[jtl] Header row detected")
    else:
        if col_count >= 9:
            col_names = [
                "timeStamp","elapsed","label","responseCode",
                "responseMessage","threadName","dataType","success",
                "failureMessage","bytes","sentBytes","grpThreads",
                "allThreads","URL","Latency","IdleTime","Connect",
            ]
        else:
            col_names = [
                "timeStamp","elapsed","label","responseCode",
                "success","bytes","grpThreads","allThreads","Latency",
            ]
        col_names = col_names[:col_count]
        reader    = csv.DictReader(lines, fieldnames=col_names)
        rows      = list(reader)
        print(f"[jtl] No header — positional mapping ({col_count} cols)")

    if not rows:
        return {}

    # ── Deduplicate double rows (JMeter sometimes writes 9-col + 17-col) ──
    deduped  = []
    seen_keys: dict[str, bool] = {}
    for row in rows:
        ts    = row.get("timeStamp", "")
        label = row.get("label", "")
        key   = f"{ts}_{label}"
        msg   = str(row.get("responseMessage", "")).strip().lower()
        is_full = msg not in ("true", "false", "")
        if key not in seen_keys:
            seen_keys[key] = is_full
            deduped.append(row)
        elif is_full and not seen_keys[key]:
            seen_keys[key] = True
            deduped = [
                row if f"{r.get('timeStamp','')}_{r.get('label','')}" == key else r
                for r in deduped
            ]
    rows = deduped
    print(f"[jtl] After dedup: {len(rows)} rows")

    # ── Response code diagnostic ───────────────────────────────────────────
    code_counts = Counter(
        f"{row.get('label','?')[:40]} → HTTP {row.get('responseCode','?')}"
        for row in rows
    )
    print("\n[jtl] Response code breakdown:")
    for entry, count in sorted(code_counts.items()):
        print(f"  {count:>6}x  {entry}")
    print()

    # ── Group by label ─────────────────────────────────────────────────────
    by_label: dict[str, list] = {}
    for row in rows:
        label = row.get("label", "unknown").strip()
        if label:
            by_label.setdefault(label, []).append(row)

    # ── Compute metrics per endpoint ───────────────────────────────────────
    metrics = {}
    for label, samples in by_label.items():
        elapsed = []
        for s in samples:
            val = str(s.get("elapsed", "")).strip()
            if val.lstrip("-").isdigit() and int(val) > 0:
                elapsed.append(int(val))
        if not elapsed:
            continue

        # Error = HTTP 4xx, 5xx, or non-numeric code
        # Note: 201 is success (DELETE and /ping on this API return 201)
        errors = 0
        for s in samples:
            code = str(s.get("responseCode", "")).strip()
            if code.isdigit():
                if int(code) >= 400 or int(code) == 0:
                    errors += 1
            else:
                errors += 1

        elapsed.sort()
        n   = len(elapsed)
        p95 = elapsed[min(int(n * 0.95), n - 1)]
        p99 = elapsed[min(int(n * 0.99), n - 1)]

        # Throughput from actual timestamps
        timestamps = [
            int(s.get("timeStamp", 0))
            for s in samples
            if str(s.get("timeStamp", "")).isdigit()
        ]
        if len(timestamps) >= 2:
            duration_s = (max(timestamps) - min(timestamps)) / 1000.0
            tps = round(n / duration_s, 2) if duration_s > 0 else 0.0
        else:
            tps = round(n / max(cfg.duration_sec, 1), 2)

        metrics[label] = {
            "total_requests" : n,
            "errors"         : errors,
            "error_rate_pct" : round(errors / n * 100, 2),
            "min_ms"         : elapsed[0],
            "max_ms"         : elapsed[-1],
            "mean_ms"        : round(mean(elapsed), 1),
            "median_ms"      : elapsed[n // 2],
            "p95_ms"         : p95,
            "p99_ms"         : p99,
            "throughput_rps" : tps,
        }

    return metrics


def check_slas(metrics: dict, cfg: Config) -> dict:
    """
    Compare metrics against SLA thresholds.
    Returns a dict of {label: [violation strings]}.
    Rule 3: Thresholds were set in config BEFORE testing.
    """
    violations = {}
    for label, m in metrics.items():
        v = []
        if m["p95_ms"] > cfg.p95_ms:
            v.append(f"P95 {m['p95_ms']}ms > SLA {cfg.p95_ms}ms")
        if m["p99_ms"] > cfg.p99_ms:
            v.append(f"P99 {m['p99_ms']}ms > SLA {cfg.p99_ms}ms")
        if m["error_rate_pct"] > cfg.error_rate_pct:
            v.append(f"Error rate {m['error_rate_pct']}% > SLA {cfg.error_rate_pct}%")
        if m["throughput_rps"] < cfg.throughput_min:
            v.append(f"TPS {m['throughput_rps']} < min {cfg.throughput_min}")
        if v:
            violations[label] = v
    return violations
