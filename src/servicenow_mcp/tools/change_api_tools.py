"""
Change Management API tools (``/api/sn_chg_rest``) for the ServiceNow MCP server.

Covers what the Table-API based change tools cannot do: change models,
standard change templates, conflict checks and free schedule windows.

Notes from the API reference (Brazil):
- The conflict status can read "Conflict" even when nothing conflicts; only
  the (empty) ``conflicts`` array is authoritative.
- Schedule searches run asynchronously: the API returns a worker, the free
  slots arrive later in ``payload.spans`` of ``GET /change/worker/{sys_id}``.
  The search window defaults to 90 days
  (``change.conflict.next_available.schedule_window``).
- Roles: GET change_manager, itil, sn_change_read or admin; PATCH/POST
  change_manager, itil or admin; schedule per CI sn_change_writer.
"""

import logging
import time
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field

from servicenow_mcp.auth.auth_manager import AuthManager
from servicenow_mcp.tools.cmdb_api_tools import _call_api
from servicenow_mcp.tools.platform_api_tools import _lookup_sys_id
from servicenow_mcp.utils.config import ServerConfig

logger = logging.getLogger(__name__)

_BASE = "/api/sn_chg_rest/change"
_ROLE_HINT = (
    "Change Management API roles: read change_manager, itil, sn_change_read or admin; "
    "write change_manager, itil or admin; schedule per CI sn_change_writer."
)
_POLL_INTERVAL_SECONDS = 2


def _plain(record: Any) -> Any:
    """sn_chg_rest returns fields as {value, display_value}; keep the display value."""
    if isinstance(record, dict):
        if set(record) >= {"value", "display_value"} and len(record) <= 3:
            return record.get("display_value") or record.get("value")
        return {k: _plain(v) for k, v in record.items()}
    if isinstance(record, list):
        return [_plain(v) for v in record]
    return record


def _result(body: Any) -> Any:
    return body.get("result", body) if isinstance(body, dict) else body


def _change_id(config: ServerConfig, auth_manager: AuthManager, change: str):
    return _lookup_sys_id(config, auth_manager, "change_request", "number", change)


# --------------------------------------------------------------------------- models / templates


class ListChangeModelsParams(BaseModel):
    """Parameters for listing change models."""

    active_only: bool = Field(True, description="Only active models")
    name_contains: Optional[str] = Field(None, description="Only models whose name contains this text")
    limit: int = Field(50, ge=1, le=200, description="Maximum number of models")


def list_change_models(
    config: ServerConfig, auth_manager: AuthManager, params: ListChangeModelsParams
) -> Dict[str, Any]:
    """List change models (``GET /change/model``), e.g. to pick chg_model for a new change."""
    parts = []
    if params.active_only:
        parts.append("active=true")
    if params.name_contains:
        parts.append(f"nameLIKE{params.name_contains}")
    query: Dict[str, Any] = {"sysparm_limit": params.limit}
    if parts:
        query["sysparm_query"] = "^".join(parts)
    ok, body = _call_api(config, auth_manager, "GET", f"{_BASE}/model", "Listing change models",
                         params=query, role_hint=_ROLE_HINT)
    if not ok:
        return {"success": False, "message": body, "models": []}
    keep = ("sys_id", "name", "description", "active", "default_change_model", "available_in_ui", "record_preset")
    models = [{k: v for k, v in _plain(m).items() if k in keep} for m in _result(body) or [] if isinstance(m, dict)]
    models = [m for m in models if m.get("sys_id")]
    return {"success": True, "message": f"Found {len(models)} change models", "models": models}


class ListStandardChangeTemplatesParams(BaseModel):
    """Parameters for listing published standard change templates."""

    text_search: Optional[str] = Field(None, description="Full-text search in the templates")
    query: Optional[str] = Field(None, description="Encoded query, e.g. 'nameLIKEreboot'")
    limit: int = Field(25, ge=1, le=200, description="Maximum number of templates")


def list_standard_change_templates(
    config: ServerConfig, auth_manager: AuthManager, params: ListStandardChangeTemplatesParams
) -> Dict[str, Any]:
    """List published standard change templates (``GET /change/standard/template``)."""
    query: Dict[str, Any] = {"sysparm_limit": params.limit}
    if params.text_search:
        query["textSearch"] = params.text_search
    if params.query:
        query["sysparm_query"] = params.query
    ok, body = _call_api(config, auth_manager, "GET", f"{_BASE}/standard/template",
                         "Listing standard change templates", params=query, role_hint=_ROLE_HINT)
    if not ok:
        return {"success": False, "message": body, "templates": []}
    keep = ("sys_id", "name", "short_description", "category", "active", "sc_catalogs")
    templates = [{k: v for k, v in _plain(t).items() if k in keep} for t in _result(body) or [] if isinstance(t, dict)]
    templates = [t for t in templates if t.get("sys_id")]
    return {"success": True, "message": f"Found {len(templates)} templates", "templates": templates}


class CreateStandardChangeParams(BaseModel):
    """Parameters for creating a standard change from a template."""

    template: str = Field(..., description="sys_id or exact name of the standard change template (std_change_record_producer)")
    fields: Optional[Dict[str, Any]] = Field(
        None,
        description=(
            "Further field values, e.g. {'short_description': '...', 'cmdb_ci': '<sys_id>', "
            "'start_date': 'YYYY-MM-DD HH:MM:SS'}. Dates are taken as internal (UTC) values, while "
            "find_change_window returns windows in the API user's time zone - convert before using them. "
            "Description, backout/test/implementation plan come from the template and are ignored."
        ),
    )


def create_standard_change(
    config: ServerConfig, auth_manager: AuthManager, params: CreateStandardChangeParams
) -> Dict[str, Any]:
    """Create one standard change from a template (``POST /change/standard/{template_id}``)."""
    template_id, error = _lookup_sys_id(config, auth_manager, "std_change_record_producer", "name", params.template)
    if error:
        return {"success": False, "message": error}
    ok, body = _call_api(config, auth_manager, "POST", f"{_BASE}/standard/{template_id}",
                         "Creating standard change", json=params.fields or {}, role_hint=_ROLE_HINT)
    if not ok:
        return {"success": False, "message": body}
    result = _result(body) or {}
    meta = result.get("__meta", {}) if isinstance(result, dict) else {}
    change = _plain(result)
    if isinstance(change, dict):
        change.pop("__meta", None)
    summary = {k: change.get(k) for k in ("sys_id", "number", "state", "short_description", "start_date", "end_date", "cmdb_ci")} \
        if isinstance(change, dict) else change
    return {
        "success": True,
        "message": f"Created standard change {summary.get('number') if isinstance(summary, dict) else ''}".strip(),
        "change": summary,
        "ignored_fields": meta.get("ignoredFields"),
    }


# --------------------------------------------------------------------------- conflicts


class CheckChangeConflictsParams(BaseModel):
    """Parameters for the conflict check of a change."""

    change: str = Field(..., description="sys_id or number of the change request")
    action: Literal["run", "status", "cancel"] = Field(
        "run", description="run: start the check (and wait); status: read the last result; cancel: abort a running check"
    )
    wait_seconds: int = Field(30, ge=0, le=120, description="With 'run': how long to wait for the result")


def _conflict_summary(result: Dict[str, Any]) -> Dict[str, Any]:
    conflicts = result.get("conflicts") or []
    return {
        "has_conflicts": bool(conflicts),
        "conflict_count": len(conflicts),
        "conflicts": [{k: v for k, v in c.items() if not k.startswith("sys_") or k == "sys_id"}
                      for c in _plain(conflicts) if isinstance(c, dict)],
        "job_status": result.get("job_status"),
        "last_run": result.get("last_run"),
        "status": result.get("status"),
    }


def check_change_conflicts(
    config: ServerConfig, auth_manager: AuthManager, params: CheckChangeConflictsParams
) -> Dict[str, Any]:
    """Run, read or cancel the conflict check (``/change/{sys_id}/conflict``)."""
    sys_id, error = _change_id(config, auth_manager, params.change)
    if error:
        return {"success": False, "message": error}
    path = f"{_BASE}/{sys_id}/conflict"

    if params.action == "cancel":
        ok, body = _call_api(config, auth_manager, "DELETE", path, "Cancelling conflict check", role_hint=_ROLE_HINT)
        return {"success": ok, "message": "Conflict check cancelled" if ok else body}

    if params.action == "run":
        ok, body = _call_api(config, auth_manager, "POST", path, "Starting conflict check", role_hint=_ROLE_HINT)
        if not ok:
            return {"success": False, "message": body}

    deadline = time.monotonic() + (params.wait_seconds if params.action == "run" else 0)
    while True:
        ok, body = _call_api(config, auth_manager, "GET", path, "Reading conflict status", role_hint=_ROLE_HINT)
        if not ok:
            return {"success": False, "message": body}
        result = _result(body) or {}
        job_status = str(result.get("job_status", "")).lower()
        finished = job_status not in ("executing", "running", "pending", "queued", "in_progress", "in progress")
        if finished or time.monotonic() >= deadline:
            break
        time.sleep(_POLL_INTERVAL_SECONDS)

    summary = _conflict_summary(result)
    if not finished:
        message = f"Conflict check still running (job_status {result.get('job_status')}); call again with action='status'."
    elif summary["has_conflicts"]:
        message = f"{summary['conflict_count']} conflicts found"
    else:
        message = "No conflicts (the conflicts list is empty; the status field alone is not reliable)"
    return {"success": True, "message": message, **summary}


# --------------------------------------------------------------------------- schedule windows


def _wait_for_worker(config: ServerConfig, auth_manager: AuthManager, worker_id: str, wait_seconds: int):
    deadline = time.monotonic() + wait_seconds
    while True:
        ok, body = _call_api(config, auth_manager, "GET", f"{_BASE}/worker/{worker_id}",
                             "Reading change worker", role_hint=_ROLE_HINT)
        if not ok:
            return False, body
        worker = _plain(_result(body) or {})
        state = str(worker.get("state", "")).lower()
        if state in ("complete", "completed", "error", "failed", "cancelled") or time.monotonic() >= deadline:
            return True, worker
        time.sleep(_POLL_INTERVAL_SECONDS)


def _worker_response(worker: Dict[str, Any], worker_id: str) -> Dict[str, Any]:
    payload = worker.get("payload") or {}
    spans = payload.get("spans") if isinstance(payload, dict) else None
    messages = worker.get("messages") or {}
    state = worker.get("state")
    done = str(state).lower() in ("complete", "completed")
    if spans:
        message = f"{len(spans)} free windows found"
    elif done:
        message = "Finished without free windows"
    else:
        message = f"Worker state {state}; call get_change_worker later"
    return {
        "success": str(state).lower() not in ("error", "failed"),
        "message": message,
        "worker_id": worker_id,
        "state": state,
        "spans": spans,
        "messages": messages,
    }


class FindChangeWindowParams(BaseModel):
    """Parameters for finding free schedule windows."""

    duration_in_seconds: int = Field(..., gt=0, description="Required duration of the change in seconds")
    ci: Optional[str] = Field(None, description="sys_id of a CI: find windows for this CI without an existing change")
    change: Optional[str] = Field(None, description="sys_id or number of a change (needs a CI and planned start/end)")
    planned_start_time: Optional[str] = Field(None, description="Earliest start, 'YYYY-MM-DD HH:MM:SS'")
    apply_first_available: bool = Field(
        False, description="With change: set planned start/end of the change to the first free window (write)"
    )
    wait_seconds: int = Field(30, ge=0, le=120, description="How long to wait for the asynchronous result")


def find_change_window(
    config: ServerConfig, auth_manager: AuthManager, params: FindChangeWindowParams
) -> Dict[str, Any]:
    """Find free windows for a CI or a change, optionally apply the first one (asynchronous worker)."""
    if bool(params.ci) == bool(params.change):
        return {"success": False, "message": "Give either ci or change."}
    if params.apply_first_available and not params.change:
        return {"success": False, "message": "apply_first_available needs change."}

    query: Dict[str, Any] = {"duration_in_seconds": params.duration_in_seconds}
    if params.planned_start_time:
        query["planned_start_time"] = params.planned_start_time
    if params.ci:
        method, path = "GET", f"{_BASE}/ci/{params.ci}/schedule"
    else:
        sys_id, error = _change_id(config, auth_manager, params.change)
        if error:
            return {"success": False, "message": error}
        if params.apply_first_available:
            method, path = "PATCH", f"{_BASE}/{sys_id}/schedule/first_available"
        else:
            method, path = "GET", f"{_BASE}/{sys_id}/schedule"

    ok, body = _call_api(config, auth_manager, method, path, "Starting schedule search",
                         params=query, role_hint=_ROLE_HINT)
    if not ok:
        return {"success": False, "message": body}
    result = _plain(_result(body) or {})
    worker = result.get("worker", result) if isinstance(result, dict) else {}
    worker_id = worker.get("sysId") or worker.get("sys_id")
    if not worker_id:
        return {"success": True, "message": "No worker returned", "result": result}
    ok, worker_state = _wait_for_worker(config, auth_manager, worker_id, params.wait_seconds)
    if not ok:
        return {"success": False, "message": worker_state, "worker_id": worker_id}
    return _worker_response(worker_state, worker_id)


class GetChangeWorkerParams(BaseModel):
    """Parameters for reading an asynchronous change worker."""

    worker_id: str = Field(..., description="Worker sys_id returned by find_change_window")


def get_change_worker(
    config: ServerConfig, auth_manager: AuthManager, params: GetChangeWorkerParams
) -> Dict[str, Any]:
    """Read the state and result of an asynchronous change worker (``GET /change/worker/{sys_id}``)."""
    ok, worker = _wait_for_worker(config, auth_manager, params.worker_id, 0)
    if not ok:
        return {"success": False, "message": worker}
    return _worker_response(worker, params.worker_id)
