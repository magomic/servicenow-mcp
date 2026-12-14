"""
Read tool for customer updates (``sys_update_xml``).

Every captured change of an application file is a row in ``sys_update_xml``:
update name (e.g. ``sys_script_fix_<sys_id>``), type, target name, action
(INSERT_OR_UPDATE or DELETE), update set and the XML payload. Read-only:
moving or editing updates belongs in the update set UI or a reviewed script.
"""

import logging
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field

from servicenow_mcp.auth.auth_manager import AuthManager
from servicenow_mcp.tools.cmdb_api_tools import _call_api
from servicenow_mcp.tools.platform_api_tools import _lookup_sys_id
from servicenow_mcp.tools.schema_tools import _clean
from servicenow_mcp.utils.config import ServerConfig

logger = logging.getLogger(__name__)

_ROLE_HINT = "Reading sys_update_xml requires the role admin."
_FIELDS = [
    "sys_id", "name", "type", "target_name", "action", "table", "update_set", "application", "comments",
    "sys_created_on", "sys_updated_on", "sys_updated_by",
]
_KEEP_SYS = ("sys_id", "sys_created_on", "sys_updated_on", "sys_updated_by")


class ListUpdateXmlParams(BaseModel):
    """Parameters for reading customer updates."""

    update_set: Optional[str] = Field(
        None, description="Update set (sys_id or exact name; names like 'Default' exist per scope, then pass the sys_id)"
    )
    name: Optional[str] = Field(None, description="Exact update name, e.g. 'sys_script_fix_<sys_id>'")
    target_name: Optional[str] = Field(None, description="Filter: target name (display name of the record) contains")
    type: Optional[str] = Field(None, description="Filter: type, e.g. 'Business Rule', 'Fix Script', 'Access Control'")
    table: Optional[str] = Field(None, description="Filter: table of the changed record, e.g. 'sys_script'")
    action: Optional[str] = Field(None, description="Filter: 'INSERT_OR_UPDATE' or 'DELETE'")
    updated_by: Optional[str] = Field(None, description="Filter: user name of the last change")
    since: Optional[str] = Field(None, description="Changed at or after 'YYYY-MM-DD HH:MM:SS' (UTC)")
    query: Optional[str] = Field(None, description="Additional encoded query on sys_update_xml")
    include_payload: bool = Field(False, description="Include the XML payload")
    max_payload_chars: int = Field(2000, ge=0, description="Truncate the payload to this length (0 = no limit)")
    limit: int = Field(50, ge=1, le=500, description="Maximum number of updates")
    offset: int = Field(0, ge=0, description="Offset for pagination")


def list_update_xml(config: ServerConfig, auth_manager: AuthManager, params: ListUpdateXmlParams) -> Dict[str, Any]:
    """Customer updates (``sys_update_xml``), newest first."""
    parts: List[str] = []
    if params.update_set:
        set_id, error = _lookup_sys_id(config, auth_manager, "sys_update_set", "name", params.update_set)
        if error:
            return {"success": False, "message": error}
        parts.append(f"update_set={set_id}")
    if params.name:
        parts.append(f"name={params.name}")
    if params.target_name:
        parts.append(f"target_nameLIKE{params.target_name}")
    if params.type:
        parts.append(f"type={params.type}")
    if params.table:
        parts.append(f"table={params.table}")
    if params.action:
        parts.append(f"action={params.action}")
    if params.updated_by:
        parts.append(f"sys_updated_by={params.updated_by}")
    if params.since:
        parts.append(f"sys_updated_on>={params.since}")
    if params.query:
        parts.append(params.query)
    parts.append("ORDERBYDESCsys_updated_on")

    fields = _FIELDS + (["payload"] if params.include_payload else [])
    ok, body = _call_api(
        config, auth_manager, "GET", "/api/now/table/sys_update_xml", "Reading customer updates",
        params={
            "sysparm_query": "^".join(parts),
            "sysparm_fields": ",".join(fields),
            "sysparm_display_value": "true",
            "sysparm_exclude_reference_link": "true",
            "sysparm_limit": params.limit,
            "sysparm_offset": params.offset,
        },
        role_hint=_ROLE_HINT,
    )
    if not ok:
        return {"success": False, "message": body}
    rows = [_clean(r, keep_sys=_KEEP_SYS) for r in body.get("result") or []]
    if params.include_payload and params.max_payload_chars:
        for row in rows:
            payload = row.get("payload")
            if isinstance(payload, str) and len(payload) > params.max_payload_chars:
                row["payload"] = payload[: params.max_payload_chars] + f"... [truncated, {len(payload)} chars]"
    return {"success": True, "message": f"Found {len(rows)} customer updates", "count": len(rows), "updates": rows}
