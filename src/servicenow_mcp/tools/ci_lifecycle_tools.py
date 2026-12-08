"""
CI Lifecycle Management tools for the ServiceNow MCP server.

Wraps the CI Lifecycle Management REST API (``/api/now/cilifecyclemgmt``):
operational states and CI actions (e.g. Patching) with leases. All changing
calls need a ``requestor_id``: either a workflow context sys_id or an
operator registered via ``register_ci_lifecycle_operator`` (stored in
``statemgmt_register_users``). The platform enforces the rules for
not-allowed CI actions, compatible CI actions and not-allowed operational
state transitions; blocked operations are reported in ``errors``.

All parameters of this API are query parameters (no request body).

Reference: ServiceNow API Reference (Brazil), CI Lifecycle Management API.
"""

import logging
import re
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field

from servicenow_mcp.auth.auth_manager import AuthManager
from servicenow_mcp.tools.cmdb_api_tools import _call_api
from servicenow_mcp.tools.itom_tools import _is_sys_id
from servicenow_mcp.utils.config import ServerConfig

logger = logging.getLogger(__name__)

_BASE = "/api/now/cilifecyclemgmt"
_LEASE_TIME = re.compile(r"^\d{2,}:[0-5]\d:[0-5]\d$")


def _flag(value: Any) -> bool:
    """The API returns result flags as boolean or as the string 'true'/'false'."""
    return value is True or str(value).lower() == "true"


# Configuration problems (not caller mistakes) seen live, with a hint how to fix them.
_ERROR_HINTS = {
    "INVALID_CI_ACTION": (
        "The CI action is not defined in CI Lifecycle Management on this instance; define it "
        "there first (statemgmt_* configuration)."
    ),
    "UNPRIORITIZED_OPS_STATE": (
        "The operational state has no priority in CI Lifecycle Management on this instance; "
        "assign one there first (statemgmt_* configuration)."
    ),
}


def _outcome(body: Dict[str, Any], what: str) -> Dict[str, Any]:
    """Turn a {result: {result, errors}} response into a tool result."""
    result = body.get("result", {})
    if not isinstance(result, dict):
        return {"success": _flag(result), "message": what, "result": result}
    errors = result.get("errors", []) or []
    ok = _flag(result.get("result")) and not errors
    message = what if ok else f"{what} failed"
    if errors:
        message += ": " + "; ".join(
            f"{e.get('error')}: {e.get('message')}" for e in errors if isinstance(e, dict)
        )
        hints = {
            _ERROR_HINTS[e.get("error")]
            for e in errors
            if isinstance(e, dict) and e.get("error") in _ERROR_HINTS
        }
        if hints:
            message += " Hint: " + " ".join(sorted(hints))
    return {"success": ok, "message": message, "errors": errors}


def _check_sys_ids(sys_ids: List[str]) -> Optional[str]:
    if not sys_ids:
        return "No sys_ids provided."
    invalid = [s for s in sys_ids if not _is_sys_id(s)]
    if invalid:
        return f"Invalid sys_id(s): {', '.join(invalid)}"
    return None


# ---------------------------------------------------------------------------
# Read
# ---------------------------------------------------------------------------


class GetCiLifecycleStateParams(BaseModel):
    """Parameters for reading the lifecycle state of a CI."""

    sys_id: str = Field(..., description="sys_id of the CI")


def get_ci_lifecycle_state(
    config: ServerConfig,
    auth_manager: AuthManager,
    params: GetCiLifecycleStateParams,
) -> Dict[str, Any]:
    """
    Read the operational state and the active CI actions of a CI
    (``GET /statuses/{sys_id}`` and ``GET /actions/{sys_id}``).
    """
    if not _is_sys_id(params.sys_id):
        return {"success": False, "message": f"'{params.sys_id}' is not a valid sys_id."}

    ok, status_body = _call_api(
        config, auth_manager, "GET", f"{_BASE}/statuses/{params.sys_id}", "Reading operational state"
    )
    if not ok:
        return {"success": False, "message": status_body}
    ok, action_body = _call_api(
        config, auth_manager, "GET", f"{_BASE}/actions/{params.sys_id}", "Reading CI actions"
    )
    if not ok:
        return {"success": False, "message": action_body}

    status = status_body.get("result", {}) or {}
    actions = action_body.get("result", {}) or {}
    # Doc lists 'operationalStates', the example shows 'operationalState'.
    state = status.get("operationalState") or status.get("operationalStates")
    ci_actions = actions.get("ciActions") or []
    if isinstance(ci_actions, str):
        ci_actions = [a.strip() for a in ci_actions.split(",") if a.strip()]
    ci_actions = [a for a in ci_actions if a != "no_active_action"]

    return {
        "success": True,
        "message": f"Operational state: {state or 'unknown'}; active actions: {', '.join(ci_actions) or 'none'}",
        "sys_id": params.sys_id,
        "operational_state": state,
        "active_actions": ci_actions,
        "errors": (status.get("errors") or []) + (actions.get("errors") or []),
    }


class CheckCiLifecycleRuleParams(BaseModel):
    """Parameters for checking a CI lifecycle rule before changing anything."""

    check: Literal["action_not_allowed", "transition_not_allowed", "actions_compatible"] = Field(
        ...,
        description=(
            "'action_not_allowed': is action_name forbidden for ci_class in ops_label? "
            "'transition_not_allowed': is ops_label -> transition_ops_label forbidden for ci_class? "
            "'actions_compatible': are action_name and other_action_name compatible?"
        ),
    )
    ci_class: Optional[str] = Field(None, description="CI class, e.g. 'cmdb_ci_computer'")
    ops_label: Optional[str] = Field(None, description="Operational state label, e.g. 'DR Standby'")
    transition_ops_label: Optional[str] = Field(None, description="Target state for transition_not_allowed")
    action_name: Optional[str] = Field(None, description="CI action, e.g. 'Patching'")
    other_action_name: Optional[str] = Field(None, description="Second CI action for actions_compatible")


def check_ci_lifecycle_rule(
    config: ServerConfig,
    auth_manager: AuthManager,
    params: CheckCiLifecycleRuleParams,
) -> Dict[str, Any]:
    """
    Check a lifecycle rule without changing anything (``GET /notAllowedAction``,
    ``/notAllowedOpsTransition`` or ``/compatActions``).
    """
    spec = {
        "action_not_allowed": (
            "notAllowedAction",
            {"actionName": params.action_name, "ciClass": params.ci_class, "opsLabel": params.ops_label},
        ),
        "transition_not_allowed": (
            "notAllowedOpsTransition",
            {
                "ciClass": params.ci_class,
                "opsLabel": params.ops_label,
                "transitionOpsLabel": params.transition_ops_label,
            },
        ),
        "actions_compatible": (
            "compatActions",
            {"actionName": params.action_name, "otherActionName": params.other_action_name},
        ),
    }
    endpoint, query = spec[params.check]
    missing = [k for k, v in query.items() if not v]
    if missing:
        return {"success": False, "message": f"Missing parameter(s) for {params.check}: {', '.join(missing)}"}

    ok, body = _call_api(config, auth_manager, "GET", f"{_BASE}/{endpoint}", "Checking lifecycle rule", params=query)
    if not ok:
        return {"success": False, "message": body}

    value = _flag(body.get("result"))
    texts = {
        "action_not_allowed": ("NOT allowed", "allowed"),
        "transition_not_allowed": ("NOT allowed", "allowed"),
        "actions_compatible": ("compatible", "NOT compatible"),
    }
    yes, no = texts[params.check]
    return {
        "success": True,
        "message": f"{params.check}: {yes if value else no}",
        "check": params.check,
        "result": value,
    }


# ---------------------------------------------------------------------------
# Write
# ---------------------------------------------------------------------------


class RegisterCiLifecycleOperatorParams(BaseModel):
    """No parameters: registers the authenticated user as operator."""


def register_ci_lifecycle_operator(
    config: ServerConfig,
    auth_manager: AuthManager,
    params: RegisterCiLifecycleOperatorParams,
) -> Dict[str, Any]:
    """
    Register an operator for a non-workflow user (``POST /operators``). The
    returned requestor_id is needed to set CI actions and operational states.
    """
    ok, body = _call_api(config, auth_manager, "POST", f"{_BASE}/operators", "Registering operator")
    if not ok:
        return {"success": False, "message": body}
    outcome = _outcome(body, "Operator registered")
    outcome["requestor_id"] = (body.get("result", {}) or {}).get("requestorId")
    return outcome


class SetCiOperationalStateParams(BaseModel):
    """Parameters for setting the operational state of CIs."""

    sys_ids: List[str] = Field(..., description="sys_ids of the CIs")
    ops_label: str = Field(..., description="Operational state label to set, e.g. 'Repair in Progress'")
    requestor_id: str = Field(
        ..., description="Workflow context sys_id or requestor_id from register_ci_lifecycle_operator"
    )
    old_ops_labels: Optional[List[str]] = Field(
        None, description="Only set the state if all CIs are currently in one of these states"
    )


def set_ci_operational_state(
    config: ServerConfig,
    auth_manager: AuthManager,
    params: SetCiOperationalStateParams,
) -> Dict[str, Any]:
    """Set the operational state of one or more CIs (``POST /statuses``)."""
    error = _check_sys_ids(params.sys_ids)
    if error:
        return {"success": False, "message": error}
    query = {"sysIds": ",".join(params.sys_ids), "opsLabel": params.ops_label, "requestorId": params.requestor_id}
    if params.old_ops_labels:
        query["oldOpsLabels"] = ",".join(params.old_ops_labels)

    ok, body = _call_api(config, auth_manager, "POST", f"{_BASE}/statuses", "Setting operational state", params=query)
    if not ok:
        return {"success": False, "message": body}
    return _outcome(body, f"Operational state '{params.ops_label}' set for {len(params.sys_ids)} CI(s)")


class SetCiActionParams(BaseModel):
    """Parameters for adding a CI action (e.g. Patching) to CIs."""

    sys_ids: List[str] = Field(..., description="sys_ids of the CIs")
    action_name: str = Field(..., description="CI action, e.g. 'Patching' or 'Provisioning'")
    requestor_id: str = Field(
        ..., description="Workflow context sys_id or requestor_id from register_ci_lifecycle_operator"
    )
    lease_time: Optional[str] = Field(None, description="Lease duration HH:MM:SS, e.g. '02:00:00'")
    old_action_names: Optional[List[str]] = Field(
        None, description="Only set the action if all CIs already have these actions"
    )


def set_ci_action(
    config: ServerConfig,
    auth_manager: AuthManager,
    params: SetCiActionParams,
) -> Dict[str, Any]:
    """Add a CI action to one or more CIs (``POST /actions``)."""
    error = _check_sys_ids(params.sys_ids)
    if error:
        return {"success": False, "message": error}
    if params.lease_time and not _LEASE_TIME.match(params.lease_time):
        return {"success": False, "message": f"lease_time '{params.lease_time}' must have the format HH:MM:SS."}
    query = {"sysIds": ",".join(params.sys_ids), "actionName": params.action_name, "requestorId": params.requestor_id}
    if params.lease_time:
        query["leaseTime"] = params.lease_time
    if params.old_action_names:
        query["oldActionNames"] = ",".join(params.old_action_names)

    ok, body = _call_api(config, auth_manager, "POST", f"{_BASE}/actions", "Setting CI action", params=query)
    if not ok:
        return {"success": False, "message": body}
    return _outcome(body, f"CI action '{params.action_name}' set for {len(params.sys_ids)} CI(s)")


class RemoveCiActionParams(BaseModel):
    """Parameters for removing a CI action from CIs."""

    sys_ids: List[str] = Field(..., description="sys_ids of the CIs")
    action_name: str = Field(..., description="CI action to remove, e.g. 'Patching'")
    requestor_id: str = Field(..., description="The requestor_id that set the action")


def remove_ci_action(
    config: ServerConfig,
    auth_manager: AuthManager,
    params: RemoveCiActionParams,
) -> Dict[str, Any]:
    """Remove a CI action from one or more CIs (``DELETE /actions``)."""
    error = _check_sys_ids(params.sys_ids)
    if error:
        return {"success": False, "message": error}
    query = {"sysIds": ",".join(params.sys_ids), "actionName": params.action_name, "requestorId": params.requestor_id}

    ok, body = _call_api(config, auth_manager, "DELETE", f"{_BASE}/actions", "Removing CI action", params=query)
    if not ok:
        return {"success": False, "message": body}
    return _outcome(body, f"CI action '{params.action_name}' removed from {len(params.sys_ids)} CI(s)")
