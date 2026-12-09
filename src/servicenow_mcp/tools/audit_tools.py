"""
Audit tool for the ServiceNow MCP server: read-only access to ``sys_audit``.

``sys_audit`` holds one row per changed field: table, document key, field,
user, old and new value. Reference values are stored as sys_ids and date
values in UTC. Writing or deleting audit rows is deliberately not offered.

Notes (Platform Security docs, Australia/Brazil):
- Read access: role audit_viewer (or admin). The table can be a protected
  table, then even admins need the granted log roles.
- Inserts are only audited with ``glide.sys.audit_inserts`` = true; the docs
  contradict each other on the default.
- Not audited, among others: sys_* fields (except sys_class_name and
  sys_domain_id), ``no_audit`` fields, encrypted fields, import sets, upgrades,
  update sets, display value changes of referenced records.
- ``sys_audit`` is a very large table. The tool therefore always filters by
  table and requires either a record or a start time.
"""

import logging
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field

from servicenow_mcp.auth.auth_manager import AuthManager
from servicenow_mcp.tools.cmdb_api_tools import _call_api
from servicenow_mcp.tools.itom_tools import _is_sys_id
from servicenow_mcp.utils.config import ServerConfig

logger = logging.getLogger(__name__)

_ROLE_HINT = (
    "Reading sys_audit requires the role audit_viewer (or admin); if sys_audit is a protected table, "
    "the corresponding log role is needed as well."
)
_FIELDS = "sys_id,tablename,documentkey,fieldname,oldvalue,newvalue,user,reason,record_checkpoint,sys_created_on"


class GetAuditHistoryParams(BaseModel):
    """Parameters for reading audit entries."""

    table: str = Field(..., description="Audited table (sys_audit.tablename), e.g. 'incident' or 'cmdb_ci_win_server'")
    record: Optional[str] = Field(None, description="sys_id of the record, or its number (looked up in 'table')")
    fields: Optional[List[str]] = Field(None, description="Only changes of these fields, e.g. ['state', 'assigned_to']")
    user: Optional[str] = Field(None, description="Only changes by this user (user_name as stored in sys_audit.user)")
    since: Optional[str] = Field(None, description="Changes at or after this time, 'YYYY-MM-DD HH:MM:SS' in UTC")
    until: Optional[str] = Field(None, description="Changes before this time, 'YYYY-MM-DD HH:MM:SS' in UTC")
    include_deletions: bool = Field(True, description="Include DELETED markers (fieldname 'DELETED')")
    group_by_change: bool = Field(
        True, description="Group field changes of the same update (same record, user, time) into one entry"
    )
    query: Optional[str] = Field(None, description="Additional encoded query on sys_audit")
    limit: int = Field(100, ge=1, le=1000, description="Maximum number of audit rows (field changes)")
    offset: int = Field(0, ge=0, description="Offset for pagination")


def _resolve_record(config, auth_manager, table: str, record: str):
    if _is_sys_id(record):
        return record, None
    ok, body = _call_api(
        config, auth_manager, "GET", f"/api/now/table/{table}", "Looking up record",
        params={"sysparm_query": f"number={record}", "sysparm_fields": "sys_id", "sysparm_limit": 2},
    )
    if not ok:
        return None, body
    rows = body.get("result") or []
    if len(rows) != 1:
        return None, f"No unique record with number '{record}' in {table}; pass the sys_id."
    return rows[0]["sys_id"], None


def _group(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    groups: Dict[tuple, Dict[str, Any]] = {}
    for row in rows:
        key = (row.get("documentkey"), row.get("user"), row.get("sys_created_on"), row.get("record_checkpoint"))
        entry = groups.get(key)
        if entry is None:
            entry = groups[key] = {
                "time_utc": row.get("sys_created_on"),
                "user": row.get("user"),
                "record": row.get("documentkey"),
                "update": row.get("record_checkpoint"),
                "reason": row.get("reason") or None,
                "changes": [],
            }
        entry["changes"].append({"field": row.get("fieldname"), "old": row.get("oldvalue"), "new": row.get("newvalue")})
    return [{k: v for k, v in e.items() if v is not None} for e in groups.values()]


def get_audit_history(
    config: ServerConfig, auth_manager: AuthManager, params: GetAuditHistoryParams
) -> Dict[str, Any]:
    """
    Read field changes from ``sys_audit`` for a record or a time window, newest
    first. Reference values are sys_ids, times are UTC.
    """
    if not params.record and not params.since:
        return {
            "success": False,
            "message": "sys_audit is very large: give record or since (UTC) to limit the query.",
        }
    parts = [f"tablename={params.table}"]
    if params.record:
        sys_id, error = _resolve_record(config, auth_manager, params.table, params.record)
        if error:
            return {"success": False, "message": error}
        parts.append(f"documentkey={sys_id}")
    if params.fields:
        parts.append("fieldnameIN" + ",".join(params.fields))
    if params.user:
        parts.append(f"user={params.user}")
    if params.since:
        parts.append(f"sys_created_on>={params.since}")
    if params.until:
        parts.append(f"sys_created_on<{params.until}")
    if not params.include_deletions:
        parts.append("fieldname!=DELETED")
    if params.query:
        parts.append(params.query)
    parts.append("ORDERBYDESCsys_created_on")

    ok, body = _call_api(
        config, auth_manager, "GET", "/api/now/table/sys_audit", "Reading audit history",
        params={"sysparm_query": "^".join(parts), "sysparm_fields": _FIELDS,
                "sysparm_limit": params.limit, "sysparm_offset": params.offset},
        role_hint=_ROLE_HINT,
    )
    if not ok:
        return {"success": False, "message": body, "entries": []}
    rows = body.get("result") or []
    entries = _group(rows) if params.group_by_change else rows
    message = f"{len(rows)} field changes" + (f" in {len(entries)} updates" if params.group_by_change else "")
    if not rows:
        message += " (the table or fields may not be audited; inserts are only audited with glide.sys.audit_inserts)"
    if len(rows) == params.limit:
        message += f"; limit reached, use offset={params.offset + params.limit} for more"
    return {"success": True, "message": message, "entries": entries}
