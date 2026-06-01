"""
core/jmx_generator.py
──────────────────────
Generates a JMeter JMX test plan following the three industry golden rules:

  Rule 1 — Baseline first: caller passes profile name in test plan title
  Rule 2 — loops=-1 with scheduler duration (never fixed loop count)
  Rule 3 — SLA thresholds come from config, set before testing

Key difference from legacy agent:
  OLD: loops=7, scheduler=false  (workaround for Windows hang)
  NEW: loops=-1, scheduler=true, duration=N  (industry standard)
"""

import json
from pathlib import Path
from core.config import ServiceConfig as Config


def generate_jmx(
    endpoints: list[dict],
    output_path: Path,
    cfg: Config,
    token: str = "abc123",
    booking_id: str = "1",
) -> str:
    """
    Write a JMeter 5.6 JMX test plan to output_path.
    Uses scheduler=true and loops=-1 (infinite) with duration_sec from config.
    """

    booking_body = json.dumps({
        "firstname"   : "PerfAgent",
        "lastname"    : "Pro",
        "totalprice"  : 100,
        "depositpaid" : True,
        "bookingdates": {"checkin": "2025-06-01", "checkout": "2025-06-07"},
        "additionalneeds": "industry standard test",
    })
    put_body = json.dumps({
        "firstname"   : "Updated",
        "lastname"    : "Pro",
        "totalprice"  : 150,
        "depositpaid" : True,
        "bookingdates": {"checkin": "2025-06-01", "checkout": "2025-06-07"},
        "additionalneeds": "updated",
    })
    patch_body = json.dumps({"firstname": "Patched", "totalprice": 200})
    auth_body  = json.dumps({
        "username": cfg.auth.get("username", "admin"),
        "password": cfg.auth.get("password", "password123"),
    })

    # ── Parse host/protocol from base_url ─────────────────────────────────
    from urllib.parse import urlparse
    parsed   = urlparse(cfg.base_url)
    host     = parsed.hostname or "restful-booker.herokuapp.com"
    protocol = parsed.scheme   or "https"
    port     = str(parsed.port) if parsed.port else ("443" if protocol == "https" else "80")

    # ── Build sampler XML ──────────────────────────────────────────────────
    # Step 0 per loop: fetch fresh token dynamically inside JMeter
    samplers_xml = f"""
          <!-- ── Step 0a: Fetch fresh auth token per loop ── -->
          <HTTPSamplerProxy guiclass="HttpTestSampleGui" testclass="HTTPSamplerProxy"
              testname="POST /auth - fetch token" enabled="true">
            <stringProp name="HTTPSampler.domain">{host}</stringProp>
            <stringProp name="HTTPSampler.port">{port}</stringProp>
            <stringProp name="HTTPSampler.protocol">{protocol}</stringProp>
            <stringProp name="HTTPSampler.path">/auth</stringProp>
            <stringProp name="HTTPSampler.method">POST</stringProp>
            <boolProp name="HTTPSampler.follow_redirects">true</boolProp>
            <boolProp name="HTTPSampler.use_keepalive">true</boolProp>
            <boolProp name="HTTPSampler.postBodyRaw">true</boolProp>
            <elementProp name="HTTPsampler.Arguments" elementType="Arguments">
              <collectionProp name="Arguments.arguments">
                <elementProp name="" elementType="HTTPArgument">
                  <stringProp name="Argument.value">{auth_body}</stringProp>
                  <boolProp name="HTTPArgument.always_encode">false</boolProp>
                </elementProp>
              </collectionProp>
            </elementProp>
          </HTTPSamplerProxy>
          <hashTree>
            <RegexExtractor guiclass="RegexExtractorGui" testclass="RegexExtractor"
                testname="Extract token" enabled="true">
              <stringProp name="RegexExtractor.useHeaders">false</stringProp>
              <stringProp name="RegexExtractor.refname">LOOP_TOKEN</stringProp>
              <stringProp name="RegexExtractor.regex">"token":"([^"]+)"</stringProp>
              <stringProp name="RegexExtractor.template">$1$</stringProp>
              <stringProp name="RegexExtractor.default">fallback_token</stringProp>
              <stringProp name="RegexExtractor.match_no">1</stringProp>
            </RegexExtractor>
            <hashTree/>
          </hashTree>

          <!-- ── Step 0b: Create fresh booking per loop ── -->
          <HTTPSamplerProxy guiclass="HttpTestSampleGui" testclass="HTTPSamplerProxy"
              testname="POST /booking - setup fresh booking" enabled="true">
            <stringProp name="HTTPSampler.domain">{host}</stringProp>
            <stringProp name="HTTPSampler.port">{port}</stringProp>
            <stringProp name="HTTPSampler.protocol">{protocol}</stringProp>
            <stringProp name="HTTPSampler.path">/booking</stringProp>
            <stringProp name="HTTPSampler.method">POST</stringProp>
            <boolProp name="HTTPSampler.follow_redirects">true</boolProp>
            <boolProp name="HTTPSampler.use_keepalive">true</boolProp>
            <boolProp name="HTTPSampler.postBodyRaw">true</boolProp>
            <elementProp name="HTTPsampler.Arguments" elementType="Arguments">
              <collectionProp name="Arguments.arguments">
                <elementProp name="" elementType="HTTPArgument">
                  <stringProp name="Argument.value">{booking_body}</stringProp>
                  <boolProp name="HTTPArgument.always_encode">false</boolProp>
                </elementProp>
              </collectionProp>
            </elementProp>
          </HTTPSamplerProxy>
          <hashTree>
            <RegexExtractor guiclass="RegexExtractorGui" testclass="RegexExtractor"
                testname="Extract booking ID" enabled="true">
              <stringProp name="RegexExtractor.useHeaders">false</stringProp>
              <stringProp name="RegexExtractor.refname">LOOP_BOOKING_ID</stringProp>
              <stringProp name="RegexExtractor.regex">"bookingid":(\\d+)</stringProp>
              <stringProp name="RegexExtractor.template">$1$</stringProp>
              <stringProp name="RegexExtractor.default">1</stringProp>
              <stringProp name="RegexExtractor.match_no">1</stringProp>
            </RegexExtractor>
            <hashTree/>
          </hashTree>"""

    for ep in endpoints:
        # Skip — both handled as setup steps above
        if ep["operation_id"] in ("createBooking", "createToken"):
            continue

        path   = ep["path"]
        method = ep["method"]
        name   = f"{method} {ep['path']} - {ep['summary']}"

        # Resolve path params using captured JMeter variable
        for param in ep.get("path_params", {}).keys():
            path = path.replace(f"{{{param}}}", "${LOOP_BOOKING_ID}")

        # Select correct body
        if method == "PUT":
            body = put_body
        elif method == "PATCH":
            body = patch_body
        elif ep.get("body") and method == "POST":
            body = json.dumps(ep["body"])
        else:
            body = ""

        body_xml = f"""
              <boolProp name="HTTPSampler.postBodyRaw">true</boolProp>
              <elementProp name="HTTPsampler.Arguments" elementType="Arguments">
                <collectionProp name="Arguments.arguments">
                  <elementProp name="" elementType="HTTPArgument">
                    <stringProp name="Argument.value">{body}</stringProp>
                    <boolProp name="HTTPArgument.always_encode">false</boolProp>
                  </elementProp>
                </collectionProp>
              </elementProp>""" if body else """
              <elementProp name="HTTPsampler.Arguments" elementType="Arguments">
                <collectionProp name="Arguments.arguments"/>
              </elementProp>"""

        # Use dynamic LOOP_TOKEN for ALL write operations
        needs_auth = (
            ep.get("requires_auth")
            or method in ("PUT", "PATCH", "DELETE")
        )
        auth_xml = f"""
            <HeaderManager guiclass="HeaderPanel" testclass="HeaderManager"
                testname="Auth Header" enabled="true">
              <collectionProp name="HeaderManager.headers">
                <elementProp name="" elementType="Header">
                  <stringProp name="Header.name">Cookie</stringProp>
                  <stringProp name="Header.value">token=${{LOOP_TOKEN}}</stringProp>
                </elementProp>
              </collectionProp>
            </HeaderManager>
            <hashTree/>""" if needs_auth else ""

        samplers_xml += f"""
          <HTTPSamplerProxy guiclass="HttpTestSampleGui" testclass="HTTPSamplerProxy"
              testname="{name}" enabled="true">
            <stringProp name="HTTPSampler.domain">{host}</stringProp>
            <stringProp name="HTTPSampler.port">{port}</stringProp>
            <stringProp name="HTTPSampler.protocol">{protocol}</stringProp>
            <stringProp name="HTTPSampler.path">{path}</stringProp>
            <stringProp name="HTTPSampler.method">{method}</stringProp>
            <boolProp name="HTTPSampler.follow_redirects">true</boolProp>
            <boolProp name="HTTPSampler.use_keepalive">true</boolProp>
            {body_xml}
          </HTTPSamplerProxy>
          <hashTree>{auth_xml}
          </hashTree>"""

    jtl_path = str(output_path.parent / "results.jtl").replace("\\", "/")

    # ── INDUSTRY STANDARD: loops=-1, scheduler=true, duration from config ──
    jmx = f"""<?xml version="1.0" encoding="UTF-8"?>
<jmeterTestPlan version="1.2" properties="5.0" jmeter="5.6.3">
  <hashTree>
    <TestPlan guiclass="TestPlanGui" testclass="TestPlan"
        testname="PerfAgentPro — {cfg.profile_name.upper()} — {cfg.description}"
        enabled="true">
      <boolProp name="TestPlan.functional_mode">false</boolProp>
      <boolProp name="TestPlan.serialize_threadgroups">false</boolProp>
      <elementProp name="TestPlan.user_defined_variables" elementType="Arguments">
        <collectionProp name="Arguments.arguments"/>
      </elementProp>
    </TestPlan>
    <hashTree>

      <HeaderManager guiclass="HeaderPanel" testclass="HeaderManager"
          testname="Global Headers" enabled="true">
        <collectionProp name="HeaderManager.headers">
          <elementProp name="" elementType="Header">
            <stringProp name="Header.name">Content-Type</stringProp>
            <stringProp name="Header.value">application/json</stringProp>
          </elementProp>
          <elementProp name="" elementType="Header">
            <stringProp name="Header.name">Accept</stringProp>
            <stringProp name="Header.value">application/json</stringProp>
          </elementProp>
        </collectionProp>
      </HeaderManager>
      <hashTree/>

      <!-- ═══════════════════════════════════════════════════════
           INDUSTRY RULE 2: loops=-1 (infinite) + scheduler=true
           Duration controlled by duration_sec from config.
           This is the correct production approach.
           ═══════════════════════════════════════════════════════ -->
      <ThreadGroup guiclass="ThreadGroupGui" testclass="ThreadGroup"
          testname="{cfg.profile_name} — {cfg.threads} threads — {cfg.duration_sec}s"
          enabled="true">
        <stringProp name="ThreadGroup.num_threads">{cfg.threads}</stringProp>
        <stringProp name="ThreadGroup.ramp_time">{cfg.ramp_up_sec}</stringProp>

        <!-- scheduler=true: run for duration_sec then stop -->
        <boolProp name="ThreadGroup.scheduler">true</boolProp>
        <stringProp name="ThreadGroup.duration">{cfg.duration_sec}</stringProp>
        <stringProp name="ThreadGroup.delay">0</stringProp>

        <elementProp name="ThreadGroup.main_controller" elementType="LoopController"
            guiclass="LoopControlPanel" testclass="LoopController">
          <!-- loops=-1 means infinite — scheduler stops the test -->
          <boolProp name="LoopController.continue_forever">true</boolProp>
          <stringProp name="LoopController.loops">-1</stringProp>
        </elementProp>
      </ThreadGroup>
      <hashTree>
        {samplers_xml}

        <ResultCollector guiclass="SimpleDataWriter" testclass="ResultCollector"
            testname="Save Results" enabled="true">
          <boolProp name="ResultCollector.error_logging">false</boolProp>
          <objProp>
            <name>saveConfig</name>
            <value class="SampleSaveConfiguration">
              <time>true</time>
              <latency>true</latency>
              <timestamp>true</timestamp>
              <success>true</success>
              <label>true</label>
              <code>true</code>
              <bytes>true</bytes>
              <threadCounts>true</threadCounts>
            </value>
          </objProp>
          <stringProp name="filename">{jtl_path}</stringProp>
        </ResultCollector>
        <hashTree/>
      </hashTree>
    </hashTree>
  </hashTree>
</jmeterTestPlan>"""

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(jmx, encoding="utf-8")
    print(f"[jmx] Written: {output_path}")
    print(f"[jmx] Profile : {cfg.profile_name} | threads={cfg.threads} | "
          f"ramp={cfg.ramp_up_sec}s | duration={cfg.duration_sec}s | loops=-1")
    return str(output_path)
