"""
Application Service tools for the ServiceNow MCP server.

Wraps the SG Services REST API (``/api/sn_service_graph/sg_services/app_service``,
plugin "CMDB Application API and CLI", scope ``sn_service_graph``). It
registers, populates and controls the lifecycle of Application Services
without needing to know source tables or relationship types.

An Application Service is identified by, in this order of precedence:
``sys_id`` > ``number`` > IRE fields (e.g. name, environment, version). If a
higher-ranked key is given, the others are ignored by the platform.

Note: the legacy Application Service API is no longer supported since Rome;
this API is its replacement.

Reference: ServiceNow API Reference (Brazil), SG Services API.
"""

import logging
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field

from servicenow_mcp.auth.auth_manager import AuthManager
from servicenow_mcp.tools.cmdb_api_tools import _call_api
from servicenow_mcp.utils.config import ServerConfig

logger = logging.getLogger(__name__)

_BASE = "/api/sn_service_graph/sg_services/app_service"
_MAX_RELATIONSHIPS = 25
_ROLE_HINT = (
    "Requires the plugin 'CMDB Application API and CLI' (sn_service_graph) and an "
    "app_service role (app_service_user sees only Operational services, app_service_admin sees all)."
)


class AppServiceIdentifier(BaseModel):
    """How to identify an Application Service (precedence: sys_id > number > IRE fields)."""

    sys_id: Optional[str] = Field(None, description="sys_id in cmdb_ci_service_auto")
    number: Optional[str] = Field(None, description="Service number, e.g. 'SNSVC0001014'")
    ire_fields: Optional[Dict[str, Any]] = Field(
        None, description="IRE fields, e.g. {'name': 'Web Shop', 'environment': 'Test', 'version': '1.0'}"
    )


def _identifier_body(identifier: AppServiceIdentifier) -> Optional[Dict[str, Any]]:
    body: Dict[str, Any] = dict(identifier.ire_fields or {})
    if identifier.number:
        body["number"] = identifier.number
    if identifier.sys_id:
        body["sys_id"] = identifier.sys_id
    return body or None


def _unwrap(body: Any) -> Dict[str, Any]:
    """Scripted REST APIs usually wrap their answer in 'result'."""
    if isinstance(body, dict) and isinstance(body.get("result"), dict):
        return body["result"]
    return body if isinstance(body, dict) else {}


def _status_ok(result: Dict[str, Any]) -> bool:
    status = str(result.get("status", "")).lower()
    return status not in ("failure", "failed", "error")


class FindAppServiceParams(BaseModel):
    """Parameters for finding an Application Service."""

    service: AppServiceIdentifier = Field(..., description="Which service to find")
    include_all_fields: bool = Field(
        False, description="Return all ~150 fields of the service record instead of the key fields"
    )


# Key fields of the (large) service record returned by /find.
_KEY_FIELDS = (
    "sys_id", "number", "name", "sys_class_name", "environment", "version",
    "short_description", "operational_status", "install_status", "life_cycle_stage",
    "life_cycle_stage_status", "service_classification", "used_for",
    "busines_criticality", "owned_by", "managed_by", "support_group", "relationships",
)


def find_app_service(
    config: ServerConfig,
    auth_manager: AuthManager,
    params: FindAppServiceParams,
) -> Dict[str, Any]:
    """Find an Application Service incl. its upstream relationships (``POST /find``)."""
    body = _identifier_body(params.service)
    if not body:
        return {"success": False, "message": "Provide sys_id, number or ire_fields."}

    ok, response = _call_api(
        config, auth_manager, "POST", f"{_BASE}/find", "Finding application service",
        json=body, role_hint=_ROLE_HINT,
    )
    if not ok:
        return {"success": False, "message": response}
    result = _unwrap(response)
    service = result if params.include_all_fields else {k: result.get(k) for k in _KEY_FIELDS if k in result}
    return {
        "success": True,
        "message": f"Application service {result.get('name') or result.get('number') or result.get('sys_id')}",
        "app_service": service,
    }


class RegisterAppServiceParams(BaseModel):
    """Parameters for registering (creating) an Application Service."""

    name: str = Field(..., description="Name of the service")
    ire_fields: Optional[Dict[str, Any]] = Field(
        None, description="Further identifying fields, e.g. {'environment': 'Test', 'version': '1.0'}"
    )
    number: Optional[str] = Field(None, description="Optional service number")
    tags: Optional[List[Dict[str, str]]] = Field(
        None, description="Tags, e.g. [{'key': 'app', 'value': 'webshop'}]"
    )
    relationships: Optional[Dict[str, List[Dict[str, Any]]]] = Field(
        None,
        description=(
            "Upstream relationships by type, each entry identified by sys_id, number or IRE fields. "
            "Types per API reference: business_app, business_service_offering, parent_app_service, "
            "technical_service_offering (the doc example uses 'business_application'; keys are "
            "passed through unchanged). Max. 25 relationships in total."
        ),
    )


def register_app_service(
    config: ServerConfig,
    auth_manager: AuthManager,
    params: RegisterAppServiceParams,
) -> Dict[str, Any]:
    """
    Register an Application Service (``POST /register``). Returns status
    'Insert' or 'No action' if the service already exists.
    """
    if params.relationships:
        total = sum(len(v or []) for v in params.relationships.values())
        if total > _MAX_RELATIONSHIPS:
            return {
                "success": False,
                "message": f"{total} relationships given; the API allows at most {_MAX_RELATIONSHIPS}.",
            }

    body: Dict[str, Any] = {**(params.ire_fields or {}), "name": params.name}
    if params.number:
        body["number"] = params.number
    if params.tags:
        body["tags"] = params.tags
    if params.relationships:
        body["relationships"] = params.relationships

    ok, response = _call_api(
        config, auth_manager, "POST", f"{_BASE}/register", "Registering application service",
        json=body, role_hint=_ROLE_HINT,
    )
    if not ok:
        return {"success": False, "message": response}
    result = _unwrap(response)
    return {
        "success": _status_ok(result),
        "message": f"{result.get('status', 'Done')}: {result.get('message', '')}".strip(": "),
        "status": result.get("status"),
        "app_service": result.get("app_service"),
    }


class PopulateAppServiceParams(BaseModel):
    """Parameters for populating an Application Service with CIs."""

    service: AppServiceIdentifier = Field(..., description="Which service to populate")
    population_type: Literal[
        "cmdb_group", "service_hierarchy", "dynamic_service", "tag_list", "tag_based_service_family"
    ] = Field(..., description="Population method")
    group_id: Optional[str] = Field(None, description="CMDB group ID (for cmdb_group)")
    service_relations: Optional[List[Dict[str, str]]] = Field(
        None,
        description=(
            "Parent/child pairs of CI sys_ids (for service_hierarchy), e.g. "
            "[{'parent': '', 'child': '<entry point sys_id>'}, {'parent': '<entry point sys_id>', "
            "'child': '<server sys_id>'}]; the entry point has parent ''. Use sys_ids, not names: "
            "the API reference says 'name', but live tests showed names fail with SGERROR501."
        ),
    )
    tags: Optional[List[Dict[str, str]]] = Field(
        None, description="Tags from cmdb_key_value (for tag_list), e.g. [{'tag': 'app', 'value': 'webshop'}]"
    )
    service_candidate: Optional[str] = Field(None, description="Service candidate ID (for tag_based_service_family)")
    levels: Optional[int] = Field(
        None, description="Levels to build; default from svc.manual.convert.levels.default_value, else 3"
    )


_REQUIRED_FOR_TYPE = {
    "cmdb_group": "group_id",
    "service_hierarchy": "service_relations",
    "tag_list": "tags",
    "tag_based_service_family": "service_candidate",
}


def populate_app_service(
    config: ServerConfig,
    auth_manager: AuthManager,
    params: PopulateAppServiceParams,
) -> Dict[str, Any]:
    """Populate an Application Service with CIs (``POST /populate``)."""
    body = _identifier_body(params.service)
    if not body:
        return {"success": False, "message": "Provide sys_id, number or ire_fields of the service."}

    required = _REQUIRED_FOR_TYPE.get(params.population_type)
    if required and not getattr(params, required):
        return {"success": False, "message": f"population_type '{params.population_type}' requires {required}."}

    method: Dict[str, Any] = {"type": params.population_type}
    for field in ("group_id", "service_relations", "tags", "service_candidate", "levels"):
        value = getattr(params, field)
        if value not in (None, [], ""):
            method[field] = value
    body["population_method"] = method

    ok, response = _call_api(
        config, auth_manager, "POST", f"{_BASE}/populate", "Populating application service",
        json=body, role_hint=_ROLE_HINT,
    )
    if not ok:
        return {"success": False, "message": response}
    result = _unwrap(response)
    return {
        "success": _status_ok(result),
        "message": f"Populate ({params.population_type}): {result.get('status', 'done')}",
        "result": result,
    }


class SetAppServiceStateParams(BaseModel):
    """Parameters for changing the lifecycle state of an Application Service."""

    service: AppServiceIdentifier = Field(..., description="Which service to change")
    state: Literal["ACTIVATE", "DEACTIVATE", "RETIRE"] = Field(
        ...,
        description=(
            "ACTIVATE: Operational / In Use / Operational. DEACTIVATE: Design / Build / "
            "Non-Operational. RETIRE: End Of Life / Retired / Retired."
        ),
    )


def set_app_service_state(
    config: ServerConfig,
    auth_manager: AuthManager,
    params: SetAppServiceStateParams,
) -> Dict[str, Any]:
    """Set the lifecycle state of an Application Service (``POST /state``)."""
    body = _identifier_body(params.service)
    if not body:
        return {"success": False, "message": "Provide sys_id, number or ire_fields of the service."}
    body["state"] = params.state

    ok, response = _call_api(
        config, auth_manager, "POST", f"{_BASE}/state", "Setting application service state",
        json=body, role_hint=_ROLE_HINT,
    )
    if not ok:
        return {"success": False, "message": response}
    result = _unwrap(response)
    return {
        "success": _status_ok(result),
        "message": f"State {params.state}: {result.get('status', 'done')}",
        "result": result,
    }
