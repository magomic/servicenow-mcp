"""
Platform REST API tools for the ServiceNow MCP server.

- Aggregate API (``/api/now/stats``): counts and aggregates on any table
- Attachment API (``/api/now/attachment``): list, read, upload, rename
- User Role Inheritance API (``/api/global/user_role_inheritance``)
- System properties (Table API on ``sys_properties``)
- Knowledge Management REST API (``/api/sn_km_api/knowledge``): ranked search

Reference: ServiceNow API Reference (Brazil); sys_properties: Platform
Administration (Australia).
"""

import base64
import logging
import mimetypes
import os
from typing import Any, Dict, List, Literal, Optional, Tuple

import requests
from pydantic import BaseModel, Field

from servicenow_mcp.auth.auth_manager import AuthManager
from servicenow_mcp.tools.cmdb_api_tools import _call_api
from servicenow_mcp.tools.itom_tools import _extract_servicenow_error_detail, _is_sys_id
from servicenow_mcp.utils.config import ServerConfig
from servicenow_mcp.utils.http import request as http_request

logger = logging.getLogger(__name__)


def _lookup_sys_id(
    config: ServerConfig, auth_manager: AuthManager, table: str, field: str, value: str
) -> Tuple[Optional[str], Optional[str]]:
    """
    Return (sys_id, None) for a sys_id or a unique ``field=value`` match,
    otherwise (None, error message).
    """
    if _is_sys_id(value):
        return value, None
    ok, body = _call_api(
        config, auth_manager, "GET", f"/api/now/table/{table}", f"Looking up {table}",
        params={"sysparm_query": f"{field}={value}", "sysparm_fields": "sys_id", "sysparm_limit": 2},
    )
    if not ok:
        return None, body
    rows = body.get("result") or []
    if not rows:
        return None, f"No {table} record with {field}='{value}'."
    if len(rows) > 1:
        return None, f"Several {table} records have {field}='{value}'; pass the sys_id."
    return rows[0].get("sys_id"), None


def _csv(values: Optional[List[str]]) -> Optional[str]:
    return ",".join(values) if values else None


# --------------------------------------------------------------------------- Aggregate API


class AggregateRecordsParams(BaseModel):
    """Parameters for aggregating records of a table."""

    table: str = Field(..., description="Table, e.g. 'incident'")
    query: Optional[str] = Field(None, description="Encoded query, e.g. 'active=true'")
    count: bool = Field(True, description="Return the record count (sysparm_count)")
    group_by: Optional[List[str]] = Field(None, description="Fields to group by, e.g. ['priority']")
    avg_fields: Optional[List[str]] = Field(None, description="Fields to average")
    min_fields: Optional[List[str]] = Field(None, description="Fields for minimum")
    max_fields: Optional[List[str]] = Field(None, description="Fields for maximum")
    sum_fields: Optional[List[str]] = Field(None, description="Fields to sum")
    having: Optional[str] = Field(None, description="Filter on aggregates: 'aggregate^field^operator^value', e.g. 'count^priority^>^3'")
    order_by: Optional[str] = Field(None, description="Field or aggregate to order by, e.g. 'COUNT' or 'AVG^state'")
    display_value: Literal["true", "false", "all"] = Field(
        "true", description="Display values for reference/choice group-by fields"
    )


def aggregate_records(
    config: ServerConfig, auth_manager: AuthManager, params: AggregateRecordsParams
) -> Dict[str, Any]:
    """Count, group and aggregate records (``GET /api/now/stats/{table}``)."""
    aggregates = {
        "sysparm_avg_fields": _csv(params.avg_fields),
        "sysparm_min_fields": _csv(params.min_fields),
        "sysparm_max_fields": _csv(params.max_fields),
        "sysparm_sum_fields": _csv(params.sum_fields),
    }
    if not params.count and not any(aggregates.values()):
        # Without count and without an aggregate field the API does not aggregate at all.
        return {"success": False, "message": "Set count=true or at least one of avg/min/max/sum_fields."}

    query: Dict[str, Any] = {k: v for k, v in aggregates.items() if v}
    if params.count:
        query["sysparm_count"] = "true"
    if params.query:
        query["sysparm_query"] = params.query
    if params.group_by:
        query["sysparm_group_by"] = _csv(params.group_by)
    if params.having:
        query["sysparm_having"] = params.having
    if params.order_by:
        query["sysparm_order_by"] = params.order_by
    query["sysparm_display_value"] = params.display_value

    ok, body = _call_api(
        config, auth_manager, "GET", f"/api/now/stats/{params.table}", "Aggregating records", params=query,
    )
    if not ok:
        return {"success": False, "message": body}
    result = body.get("result")
    groups = result if isinstance(result, list) else None
    return {
        "success": True,
        "message": f"Aggregated {params.table}" + (f" into {len(groups)} groups" if groups is not None else ""),
        "result": result,
    }


# --------------------------------------------------------------------------- Attachment API

_ATTACHMENT_FIELDS = (
    "sys_id", "file_name", "content_type", "size_bytes", "table_name", "table_sys_id",
    "download_link", "sys_created_on", "sys_created_by",
)
_ATTACHMENT_ROLE_HINT = (
    "Attachments need create rights on sys_attachment and read/write rights on the target table."
)


def _attachment_summary(row: Dict[str, Any]) -> Dict[str, Any]:
    return {k: row.get(k) for k in _ATTACHMENT_FIELDS if k in row}


class ListAttachmentsParams(BaseModel):
    """Parameters for listing attachment metadata."""

    table_name: Optional[str] = Field(None, description="Only attachments of this table")
    table_sys_id: Optional[str] = Field(None, description="Only attachments of this record")
    file_name_contains: Optional[str] = Field(None, description="Only files whose name contains this text")
    query: Optional[str] = Field(None, description="Additional encoded query on sys_attachment")
    limit: int = Field(20, ge=1, le=100, description="Maximum number of attachments")
    offset: int = Field(0, ge=0, description="Offset for pagination")


def list_attachments(
    config: ServerConfig, auth_manager: AuthManager, params: ListAttachmentsParams
) -> Dict[str, Any]:
    """List attachment metadata (``GET /api/now/attachment``)."""
    parts = []
    if params.table_name:
        parts.append(f"table_name={params.table_name}")
    if params.table_sys_id:
        parts.append(f"table_sys_id={params.table_sys_id}")
    if params.file_name_contains:
        parts.append(f"file_nameLIKE{params.file_name_contains}")
    if params.query:
        parts.append(params.query)
    parts.append("ORDERBYDESCsys_created_on")
    ok, body = _call_api(
        config, auth_manager, "GET", "/api/now/attachment", "Listing attachments",
        params={"sysparm_query": "^".join(parts), "sysparm_limit": params.limit, "sysparm_offset": params.offset},
        role_hint=_ATTACHMENT_ROLE_HINT,
    )
    if not ok:
        return {"success": False, "message": body, "attachments": []}
    rows = [_attachment_summary(r) for r in body.get("result") or []]
    return {"success": True, "message": f"Found {len(rows)} attachments", "attachments": rows}


class GetAttachmentParams(BaseModel):
    """Parameters for reading one attachment."""

    sys_id: str = Field(..., description="sys_id of the attachment")
    download: bool = Field(False, description="Also fetch the file content")
    save_to: Optional[str] = Field(
        None, description="Local file path to save the content to (on the machine running the MCP server)"
    )
    max_inline_bytes: int = Field(
        1_000_000, ge=0, description="Return content inline only up to this size (text as text, binary as base64)"
    )


def _is_text(content_type: str) -> bool:
    ct = (content_type or "").lower()
    return ct.startswith("text/") or any(t in ct for t in ("json", "xml", "javascript", "csv", "yaml"))


def get_attachment(
    config: ServerConfig, auth_manager: AuthManager, params: GetAttachmentParams
) -> Dict[str, Any]:
    """Read attachment metadata and optionally its content (``GET /attachment/{sys_id}[/file]``)."""
    ok, body = _call_api(
        config, auth_manager, "GET", f"/api/now/attachment/{params.sys_id}", "Reading attachment",
        role_hint=_ATTACHMENT_ROLE_HINT,
    )
    if not ok:
        return {"success": False, "message": body}
    meta = _attachment_summary(body.get("result") or {})
    result: Dict[str, Any] = {"success": True, "message": f"Attachment {meta.get('file_name')}", "attachment": meta}
    if not params.download and not params.save_to:
        return result

    url = f"{config.instance_url.rstrip('/')}/api/now/attachment/{params.sys_id}/file"
    try:
        response = http_request(
            auth_manager, "GET", url, headers={**auth_manager.get_headers(), "Accept": "*/*"},
            timeout=config.timeout,
        )
    except requests.RequestException as e:
        return {"success": False, "message": f"Downloading attachment failed: {e}", "attachment": meta}
    if response.status_code >= 400:
        detail = _extract_servicenow_error_detail(response)
        return {"success": False, "message": f"Downloading attachment failed (HTTP {response.status_code}): {detail}",
                "attachment": meta}
    content = response.content
    if params.save_to:
        with open(params.save_to, "wb") as handle:
            handle.write(content)
        result["saved_to"] = os.path.abspath(params.save_to)
    if params.download:
        if len(content) > params.max_inline_bytes:
            result["content_note"] = (
                f"{len(content)} bytes exceed max_inline_bytes ({params.max_inline_bytes}); use save_to."
            )
        else:
            text = None
            if _is_text(meta.get("content_type", "")):
                try:
                    text = content.decode("utf-8")
                except UnicodeDecodeError:
                    text = None  # declared as text but binary (e.g. .crl as text/plain)
            if text is not None:
                result["content_text"] = text
            else:
                result["content_base64"] = base64.b64encode(content).decode("ascii")
    return result


class UploadAttachmentParams(BaseModel):
    """Parameters for uploading an attachment to a record."""

    table_name: str = Field(..., description="Table of the target record, e.g. 'incident'")
    table_sys_id: str = Field(..., description="sys_id of the target record")
    file_path: Optional[str] = Field(None, description="Local file to upload (on the machine running the MCP server)")
    content_text: Optional[str] = Field(None, description="Text content to upload instead of a file")
    content_base64: Optional[str] = Field(None, description="Base64 content to upload instead of a file")
    file_name: Optional[str] = Field(None, description="File name; defaults to the name of file_path")
    content_type: Optional[str] = Field(None, description="MIME type; guessed from the file name if omitted")


def upload_attachment(
    config: ServerConfig, auth_manager: AuthManager, params: UploadAttachmentParams
) -> Dict[str, Any]:
    """Upload one file to a record (``POST /api/now/attachment/file``)."""
    sources = [s for s in (params.file_path, params.content_text, params.content_base64) if s is not None]
    if len(sources) != 1:
        return {"success": False, "message": "Give exactly one of file_path, content_text, content_base64."}
    file_name = params.file_name or (os.path.basename(params.file_path) if params.file_path else None)
    if not file_name:
        return {"success": False, "message": "file_name is required when uploading content."}
    try:
        if params.file_path:
            with open(params.file_path, "rb") as handle:
                data = handle.read()
        elif params.content_text is not None:
            data = params.content_text.encode("utf-8")
        else:
            data = base64.b64decode(params.content_base64, validate=True)
    except (OSError, ValueError) as e:
        return {"success": False, "message": f"Cannot read content: {e}"}

    content_type = params.content_type or mimetypes.guess_type(file_name)[0] or "application/octet-stream"
    url = f"{config.instance_url.rstrip('/')}/api/now/attachment/file"
    try:
        response = http_request(
            auth_manager, "POST", url,
            params={"table_name": params.table_name, "table_sys_id": params.table_sys_id, "file_name": file_name},
            data=data,
            headers={**auth_manager.get_headers(), "Content-Type": content_type, "Accept": "application/json"},
            timeout=config.timeout,
        )
    except requests.RequestException as e:
        return {"success": False, "message": f"Uploading attachment failed: {e}"}
    if response.status_code >= 400:
        detail = _extract_servicenow_error_detail(response)
        message = f"Uploading attachment failed (HTTP {response.status_code}): {detail}"
        if response.status_code in (401, 403):
            message += f". {_ATTACHMENT_ROLE_HINT}"
        return {"success": False, "message": message}
    meta = _attachment_summary((response.json() or {}).get("result") or {})
    return {"success": True, "message": f"Uploaded {file_name} ({len(data)} bytes)", "attachment": meta}


class RenameAttachmentParams(BaseModel):
    """Parameters for renaming an attachment."""

    sys_id: str = Field(..., description="sys_id of the attachment")
    file_name: str = Field(..., description="New file name")


def rename_attachment(
    config: ServerConfig, auth_manager: AuthManager, params: RenameAttachmentParams
) -> Dict[str, Any]:
    """Rename an attachment (``PATCH /api/now/attachment/{sys_id}``)."""
    ok, body = _call_api(
        config, auth_manager, "PATCH", f"/api/now/attachment/{params.sys_id}", "Renaming attachment",
        json={"file_name": params.file_name}, role_hint=_ATTACHMENT_ROLE_HINT,
    )
    if not ok:
        return {"success": False, "message": body}
    meta = _attachment_summary((body or {}).get("result") or {}) if isinstance(body, dict) else {}
    if not meta:  # the PATCH response can be empty; read the metadata again
        ok, again = _call_api(config, auth_manager, "GET", f"/api/now/attachment/{params.sys_id}",
                              "Reading attachment", role_hint=_ATTACHMENT_ROLE_HINT)
        if ok:
            meta = _attachment_summary(again.get("result") or {})
    return {"success": True, "message": f"Renamed to {params.file_name}", "attachment": meta}


# --------------------------------------------------------------------------- User Role Inheritance API


class GetUserRoleInheritanceParams(BaseModel):
    """Parameters for reading the roles of a user."""

    user: str = Field(..., description="sys_id or user_name of the user")
    include_paths: bool = Field(
        False, description="Also return the full inheritance paths (can be several hundred entries for admins)"
    )


def get_user_role_inheritance(
    config: ServerConfig, auth_manager: AuthManager, params: GetUserRoleInheritanceParams
) -> Dict[str, Any]:
    """Direct and inherited roles of a user (``GET /api/global/user_role_inheritance``)."""
    sys_id, error = _lookup_sys_id(config, auth_manager, "sys_user", "user_name", params.user)
    if error:
        return {"success": False, "message": error}
    ok, body = _call_api(
        config, auth_manager, "GET", "/api/global/user_role_inheritance", "Reading role inheritance",
        params={"user_sysid": sys_id},
        role_hint="Requires the plugin 'Contextual Security: Role Management V2 REST API'.",
    )
    if not ok:
        return {"success": False, "message": body}
    result = body.get("result", body) or {}
    from_role = result.get("from_role") or []
    from_group = result.get("from_group") or []
    direct = sorted({p.strip("/").split("/")[0] for p in from_role if p.strip("/")})
    effective = {p.rstrip("/").split("/")[-1] for p in from_role if p.strip("/")}
    groups: Dict[str, List[str]] = {}
    for entry in from_group:
        # format: "[Group name]/role/inherited_role"
        if entry.startswith("[") and "]" in entry:
            group, path = entry[1:].split("]", 1)
        else:
            group, path = "", entry
        role = path.rstrip("/").split("/")[-1]
        effective.add(role)
        groups.setdefault(group, []).append(role)
    response = {
        "success": True,
        "message": f"{params.user}: {len(effective)} effective roles, {len(direct)} directly assigned",
        "user_name": result.get("user_name"),
        "direct_roles": direct,
        "roles_from_groups": {g: sorted(set(r)) for g, r in groups.items()},
        "effective_roles": sorted(effective),
    }
    if params.include_paths:
        response["from_role"] = from_role
        response["from_group"] = from_group
    return response


# --------------------------------------------------------------------------- System properties

_PROPERTY_FIELDS = "sys_id,name,value,type,description,choices,ignore_cache,is_private,read_roles,write_roles,sys_scope,sys_updated_on"


class GetSystemPropertyParams(BaseModel):
    """Parameters for reading system properties."""

    name: Optional[str] = Field(None, description="Exact property name, e.g. 'glide.sc.req_for.roles'")
    name_contains: Optional[str] = Field(None, description="List properties whose name contains this text")
    limit: int = Field(20, ge=1, le=100, description="Maximum number of properties for name_contains")


def get_system_property(
    config: ServerConfig, auth_manager: AuthManager, params: GetSystemPropertyParams
) -> Dict[str, Any]:
    """Read one property by name or list properties by name fragment (``sys_properties``)."""
    if bool(params.name) == bool(params.name_contains):
        return {"success": False, "message": "Give either name or name_contains."}
    query = f"name={params.name}" if params.name else f"nameLIKE{params.name_contains}^ORDERBYname"
    ok, body = _call_api(
        config, auth_manager, "GET", "/api/now/table/sys_properties", "Reading system properties",
        params={"sysparm_query": query, "sysparm_fields": _PROPERTY_FIELDS, "sysparm_limit": params.limit,
                "sysparm_display_value": "true", "sysparm_exclude_reference_link": "true"},
        role_hint="Reading sys_properties usually requires the admin role.",
    )
    if not ok:
        return {"success": False, "message": body}
    rows = body.get("result") or []
    if params.name:
        if not rows:
            return {"success": False, "message": f"Property '{params.name}' does not exist (the platform default applies)."}
        return {"success": True, "message": f"Property {params.name}", "property": rows[0]}
    return {"success": True, "message": f"Found {len(rows)} properties", "properties": rows}


class SetSystemPropertyParams(BaseModel):
    """Parameters for setting a system property."""

    name: str = Field(..., description="Exact property name")
    value: str = Field(..., description="New value (all property values are strings, also 'true'/'false')")
    acknowledge_cache_flush: bool = Field(
        False,
        description=(
            "Must be true. Every change or creation of a property flushes the cache cluster-wide, "
            "which is very expensive for 1-10 minutes; do not use for values that change often."
        ),
    )
    create_if_missing: bool = Field(False, description="Create the property if it does not exist")
    type: Optional[str] = Field(None, description="Type when creating, e.g. 'string', 'integer', 'true|false'")
    description: Optional[str] = Field(None, description="Description when creating")


def set_system_property(
    config: ServerConfig, auth_manager: AuthManager, params: SetSystemPropertyParams
) -> Dict[str, Any]:
    """Set (or create) a system property; requires acknowledging the cache flush."""
    if not params.acknowledge_cache_flush:
        return {
            "success": False,
            "message": (
                "Not changed. Setting a property flushes the cache cluster-wide (expensive for 1-10 minutes). "
                "Repeat with acknowledge_cache_flush=true if this is intended."
            ),
        }
    ok, body = _call_api(
        config, auth_manager, "GET", "/api/now/table/sys_properties", "Reading system property",
        params={"sysparm_query": f"name={params.name}", "sysparm_fields": "sys_id,value", "sysparm_limit": 1},
        role_hint="Writing sys_properties requires the admin role.",
    )
    if not ok:
        return {"success": False, "message": body}
    rows = body.get("result") or []
    if rows:
        old_value = rows[0].get("value")
        if old_value == params.value:
            return {"success": True, "message": f"{params.name} already has this value; nothing changed."}
        ok, body = _call_api(
            config, auth_manager, "PATCH", f"/api/now/table/sys_properties/{rows[0]['sys_id']}",
            "Updating system property", json={"value": params.value},
            role_hint="Writing sys_properties requires the admin role.",
        )
        if not ok:
            return {"success": False, "message": body}
        return {"success": True, "message": f"Set {params.name}", "old_value": old_value, "new_value": params.value}

    if not params.create_if_missing:
        return {"success": False, "message": f"Property '{params.name}' does not exist; pass create_if_missing=true."}
    new = {"name": params.name, "value": params.value}
    if params.type:
        new["type"] = params.type
    if params.description:
        new["description"] = params.description
    ok, body = _call_api(
        config, auth_manager, "POST", "/api/now/table/sys_properties", "Creating system property",
        json=new, role_hint="Writing sys_properties requires the admin role.",
    )
    if not ok:
        return {"success": False, "message": body}
    return {"success": True, "message": f"Created {params.name}", "sys_id": (body.get("result") or {}).get("sys_id")}


# --------------------------------------------------------------------------- Knowledge search


class SearchKnowledgeParams(BaseModel):
    """Parameters for searching knowledge articles."""

    mode: Literal["search", "featured", "most_viewed"] = Field("search", description="Search, featured or most viewed")
    query: Optional[str] = Field(None, description="Search text (mode 'search')")
    kb: Optional[str] = Field(None, description="sys_id of a knowledge base to restrict to")
    filter: Optional[str] = Field(None, description="Encoded query on kb_knowledge, e.g. 'workflow_state=published'")
    fields: Optional[List[str]] = Field(None, description="Extra kb_knowledge fields to return, e.g. ['short_description','kb_category']")
    language: Optional[str] = Field(None, description="ISO 639-1 code or 'all'")
    limit: int = Field(10, ge=1, le=100, description="Maximum number of articles")
    offset: int = Field(0, ge=0, description="Offset for pagination")


def search_knowledge(
    config: ServerConfig, auth_manager: AuthManager, params: SearchKnowledgeParams
) -> Dict[str, Any]:
    """Ranked knowledge search with snippets (Knowledge Management REST API, plugin sn_km_api)."""
    if params.mode == "search" and not params.query and not params.filter:
        return {"success": False, "message": "mode 'search' needs query or filter."}
    path = "/api/sn_km_api/knowledge/articles"
    if params.mode != "search":
        path += f"/{params.mode}"
    query: Dict[str, Any] = {"limit": params.limit, "offset": params.offset}
    for key in ("query", "kb", "filter", "language"):
        value = getattr(params, key)
        if value:
            query[key] = value
    if params.fields:
        query["fields"] = _csv(params.fields)
    ok, body = _call_api(
        config, auth_manager, "GET", path, "Searching knowledge", params=query,
        role_hint="Requires the Knowledge API plugin (sn_km_api).",
    )
    if not ok:
        return {"success": False, "message": body, "articles": []}
    result = body.get("result", body) or {}
    articles = result.get("articles", []) if isinstance(result, dict) else result
    return {
        "success": True,
        "message": f"Found {len(articles)} articles",
        "articles": articles,
        "meta": result.get("meta") if isinstance(result, dict) else None,
    }
