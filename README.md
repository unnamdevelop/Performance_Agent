# Performance Agent Service

A shared REST API service that runs on your server.
Teams submit their API config and get performance reports back.
They never see the agent code, other teams' data, or server secrets.

---

## Server Setup (you do this once)

```bash
pip install -r requirements.txt

# Set server secrets
cp .env.example .env
notepad .env   # add OPENAI_API_KEY and JMETER_BIN

# Start the service
uvicorn main:app --host 0.0.0.0 --port 8000
```

Service runs at: http://your-server:8000
Interactive docs: http://your-server:8000/docs

---

## How Teams Use It (they never touch your server)

### Step 1 — Submit a job

```bash
curl -X POST http://your-server:8000/jobs/submit \
  -H "Content-Type: application/json" \
  -d '{
    "team_name"    : "payments",
    "base_url"     : "https://payments-staging.company.com",
    "spec_url"     : "https://raw.githubusercontent.com/your-org/payments-api/main/openapi.yaml",
    "profile"      : "load",
    "auth_username": "perf_tester",
    "auth_password": "test_password",
    "sla": {
      "p95_ms"         : 500,
      "p99_ms"         : 1000,
      "error_rate_pct" : 0.5,
      "throughput_min" : 20.0
    },
    "load": {
      "threads"     : 30,
      "ramp_up_sec" : 60,
      "duration_sec": 300
    }
  }'
```

Response (immediate):
```json
{
  "job_id"    : "a1b2c3d4",
  "status"    : "queued",
  "team_name" : "payments",
  "profile"   : "load",
  "status_url": "http://your-server:8000/jobs/a1b2c3d4/status",
  "report_url": "http://your-server:8000/jobs/a1b2c3d4/report"
}
```

### Step 2 — Poll for status

```bash
curl http://your-server:8000/jobs/a1b2c3d4/status
```

```json
{
  "job_id"    : "a1b2c3d4",
  "status"    : "running",
  "team_name" : "payments",
  "profile"   : "load",
  "started_at": "2024-06-01T14:30:00"
}
```

### Step 3 — Download report when completed

```bash
# HTML report (open in browser)
curl http://your-server:8000/jobs/a1b2c3d4/report > report.html
start report.html

# Markdown report
curl http://your-server:8000/jobs/a1b2c3d4/report/markdown > report.md
```

### List your team's jobs

```bash
curl "http://your-server:8000/jobs?team_name=payments"
```

---

## From CI/CD pipeline

```yaml
# .github/workflows/perf-test.yml (in the application repo)
- name: Submit performance test
  run: |
    RESPONSE=$(curl -s -X POST http://perf-server:8000/jobs/submit \
      -H "Content-Type: application/json" \
      -d '{
        "team_name": "payments",
        "base_url" : "${{ vars.STAGING_URL }}",
        "spec_url" : "https://raw.githubusercontent.com/${{ github.repository }}/main/openapi.yaml",
        "profile"  : "load",
        "sla"      : {"p95_ms": 500, "error_rate_pct": 0.5}
      }')
    JOB_ID=$(echo $RESPONSE | python3 -c "import sys,json; print(json.load(sys.stdin)['job_id'])")
    echo "JOB_ID=$JOB_ID" >> $GITHUB_ENV

- name: Wait for report
  run: |
    for i in $(seq 1 30); do
      STATUS=$(curl -s http://perf-server:8000/jobs/$JOB_ID/status | python3 -c "import sys,json; print(json.load(sys.stdin)['status'])")
      echo "Status: $STATUS"
      [ "$STATUS" = "completed" ] && break
      [ "$STATUS" = "failed"    ] && exit 1
      sleep 30
    done

- name: Download and check report
  run: |
    curl -s http://perf-server:8000/jobs/$JOB_ID/status | \
      python3 -c "
    import sys, json
    s = json.load(sys.stdin)
    print(f'Overall: {s[\"overall\"]}  Violations: {s[\"violations\"]}')
    exit(1 if s['overall'] != 'PASS' else 0)
    "
```

---

## What teams provide vs what stays on the server

| Teams provide (in request body) | Server keeps secret |
|---|---|
| Their API base_url | OPENAI_API_KEY |
| Their openapi.yaml spec | JMETER_BIN path |
| Their SLA thresholds | Agent source code |
| Their load profile settings | Other teams' results |
| Their auth credentials (not stored) | Server infrastructure |

---

## Folder structure

```
perf_agent_service/
├── main.py                  ← FastAPI app — start here
├── requirements.txt
├── .env                     ← server secrets (never shared)
├── .env.example
├── api/
│   └── models.py            ← JobRequest / JobResponse models
├── jobs/
│   ├── manager.py           ← job lifecycle, isolated workspaces
│   ├── runner.py            ← full agent pipeline per job
│   └── workspaces/          ← one folder per job (auto-created)
│       └── {job_id}/
│           ├── spec.yaml
│           ├── test_plan.jmx
│           ├── results.jtl
│           ├── index.html   ← HTML report
│           └── ai_analysis.md
├── core/
│   ├── config.py            ← ServiceConfig (built from request)
│   ├── setup.py             ← fetch token, create test data
│   ├── spec_parser.py       ← parse OpenAPI YAML
│   ├── jmx_generator.py     ← generate JMX (loops=-1, industry std)
│   ├── jmeter_runner.py     ← run JMeter non-GUI
│   └── jtl_parser.py        ← parse results + SLA check
│   └── ai_analysis.py       ← GPT-4o analysis
└── reports/
    └── writer.py            ← HTML + Markdown report generation
```
