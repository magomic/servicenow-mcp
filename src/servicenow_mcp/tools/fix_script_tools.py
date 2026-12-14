"""
Fix script tools for the ServiceNow MCP server (``sys_script_fix``): list, get,
create, update and delete.

A fix script only runs when someone starts it (Run Fix Script, or on install
of an application or update set if it is part of it), so creating and
editing does not execute anything. Changes are captured in the current
update set of the API user. Deleting is not undoable and requires confirm=true.
"""

import logging
from typing import Any, Dict, Optional

from pydantic import BaseModel, Field

from servicenow_mcp.auth.auth_manager import AuthManager
from servicenow_mcp.tools.cmdb_api_tools import _call_api
from servicenow_mcp.tools.platform_api_tools import _lookup_sys_id
from servicenow_mcp.tools.schema_tools import _EXTRA, _body, _exists, _fail, _list, _write
from servicenow_mcp.utils.config import ServerConfig

logger = logging.getLogger(__name__)

_ROLE_HINT = "Fix scripts require the role admin."
_LIST_FIELDS = ["sys_id", "name", "description", "before", "unloadable", "record_for_rollback", "sys_scope",
                "sys_updated_on"]
_MAPPING = {
    "name": "name",
    "description": "description",
    "script": "script",
    "record_for_rollback": "record_for_rollback",
    "before": "before",
    "unloadable": "unloadable",
}


def _resolve(config, auth_manager, fix_script: str):
    return _lookup_sys_id(config, auth_manager, "sys_script_fix", "name", fix_script)


class ListFixScriptsParams(BaseModel):
    """Parameters for listing fix scripts."""

    name: Optional[str] = Field(None, description="Filter: name contains this text")
    script_contains: Optional[str] = Field(None, description="Filter: script contains this text")
    scope: Optional[str] = Field(None, description="Filter: application scope name, e.g. 'global' or 'x_acme_app'")
    query: Optional[str] = Field(None, description="Additional encoded query on sys_script_fix")
    limit: int = Field(50, ge=1, le=500, description="Maximum number of fix scripts")
    offset: int = Field(0, ge=0, description="Offset for pagination")


def list_fix_scripts(config: ServerConfig, auth_manager: AuthManager, params: ListFixScriptsParams) -> Dict[str, Any]:
    """List fix scripts without their script body, newest change first."""
    parts = []
    if params.name:
        parts.append(f"nameLIKE{params.name}")
    if params.script_contains:
        parts.append(f"scriptLIKE{params.script_contains}")
    if params.scope:
        parts.append(f"sys_scope.scope={params.scope}")
    if params.query:
        parts.append(params.query)
    ok, rows = _list(config, auth_manager, "sys_script_fix", parts, _LIST_FIELDS, params.limit, params.offset,
                     "Listing fix scripts", _ROLE_HINT, "ORDERBYDESCsys_updated_on")
    if not ok:
        return _fail(rows)
    return {"success": True, "message": f"Found {len(rows)} fix scripts", "count": len(rows), "fix_scripts": rows}


class GetFixScriptParams(BaseModel):
    """Parameters for reading one fix script."""

    fix_script: str = Field(..., description="sys_id or exact name of the fix script")


def get_fix_script(config: ServerConfig, auth_manager: AuthManager, params: GetFixScriptParams) -> Dict[str, Any]:
    """One fix script incl. its script."""
    fix_id, error = _resolve(config, auth_manager, params.fix_script)
    if error:
        return _fail(error)
    ok, rows = _list(config, auth_manager, "sys_script_fix", [f"sys_id={fix_id}"], _LIST_FIELDS + ["script"], 1, 0,
                     "Reading fix script", _ROLE_HINT)
    if not ok:
        return _fail(rows)
    if not rows:
        return _fail(f"No fix script with sys_id {fix_id}.")
    return {"success": True, "message": f"Fix script {rows[0].get('name')}", "fix_script": rows[0]}


class CreateFixScriptParams(BaseModel):
    """Parameters for creating a fix script."""

    name: str = Field(..., description="Name of the fix script (must be unique)")
    script: str = Field(..., description="Server-side JavaScript. Creating does not run it.")
    description: Optional[str] = Field(None, description="Description")
    record_for_rollback: bool = Field(True, description="Record changes so a run can be rolled back")
    before: Optional[bool] = Field(None, description="Run before other application files on install")
    unloadable: Optional[bool] = Field(None, description="Unloadable flag")
    extra_fields: Optional[Dict[str, Any]] = _EXTRA


def create_fix_script(
    config: ServerConfig, auth_manager: AuthManager, params: CreateFixScriptParams
) -> Dict[str, Any]:
    """Create a fix script (it is not executed)."""
    existing, error = _exists(config, auth_manager, "sys_script_fix", f"name={params.name}")
    if error:
        return _fail(error)
    if existing:
        return _fail(f"A fix script named '{params.name}' already exists ({existing}).")
    ok, record = _write(config, auth_manager, "sys_script_fix", _body(params, _MAPPING, params.extra_fields),
                        "Creating fix script", role_hint=_ROLE_HINT)
    if not ok:
        return _fail(record)
    record.pop("script", None)
    return {"success": True, "message": f"Created fix script {record.get('name')} (not executed)", "fix_script": record}


class UpdateFixScriptParams(BaseModel):
    """Parameters for updating a fix script."""

    fix_script: str = Field(..., description="sys_id or exact name of the fix script")
    name: Optional[str] = Field(None, description="New name")
    script: Optional[str] = Field(None, description="New script (replaces the whole script)")
    description: Optional[str] = Field(None, description="New description")
    record_for_rollback: Optional[bool] = Field(None, description="Record changes so a run can be rolled back")
    before: Optional[bool] = Field(None, description="Run before other application files on install")
    unloadable: Optional[bool] = Field(None, description="Unloadable flag")
    extra_fields: Optional[Dict[str, Any]] = _EXTRA


def update_fix_script(
    config: ServerConfig, auth_manager: AuthManager, params: UpdateFixScriptParams
) -> Dict[str, Any]:
    """Update fields of a fix script (it is not executed)."""
    body = _body(params, _MAPPING, params.extra_fields)
    if not body:
        return _fail("Nothing to update.")
    fix_id, error = _resolve(config, auth_manager, params.fix_script)
    if error:
        return _fail(error)
    ok, record = _write(config, auth_manager, "sys_script_fix", body, "Updating fix script", sys_id=fix_id,
                        role_hint=_ROLE_HINT)
    if not ok:
        return _fail(record)
    record.pop("script", None)
    return {"success": True, "message": f"Updated fix script: {', '.join(sorted(body))}", "fix_script": record}


class DeleteFixScriptParams(BaseModel):
    """Parameters for deleting a fix script."""

    fix_script: str = Field(..., description="sys_id or exact name of the fix script")
    confirm: bool = Field(False, description="Must be true to delete. Deleting cannot be undone.")


def delete_fix_script(
    config: ServerConfig, auth_manager: AuthManager, params: DeleteFixScriptParams
) -> Dict[str, Any]:
    """Delete a fix script. Requires confirm=true."""
    fix_id, error = _resolve(config, auth_manager, params.fix_script)
    if error:
        return _fail(error)
    if not params.confirm:
        return _fail(f"Not deleted: confirm must be true. Fix script {fix_id} would be deleted permanently.")
    ok, body = _call_api(config, auth_manager, "DELETE", f"/api/now/table/sys_script_fix/{fix_id}",
                         "Deleting fix script", role_hint=_ROLE_HINT)
    if not ok:
        return _fail(body)
    return {"success": True, "message": "Deleted fix script", "deleted_sys_id": fix_id}
