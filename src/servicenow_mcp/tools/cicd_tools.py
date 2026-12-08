"""
CI/CD tools (``/api/sn_cicd``) and ATF code coverage for the ServiceNow MCP server.

- ATF: run a test suite, read its result, compute code coverage
- Instance Scan: full, point and suite scans, read results
- Update sets: retrieve, preview, commit, back out
- Progress of any asynchronous CI/CD operation

Requires the plugin "CICD REST API" (com.glide.continuousdelivery) and the
role sn_cicd.sys_ci_automation (or admin). The CI/CD endpoints are
asynchronous: they return a progress id at once; the state is read via
``get_cicd_progress`` (status 0 Pending, 1 Running, 2 Successful, 3 Failed,
4 Canceled). Since Tokyo, operations that need the instance-wide lock are
queued instead of rejected.

Reference: ServiceNow API Reference (Brazil), CICD API, CICD Update Set API,
ATF Code Coverage API.
"""

import logging
import time
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field

from servicenow_mcp.auth.auth_manager import AuthManager
from servicenow_mcp.tools.cmdb_api_tools import _call_api
from servicenow_mcp.utils.config import ServerConfig

logger = logging.getLogger(__name__)

_BASE = "/api/sn_cicd"
_ROLE_HINT = "Requires the role sn_cicd.sys_ci_automation (or admin) and the plugin CICD REST API."
_STATUS = {"0": "Pending", "1": "Running", "2": "Successful", "3": "Failed", "4": "Canceled"}
_POLL_INTERVAL_SECONDS = 3


def _result(body: Any) -> Dict[str, Any]:
    result = body.get("result", body) if isinstance(body, dict) else {}
    return result if isinstance(result, dict) else {}


def _link_id(result: Dict[str, Any], name: str) -> Optional[str]:
    link = (result.get("links") or {}).get(name) or {}
    return link.get("id") if isinstance(link, dict) else None


def _progress_summary(result: Dict[str, Any]) -> Dict[str, Any]:
    status = str(result.get("status", ""))
    summary = {
        "progress_id": _link_id(result, "progress"),
        "status": status,
        "status_label": result.get("status_label") or _STATUS.get(status),
        "status_message": result.get("status_message") or None,
        "status_detail": result.get("status_detail") or None,
        "error": result.get("error") or None,
        "percent_complete": result.get("percent_complete"),
    }
    for name in ("results", "source", "findings", "rollback", "stash"):
        link_id = _link_id(result, name)
        if link_id:
            summary[f"{name}_id"] = link_id
    return {k: v for k, v in summary.items() if v not in (None, "")}


def _start(config, auth_manager, path: str, action: str, query: Optional[Dict[str, Any]] = None,
           json: Optional[Any] = None, wait_seconds: int = 0) -> Dict[str, Any]:
    ok, body = _call_api(config, auth_manager, "POST", f"{_BASE}{path}", action,
                         params=query, json=json, role_hint=_ROLE_HINT)
    if not ok:
        return {"success": False, "message": body}
    summary = _progress_summary(_result(body))
    if wait_seconds and summary.get("progress_id"):
        summary = {**summary, **_wait(config, auth_manager, summary["progress_id"], wait_seconds)}
    failed = summary.get("status") in ("3", "4")
    return {
        "success": not failed,
        "message": f"{action}: {summary.get('status_label', 'started')}"
                   + (f" - {summary['status_message']}" if summary.get("status_message") else ""),
        **summary,
    }


def _wait(config, auth_manager, progress_id: str, wait_seconds: int) -> Dict[str, Any]:
    deadline = time.monotonic() + wait_seconds
    summary: Dict[str, Any] = {}
    while True:
        ok, body = _call_api(config, auth_manager, "GET", f"{_BASE}/progress/{progress_id}",
                             "Reading progress", role_hint=_ROLE_HINT)
        if not ok:
            return {"status_message": body}
        summary = _progress_summary(_result(body))
        summary.setdefault("progress_id", progress_id)
        if summary.get("status") in ("2", "3", "4") or time.monotonic() >= deadline:
            return summary
        time.sleep(_POLL_INTERVAL_SECONDS)


# --------------------------------------------------------------------------- progress


class GetCicdProgressParams(BaseModel):
    """Parameters for reading the progress of a CI/CD operation."""

    progress_id: str = Field(..., description="Progress id returned by a CI/CD tool")
    wait_seconds: int = Field(0, ge=0, le=300, description="Wait up to this long for the operation to finish")


def get_cicd_progress(
    config: ServerConfig, auth_manager: AuthManager, params: GetCicdProgressParams
) -> Dict[str, Any]:
    """Progress of an asynchronous CI/CD operation (``GET /sn_cicd/progress/{id}``)."""
    summary = _wait(config, auth_manager, params.progress_id, params.wait_seconds)
    if "status" not in summary:
        return {"success": False, "message": summary.get("status_message", "Reading progress failed")}
    return {"success": True, "message": f"Progress: {summary.get('status_label')}", **summary}


# --------------------------------------------------------------------------- ATF


class RunAtfSuiteParams(BaseModel):
    """Parameters for running an ATF test suite."""

    test_suite_sys_id: Optional[str] = Field(None, description="sys_id of the test suite")
    test_suite_name: Optional[str] = Field(None, description="Name of the test suite")
    browser_name: Optional[Literal["any", "chrome", "firefox", "edge", "ie", "safari"]] = Field(
        None, description="Browser for UI tests (needs a scheduled client test runner or headless execution)"
    )
    browser_version: Optional[str] = Field(None, description="Browser version prefix")
    os_name: Optional[str] = Field(None, description="Operating system name")
    os_version: Optional[str] = Field(None, description="Operating system version prefix")
    is_performance_run: Optional[bool] = Field(None, description="Performance run")
    run_in_cloud: Optional[bool] = Field(None, description="Run in the cloud runner")
    wait_seconds: int = Field(0, ge=0, le=300, description="Wait up to this long for the suite to finish")


def run_atf_suite(
    config: ServerConfig, auth_manager: AuthManager, params: RunAtfSuiteParams
) -> Dict[str, Any]:
    """Start an ATF test suite (``POST /sn_cicd/testsuite/run``); results via get_atf_suite_result."""
    if bool(params.test_suite_sys_id) == bool(params.test_suite_name):
        return {"success": False, "message": "Give either test_suite_sys_id or test_suite_name."}
    query = {
        k: (str(v).lower() if isinstance(v, bool) else v)
        for k, v in params.model_dump(exclude={"wait_seconds"}).items() if v is not None
    }
    result = _start(config, auth_manager, "/testsuite/run", "Running ATF suite", query=query,
                    wait_seconds=params.wait_seconds)
    if not result.get("success") and "HTTP 400" in result.get("message", ""):
        result["message"] += (
            ". Hint: test execution is disabled unless the property sn_atf.runner.enabled is 'true' "
            "(default false, meant for sub-production instances)."
        )
    return result


class GetAtfSuiteResultParams(BaseModel):
    """Parameters for reading an ATF suite result."""

    result_id: str = Field(..., description="results_id from run_atf_suite / get_cicd_progress")


def get_atf_suite_result(
    config: ServerConfig, auth_manager: AuthManager, params: GetAtfSuiteResultParams
) -> Dict[str, Any]:
    """Result of an ATF suite run (``GET /sn_cicd/testsuite/results/{id}``)."""
    ok, body = _call_api(config, auth_manager, "GET", f"{_BASE}/testsuite/results/{params.result_id}",
                         "Reading ATF suite result", role_hint=_ROLE_HINT)
    if not ok:
        return {"success": False, "message": body}
    result = _result(body)
    keep = ("test_suite_name", "test_suite_status", "test_suite_duration", "rolledup_test_success_count",
            "rolledup_test_failure_count", "rolledup_test_error_count", "rolledup_test_skip_count",
            "child_suite_results", "status", "status_label")
    summary = {k: result.get(k) for k in keep if k in result}
    failures = int(result.get("rolledup_test_failure_count") or 0) + int(result.get("rolledup_test_error_count") or 0)
    return {
        "success": True,
        "message": f"ATF suite {result.get('test_suite_name', '')}: {result.get('test_suite_status', '')}"
                   f" ({failures} failed or errored)".strip(),
        "result": summary or result,
    }


class GetAtfCodeCoverageParams(BaseModel):
    """Parameters for ATF code coverage."""

    test_suite_result_ids: Optional[List[str]] = Field(None, description="sys_ids from sys_atf_test_suite_result")
    test_result_ids: Optional[List[str]] = Field(None, description="sys_ids from sys_atf_test_result")
    sys_scopes: Optional[List[str]] = Field(None, description="Only scripts of these scopes (OR); empty = all")
    verbose: bool = Field(False, description="Details per script")


def get_atf_code_coverage(
    config: ServerConfig, auth_manager: AuthManager, params: GetAtfCodeCoverageParams
) -> Dict[str, Any]:
    """Code coverage of ATF runs over all scripts (``POST /api/now/atf/code_coverage/all``)."""
    if not params.test_suite_result_ids and not params.test_result_ids:
        return {"success": False, "message": "Give test_suite_result_ids and/or test_result_ids."}
    body: Dict[str, Any] = {"verbose": params.verbose}
    if params.test_suite_result_ids:
        body["test_suite_result_ids"] = params.test_suite_result_ids
    if params.test_result_ids:
        body["test_result_ids"] = params.test_result_ids
    if params.sys_scopes:
        body["sys_scopes"] = params.sys_scopes
    ok, response = _call_api(config, auth_manager, "POST", "/api/now/atf/code_coverage/all",
                             "Computing ATF code coverage", json=body)
    if not ok:
        return {"success": False, "message": response}
    result = _result(response)
    message = f"Total coverage: {result.get('total')}"
    if result.get("was_truncated"):
        message += f" (truncated: {result.get('truncation_message')})"
    return {"success": True, "message": message, "result": result}


# --------------------------------------------------------------------------- Instance Scan


class RunInstanceScanParams(BaseModel):
    """Parameters for an Instance Scan."""

    scan_type: Literal["full", "point", "suite_scoped_apps", "suite_update_sets", "combo"] = Field(
        ..., description="full: all active checks (heavy); point: one record; suite_*: a check suite; combo: repeat a scan"
    )
    target_table: Optional[str] = Field(None, description="point: table of the record, e.g. 'sys_script'")
    target_sys_id: Optional[str] = Field(None, description="point: sys_id of the record")
    suite_sys_id: Optional[str] = Field(None, description="suite_*: sys_id of the check suite (scan_check_suite)")
    app_scope_sys_ids: Optional[List[str]] = Field(None, description="suite_scoped_apps: sys_scope sys_ids")
    update_set_sys_ids: Optional[List[str]] = Field(None, description="suite_update_sets: sys_update_set sys_ids")
    combo_sys_id: Optional[str] = Field(None, description="combo: sys_id of scan_combo")
    wait_seconds: int = Field(0, ge=0, le=300, description="Wait up to this long for the scan to finish")


def run_instance_scan(
    config: ServerConfig, auth_manager: AuthManager, params: RunInstanceScanParams
) -> Dict[str, Any]:
    """Start an Instance Scan; findings via get_instance_scan_result."""
    t = params.scan_type
    if t == "full":
        path, query, body = "/instance_scan/full_scan", None, None
    elif t == "point":
        if not (params.target_table and params.target_sys_id):
            return {"success": False, "message": "point scan needs target_table and target_sys_id."}
        path, query, body = "/instance_scan/point_scan", {
            "target_table": params.target_table, "target_sys_id": params.target_sys_id}, None
    elif t in ("suite_scoped_apps", "suite_update_sets"):
        ids = params.app_scope_sys_ids if t == "suite_scoped_apps" else params.update_set_sys_ids
        key = "app_scope_sys_ids" if t == "suite_scoped_apps" else "update_set_sys_ids"
        if not (params.suite_sys_id and ids):
            return {"success": False, "message": f"{t} needs suite_sys_id and {key}."}
        suffix = "scoped_apps" if t == "suite_scoped_apps" else "update_sets"
        path, query, body = f"/instance_scan/suite_scan/{params.suite_sys_id}/{suffix}", None, {key: ids}
    else:
        if not params.combo_sys_id:
            return {"success": False, "message": "combo scan needs combo_sys_id."}
        path, query, body = f"/instance_scan/suite_scan/combo/{params.combo_sys_id}", None, None
    return _start(config, auth_manager, path, f"Instance scan ({t})", query=query, json=body,
                  wait_seconds=params.wait_seconds)


class GetInstanceScanResultParams(BaseModel):
    """Parameters for reading an Instance Scan result."""

    progress_id: str = Field(..., description="progress_id returned by run_instance_scan")
    include_findings: bool = Field(True, description="Also read the findings (scan_finding) of the scan")
    findings_limit: int = Field(50, ge=1, le=500, description="Maximum number of findings")


def get_instance_scan_result(
    config: ServerConfig, auth_manager: AuthManager, params: GetInstanceScanResultParams
) -> Dict[str, Any]:
    """Result of an Instance Scan (``GET /sn_cicd/instance_scan/result/{progress_id}``) incl. findings."""
    ok, body = _call_api(config, auth_manager, "GET", f"{_BASE}/instance_scan/result/{params.progress_id}",
                         "Reading instance scan result", role_hint=_ROLE_HINT)
    if not ok:
        return {"success": False, "message": body}
    result = _result(body)
    summary = _progress_summary(result)
    response: Dict[str, Any] = {"success": True, "message": f"Instance scan: {summary.get('status_label')}", **summary}

    results_id = summary.get("results_id")
    if params.include_findings and results_id:
        ok, findings = _call_api(
            config, auth_manager, "GET", "/api/now/table/scan_finding", "Reading scan findings",
            params={
                "sysparm_query": f"result={results_id}^ORDERBYcheck",
                "sysparm_fields": "sys_id,check,source,source_table,finding_details,priority,state",
                "sysparm_display_value": "true",
                "sysparm_limit": params.findings_limit,
            },
        )
        if ok:
            rows = findings.get("result") or []
            response["findings"] = rows
            response["message"] += f", {len(rows)} findings returned"
        else:
            response["findings_error"] = findings
    return response


# --------------------------------------------------------------------------- Update sets


class RetrieveUpdateSetParams(BaseModel):
    """Parameters for retrieving an update set from a source instance."""

    update_set_id: str = Field(..., description="sys_id of the update set on the source instance")
    update_source_id: Optional[str] = Field(None, description="sys_id of the update source (sys_update_set_source)")
    update_source_instance_id: Optional[str] = Field(None, description="Instance id of the update source")
    auto_preview: bool = Field(True, description="Preview automatically after retrieving")
    cleanup_retrieved: bool = Field(False, description="Remove an already retrieved copy first")
    wait_seconds: int = Field(0, ge=0, le=300, description="Wait up to this long for completion")


def retrieve_update_set(
    config: ServerConfig, auth_manager: AuthManager, params: RetrieveUpdateSetParams
) -> Dict[str, Any]:
    """Retrieve an update set from a source instance (``POST /sn_cicd/update_set/retrieve``)."""
    if not params.update_source_id and not params.update_source_instance_id:
        return {"success": False, "message": "Give update_source_id or update_source_instance_id."}
    query = {
        "update_set_id": params.update_set_id,
        "auto_preview": str(params.auto_preview).lower(),
        "cleanup_retrieved": str(params.cleanup_retrieved).lower(),
    }
    if params.update_source_id:
        query["update_source_id"] = params.update_source_id
    if params.update_source_instance_id:
        query["update_source_instance_id"] = params.update_source_instance_id
    return _start(config, auth_manager, "/update_set/retrieve", "Retrieving update set", query=query,
                  wait_seconds=params.wait_seconds)


class PreviewUpdateSetParams(BaseModel):
    """Parameters for previewing a retrieved update set."""

    remote_update_set_id: str = Field(..., description="sys_id of the retrieved update set (sys_remote_update_set)")
    wait_seconds: int = Field(0, ge=0, le=300, description="Wait up to this long for completion")


def preview_update_set(
    config: ServerConfig, auth_manager: AuthManager, params: PreviewUpdateSetParams
) -> Dict[str, Any]:
    """Preview (conflict check) a retrieved update set (``POST /update_set/preview/{id}``)."""
    return _start(config, auth_manager, f"/update_set/preview/{params.remote_update_set_id}",
                  "Previewing update set", wait_seconds=params.wait_seconds)


class CommitUpdateSetParams(BaseModel):
    """Parameters for committing retrieved update sets."""

    remote_update_set_ids: List[str] = Field(
        ..., min_length=1, description="sys_ids of retrieved update sets; several are committed in this order"
    )
    force_commit: bool = Field(False, description="Commit even without a prior preview (use with care)")
    wait_seconds: int = Field(0, ge=0, le=300, description="Wait up to this long for completion")


def commit_update_set(
    config: ServerConfig, auth_manager: AuthManager, params: CommitUpdateSetParams
) -> Dict[str, Any]:
    """Commit one or several retrieved update sets (``/update_set/commit`` or ``/commitMultiple``)."""
    force = str(params.force_commit).lower()
    if len(params.remote_update_set_ids) == 1:
        return _start(config, auth_manager, f"/update_set/commit/{params.remote_update_set_ids[0]}",
                      "Committing update set", query={"force_commit": force}, wait_seconds=params.wait_seconds)
    return _start(config, auth_manager, "/update_set/commitMultiple", "Committing update sets",
                  query={"remote_update_set_ids": ",".join(params.remote_update_set_ids), "force_commit": force},
                  wait_seconds=params.wait_seconds)


class BackOutUpdateSetParams(BaseModel):
    """Parameters for backing out a committed update set."""

    update_set_id: str = Field(..., description="sys_id of the committed update set (sys_update_set)")
    rollback_installs: bool = Field(
        True, description="Also roll back batch installations made during the commit (platform default true)"
    )
    wait_seconds: int = Field(0, ge=0, le=300, description="Wait up to this long for completion")


def back_out_update_set(
    config: ServerConfig, auth_manager: AuthManager, params: BackOutUpdateSetParams
) -> Dict[str, Any]:
    """Back out a committed update set (``POST /sn_cicd/update_set/back_out``)."""
    return _start(config, auth_manager, "/update_set/back_out", "Backing out update set",
                  query={"update_set_id": params.update_set_id,
                         "rollback_installs": str(params.rollback_installs).lower()},
                  wait_seconds=params.wait_seconds)
