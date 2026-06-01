"""
core/spec_parser.py
───────────────────
Parses both Swagger 2.0 and OpenAPI 3.x specs (YAML or JSON).
Auto-detects the format and normalises to a common endpoint list.
"""

import json
from pathlib import Path
import yaml


def parse_spec(spec_file: Path) -> list[dict]:
    """
    Read a Swagger 2.0 or OpenAPI 3.x file (YAML or JSON)
    and return a list of endpoint dicts for JMX generation.
    """
    content = spec_file.read_text(encoding="utf-8")

    # ── Auto-detect JSON vs YAML ──────────────────────────────────────────
    try:
        spec = json.loads(content)
    except json.JSONDecodeError:
        spec = yaml.safe_load(content)

    # ── Auto-detect Swagger 2.0 vs OpenAPI 3.x ───────────────────────────
    if "swagger" in spec and str(spec["swagger"]).startswith("2"):
        endpoints = _parse_swagger2(spec)
        fmt = "Swagger 2.0"
    elif "openapi" in spec and str(spec["openapi"]).startswith("3"):
        endpoints = _parse_openapi3(spec)
        fmt = "OpenAPI 3.x"
    else:
        raise ValueError(
            f"Unrecognised spec format in {spec_file.name}. "
            "Expected 'swagger: 2.x' or 'openapi: 3.x'."
        )

    print(f"[spec] Format   : {fmt}")
    print(f"[spec] Parsed {len(endpoints)} endpoints from {spec_file.name}")
    return endpoints


# ── OpenAPI 3.x parser ───────────────────────────────────────────────────────

def _parse_openapi3(spec: dict) -> list[dict]:
    base_url  = spec.get("servers", [{}])[0].get("url", "")
    endpoints = []

    for path, path_item in spec.get("paths", {}).items():
        for method, op in path_item.items():
            if method.upper() not in ("GET","POST","PUT","PATCH","DELETE"):
                continue

            body_example = None
            for ct, content in op.get("requestBody",{}).get("content",{}).items():
                if "application/json" in ct:
                    body_example = (
                        content.get("example")
                        or _schema_to_example(content.get("schema", {}))
                    )
                    break

            path_params = {
                p["name"]: p.get("example","1")
                for p in op.get("parameters",[])
                if p.get("in") == "path"
            }

            endpoints.append({
                "operation_id" : op.get("operationId", f"{method}_{path}"),
                "method"       : method.upper(),
                "path"         : path,
                "base_url"     : base_url,
                "body"         : body_example,
                "path_params"  : path_params,
                "tags"         : op.get("tags", []),
                "requires_auth": "security" in op,
                "summary"      : op.get("summary", ""),
            })

    return endpoints


# ── Swagger 2.0 parser ───────────────────────────────────────────────────────

def _parse_swagger2(spec: dict) -> list[dict]:
    """
    Swagger 2.0 uses host + basePath + schemes instead of servers[].
    Body is in parameters with in=body, not requestBody.
    """
    scheme   = (spec.get("schemes") or ["https"])[0]
    host     = spec.get("host", "")
    basePath = spec.get("basePath", "")
    base_url = f"{scheme}://{host}{basePath}".rstrip("/")

    # Resolve $ref definitions inline
    definitions = spec.get("definitions", {})
    endpoints   = []

    for path, path_item in spec.get("paths", {}).items():
        for method, op in path_item.items():
            if method.upper() not in ("GET","POST","PUT","PATCH","DELETE"):
                continue

            # Body param — Swagger 2 uses parameters with in=body
            body_example = None
            path_params  = {}
            for param in op.get("parameters", []):
                if param.get("in") == "body":
                    schema = param.get("schema", {})
                    # Resolve top-level $ref
                    if "$ref" in schema:
                        ref_name = schema["$ref"].split("/")[-1]
                        schema   = definitions.get(ref_name, {})
                    body_example = (
                        schema.get("example")
                        or _schema_to_example(schema)
                    )
                elif param.get("in") == "path":
                    path_params[param["name"]] = param.get("default",
                                                  param.get("example","1"))

            # Security — Swagger 2 uses securityDefinitions globally
            requires_auth = (
                "security" in op
                or bool(spec.get("security"))
            )

            endpoints.append({
                "operation_id" : op.get("operationId", f"{method}_{path}"),
                "method"       : method.upper(),
                "path"         : path,
                "base_url"     : base_url,
                "body"         : body_example,
                "path_params"  : path_params,
                "tags"         : op.get("tags", []),
                "requires_auth": requires_auth,
                "summary"      : op.get("summary", ""),
            })

    return endpoints


# ── Shared helper ─────────────────────────────────────────────────────────────

def _schema_to_example(schema: dict) -> dict | None:
    """Best-effort minimal example from a JSON Schema object."""
    props = schema.get("properties", {})
    if not props:
        return None
    defaults = {"string":"test", "integer":1, "boolean":True, "number":1.0}
    return {
        k: v.get("example", defaults.get(v.get("type","string"),"test"))
        for k, v in props.items()
    }
