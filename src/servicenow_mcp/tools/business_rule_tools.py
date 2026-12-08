"""
Business Rule tools for the ServiceNow MCP server.

Reads, creates and modifies server-side Business Rules (table ``sys_script``)
through the Table API. Deleting is intentionally not offered.

Field mapping (tool parameter -> ``sys_script`` column):

- ``table`` -> ``collection``
- ``when`` -> ``when`` (before, after, async, display)
- ``on_insert`` / ``on_update`` / ``on_delete`` / ``on_query`` ->
  ``action_insert`` / ``action_update`` / ``action_delete`` / ``action_query``
- ``filter_condition`` -> ``filter_condition`` (encoded query, "When to run")
- ``condition`` -> ``condition`` (server-side script condition, "Advanced")
- ``script`` -> ``script`` (requires ``advanced=true`` to run)

New Business Rules are created inactive unless ``active=true`` is passed, so a
rule never fires before it has been reviewed. Records are created in the
application scope that is current for the API user (usually Global).
"""

import logging
from typing import Any, Dict, List, Literal, Optional, Tuple

from pydantic import BaseModel, Field

from servicenow_mcp.auth.auth_manager import AuthManager
from servicenow_mcp.tools.cmdb_api_tools import _call_api
from servicenow_mcp.tools.itom_tools import _is_sys_id
from servicenow_mcp.utils.config import ServerConfig

logger = logging.getLogger(__name__)

_TABLE_PATH = "/api/now/table/sys_script"
_ROLE_HINT = "Reading and writing Business Rules (sys_script) usually requires the admin role."

When = Literal["before", "after", "async", "display"]

# Fields returned by list (no script) and get (incl. script).
_SUMMARY_FIELDS = [
    "sys_id", "name", "collection", "when", "order", "priority", "active", "advanced",
    "action_insert", "action_update", "action_delete", "action_query",
    "filter_condition", "condition", "description", "sys_scope", "sys_package",
    "sys_updated_on", "sys_updated_by",
]
_DETAIL_FIELDS = _SUMMARY_FIELDS + [
    "script", "abort_action", "add_message", "message", "role_conditions",
    "sys_created_on", "sys_created_by",
]


def _value(field: Any) -> Any:
    """With display_value=all a field is {'value', 'display_value'}; return the raw value."""
    return field.get("value") if isinstance(field, dict) else field


def _display(field: Any) -> Any:
    return field.get("display_value") if isinstance(field, dict) else field


def _bool(field: Any) -> Optional[bool]:
    raw = _value(field)
    if raw in (None, ""):
        return None
    return str(raw).lower() == "true"


def _format_rule(record: Dict[str, Any], include_script: bool) -> Dict[str, Any]:
    rule: Dict[str, Any] = {
        "sys_id": _value(record.get("sys_id")),
        "name": _value(record.get("name")),
        "table": _value(record.get("collection")),
        "when": _value(record.get("when")),
        "order": _value(record.get("order")),
        "priority": _value(record.get("priority")),
        "active": _bool(record.get("active")),
        "advanced": _bool(record.get("advanced")),
        "on_insert": _bool(record.get("action_insert")),
        "on_update": _bool(record.get("action_update")),
        "on_delete": _bool(record.get("action_delete")),
        "on_query": _bool(record.get("action_query")),
        "filter_condition": _value(record.get("filter_condition")) or None,
        "condition": _value(record.get("condition")) or None,
        "description": _value(record.get("description")) or None,
        "scope": _display(record.get("sys_scope")),
        "updated_on": _value(record.get("sys_updated_on")),
        "updated_by": _value(record.get("sys_updated_by")),
    }
    if include_script:
        rule.update({
            "script": _value(record.get("script")),
            "abort_action": _bool(record.get("abort_action")),
            "add_message": _bool(record.get("add_message")),
            "message": _value(record.get("message")) or None,
            "role_conditions": _value(record.get("role_conditions")) or None,
            "created_on": _value(record.get("sys_created_on")),
            "created_by": _value(record.get("sys_created_by")),
        })
    return rule


def _table_exists(config: ServerConfig, auth_manager: AuthManager, table: str) -> Tuple[bool, Optional[str]]:
    """Check sys_db_object for the table. Returns (exists, error_message_if_check_failed)."""
    ok, body = _call_api(
        config, auth_manager, "GET", "/api/now/table/sys_db_object", "Checking table",
        params={"sysparm_query": f"name={table}", "sysparm_fields": "name", "sysparm_limit": 1},
    )
    if not ok:
        return False, body
    return bool(body.get("result")), None


def _resolve_rule(
    config: ServerConfig, auth_manager: AuthManager, business_rule: str, table: Optional[str]
) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    """
    Find one Business Rule by sys_id or exact name (optionally narrowed by
    table). Returns (record, None) or (None, error_message).
    """
    fields = ",".join(_DETAIL_FIELDS)
    if _is_sys_id(business_rule):
        ok, body = _call_api(
            config, auth_manager, "GET", f"{_TABLE_PATH}/{business_rule}", "Reading business rule",
            params={"sysparm_fields": fields, "sysparm_display_value": "all"}, role_hint=_ROLE_HINT,
        )
        if not ok:
            return None, body
        record = body.get("result")
        return (record, None) if record else (None, f"Business rule {business_rule} not found.")

    query = f"name={business_rule}"
    if table:
        query += f"^collection={table}"
    ok, body = _call_api(
        config, auth_manager, "GET", _TABLE_PATH, "Reading business rule",
        params={"sysparm_query": query, "sysparm_fields": fields, "sysparm_display_value": "all",
                "sysparm_limit": 10},
        role_hint=_ROLE_HINT,
    )
    if not ok:
        return None, body
    records: List[Dict[str, Any]] = body.get("result") or []
    if not records:
        return None, f"No business rule named '{business_rule}'" + (f" on table {table}." if table else ".")
    if len(records) > 1:
        candidates = ", ".join(
            f"{_value(r.get('sys_id'))} ({_value(r.get('collection'))})" for r in records
        )
        return None, (
            f"{len(records)} business rules are named '{business_rule}': {candidates}. "
            "Pass the sys_id or the table."
        )
    return records[0], None


# --------------------------------------------------------------------------- list


class ListBusinessRulesParams(BaseModel):
    """Parameters for listing Business Rules."""

    table: Optional[str] = Field(None, description="Only rules on this table (sys_script.collection), e.g. 'incident'")
    active: Optional[bool] = Field(None, description="Filter by active flag")
    when: Optional[When] = Field(None, description="Filter by when the rule runs")
    name_contains: Optional[str] = Field(None, description="Only rules whose name contains this text")
    script_contains: Optional[str] = Field(None, description="Only rules whose script contains this text")
    query: Optional[str] = Field(None, description="Additional encoded query, e.g. 'sys_scope.scope=global'")
    include_script: bool = Field(False, description="Also return script and the other detail fields")
    limit: int = Field(20, ge=1, le=100, description="Maximum number of rules (1-100)")
    offset: int = Field(0, ge=0, description="Offset for pagination")


def list_business_rules(
    config: ServerConfig,
    auth_manager: AuthManager,
    params: ListBusinessRulesParams,
) -> Dict[str, Any]:
    """List Business Rules, ordered by table, when and order."""
    parts: List[str] = []
    if params.table:
        parts.append(f"collection={params.table}")
    if params.active is not None:
        parts.append(f"active={str(params.active).lower()}")
    if params.when:
        parts.append(f"when={params.when}")
    if params.name_contains:
        parts.append(f"nameLIKE{params.name_contains}")
    if params.script_contains:
        parts.append(f"scriptLIKE{params.script_contains}")
    if params.query:
        parts.append(params.query)
    parts.append("ORDERBYcollection^ORDERBYwhen^ORDERBYorder")

    fields = _DETAIL_FIELDS if params.include_script else _SUMMARY_FIELDS
    ok, body = _call_api(
        config, auth_manager, "GET", _TABLE_PATH, "Listing business rules",
        params={
            "sysparm_query": "^".join(parts),
            "sysparm_fields": ",".join(fields),
            "sysparm_display_value": "all",
            "sysparm_limit": params.limit,
            "sysparm_offset": params.offset,
        },
        role_hint=_ROLE_HINT,
    )
    if not ok:
        return {"success": False, "message": body, "business_rules": []}

    rules = [_format_rule(r, params.include_script) for r in body.get("result") or []]
    return {
        "success": True,
        "message": f"Found {len(rules)} business rules",
        "business_rules": rules,
        "limit": params.limit,
        "offset": params.offset,
    }


# --------------------------------------------------------------------------- get


class GetBusinessRuleParams(BaseModel):
    """Parameters for reading one Business Rule."""

    business_rule: str = Field(..., description="sys_id or exact name of the business rule")
    table: Optional[str] = Field(None, description="Table, to disambiguate when several rules share the name")


def get_business_rule(
    config: ServerConfig,
    auth_manager: AuthManager,
    params: GetBusinessRuleParams,
) -> Dict[str, Any]:
    """Read one Business Rule incl. script, condition and message settings."""
    record, error = _resolve_rule(config, auth_manager, params.business_rule, params.table)
    if error:
        return {"success": False, "message": error}
    rule = _format_rule(record, include_script=True)
    return {"success": True, "message": f"Business rule '{rule['name']}' on {rule['table']}", "business_rule": rule}


# --------------------------------------------------------------------------- create / update


class _RuleFields(BaseModel):
    """Writable fields shared by create and update."""

    order: Optional[int] = Field(None, description="Execution order (lower runs first; platform default 100)")
    priority: Optional[int] = Field(None, description="Priority for async rules (platform default 100)")
    on_insert: Optional[bool] = Field(None, description="Run on insert (action_insert)")
    on_update: Optional[bool] = Field(None, description="Run on update (action_update)")
    on_delete: Optional[bool] = Field(None, description="Run on delete (action_delete)")
    on_query: Optional[bool] = Field(None, description="Run on query (action_query; only with when='before')")
    filter_condition: Optional[str] = Field(
        None, description="Encoded query for 'When to run', e.g. 'priority=1^stateCHANGES'"
    )
    condition: Optional[str] = Field(
        None, description="Server-side script condition, e.g. \"current.state.changesTo(6)\""
    )
    script: Optional[str] = Field(
        None,
        description=(
            "Server-side script, typically "
            "\"(function executeRule(current, previous /*null when async*/) {\\n  ...\\n})(current, previous);\". "
            "Setting script or condition also sets advanced=true unless advanced is given."
        ),
    )
    advanced: Optional[bool] = Field(None, description="Advanced flag; without it script and condition do not run")
    description: Optional[str] = Field(None, description="Description of the rule")
    abort_action: Optional[bool] = Field(None, description="Abort the database action (only with when='before')")
    add_message: Optional[bool] = Field(None, description="Show 'message' to the user")
    message: Optional[str] = Field(None, description="Message text shown when add_message is true")


_FIELD_MAP = {
    "order": "order",
    "priority": "priority",
    "on_insert": "action_insert",
    "on_update": "action_update",
    "on_delete": "action_delete",
    "on_query": "action_query",
    "filter_condition": "filter_condition",
    "condition": "condition",
    "script": "script",
    "advanced": "advanced",
    "description": "description",
    "abort_action": "abort_action",
    "add_message": "add_message",
    "message": "message",
}


def _payload(params: BaseModel) -> Dict[str, Any]:
    body: Dict[str, Any] = {}
    for param, column in _FIELD_MAP.items():
        value = getattr(params, param, None)
        if value is not None:
            body[column] = str(value).lower() if isinstance(value, bool) else value
    if "advanced" not in body and (body.get("script") or body.get("condition")):
        body["advanced"] = "true"
    return body


def _check_combination(when: Optional[str], body: Dict[str, Any]) -> Optional[str]:
    """Reject settings the platform would silently ignore."""
    if when and when != "before":
        if body.get("action_query") == "true":
            return "on_query requires when='before'."
        if body.get("abort_action") == "true":
            return "abort_action requires when='before'."
    if body.get("add_message") == "true" and not body.get("message"):
        return "add_message=true requires message."
    return None


class CreateBusinessRuleParams(_RuleFields):
    """Parameters for creating a Business Rule."""

    name: str = Field(..., description="Name of the business rule")
    table: str = Field(..., description="Table the rule runs on (sys_script.collection), e.g. 'incident'")
    when: When = Field(..., description="before, after, async or display")
    active: bool = Field(
        False, description="Activate immediately. Default false: the rule is created inactive for review"
    )


def create_business_rule(
    config: ServerConfig,
    auth_manager: AuthManager,
    params: CreateBusinessRuleParams,
) -> Dict[str, Any]:
    """Create a Business Rule (inactive unless active=true)."""
    body = _payload(params)
    body.update({"name": params.name, "collection": params.table, "when": params.when,
                 "active": str(params.active).lower()})

    if params.when != "display" and not any(
        body.get(c) == "true" for c in ("action_insert", "action_update", "action_delete", "action_query")
    ):
        return {
            "success": False,
            "message": "Set at least one of on_insert, on_update, on_delete, on_query (not needed for when='display').",
        }
    problem = _check_combination(params.when, body)
    if problem:
        return {"success": False, "message": problem}

    exists, error = _table_exists(config, auth_manager, params.table)
    if error:
        return {"success": False, "message": error}
    if not exists:
        return {"success": False, "message": f"Table '{params.table}' does not exist."}

    ok, response = _call_api(
        config, auth_manager, "POST", _TABLE_PATH, "Creating business rule",
        params={"sysparm_display_value": "all", "sysparm_fields": ",".join(_DETAIL_FIELDS)},
        json=body, role_hint=_ROLE_HINT,
    )
    if not ok:
        return {"success": False, "message": response}
    rule = _format_rule(response.get("result") or {}, include_script=True)
    state = "active" if rule.get("active") else "inactive"
    return {
        "success": True,
        "message": f"Created {state} business rule '{rule['name']}' on {rule['table']} ({rule['sys_id']})",
        "business_rule": rule,
    }


class UpdateBusinessRuleParams(_RuleFields):
    """Parameters for modifying a Business Rule. Only the given fields change."""

    business_rule: str = Field(..., description="sys_id or exact name of the business rule to change")
    lookup_table: Optional[str] = Field(
        None, description="Table, to disambiguate business_rule by name (does not move the rule)"
    )
    name: Optional[str] = Field(None, description="New name")
    table: Optional[str] = Field(None, description="Move the rule to this table")
    when: Optional[When] = Field(None, description="New 'when' value")
    active: Optional[bool] = Field(None, description="Activate or deactivate the rule")


def update_business_rule(
    config: ServerConfig,
    auth_manager: AuthManager,
    params: UpdateBusinessRuleParams,
) -> Dict[str, Any]:
    """Modify a Business Rule; fields that are not given stay unchanged."""
    body = _payload(params)
    if params.name is not None:
        body["name"] = params.name
    if params.table is not None:
        body["collection"] = params.table
    if params.when is not None:
        body["when"] = params.when
    if params.active is not None:
        body["active"] = str(params.active).lower()
    if not body:
        return {"success": False, "message": "No fields to change were given."}

    record, error = _resolve_rule(config, auth_manager, params.business_rule, params.lookup_table)
    if error:
        return {"success": False, "message": error}
    sys_id = _value(record.get("sys_id"))

    effective_when = params.when or _value(record.get("when"))
    merged = {c: _value(record.get(c)) for c in ("action_query", "abort_action", "add_message", "message")}
    merged.update({k: v for k, v in body.items() if k in merged})
    problem = _check_combination(effective_when, merged)
    if problem:
        return {"success": False, "message": problem}

    if params.table:
        exists, error = _table_exists(config, auth_manager, params.table)
        if error:
            return {"success": False, "message": error}
        if not exists:
            return {"success": False, "message": f"Table '{params.table}' does not exist."}

    ok, response = _call_api(
        config, auth_manager, "PATCH", f"{_TABLE_PATH}/{sys_id}", "Updating business rule",
        params={"sysparm_display_value": "all", "sysparm_fields": ",".join(_DETAIL_FIELDS)},
        json=body, role_hint=_ROLE_HINT,
    )
    if not ok:
        return {"success": False, "message": response}
    rule = _format_rule(response.get("result") or {}, include_script=True)
    return {
        "success": True,
        "message": f"Updated business rule '{rule['name']}' ({sys_id}): {', '.join(sorted(body))}",
        "business_rule": rule,
    }
