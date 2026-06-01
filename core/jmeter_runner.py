"""
core/jmeter_runner.py
──────────────────────
Executes JMeter in non-GUI mode and returns True/False.
Handles Windows .bat invocation correctly (env cleanup, cwd fix).
"""

import os
import platform
import subprocess
from pathlib import Path
from core.config import ServiceConfig as Config


def run_jmeter(jmx_file: str, jtl_file: str, cfg: Config) -> bool:
    """
    Run JMeter non-GUI against jmx_file, write results to jtl_file.
    Supports three certificate scenarios:
      1. Standard HTTPS      — no extra args needed
      2. Self-signed/CA cert — imports into temp truststore via keytool
      3. Client cert (mTLS)  — passes keystore to JVM
      4. Skip SSL verify     — disables cert validation (dev only)
    """
    import shutil
    import subprocess as sp

    jmx_abs = str(Path(jmx_file).resolve())
    jtl_abs = str(Path(jtl_file).resolve())

    # Delete existing JTL so we start clean
    jtl_path = Path(jtl_abs)
    if jtl_path.exists():
        jtl_path.unlink()

    # ── Build certificate JVM args ────────────────────────────────────────
    cert_jvm_args = _build_cert_jvm_args(cfg)

    jmeter_args = [
        "-n",
        "-t", jmx_abs,
        "-l", jtl_abs,
        "-Jjmeter.save.saveservice.output_format=csv",
        "-Jjmeter.save.saveservice.print_field_names=true",
        "-Jjmeter.save.saveservice.time=true",
        "-Jjmeter.save.saveservice.latency=true",
        "-Jjmeter.save.saveservice.timestamp=true",
        "-Jjmeter.save.saveservice.success=true",
        "-Jjmeter.save.saveservice.label=true",
        "-Jjmeter.save.saveservice.code=true",
        "-Jjmeter.save.saveservice.bytes=true",
        "-Jjmeter.save.saveservice.threadCounts=true",
    ] + cert_jvm_args

    jmeter_bin_path = Path(cfg.jmeter_bin).resolve()
    jmeter_bin_dir  = str(jmeter_bin_path.parent)
    jmeter_bin_name = jmeter_bin_path.name

    if platform.system() == "Windows":
        # CRITICAL: unset JMETER_BIN from env before calling jmeter.bat
        # jmeter.bat uses %JMETER_BIN% internally — if it's set to the .bat
        # path it produces "jmeter.batApacheJMeter.jar" (no separator).
        env = os.environ.copy()
        env.pop("JMETER_BIN", None)
        cmd = ["cmd", "/c", jmeter_bin_name] + jmeter_args
    else:
        env = os.environ.copy()
        cmd = [str(jmeter_bin_path)] + jmeter_args

    print(f"\n[jmeter] cwd : {jmeter_bin_dir}")
    print(f"[jmeter] cmd : {' '.join(cmd[:6])} ...")
    print(f"[jmeter] Running {cfg.profile_name} test "
          f"({cfg.threads} threads, {cfg.duration_sec}s duration)...\n")

    # Timeout = duration + ramp_up + 120s buffer
    timeout = cfg.duration_sec + cfg.ramp_up_sec + 120

    try:
        result = subprocess.run(
            cmd,
            cwd=jmeter_bin_dir,
            env=env,
            capture_output=False,
            text=True,
            timeout=timeout,
        )
        if result.returncode != 0:
            print(f"[jmeter] ERROR: exited with code {result.returncode}")
            _print_jmeter_log(jmeter_bin_dir)
            return False

        print(f"\n[jmeter] Test complete. JTL: {jtl_file}")
        return True

    except FileNotFoundError:
        print(f"[jmeter] ERROR: '{cfg.jmeter_bin}' not found.")
        print("[jmeter] Check JMETER_BIN in your .env file.")
        return False
    except subprocess.TimeoutExpired:
        print(f"[jmeter] ERROR: Test timed out after {timeout}s")
        return False


def _build_cert_jvm_args(cfg: Config) -> list[str]:
    """
    Build JVM arguments for certificate scenarios.

    Scenario 1 — Standard HTTPS: no args needed, return []
    Scenario 2 — Self-signed/private CA:
        Import server CA cert into a temp JKS truststore using keytool,
        then pass it as -Djavax.net.ssl.trustStore=...
    Scenario 3 — Client cert (mTLS):
        Pass client .p12 as -Djavax.net.ssl.keyStore=...
        with password from env
    Scenario 4 — Skip SSL verify:
        Pass JMeter property to disable cert checking
    """
    import shutil
    import subprocess as sp
    import tempfile

    args = []

    # ── Scenario 4: skip SSL verify (dev only) ───────────────────────────
    if cfg.skip_ssl_verify:
        print("[cert] WARNING: SSL verification disabled (dev/test only)")
        args += [
            "-Jhttps.use.cached.ssl.context=false",
            "-Djavax.net.ssl.trustStore=NONE",
        ]
        return args

    # ── Scenario 2: server CA cert (self-signed) ─────────────────────────
    if cfg.server_ca_enabled:
        ca_file = cfg.server_ca_file
        if not ca_file.exists():
            print(f"[cert] ERROR: server CA cert not found: {ca_file}")
            print("[cert] Continuing without custom truststore — may get SSL errors")
        else:
            print(f"[cert] Importing server CA cert: {ca_file.name}")
            # Create a temp truststore and import the CA cert
            ts_path  = Path(tempfile.gettempdir()) / "perf_agent_truststore.jks"
            ts_pass  = "changeit"
            keytool  = _find_keytool()

            if keytool:
                # Remove old truststore if exists
                if ts_path.exists():
                    ts_path.unlink()
                try:
                    sp.run([
                        keytool,
                        "-import", "-trustcacerts",
                        "-alias", "perf-agent-ca",
                        "-file", str(ca_file),
                        "-keystore", str(ts_path),
                        "-storepass", ts_pass,
                        "-noprompt",
                    ], check=True, capture_output=True)
                    print(f"[cert] Truststore created: {ts_path}")
                    args += [
                        f"-Djavax.net.ssl.trustStore={ts_path}",
                        f"-Djavax.net.ssl.trustStorePassword={ts_pass}",
                        "-Djavax.net.ssl.trustStoreType=JKS",
                    ]
                except sp.CalledProcessError as e:
                    print(f"[cert] keytool import failed: {e.stderr.decode()}")
            else:
                print("[cert] keytool not found on PATH — skipping truststore import")
                print("[cert] Ensure Java bin directory is on PATH")

    # ── Scenario 3: client certificate (mTLS) ────────────────────────────
    if cfg.client_cert_enabled:
        cert_file = cfg.client_cert_file
        if not cert_file.exists():
            print(f"[cert] ERROR: client cert not found: {cert_file}")
            print("[cert] Continuing without client cert — API may reject requests")
        else:
            if not cfg.client_cert_password:
                print("[cert] WARNING: CLIENT_CERT_PASSWORD not set in .env")
                print("[cert] Add: CLIENT_CERT_PASSWORD=your-password to .env")
            print(f"[cert] Using client cert (mTLS): {cert_file.name}")
            args += [
                f"-Djavax.net.ssl.keyStore={cert_file}",
                f"-Djavax.net.ssl.keyStorePassword={cfg.client_cert_password}",
                "-Djavax.net.ssl.keyStoreType=PKCS12",
                "-Jhttps.use.cached.ssl.context=false",
            ]

    return args


def _find_keytool() -> str | None:
    """Find keytool executable (part of JDK)."""
    import shutil
    kt = shutil.which("keytool")
    if kt:
        return kt
    # Common Windows JDK locations
    from pathlib import Path
    candidates = [
        Path(r"C:\Program Files\Java"),
        Path(r"C:\Program Files\Eclipse Adoptium"),
        Path(r"C:\Program Files\Microsoft"),
    ]
    for base in candidates:
        if base.exists():
            for jdk in sorted(base.iterdir(), reverse=True):
                kt_path = jdk / "bin" / "keytool.exe"
                if kt_path.exists():
                    return str(kt_path)
    return None


def _print_jmeter_log(jmeter_bin_dir: str):
    """Print last 20 lines of jmeter.log for quick diagnosis."""
    log_path = Path(jmeter_bin_dir) / "jmeter.log"
    if log_path.exists():
        lines = log_path.read_text(encoding="utf-8", errors="ignore").splitlines()
        print("\n[jmeter] Last 20 lines of jmeter.log:")
        for line in lines[-20:]:
            print(f"  {line}")
