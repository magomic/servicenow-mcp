"""
Service Catalog ordering tools (``/api/sn_sc/servicecatalog``) for the ServiceNow MCP server.

Orders catalog items directly (``order_now``), submits record producers and
reads item details incl. variables. The request is placed as the API user.

Notes from the API reference (Brazil):
- Who may be "requested for" is controlled by ``glide.sc.req_for.roles`` and
  ``glide.sc.req_for.roles.default``.
- All mandatory variables must be supplied.
"""

import logging
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field

from servicenow_mcp.auth.auth_manager import AuthManager
from servicenow_mcp.tools.cmdb_api_tools import _call_api
from servicenow_mcp.tools.platform_api_tools import _lookup_sys_id
from servicenow_mcp.utils.config import ServerConfig

logger = logging.getLogger(__name__)

_BASE = "/api/sn_sc/servicecatalog"


def _result(body: Any) -> Any:
    return body.get("result", body) if isinstance(body, dict) else body


def _item_id(config: ServerConfig, auth_manager: AuthManager, item: str):
    return _lookup_sys_id(config, auth_manager, "sc_cat_item", "name", item)


def _variable_summary(var: Dict[str, Any]) -> Dict[str, Any]:
    summary = {
        "name": var.get("name"),
        "label": var.get("label"),
        "type": var.get("friendly_type") or var.get("type"),
        "mandatory": bool(var.get("mandatory")),
        "default": var.get("value") or None,
        "read_only": bool(var.get("read_only")) or None,
    }
    choices = var.get("choices")
    if choices:
        summary["choices"] = [{"value": c.get("value"), "label": c.get("label")} for c in choices]
    if var.get("reference"):
        summary["reference_table"] = var.get("reference")
    return {k: v for k, v in summary.items() if v not in (None, [], "")}


def _flatten_variables(variables: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Variable sets nest their variables in 'children'."""
    flat: List[Dict[str, Any]] = []
    for var in variables or []:
        if var.get("children"):
            flat.extend(_flatten_variables(var["children"]))
        if var.get("name"):
            flat.append(var)
    return flat


def _fetch_item(config: ServerConfig, auth_manager: AuthManager, item_id: str):
    return _call_api(config, auth_manager, "GET", f"{_BASE}/items/{item_id}", "Reading catalog item")


class GetCatalogItemDetailsParams(BaseModel):
    """Parameters for reading a catalog item incl. variables."""

    item: str = Field(..., description="sys_id or exact name of the catalog item or record producer")
    include_scripts: bool = Field(False, description="Also return client scripts and UI policies")


def get_catalog_item_details(
    config: ServerConfig, auth_manager: AuthManager, params: GetCatalogItemDetailsParams
) -> Dict[str, Any]:
    """Catalog item with its variables (name, type, mandatory, choices) (``GET /items/{sys_id}``)."""
    item_id, error = _item_id(config, auth_manager, params.item)
    if error:
        return {"success": False, "message": error}
    ok, body = _fetch_item(config, auth_manager, item_id)
    if not ok:
        return {"success": False, "message": body}
    item = _result(body) or {}
    variables = [_variable_summary(v) for v in _flatten_variables(item.get("variables"))]
    details = {
        "sys_id": item.get("sys_id"),
        "name": item.get("name"),
        "short_description": item.get("short_description"),
        "sys_class_name": item.get("sys_class_name"),
        "price": item.get("price"),
        "recurring_price": item.get("recurring_price"),
        "categories": [c.get("title") for c in item.get("categories") or [] if isinstance(c, dict)],
        "mandatory_variables": [v["name"] for v in variables if v.get("mandatory")],
        "variables": variables,
    }
    if params.include_scripts:
        details["client_scripts"] = item.get("client_script")
        details["ui_policies"] = item.get("ui_policy")
    return {"success": True, "message": f"Catalog item {details['name']}", "item": details}


def _missing_mandatory(config: ServerConfig, auth_manager: AuthManager, item_id: str, given: Dict[str, Any]):
    """Return (missing_names, error). If the item cannot be read, skip the check."""
    ok, body = _fetch_item(config, auth_manager, item_id)
    if not ok:
        return [], None
    variables = _flatten_variables((_result(body) or {}).get("variables"))
    missing = [
        v["name"] for v in variables
        if v.get("mandatory") and not v.get("value") and given.get(v["name"]) in (None, "")
    ]
    return missing, None


class OrderCatalogItemParams(BaseModel):
    """Parameters for ordering a catalog item."""

    item: str = Field(..., description="sys_id or exact name of the catalog item")
    quantity: int = Field(1, ge=1, description="Quantity")
    variables: Optional[Dict[str, Any]] = Field(None, description="Variable values by variable name")
    requested_for: Optional[str] = Field(None, description="sys_id or user_name of the user the item is for")


def order_catalog_item(
    config: ServerConfig, auth_manager: AuthManager, params: OrderCatalogItemParams
) -> Dict[str, Any]:
    """Order a catalog item directly (``POST /items/{sys_id}/order_now``)."""
    item_id, error = _item_id(config, auth_manager, params.item)
    if error:
        return {"success": False, "message": error}
    variables = params.variables or {}
    missing, _ = _missing_mandatory(config, auth_manager, item_id, variables)
    if missing:
        return {"success": False, "message": f"Mandatory variables missing: {', '.join(missing)}"}

    body: Dict[str, Any] = {"sysparm_quantity": str(params.quantity), "variables": variables}
    if params.requested_for:
        user_id, error = _lookup_sys_id(config, auth_manager, "sys_user", "user_name", params.requested_for)
        if error:
            return {"success": False, "message": error}
        body["sysparm_requested_for"] = user_id

    ok, response = _call_api(config, auth_manager, "POST", f"{_BASE}/items/{item_id}/order_now",
                             "Ordering catalog item", json=body)
    if not ok:
        return {"success": False, "message": response}
    result = _result(response) or {}
    return {
        "success": True,
        "message": f"Ordered: request {result.get('request_number') or result.get('number')}",
        "request_number": result.get("request_number") or result.get("number"),
        "request_id": result.get("request_id") or result.get("sys_id"),
        "result": result,
    }


class SubmitRecordProducerParams(BaseModel):
    """Parameters for submitting a record producer."""

    item: str = Field(..., description="sys_id or exact name of the record producer")
    variables: Optional[Dict[str, Any]] = Field(None, description="Variable values by variable name")


def submit_record_producer(
    config: ServerConfig, auth_manager: AuthManager, params: SubmitRecordProducerParams
) -> Dict[str, Any]:
    """Submit a record producer (``POST /items/{sys_id}/submit_producer``); returns the created record."""
    item_id, error = _item_id(config, auth_manager, params.item)
    if error:
        return {"success": False, "message": error}
    variables = params.variables or {}
    missing, _ = _missing_mandatory(config, auth_manager, item_id, variables)
    if missing:
        return {"success": False, "message": f"Mandatory variables missing: {', '.join(missing)}"}

    ok, response = _call_api(config, auth_manager, "POST", f"{_BASE}/items/{item_id}/submit_producer",
                             "Submitting record producer", json={"variables": variables})
    if not ok:
        return {"success": False, "message": response}
    result = _result(response) or {}
    return {
        "success": True,
        "message": f"Created {result.get('table')} {result.get('number')}",
        "number": result.get("number"),
        "sys_id": result.get("sys_id"),
        "table": result.get("table"),
        "result": result,
    }
