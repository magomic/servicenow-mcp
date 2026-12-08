"""
CMDB REST API tools for the ServiceNow MCP server.

Wraps the dedicated CMDB REST APIs (rather than the generic Table API used by
most of ``itom_tools``):

- CMDB Instance API (``/api/now/cmdb/instance``): read, add and delete CI
  relationships.
- CMDB Meta API (``/api/now/cmdb/meta``): class metadata incl.
  identification and relationship rules.
- Identification and Reconciliation API (``/api/now/identifyreconcile``):
  commit (or simulate) CI payloads through the IRE, incl. the Enhanced IRE
  endpoints.

Plus read-only Table API views that help troubleshoot IRE ingestion and
Discovery runs: IRE partial/incomplete payloads and the per-device results of
a Discovery run (``discovery_device_history``).

Reference: ServiceNow API Reference (Brazil), CMDB Instance, CMDB Meta and
Identification and Reconciliation REST APIs.
"""

import logging
from typing import Any, Dict, List, Literal, Optional, Tuple

import requests
from pydantic import BaseModel, Field

from servicenow_mcp.auth.auth_manager import AuthManager
from servicenow_mcp.tools.itom_tools import (
    _extract_servicenow_error_detail,
    _get_class_ancestors,
    _get_discovery_source_choices,
    _is_sys_id,
    _resolve_record,
    _validate_cmdb_table,
)
from servicenow_mcp.utils.config import ServerConfig
from servicenow_mcp.utils.http import request as http_request

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------


def _call_api(
    config: ServerConfig,
    auth_manager: AuthManager,
    method: str,
    path: str,
    action: str,
    params: Optional[Dict[str, Any]] = None,
    json: Optional[Any] = None,
    role_hint: Optional[str] = None,
    headers: Optional[Dict[str, str]] = None,
) -> Tuple[bool, Any]:
    """
    Call a ServiceNow REST endpoint and return (ok, body_or_message).

    ``path`` starts with ``/api/...`` and is appended to the instance URL, so
    it works for both ``/api/now/...`` and scoped APIs like
    ``/api/sn_service_graph/...``. On failure the second element is a
    human-readable error message (incl. ServiceNow's error detail, if any).
    """
    url = f"{config.instance_url.rstrip('/')}{path}"
    try:
        response = http_request(
            auth_manager,
            method,
            url,
            params=params,
            json=json,
            headers={**auth_manager.get_headers(), **(headers or {})},
            timeout=config.timeout,
        )
    except requests.RequestException as e:
        logger.error(f"{action} failed: {e}")
        return False, f"{action} failed: {str(e)}"

    if response.status_code >= 400:
        detail = _extract_servicenow_error_detail(response) or _fallback_error_detail(response)
        message = f"{action} failed (HTTP {response.status_code})"
        if detail:
            message += f": {detail}"
        if response.status_code in (401, 403) and role_hint:
            message += f". {role_hint}"
        if detail and "does not represent any resource" in detail:
            message += (
                ". This API endpoint does not exist on the instance; the plugin that "
                "provides it is probably not installed or not active."
            )
        logger.error(message)
        return False, message

    try:
        return True, response.json()
    except ValueError:
        return True, {}


def _fallback_error_detail(response: Any) -> Optional[str]:
    """Error text for bodies without {'error': {...}}, e.g. {'result': {'status_message': ...}}."""
    try:
        body = response.json()
    except (ValueError, AttributeError):
        text = getattr(response, "text", "") or ""
        return text.strip()[:300] or None
    if isinstance(body, dict):
        result = body.get("result")
        if isinstance(result, dict):
            for key in ("error", "status_message", "message", "status_detail"):
                if isinstance(result.get(key), str) and result[key]:
                    return result[key]
        if isinstance(body.get("error"), str):
            return body["error"]
    return str(body)[:300] or None


def _validate_source(config: ServerConfig, auth_manager: AuthManager, source: str) -> Optional[str]:
    """
    Return an error message if ``source`` is not a cmdb_ci.discovery_source
    choice value, else None. If the choice list cannot be loaded, validation is
    skipped (the API itself rejects invalid values).
    """
    try:
        choices = _get_discovery_source_choices(config, auth_manager)
    except requests.RequestException:
        return None
    if choices and source not in choices:
        return (
            f"'{source}' is not a valid discovery_source. Valid values: "
            f"{', '.join(sorted(choices))}."
        )
    return None


def _ref_value(value: Any) -> Optional[str]:
    """sys_id from a CMDB API reference object ({value, display_value, link}) or plain string."""
    if isinstance(value, dict):
        return value.get("value") or None
    return value or None


def _ref_display(value: Any) -> Optional[str]:
    """Display value from a CMDB API reference object or plain string."""
    if isinstance(value, dict):
        return value.get("display_value") or value.get("value") or None
    return value or None


# ---------------------------------------------------------------------------
# CI relationships (CMDB Instance API)
# ---------------------------------------------------------------------------


def _relation_summary(rel: Dict[str, Any], direction: str) -> Dict[str, Any]:
    """
    Flatten one entry of inbound_relations/outbound_relations.

    outbound: the queried CI is the parent, ``target`` is the child.
    inbound: ``target`` is the parent, the queried CI is the child.
    """
    return {
        "rel_sys_id": rel.get("sys_id"),
        "direction": direction,
        "type": _ref_display(rel.get("type")),
        "type_sys_id": _ref_value(rel.get("type")),
        "target_name": _ref_display(rel.get("target")),
        "target_sys_id": _ref_value(rel.get("target")),
        "target_role": "child" if direction == "outbound" else "parent",
    }


class GetCmdbCiRelationsParams(BaseModel):
    """Parameters for reading the relationships of one CI."""

    class_name: str = Field(
        ...,
        description="CMDB class of the CI, e.g. 'cmdb_ci_linux_server' (cmdb_ci or an extending table).",
    )
    sys_id: str = Field(..., description="sys_id of the CI")
    include_attributes: bool = Field(
        False, description="Also return all CI attributes (can be large)."
    )


def get_cmdb_ci_relations(
    config: ServerConfig,
    auth_manager: AuthManager,
    params: GetCmdbCiRelationsParams,
) -> Dict[str, Any]:
    """
    Read the inbound and outbound relationships of a CI.

    Uses ``GET /api/now/cmdb/instance/{className}/{sys_id}`` (role ``itil``).
    Outbound: the CI is the parent; inbound: the CI is the child.
    """
    if not _is_sys_id(params.sys_id):
        return {"success": False, "message": f"'{params.sys_id}' is not a valid sys_id."}
    table_error = _validate_cmdb_table(config, auth_manager, params.class_name)
    if table_error:
        return {"success": False, "message": table_error}

    ok, body = _call_api(
        config,
        auth_manager,
        "GET",
        f"/api/now/cmdb/instance/{params.class_name}/{params.sys_id}",
        "Reading CI relationships",
        role_hint="Requires the 'itil' role.",
    )
    if not ok:
        return {"success": False, "message": body}

    result = body.get("result", {}) or {}
    attributes = result.get("attributes", {}) or {}
    outbound = [_relation_summary(r, "outbound") for r in result.get("outbound_relations", []) or []]
    inbound = [_relation_summary(r, "inbound") for r in result.get("inbound_relations", []) or []]

    response: Dict[str, Any] = {
        "success": True,
        "message": (
            f"CI {attributes.get('name') or params.sys_id}: "
            f"{len(outbound)} outbound, {len(inbound)} inbound relationship(s)"
        ),
        "ci": {
            "sys_id": params.sys_id,
            "name": attributes.get("name"),
            "class_name": attributes.get("sys_class_name") or params.class_name,
        },
        "outbound_relations": outbound,
        "inbound_relations": inbound,
    }
    if params.include_attributes:
        response["attributes"] = attributes
    return response


def _resolve_rel_type(
    config: ServerConfig, auth_manager: AuthManager, relation_type: str
) -> Tuple[Optional[str], Optional[str]]:
    """Return (type_sys_id, error). Accepts a cmdb_rel_type sys_id or its exact name."""
    if _is_sys_id(relation_type):
        return relation_type, None
    ok, body = _call_api(
        config,
        auth_manager,
        "GET",
        "/api/now/table/cmdb_rel_type",
        "Looking up relationship type",
        params={"sysparm_query": f"name={relation_type}", "sysparm_fields": "sys_id,name", "sysparm_limit": 2},
    )
    if not ok:
        return None, body
    rows = body.get("result", []) or []
    if not rows:
        return None, (
            f"Relationship type '{relation_type}' not found in cmdb_rel_type. Use the exact name, "
            "e.g. 'Runs on::Runs', 'Depends on::Used by', 'Hosted on::Hosts', or a sys_id."
        )
    return rows[0]["sys_id"], None


class AddCmdbCiRelationParams(BaseModel):
    """Parameters for adding one relationship to a CI."""

    class_name: str = Field(..., description="CMDB class of the CI, e.g. 'cmdb_ci_win_server'.")
    sys_id: str = Field(..., description="sys_id of the CI the relationship is added to")
    target_sys_id: str = Field(..., description="sys_id of the other CI (from cmdb_ci)")
    relation_type: str = Field(
        ...,
        description="Relationship type: exact cmdb_rel_type name such as 'Runs on::Runs' or 'Depends on::Used by', or its sys_id.",
    )
    direction: Literal["outbound", "inbound"] = Field(
        "outbound",
        description=(
            "'outbound': the CI (sys_id) is the PARENT and target is the child. "
            "'inbound': target is the PARENT and the CI is the child."
        ),
    )
    source: str = Field(
        ...,
        description="Required by the API: a cmdb_ci.discovery_source choice value, e.g. 'ServiceNow'.",
    )


def add_cmdb_ci_relation(
    config: ServerConfig,
    auth_manager: AuthManager,
    params: AddCmdbCiRelationParams,
) -> Dict[str, Any]:
    """
    Add one inbound or outbound relationship to a CI.

    Uses ``POST /api/now/cmdb/instance/{className}/{sys_id}/relation``.
    """
    for label, value in (("sys_id", params.sys_id), ("target_sys_id", params.target_sys_id)):
        if not _is_sys_id(value):
            return {"success": False, "message": f"{label} '{value}' is not a valid sys_id."}
    if params.sys_id == params.target_sys_id:
        return {"success": False, "message": "A CI cannot be related to itself."}

    table_error = _validate_cmdb_table(config, auth_manager, params.class_name)
    if table_error:
        return {"success": False, "message": table_error}
    source_error = _validate_source(config, auth_manager, params.source)
    if source_error:
        return {"success": False, "message": source_error}

    type_sys_id, type_error = _resolve_rel_type(config, auth_manager, params.relation_type)
    if type_error:
        return {"success": False, "message": type_error}

    key = f"{params.direction}_relations"
    ok, body = _call_api(
        config,
        auth_manager,
        "POST",
        f"/api/now/cmdb/instance/{params.class_name}/{params.sys_id}/relation",
        "Adding CI relationship",
        json={key: [{"target": params.target_sys_id, "type": type_sys_id}], "source": params.source},
        role_hint="Requires the 'itil' role.",
    )
    if not ok:
        return {"success": False, "message": body}

    result = body.get("result", {}) or {}
    created = next(
        (
            _relation_summary(r, params.direction)
            for r in result.get(key, []) or []
            if _ref_value(r.get("target")) == params.target_sys_id
            and _ref_value(r.get("type")) == type_sys_id
        ),
        None,
    )
    return {
        "success": True,
        "message": f"Relationship added ({params.direction}, type {params.relation_type})",
        "relation": created,
    }


def _dependency_reason(
    config: ServerConfig,
    auth_manager: AuthManager,
    parent_class: str,
    child_class: str,
    type_sys_id: str,
) -> Optional[str]:
    """
    Return a reason string if the relationship parent_class -[type]-> child_class
    is a dependent relationship the IRE uses for identification, else None.

    Uses the CMDB Meta API: a class whose effective identification rule is
    dependent (``is_independent`` false) lists the relationships it depends on
    in ``identification_rules.depends_on`` ({parent, relation_type, child},
    classes possibly being ancestors). Example: the Application Rule of
    cmdb_ci_appl depends on cmdb_ci_appl -[Runs on]-> cmdb_ci_hardware, so the
    dependent CI is the PARENT here. Both ends are checked.

    Raises requests.RequestException if the metadata cannot be read.
    """
    parent_chain = set(_get_class_ancestors(config, auth_manager, parent_class))
    child_chain = set(_get_class_ancestors(config, auth_manager, child_class))

    for side_class in dict.fromkeys((parent_class, child_class)):
        ok, body = _call_api(
            config,
            auth_manager,
            "GET",
            f"/api/now/cmdb/meta/{side_class}",
            "Reading class metadata for dependency check",
        )
        if not ok:
            raise requests.RequestException(body)
        rule = (body.get("result", {}) or {}).get("identification_rules") or {}
        if str(rule.get("is_independent")).lower() != "false":
            continue
        for dep in rule.get("depends_on", []) or []:
            if (
                dep.get("relation_type") == type_sys_id
                and dep.get("parent") in parent_chain
                and dep.get("child") in child_chain
            ):
                return (
                    f"the identification rule '{rule.get('name')}' of class '{side_class}' "
                    f"depends on {dep.get('parent')} -> {dep.get('child')} with this "
                    "relationship type"
                )
    return None


class DeleteCmdbCiRelationParams(BaseModel):
    """Parameters for deleting one relationship of a CI."""

    class_name: str = Field(..., description="CMDB class of the CI, e.g. 'cmdb_ci_win_server'.")
    sys_id: str = Field(..., description="sys_id of the CI (parent or child of the relationship)")
    rel_sys_id: str = Field(
        ..., description="sys_id of the relationship (cmdb_rel_ci), see get_cmdb_ci_relations"
    )
    allow_dependent: bool = Field(
        False,
        description=(
            "Set true only after checking the impact: deletes the relationship even if it is a "
            "DEPENDENT relationship that the IRE uses to identify a CI (e.g. an application "
            "'Runs on' a server, per the class's identification rule)."
        ),
    )


def delete_cmdb_ci_relation(
    config: ServerConfig,
    auth_manager: AuthManager,
    params: DeleteCmdbCiRelationParams,
) -> Dict[str, Any]:
    """
    Delete one relationship of a CI.

    Uses ``DELETE /api/now/cmdb/instance/{className}/{sys_id}/relation/{rel_sys_id}``.
    Dependent relationships are used by the IRE for identification and should
    not be deleted directly; this tool therefore refuses to delete a
    relationship that matches a ``depends_on`` entry of the parent's or the
    child's identification rule (CMDB Meta API) unless ``allow_dependent`` is
    set. If that check cannot be performed, it refuses as well.
    """
    for label, value in (("sys_id", params.sys_id), ("rel_sys_id", params.rel_sys_id)):
        if not _is_sys_id(value):
            return {"success": False, "message": f"{label} '{value}' is not a valid sys_id."}
    table_error = _validate_cmdb_table(config, auth_manager, params.class_name)
    if table_error:
        return {"success": False, "message": table_error}

    ok, body = _call_api(
        config,
        auth_manager,
        "GET",
        f"/api/now/table/cmdb_rel_ci/{params.rel_sys_id}",
        "Reading relationship",
        params={
            "sysparm_fields": "parent,child,type,parent.sys_class_name,child.sys_class_name",
            "sysparm_display_value": "all",
            "sysparm_exclude_reference_link": "true",
        },
    )
    if not ok:
        return {"success": False, "message": body}
    rel = body.get("result", {}) or {}
    parent_id = _ref_value(rel.get("parent"))
    child_id = _ref_value(rel.get("child"))
    if params.sys_id not in (parent_id, child_id):
        return {
            "success": False,
            "message": f"Relationship {params.rel_sys_id} does not belong to CI {params.sys_id}.",
        }

    relation_info = {
        "rel_sys_id": params.rel_sys_id,
        "parent": _ref_display(rel.get("parent")),
        "child": _ref_display(rel.get("child")),
        "type": _ref_display(rel.get("type")),
    }

    if not params.allow_dependent:
        parent_class = _ref_value(rel.get("parent.sys_class_name"))
        child_class = _ref_value(rel.get("child.sys_class_name"))
        type_sys_id = _ref_value(rel.get("type"))
        try:
            if not (parent_class and child_class and type_sys_id):
                raise requests.RequestException("parent/child class or relationship type unknown")
            reason = _dependency_reason(config, auth_manager, parent_class, child_class, type_sys_id)
        except requests.RequestException as e:
            return {
                "success": False,
                "message": (
                    f"Could not verify whether this is a dependent relationship ({e}). "
                    "Not deleted. Re-run with allow_dependent=true if you are sure."
                ),
                "relation": relation_info,
            }
        if reason:
            return {
                "success": False,
                "message": (
                    f"Not deleted: this is a dependent relationship ({reason}). The IRE uses it "
                    "to identify the dependent CI, so it should not be deleted directly. Re-run "
                    "with allow_dependent=true only if you are sure."
                ),
                "relation": relation_info,
            }

    ok, body = _call_api(
        config,
        auth_manager,
        "DELETE",
        f"/api/now/cmdb/instance/{params.class_name}/{params.sys_id}/relation/{params.rel_sys_id}",
        "Deleting CI relationship",
        role_hint="Requires the 'itil' role.",
    )
    if not ok:
        return {"success": False, "message": body}
    return {"success": True, "message": "Relationship deleted", "relation": relation_info}


# ---------------------------------------------------------------------------
# Class metadata (CMDB Meta API)
# ---------------------------------------------------------------------------


class GetCmdbClassMetaParams(BaseModel):
    """Parameters for reading CMDB class metadata."""

    class_name: str = Field(..., description="CMDB class, e.g. 'cmdb_ci_linux_server'.")
    include_attributes: bool = Field(
        False, description="Also return the full attribute (field) list of the class (can be large)."
    )
    include_details: bool = Field(
        False,
        description=(
            "Also return child classes, related-entry rules and relationship rules (can be "
            "large; by default only counts are returned)."
        ),
    )


def _dedupe(rows: List[Any]) -> List[Any]:
    """Remove exact duplicates (the Meta API repeats relationship rules) keeping order."""
    seen = set()
    unique = []
    for row in rows:
        key = repr(sorted(row.items())) if isinstance(row, dict) else repr(row)
        if key not in seen:
            seen.add(key)
            unique.append(row)
    return unique


def get_cmdb_class_meta(
    config: ServerConfig,
    auth_manager: AuthManager,
    params: GetCmdbClassMetaParams,
) -> Dict[str, Any]:
    """
    Read the metadata of a CMDB class: parent, child classes, identification
    rules and relationship rules (``GET /api/now/cmdb/meta/{className}``,
    role ``itil``). Useful before building an IRE payload.
    """
    table_error = _validate_cmdb_table(config, auth_manager, params.class_name)
    if table_error:
        return {"success": False, "message": table_error}

    ok, body = _call_api(
        config,
        auth_manager,
        "GET",
        f"/api/now/cmdb/meta/{params.class_name}",
        "Reading CMDB class metadata",
        role_hint="Requires the 'itil' role.",
    )
    if not ok:
        return {"success": False, "message": body}

    result = body.get("result", {}) or {}
    attributes = result.get("attributes", []) or []
    children = result.get("children", []) or []
    rule = result.get("identification_rules") or {}
    related_rules = rule.get("related_rules", []) or []
    relationship_rules = _dedupe(result.get("relationship_rules", []) or [])

    identification: Dict[str, Any] = {
        "name": rule.get("name"),
        "applies_to": rule.get("applies_to"),
        "is_independent": rule.get("is_independent"),
        "active": rule.get("active"),
        "identifiers": [
            {k: e.get(k) for k in ("order", "attributes", "table", "condition", "allow_null_attribute", "active")}
            for e in rule.get("identifiers", []) or []
        ],
        "depends_on": rule.get("depends_on", []) or [],
        "related_rule_count": len(related_rules),
    }
    meta: Dict[str, Any] = {
        "name": result.get("name"),
        "label": result.get("label"),
        "parent": result.get("parent"),
        "is_extendable": result.get("is_extendable"),
        "child_class_count": len(children),
        "identification_rule": identification,
        "relationship_rule_count": len(relationship_rules),
        "attribute_count": len(attributes),
    }
    if params.include_details:
        meta["children"] = children
        identification["related_rules"] = related_rules
        meta["relationship_rules"] = relationship_rules
    if params.include_attributes:
        meta["attributes"] = attributes
    return {
        "success": True,
        "message": f"Metadata for {result.get('label') or params.class_name}",
        "class_meta": meta,
    }


# ---------------------------------------------------------------------------
# Identification and Reconciliation API (commit / simulate)
# ---------------------------------------------------------------------------


class IdentifyReconcileCisParams(BaseModel):
    """Parameters for sending CI payloads through the IRE."""

    items: List[Dict[str, Any]] = Field(
        ...,
        description=(
            "IRE items, e.g. [{'className': 'cmdb_ci_linux_server', 'values': {'name': 'web01', "
            "'serial_number': 'ABC123'}}]. Optional per item: internal_id, lookup, related, "
            "settings, sys_object_source_info. Reference fields as sys_id."
        ),
    )
    data_source: str = Field(
        ...,
        description=(
            "sysparm_data_source: a cmdb_ci.discovery_source choice value, e.g. 'ServiceNow'. "
            "Required here: without it the API puts the payload into the incomplete payloads table."
        ),
    )
    relations: Optional[List[Dict[str, Any]]] = Field(
        None,
        description=(
            "Optional relations, e.g. [{'parent': 0, 'child': 1, 'type': 'Runs on::Runs'}] "
            "(indices into items) or with parent_id/child_id = internal_id."
        ),
    )
    reference_items: Optional[List[Dict[str, Any]]] = Field(
        None, description="Optional referenceItems (referenced, referencedBy, referenceField)."
    )
    simulate: bool = Field(
        False,
        description="True: only simulate (nothing is committed). Recommended before a real commit.",
    )
    enhanced: bool = Field(
        False,
        description="Use the Enhanced IRE endpoint (partial payloads, deduplication, summary).",
    )
    options: Optional[str] = Field(
        None,
        description=(
            "Enhanced IRE options (only with enhanced=true), e.g. "
            "'partial_payloads:false,generate_summary:true'. Note: while partial_payloads is "
            "on (default), partial_commits and deduplicate_payloads are always on."
        ),
    )


def _ire_item_summary(item: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "class_name": item.get("className"),
        "operation": item.get("operation"),
        "sys_id": item.get("sysId"),
        "identification_attempts": item.get("identificationAttempts", []),
        "errors": item.get("errors", []),
        "warnings": item.get("warnings", []),
        "info": item.get("info"),
    }


def identify_reconcile_cis(
    config: ServerConfig,
    auth_manager: AuthManager,
    params: IdentifyReconcileCisParams,
) -> Dict[str, Any]:
    """
    Create or update CIs through the Identification and Reconciliation Engine
    (``POST /api/now/identifyreconcile`` or ``/enhanced``; with
    ``simulate=true`` ``/query`` or ``/queryEnhanced``). Role ``itil`` or
    ``asset``. The IRE avoids duplicates and only applies attributes from
    authorized sources, so it is preferred over direct CMDB writes.
    """
    if not params.items:
        return {"success": False, "message": "No items provided."}
    if params.options and not params.enhanced:
        return {"success": False, "message": "options can only be used with enhanced=true."}

    for index, item in enumerate(params.items):
        class_name = item.get("className") if isinstance(item, dict) else None
        if not class_name:
            return {"success": False, "message": f"items[{index}] has no className."}
        table_error = _validate_cmdb_table(config, auth_manager, class_name)
        if table_error:
            return {"success": False, "message": f"items[{index}]: {table_error}"}

    source_error = _validate_source(config, auth_manager, params.data_source)
    if source_error:
        return {"success": False, "message": source_error}

    endpoint = {
        (False, False): "",
        (False, True): "/enhanced",
        (True, False): "/query",
        (True, True): "/queryEnhanced",
    }[(params.simulate, params.enhanced)]

    payload: Dict[str, Any] = {"items": params.items}
    if params.relations:
        payload["relations"] = params.relations
    if params.reference_items:
        payload["referenceItems"] = params.reference_items

    query: Dict[str, Any] = {"sysparm_data_source": params.data_source}
    if params.options:
        query["options"] = params.options

    ok, body = _call_api(
        config,
        auth_manager,
        "POST",
        f"/api/now/identifyreconcile{endpoint}",
        "Simulating IRE payload" if params.simulate else "Committing IRE payload",
        params=query,
        json=payload,
        role_hint="Requires the 'itil' or 'asset' role.",
    )
    if not ok:
        return {"success": False, "message": body}

    result = body.get("result", {}) or {}
    items = [_ire_item_summary(i) for i in result.get("items", []) or []]
    operations = ", ".join(f"{i['class_name']}: {i['operation']}" for i in items) or "no items"
    has_error = bool(result.get("hasError"))

    return {
        "success": not has_error,
        "simulated": params.simulate,
        "message": (
            f"{'Simulated' if params.simulate else 'Committed'} via IRE "
            f"({operations}){' with errors' if has_error else ''}"
        ),
        "items": items,
        "relations": result.get("relations", []),
        "additional_committed_items": result.get("additionalCommittedItems", []),
        "has_error": has_error,
        "has_warning": bool(result.get("hasWarning")),
        "summary": result.get("summary"),
    }


# ---------------------------------------------------------------------------
# IRE partial / incomplete payloads (read-only, Table API)
# ---------------------------------------------------------------------------

_KEEP_SYS_FIELDS = {"sys_id", "sys_created_on", "sys_updated_on"}


def _list_ire_payload_table(
    config: ServerConfig,
    auth_manager: AuthManager,
    table: str,
    limit: int,
    offset: int,
    query: Optional[str],
    max_field_chars: int,
) -> Dict[str, Any]:
    filters = [query] if query else []
    filters.append("ORDERBYDESCsys_created_on")
    ok, body = _call_api(
        config,
        auth_manager,
        "GET",
        f"/api/now/table/{table}",
        f"Reading {table}",
        params={
            "sysparm_query": "^".join(filters),
            "sysparm_limit": max(1, min(limit, 100)),
            "sysparm_offset": offset,
            "sysparm_display_value": "true",
            "sysparm_exclude_reference_link": "true",
        },
    )
    if not ok:
        return {"success": False, "message": body, "records": []}

    records = []
    truncated = 0
    for row in body.get("result", []) or []:
        clean = {}
        for key, value in row.items():
            if key.startswith("sys_") and key not in _KEEP_SYS_FIELDS:
                continue
            if max_field_chars > 0 and isinstance(value, str) and len(value) > max_field_chars:
                value = value[:max_field_chars] + f"... [truncated, {len(value)} chars]"
                truncated += 1
            clean[key] = value
        records.append(clean)

    message = f"Found {len(records)} record(s) in {table}"
    if truncated:
        message += f" ({truncated} value(s) truncated, raise max_field_chars to see more)"
    return {"success": True, "message": message, "table": table, "records": records}


class ListIrePayloadsParams(BaseModel):
    """Parameters for listing IRE partial or incomplete payloads."""

    limit: int = Field(10, description="Maximum number of records (1-100)")
    offset: int = Field(0, description="Offset for pagination")
    query: Optional[str] = Field(None, description="Optional encoded query to filter the records")
    max_field_chars: int = Field(
        1000, description="Truncate long values such as the JSON payload (0 = no truncation)"
    )


def list_ire_partial_payloads(
    config: ServerConfig,
    auth_manager: AuthManager,
    params: ListIrePayloadsParams,
) -> Dict[str, Any]:
    """
    List IRE partial payloads (``cmdb_ire_partial_payloads``): items that
    could not be committed yet and wait to be merged with a later matching
    payload. Partial payloads are deleted after 90 days.
    """
    return _list_ire_payload_table(
        config, auth_manager, "cmdb_ire_partial_payloads",
        params.limit, params.offset, params.query, params.max_field_chars,
    )


def list_ire_incomplete_payloads(
    config: ServerConfig,
    auth_manager: AuthManager,
    params: ListIrePayloadsParams,
) -> Dict[str, Any]:
    """
    List IRE incomplete payloads (``cmdb_ire_incomplete_payloads``): items
    that could not be identified; logged only and never processed again.
    """
    return _list_ire_payload_table(
        config, auth_manager, "cmdb_ire_incomplete_payloads",
        params.limit, params.offset, params.query, params.max_field_chars,
    )


# ---------------------------------------------------------------------------
# Discovery results per device (discovery_device_history)
# ---------------------------------------------------------------------------


class GetDiscoveryCiResultsParams(BaseModel):
    """Parameters for reading the per-device results of a Discovery run."""

    status_id: str = Field(..., description="Discovery status sys_id or number, e.g. 'DIS0010004'")
    limit: int = Field(100, description="Maximum number of device records (1-500)")
    only_problems: bool = Field(
        False, description="Only return devices with issues or without a CI"
    )


def get_discovery_ci_results(
    config: ServerConfig,
    auth_manager: AuthManager,
    params: GetDiscoveryCiResultsParams,
) -> Dict[str, Any]:
    """
    Show what a Discovery run did per IP address: classification, resulting
    CI, last state and number of issues (``discovery_device_history``).
    """
    try:
        status = _resolve_record(config, auth_manager, "discovery_status", params.status_id, ["number"])
    except requests.RequestException as e:
        return {"success": False, "message": f"Failed to read Discovery status: {str(e)}"}
    if not status:
        return {"success": False, "message": f"Discovery status not found: {params.status_id}"}

    ok, body = _call_api(
        config,
        auth_manager,
        "GET",
        "/api/now/table/discovery_device_history",
        "Reading Discovery device history",
        params={
            "sysparm_query": f"status={status['sys_id']}^ORDERBYsource",
            "sysparm_fields": (
                "sys_id,source,cmdb_ci,classified_as,classification_probe,last_state,"
                "current_state,issues,scan_status,dns_name,sys_created_on"
            ),
            "sysparm_limit": max(1, min(params.limit, 500)),
            "sysparm_display_value": "true",
            "sysparm_exclude_reference_link": "true",
        },
    )
    if not ok:
        return {"success": False, "message": body}

    devices = []
    state_counts: Dict[str, int] = {}
    for row in body.get("result", []) or []:
        issues = row.get("issues") or "0"
        device = {
            "ip": row.get("source"),
            "ci": row.get("cmdb_ci") or None,
            "classified_as": row.get("classified_as") or None,
            "classification_probe": row.get("classification_probe") or None,
            "last_state": row.get("last_state") or None,
            "current_state": row.get("current_state") or None,
            "issues": issues,
            "scan_status": row.get("scan_status") or None,
            "dns_name": row.get("dns_name") or None,
        }
        state = device["last_state"] or "unknown"
        state_counts[state] = state_counts.get(state, 0) + 1
        if params.only_problems and issues in ("0", "") and device["ci"]:
            continue
        devices.append(device)

    return {
        "success": True,
        "message": f"Discovery {status.get('number')}: {sum(state_counts.values())} device(s)",
        "discovery_status": {
            "sys_id": status.get("sys_id"),
            "number": status.get("number"),
            "state": status.get("state"),
        },
        "last_state_counts": state_counts,
        "devices": devices,
    }
