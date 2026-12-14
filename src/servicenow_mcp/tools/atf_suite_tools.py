"""
ATF suite, result, runner, step configuration and schedule tools for the
ServiceNow MCP server (Table API).

Tables:
- ``sys_atf_test_suite`` (read/create/update) and ``sys_atf_test_suite_test``
  (test membership: add/remove, execution order, abort on failure)
- ``sys_atf_test_suite_result`` (suite results, read)
- ``sys_atf_test_result`` with ``sys_atf_test_result_step`` (step results) and
  ``sys_atf_test_result_item`` (test log), read
- ``sys_atf_agent`` (client test runners, read). UI steps only run when a
  matching runner is online.
- ``sys_atf_step_config`` (available step types, read)
- ``sys_atf_schedule`` / ``sys_atf_schedule_run`` (suite schedules, read only,
  because an active schedule starts runs)

Running suites stays with ``run_atf_suite`` (CI/CD API). Roles: atf_test_designer
or atf_test_admin (or admin).
"""

import logging
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field

from servicenow_mcp.auth.auth_manager import AuthManager
from servicenow_mcp.tools.atf_test_tools import _ROLE_HINT, _RESULT_FIELDS, _resolve_test, _truncate
from servicenow_mcp.tools.cmdb_api_tools import _call_api
from servicenow_mcp.tools.platform_api_tools import _lookup_sys_id
from servicenow_mcp.tools.schema_tools import _EXTRA, _body, _exists, _fail, _list, _write
from servicenow_mcp.utils.config import ServerConfig

logger = logging.getLogger(__name__)

_SUITE_FIELDS = ["sys_id", "name", "description", "active", "parent", "input_filter", "sys_scope", "sys_updated_on"]
_SUITE_RESULT_FIELDS = [
    "sys_id", "number", "test_suite", "status", "start_time", "end_time", "run_time", "parent", "base_suite_result",
    "rolled_up_test_success_count", "rolled_up_test_success_with_warnings_count", "rolled_up_test_failure_count",
    "rolled_up_test_error_count", "rolled_up_test_skip_count", "rolled_up_test_canceled_count",
]
_STEP_RESULT_FIELDS = ["order", "step", "description", "status", "summary", "output", "run_time", "start_time"]
_LOG_FIELDS = ["type", "status", "description", "summary", "output", "start_time"]


def _drop_duplicate_summary(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Step results often repeat the output as summary; keep it only if it differs."""
    for row in rows:
        if row.get("summary") and row.get("summary") == row.get("output"):
            del row["summary"]
    return rows


def _resolve_suite(config, auth_manager, suite: str):
    return _lookup_sys_id(config, auth_manager, "sys_atf_test_suite", "name", suite)


# --------------------------------------------------------------------------- suites


class ListAtfTestSuitesParams(BaseModel):
    """Parameters for listing ATF test suites."""

    name: Optional[str] = Field(None, description="Filter: name contains this text")
    active: Optional[bool] = Field(None, description="Filter by active flag")
    parent: Optional[str] = Field(None, description="Only child suites of this suite (name or sys_id)")
    query: Optional[str] = Field(None, description="Additional encoded query on sys_atf_test_suite")
    limit: int = Field(50, ge=1, le=500, description="Maximum number of suites")
    offset: int = Field(0, ge=0, description="Offset for pagination")


def list_atf_test_suites(
    config: ServerConfig, auth_manager: AuthManager, params: ListAtfTestSuitesParams
) -> Dict[str, Any]:
    """List ATF test suites (``sys_atf_test_suite``)."""
    parts = []
    if params.name:
        parts.append(f"nameLIKE{params.name}")
    if params.active is not None:
        parts.append(f"active={str(params.active).lower()}")
    if params.parent:
        parent_id, error = _resolve_suite(config, auth_manager, params.parent)
        if error:
            return _fail(error)
        parts.append(f"parent={parent_id}")
    if params.query:
        parts.append(params.query)
    ok, rows = _list(config, auth_manager, "sys_atf_test_suite", parts, _SUITE_FIELDS, params.limit, params.offset,
                     "Listing ATF test suites", _ROLE_HINT, "ORDERBYname")
    if not ok:
        return _fail(rows)
    return {"success": True, "message": f"Found {len(rows)} ATF test suites", "count": len(rows), "suites": rows}


class GetAtfTestSuiteParams(BaseModel):
    """Parameters for reading one ATF test suite."""

    suite: str = Field(..., description="sys_id or exact name of the suite")
    results_limit: int = Field(5, ge=0, le=50, description="Number of most recent suite results (0 = none)")


def get_atf_test_suite(
    config: ServerConfig, auth_manager: AuthManager, params: GetAtfTestSuiteParams
) -> Dict[str, Any]:
    """One suite with its tests (in execution order), child suites, schedules and recent results."""
    suite_id, error = _resolve_suite(config, auth_manager, params.suite)
    if error:
        return _fail(error)
    ok, rows = _list(config, auth_manager, "sys_atf_test_suite", [f"sys_id={suite_id}"], _SUITE_FIELDS, 1, 0,
                     "Reading ATF test suite", _ROLE_HINT)
    if not ok:
        return _fail(rows)
    if not rows:
        return _fail(f"No ATF test suite with sys_id {suite_id}.")
    suite = rows[0]

    ok, tests = _list(config, auth_manager, "sys_atf_test_suite_test", [f"test_suite={suite_id}"],
                      ["sys_id", "order", "test", "abort_on_failure"], 1000, 0, "Reading suite tests", _ROLE_HINT,
                      "ORDERBYorder")
    if not ok:
        return _fail(tests)
    suite["tests"] = [{"test": t.get("test"), "order": t.get("order"), "abort_on_failure": t.get("abort_on_failure"),
                       "link_sys_id": t.get("sys_id")} for t in tests]

    ok, children = _list(config, auth_manager, "sys_atf_test_suite", [f"parent={suite_id}"], ["sys_id", "name", "active"],
                         200, 0, "Reading child suites", _ROLE_HINT, "ORDERBYname")
    if ok:
        suite["child_suites"] = children
    ok, runs = _list(config, auth_manager, "sys_atf_schedule_run", [f"test_suite={suite_id}"],
                     ["schedule", "active", "browser_name", "os_name"], 50, 0, "Reading suite schedules", _ROLE_HINT)
    if ok:
        suite["schedules"] = runs
    if params.results_limit:
        ok, results = _list(config, auth_manager, "sys_atf_test_suite_result", [f"test_suite={suite_id}"],
                            [f for f in _SUITE_RESULT_FIELDS if f != "test_suite"], params.results_limit, 0,
                            "Reading suite results", _ROLE_HINT, "ORDERBYDESCsys_created_on")
        if ok:
            suite["recent_results"] = results
    return {
        "success": True,
        "message": f"ATF test suite {suite.get('name')}, {len(suite['tests'])} tests",
        "suite": suite,
    }


_SUITE_MAPPING = {"name": "name", "description": "description", "active": "active", "input_filter": "input_filter"}


class CreateAtfTestSuiteParams(BaseModel):
    """Parameters for creating an ATF test suite."""

    name: str = Field(..., description="Name of the suite (must be unique)")
    description: Optional[str] = Field(None, description="Description")
    active: bool = Field(True, description="Active flag")
    parent: Optional[str] = Field(None, description="Parent suite (name or sys_id)")
    input_filter: Optional[str] = Field(
        None, description="Encoded query on sys_atf_test; matching tests are added dynamically"
    )
    extra_fields: Optional[Dict[str, Any]] = _EXTRA


def create_atf_test_suite(
    config: ServerConfig, auth_manager: AuthManager, params: CreateAtfTestSuiteParams
) -> Dict[str, Any]:
    """Create an ATF test suite."""
    existing, error = _exists(config, auth_manager, "sys_atf_test_suite", f"name={params.name}")
    if error:
        return _fail(error)
    if existing:
        return _fail(f"An ATF test suite named '{params.name}' already exists ({existing}).")
    body = _body(params, _SUITE_MAPPING, params.extra_fields)
    if params.parent:
        parent_id, error = _resolve_suite(config, auth_manager, params.parent)
        if error:
            return _fail(error)
        body["parent"] = parent_id
    ok, record = _write(config, auth_manager, "sys_atf_test_suite", body, "Creating ATF test suite",
                        role_hint=_ROLE_HINT)
    if not ok:
        return _fail(record)
    return {"success": True, "message": f"Created ATF test suite {record.get('name')}", "suite": record}


class UpdateAtfTestSuiteParams(BaseModel):
    """Parameters for updating an ATF test suite."""

    suite: str = Field(..., description="sys_id or exact name of the suite")
    name: Optional[str] = Field(None, description="New name")
    description: Optional[str] = Field(None, description="New description")
    active: Optional[bool] = Field(None, description="Active flag")
    parent: Optional[str] = Field(None, description="New parent suite (name or sys_id); '' removes the parent")
    input_filter: Optional[str] = Field(None, description="Encoded query on sys_atf_test for dynamic membership")
    extra_fields: Optional[Dict[str, Any]] = _EXTRA


def update_atf_test_suite(
    config: ServerConfig, auth_manager: AuthManager, params: UpdateAtfTestSuiteParams
) -> Dict[str, Any]:
    """Update fields of an ATF test suite."""
    body = _body(params, _SUITE_MAPPING, params.extra_fields)
    if params.parent is not None:
        if params.parent == "":
            body["parent"] = ""
        else:
            parent_id, error = _resolve_suite(config, auth_manager, params.parent)
            if error:
                return _fail(error)
            body["parent"] = parent_id
    if not body:
        return _fail("Nothing to update.")
    suite_id, error = _resolve_suite(config, auth_manager, params.suite)
    if error:
        return _fail(error)
    if body.get("parent") == suite_id:
        return _fail("A suite cannot be its own parent.")
    ok, record = _write(config, auth_manager, "sys_atf_test_suite", body, "Updating ATF test suite", sys_id=suite_id,
                        role_hint=_ROLE_HINT)
    if not ok:
        return _fail(record)
    return {"success": True, "message": f"Updated ATF test suite: {', '.join(sorted(body))}", "suite": record}


class AddAtfTestToSuiteParams(BaseModel):
    """Parameters for adding a test to a suite."""

    suite: str = Field(..., description="sys_id or exact name of the suite")
    test: str = Field(..., description="sys_id or exact name of the test")
    order: Optional[int] = Field(None, description="Execution order within the suite")
    abort_on_failure: bool = Field(False, description="Skip the following tests if this test fails")


def add_atf_test_to_suite(
    config: ServerConfig, auth_manager: AuthManager, params: AddAtfTestToSuiteParams
) -> Dict[str, Any]:
    """Add a test to a suite (``sys_atf_test_suite_test``)."""
    suite_id, error = _resolve_suite(config, auth_manager, params.suite)
    if error:
        return _fail(error)
    test_id, error = _resolve_test(config, auth_manager, params.test)
    if error:
        return _fail(error)
    existing, error = _exists(config, auth_manager, "sys_atf_test_suite_test", f"test_suite={suite_id}^test={test_id}")
    if error:
        return _fail(error)
    if existing:
        return _fail(f"The test is already in the suite ({existing}).")
    body: Dict[str, Any] = {"test_suite": suite_id, "test": test_id,
                            "abort_on_failure": str(params.abort_on_failure).lower()}
    if params.order is not None:
        body["order"] = params.order
    ok, record = _write(config, auth_manager, "sys_atf_test_suite_test", body, "Adding test to suite",
                        role_hint=_ROLE_HINT)
    if not ok:
        return _fail(record)
    return {"success": True, "message": f"Added {record.get('test')} to {record.get('test_suite')}", "link": record}


class RemoveAtfTestFromSuiteParams(BaseModel):
    """Parameters for removing a test from a suite."""

    suite: str = Field(..., description="sys_id or exact name of the suite")
    test: str = Field(..., description="sys_id or exact name of the test")


def remove_atf_test_from_suite(
    config: ServerConfig, auth_manager: AuthManager, params: RemoveAtfTestFromSuiteParams
) -> Dict[str, Any]:
    """Remove a test from a suite. Deletes only the membership record, not the test."""
    suite_id, error = _resolve_suite(config, auth_manager, params.suite)
    if error:
        return _fail(error)
    test_id, error = _resolve_test(config, auth_manager, params.test)
    if error:
        return _fail(error)
    link_id, error = _exists(config, auth_manager, "sys_atf_test_suite_test", f"test_suite={suite_id}^test={test_id}")
    if error:
        return _fail(error)
    if not link_id:
        return _fail("The test is not in the suite.")
    ok, body = _call_api(config, auth_manager, "DELETE", f"/api/now/table/sys_atf_test_suite_test/{link_id}",
                         "Removing test from suite", role_hint=_ROLE_HINT)
    if not ok:
        return _fail(body)
    return {"success": True, "message": "Removed the test from the suite (the test itself is unchanged)",
            "removed_link_sys_id": link_id}


# --------------------------------------------------------------------------- results


class ListAtfSuiteResultsParams(BaseModel):
    """Parameters for listing ATF suite results."""

    suite: Optional[str] = Field(None, description="sys_id or exact name of the suite; omit for all suites")
    status: Optional[str] = Field(None, description="Filter by status, e.g. 'success', 'failure', 'error', 'running'")
    since: Optional[str] = Field(None, description="Results created at or after 'YYYY-MM-DD HH:MM:SS' (UTC)")
    top_level_only: bool = Field(True, description="Only top-level results (no child suite results)")
    limit: int = Field(20, ge=1, le=200, description="Maximum number of results")
    offset: int = Field(0, ge=0, description="Offset for pagination")


def list_atf_suite_results(
    config: ServerConfig, auth_manager: AuthManager, params: ListAtfSuiteResultsParams
) -> Dict[str, Any]:
    """ATF suite results (``sys_atf_test_suite_result``), newest first, with rolled-up counts."""
    parts = []
    if params.suite:
        suite_id, error = _resolve_suite(config, auth_manager, params.suite)
        if error:
            return _fail(error)
        parts.append(f"test_suite={suite_id}")
    if params.status:
        parts.append(f"status={params.status}")
    if params.since:
        parts.append(f"sys_created_on>={params.since}")
    if params.top_level_only:
        parts.append("parentISEMPTY")
    ok, rows = _list(config, auth_manager, "sys_atf_test_suite_result", parts, _SUITE_RESULT_FIELDS, params.limit,
                     params.offset, "Reading ATF suite results", _ROLE_HINT, "ORDERBYDESCsys_created_on")
    if not ok:
        return _fail(rows)
    return {"success": True, "message": f"Found {len(rows)} ATF suite results", "count": len(rows), "results": rows}


class GetAtfTestResultParams(BaseModel):
    """Parameters for reading one ATF test result in detail."""

    result_id: str = Field(..., description="sys_id of the test result (sys_atf_test_result)")
    include_steps: bool = Field(True, description="Include step results (sys_atf_test_result_step)")
    include_log: bool = Field(False, description="Include the test log (sys_atf_test_result_item)")
    max_output_chars: int = Field(1000, ge=0, description="Truncate outputs to this length (0 = no limit)")


def get_atf_test_result(
    config: ServerConfig, auth_manager: AuthManager, params: GetAtfTestResultParams
) -> Dict[str, Any]:
    """One test result with step results and, optionally, the test log."""
    ok, rows = _list(config, auth_manager, "sys_atf_test_result", [f"sys_id={params.result_id}"],
                     _RESULT_FIELDS + ["test_name", "first_failing_client_error", "previous_test_result", "parent"], 1, 0,
                     "Reading ATF test result", _ROLE_HINT)
    if not ok:
        return _fail(rows)
    if not rows:
        return _fail(f"No ATF test result with sys_id {params.result_id}.")
    result = _truncate(rows, "output", params.max_output_chars)[0]
    test_name = result.pop("test_name", None)
    if not result.get("test") and test_name:
        result["test"] = f"{test_name} (test record no longer exists)"
    if params.include_steps:
        ok, steps = _list(config, auth_manager, "sys_atf_test_result_step", [f"test_result={params.result_id}"],
                          _STEP_RESULT_FIELDS, 500, 0, "Reading step results", _ROLE_HINT, "ORDERBYorder")
        if not ok:
            return _fail(steps)
        result["step_results"] = _truncate(_drop_duplicate_summary(steps), "output", params.max_output_chars)
    if params.include_log:
        ok, log = _list(config, auth_manager, "sys_atf_test_result_item", [f"test_result={params.result_id}"],
                        _LOG_FIELDS, 500, 0, "Reading test log", _ROLE_HINT, "ORDERBYrecorded_at")
        if not ok:
            return _fail(log)
        result["log"] = _truncate(_drop_duplicate_summary(log), "output", params.max_output_chars)
    return {
        "success": True,
        "message": f"ATF test result {result.get('test', '')}: {result.get('status', '')}".strip(),
        "result": result,
    }


# --------------------------------------------------------------------------- runners, step configs, schedules


class ListAtfTestRunnersParams(BaseModel):
    """Parameters for listing ATF client test runners."""

    status: Optional[str] = Field(None, description="Filter by status, e.g. 'online' or 'offline'")
    type: Optional[str] = Field(None, description="Filter by runner type, e.g. 'manual' or 'scheduled'")
    limit: int = Field(50, ge=1, le=200, description="Maximum number of runners")


def list_atf_test_runners(
    config: ServerConfig, auth_manager: AuthManager, params: ListAtfTestRunnersParams
) -> Dict[str, Any]:
    """Client test runners (``sys_atf_agent``). UI steps wait until a matching runner is online."""
    parts = []
    if params.status:
        parts.append(f"status={params.status}")
    if params.type:
        parts.append(f"type={params.type}")
    fields = ["sys_id", "type", "user", "status", "status_reason", "last_checkin", "browser_name", "browser_version",
              "os_name", "os_version", "headless", "is_cloud_runner"]
    ok, rows = _list(config, auth_manager, "sys_atf_agent", parts, fields, params.limit, 0, "Reading ATF test runners",
                     _ROLE_HINT, "ORDERBYDESClast_checkin")
    if not ok:
        return _fail(rows)
    message = f"Found {len(rows)} ATF test runners"
    if not rows:
        message += "; without an online runner, tests with UI steps stay in 'Waiting'"
    return {"success": True, "message": message, "count": len(rows), "runners": rows}


class ListAtfStepConfigsParams(BaseModel):
    """Parameters for listing ATF step configurations."""

    name: Optional[str] = Field(None, description="Filter: name contains this text")
    category: Optional[str] = Field(None, description="Filter: category name contains this text, e.g. 'Server'")
    include_inactive: bool = Field(False, description="Include inactive and deprecated step configurations")
    limit: int = Field(100, ge=1, le=500, description="Maximum number of step configurations")
    offset: int = Field(0, ge=0, description="Offset for pagination")


def list_atf_step_configs(
    config: ServerConfig, auth_manager: AuthManager, params: ListAtfStepConfigsParams
) -> Dict[str, Any]:
    """Available ATF step types (``sys_atf_step_config``), e.g. to explain the steps of a test."""
    parts = []
    if params.name:
        parts.append(f"nameLIKE{params.name}")
    if params.category:
        parts.append(f"category.nameLIKE{params.category}")
    if not params.include_inactive:
        parts.append("active=true^deprecated=false")
    fields = ["sys_id", "name", "category", "step_env", "class_type", "active", "deprecated"]
    ok, rows = _list(config, auth_manager, "sys_atf_step_config", parts, fields, params.limit, params.offset,
                     "Reading ATF step configurations", _ROLE_HINT, "ORDERBYcategory^ORDERBYname")
    if not ok:
        return _fail(rows)
    return {"success": True, "message": f"Found {len(rows)} step configurations", "count": len(rows),
            "step_configs": rows}


class ListAtfSchedulesParams(BaseModel):
    """Parameters for listing ATF suite schedules."""

    name: Optional[str] = Field(None, description="Filter: name contains this text")
    active: Optional[bool] = Field(None, description="Filter by active flag")
    limit: int = Field(50, ge=1, le=200, description="Maximum number of schedules")


def list_atf_schedules(
    config: ServerConfig, auth_manager: AuthManager, params: ListAtfSchedulesParams
) -> Dict[str, Any]:
    """Suite schedules (``sys_atf_schedule``) with their scheduled suite runs (``sys_atf_schedule_run``). Read-only."""
    parts = []
    if params.name:
        parts.append(f"nameLIKE{params.name}")
    if params.active is not None:
        parts.append(f"active={str(params.active).lower()}")
    fields = ["sys_id", "name", "active", "run_type", "run_dayofweek", "run_dayofmonth", "run_time", "run_period",
              "time_zone", "conditional", "run_as", "run_in_cloud", "description"]
    ok, schedules = _list(config, auth_manager, "sys_atf_schedule", parts, fields, params.limit, 0,
                          "Reading ATF schedules", _ROLE_HINT, "ORDERBYname")
    if not ok:
        return _fail(schedules)
    ids = [s["sys_id"] for s in schedules if s.get("sys_id")]
    if ids:
        # display_value=all: group by the schedule's sys_id, because schedule names are often identical
        # (e.g. every CI/CD run creates a "CICD adhoc schedule")
        ok, body = _call_api(
            config, auth_manager, "GET", "/api/now/table/sys_atf_schedule_run", "Reading scheduled suite runs",
            params={
                "sysparm_query": "scheduleIN" + ",".join(ids) + "^ORDERBYorder",
                "sysparm_fields": "schedule,test_suite,active,order,browser_name,browser_version,os_name,os_version",
                "sysparm_display_value": "all",
                "sysparm_exclude_reference_link": "true",
                "sysparm_limit": 500,
            },
            role_hint=_ROLE_HINT,
        )
        if ok:
            by_id: Dict[str, List[Dict[str, Any]]] = {}
            for run in body.get("result") or []:
                schedule_id = (run.pop("schedule", None) or {}).get("value", "")
                flat = {k: (v.get("display_value") if isinstance(v, dict) else v) for k, v in run.items()}
                by_id.setdefault(schedule_id, []).append({k: v for k, v in flat.items() if v not in ("", None)})
            for schedule in schedules:
                schedule["suite_runs"] = by_id.get(schedule.get("sys_id", ""), [])
    return {"success": True, "message": f"Found {len(schedules)} ATF schedules", "count": len(schedules),
            "schedules": schedules}
