"""
ATF test tools for the ServiceNow MCP server: read, create and update
``sys_atf_test``, read its steps (``sys_atf_step``) and check its results
(``sys_atf_test_result``).

Complements the CI/CD tools ``run_atf_suite``, ``get_atf_suite_result`` and
``get_atf_code_coverage``, which work on suites via ``/api/sn_cicd``.

Notes:
- Steps are read-only here: step inputs are stored as variables
  (``sys_atf_step.inputs``, type glide_var) and cannot be written reliably
  through the Table API. Build steps in the ATF test designer.
- There is no REST API to run a single test; run it through a suite
  (``run_atf_suite``) or in the UI.
- Roles: reading and writing tests needs atf_test_designer or atf_test_admin
  (or admin).
"""

import logging
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field

from servicenow_mcp.auth.auth_manager import AuthManager
from servicenow_mcp.tools.cmdb_api_tools import _call_api
from servicenow_mcp.tools.platform_api_tools import _lookup_sys_id
from servicenow_mcp.tools.schema_tools import _EXTRA, _body, _exists, _fail, _list, _write
from servicenow_mcp.utils.config import ServerConfig

logger = logging.getLogger(__name__)

_ROLE_HINT = "ATF tests need the role atf_test_designer or atf_test_admin (or admin)."
_TEST_FIELDS = [
    "sys_id", "name", "description", "active", "fail_on_server_error", "enable_parameterized_testing",
    "test_origin", "sys_scope", "sys_updated_on", "sys_updated_by",
]
_STEP_FIELDS = ["sys_id", "order", "display_name", "step_config", "description", "notes", "active", "table", "timeout"]
_RESULT_FIELDS = [
    "sys_id", "test", "status", "start_time", "end_time", "run_time", "first_failing_step", "output",
    "sys_created_on",
]


def _truncate(rows: List[Dict[str, Any]], field: str, max_chars: int) -> List[Dict[str, Any]]:
    if max_chars <= 0:
        return rows
    for row in rows:
        value = row.get(field)
        if isinstance(value, str) and len(value) > max_chars:
            row[field] = value[:max_chars] + f"... [truncated, {len(value)} chars]"
    return rows


def _resolve_test(config, auth_manager, test: str):
    return _lookup_sys_id(config, auth_manager, "sys_atf_test", "name", test)


# --------------------------------------------------------------------------- list


class ListAtfTestsParams(BaseModel):
    """Parameters for listing ATF tests."""

    name: Optional[str] = Field(None, description="Filter: name contains this text")
    active: Optional[bool] = Field(None, description="Filter by active flag")
    suite: Optional[str] = Field(None, description="Only tests in this suite (sys_atf_test_suite name or sys_id)")
    query: Optional[str] = Field(None, description="Additional encoded query on sys_atf_test")
    limit: int = Field(50, ge=1, le=500, description="Maximum number of tests")
    offset: int = Field(0, ge=0, description="Offset for pagination")


def list_atf_tests(config: ServerConfig, auth_manager: AuthManager, params: ListAtfTestsParams) -> Dict[str, Any]:
    """List ATF tests (``sys_atf_test``)."""
    parts = []
    if params.name:
        parts.append(f"nameLIKE{params.name}")
    if params.active is not None:
        parts.append(f"active={str(params.active).lower()}")
    if params.suite:
        suite_id, error = _lookup_sys_id(config, auth_manager, "sys_atf_test_suite", "name", params.suite)
        if error:
            return _fail(error)
        # raw sys_ids, because _list returns display values (names)
        ok, raw = _list_raw_ids(config, auth_manager, suite_id)
        if not ok:
            return _fail(raw)
        if not raw:
            return {"success": True, "message": "The suite has no tests.", "count": 0, "tests": []}
        parts.append("sys_idIN" + ",".join(raw))
    if params.query:
        parts.append(params.query)
    ok, rows = _list(config, auth_manager, "sys_atf_test", parts, _TEST_FIELDS, params.limit, params.offset,
                     "Listing ATF tests", _ROLE_HINT, "ORDERBYname")
    if not ok:
        return _fail(rows)
    return {"success": True, "message": f"Found {len(rows)} ATF tests", "count": len(rows), "tests": rows}


def _list_raw_ids(config, auth_manager, suite_id: str):
    ok, body = _call_api(
        config, auth_manager, "GET", "/api/now/table/sys_atf_test_suite_test", "Reading suite members",
        params={"sysparm_query": f"test_suite={suite_id}", "sysparm_fields": "test", "sysparm_limit": 1000,
                "sysparm_exclude_reference_link": "true"},
        role_hint=_ROLE_HINT,
    )
    if not ok:
        return False, body
    return True, [r.get("test") for r in body.get("result") or [] if r.get("test")]


# --------------------------------------------------------------------------- get


class GetAtfTestParams(BaseModel):
    """Parameters for reading one ATF test."""

    test: str = Field(..., description="sys_id or exact name of the test")
    include_steps: bool = Field(True, description="Include the steps (sys_atf_step) in order")
    results_limit: int = Field(5, ge=0, le=50, description="Number of most recent results to include (0 = none)")
    max_output_chars: int = Field(500, ge=0, description="Truncate result output to this length (0 = no limit)")


def get_atf_test(config: ServerConfig, auth_manager: AuthManager, params: GetAtfTestParams) -> Dict[str, Any]:
    """One ATF test with steps, suites and recent results."""
    test_id, error = _resolve_test(config, auth_manager, params.test)
    if error:
        return _fail(error)
    ok, rows = _list(config, auth_manager, "sys_atf_test", [f"sys_id={test_id}"], _TEST_FIELDS, 1, 0,
                     "Reading ATF test", _ROLE_HINT)
    if not ok:
        return _fail(rows)
    if not rows:
        return _fail(f"No ATF test with sys_id {test_id}.")
    test = rows[0]

    if params.include_steps:
        ok, steps = _list(config, auth_manager, "sys_atf_step", [f"test={test_id}"], _STEP_FIELDS, 500, 0,
                          "Reading ATF steps", _ROLE_HINT, "ORDERBYorder")
        if not ok:
            return _fail(steps)
        test["steps"] = steps

    ok, suites = _list(config, auth_manager, "sys_atf_test_suite_test", [f"test={test_id}"],
                       ["test_suite", "order"], 100, 0, "Reading suites of the test", _ROLE_HINT)
    if ok:
        test["suites"] = [s.get("test_suite") for s in suites if s.get("test_suite")]

    if params.results_limit:
        ok, results = _list(config, auth_manager, "sys_atf_test_result", [f"test={test_id}"],
                            [f for f in _RESULT_FIELDS if f != "test"], params.results_limit, 0,
                            "Reading ATF results", _ROLE_HINT, "ORDERBYDESCsys_created_on")
        if ok:
            test["recent_results"] = _truncate(results, "output", params.max_output_chars)

    steps_info = f", {len(test.get('steps', []))} steps" if params.include_steps else ""
    return {"success": True, "message": f"ATF test {test.get('name')}{steps_info}", "test": test}


# --------------------------------------------------------------------------- create / update

_MAPPING = {
    "name": "name",
    "description": "description",
    "active": "active",
    "fail_on_server_error": "fail_on_server_error",
}


class CreateAtfTestParams(BaseModel):
    """Parameters for creating an ATF test (without steps)."""

    name: str = Field(..., description="Name of the test (must be unique)")
    description: Optional[str] = Field(None, description="Description")
    active: bool = Field(True, description="Active flag")
    fail_on_server_error: Optional[bool] = Field(None, description="Fail the test on server-side errors")
    extra_fields: Optional[Dict[str, Any]] = _EXTRA


def create_atf_test(config: ServerConfig, auth_manager: AuthManager, params: CreateAtfTestParams) -> Dict[str, Any]:
    """Create an ATF test record. Steps are added in the ATF test designer."""
    existing, error = _exists(config, auth_manager, "sys_atf_test", f"name={params.name}")
    if error:
        return _fail(error)
    if existing:
        return _fail(f"An ATF test named '{params.name}' already exists ({existing}).")
    ok, record = _write(config, auth_manager, "sys_atf_test", _body(params, _MAPPING, params.extra_fields),
                        "Creating ATF test", role_hint=_ROLE_HINT)
    if not ok:
        return _fail(record)
    return {
        "success": True,
        "message": f"Created ATF test {record.get('name')} (add steps in the ATF test designer)",
        "test": record,
    }


class UpdateAtfTestParams(BaseModel):
    """Parameters for updating an ATF test."""

    test: str = Field(..., description="sys_id or exact name of the test")
    name: Optional[str] = Field(None, description="New name")
    description: Optional[str] = Field(None, description="New description")
    active: Optional[bool] = Field(None, description="Active flag")
    fail_on_server_error: Optional[bool] = Field(None, description="Fail the test on server-side errors")
    extra_fields: Optional[Dict[str, Any]] = _EXTRA


def update_atf_test(config: ServerConfig, auth_manager: AuthManager, params: UpdateAtfTestParams) -> Dict[str, Any]:
    """Update fields of an ATF test."""
    body = _body(params, _MAPPING, params.extra_fields)
    if not body:
        return _fail("Nothing to update.")
    test_id, error = _resolve_test(config, auth_manager, params.test)
    if error:
        return _fail(error)
    ok, record = _write(config, auth_manager, "sys_atf_test", body, "Updating ATF test", sys_id=test_id,
                        role_hint=_ROLE_HINT)
    if not ok:
        return _fail(record)
    return {"success": True, "message": f"Updated ATF test: {', '.join(sorted(body))}", "test": record}


# --------------------------------------------------------------------------- results


class ListAtfTestResultsParams(BaseModel):
    """Parameters for checking ATF test results."""

    test: Optional[str] = Field(None, description="sys_id or exact name of the test; omit for all tests")
    status: Optional[str] = Field(None, description="Filter by status, e.g. 'success', 'failure', 'error', 'skipped'")
    since: Optional[str] = Field(None, description="Results created at or after 'YYYY-MM-DD HH:MM:SS' (UTC)")
    max_output_chars: int = Field(1000, ge=0, description="Truncate output to this length (0 = no limit)")
    limit: int = Field(20, ge=1, le=200, description="Maximum number of results")
    offset: int = Field(0, ge=0, description="Offset for pagination")


def list_atf_test_results(
    config: ServerConfig, auth_manager: AuthManager, params: ListAtfTestResultsParams
) -> Dict[str, Any]:
    """Recent ATF test results (``sys_atf_test_result``), newest first."""
    parts = []
    if params.test:
        test_id, error = _resolve_test(config, auth_manager, params.test)
        if error:
            return _fail(error)
        parts.append(f"test={test_id}")
    if params.status:
        parts.append(f"status={params.status}")
    if params.since:
        parts.append(f"sys_created_on>={params.since}")
    ok, rows = _list(config, auth_manager, "sys_atf_test_result", parts, _RESULT_FIELDS, params.limit,
                     params.offset, "Reading ATF results", _ROLE_HINT, "ORDERBYDESCsys_created_on")
    if not ok:
        return _fail(rows)
    rows = _truncate(rows, "output", params.max_output_chars)
    counts: Dict[str, int] = {}
    for row in rows:
        counts[row.get("status", "")] = counts.get(row.get("status", ""), 0) + 1
    summary = ", ".join(f"{k or 'unknown'}: {v}" for k, v in sorted(counts.items()))
    return {
        "success": True,
        "message": f"Found {len(rows)} ATF results" + (f" ({summary})" if summary else ""),
        "count": len(rows),
        "results": rows,
    }
