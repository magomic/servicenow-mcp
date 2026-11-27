"""
Read-only generic table access for the ServiceNow MCP server.

Provides ``get_table_records`` to read records from an allowlisted set of
tables via the Table API (GET only). The allowlist defaults to the Discovery
pattern tables and can be extended with the environment variable
``MCP_READ_TABLES`` (comma-separated table names).
"""

import logging
import os
from typing import Any, Dict, List, Optional

import requests
from servicenow_mcp.utils.http import request as http_request
from pydantic import BaseModel, Field

from servicenow_mcp.auth.auth_manager import AuthManager
from servicenow_mcp.utils.config import ServerConfig

logger = logging.getLogger(__name__)

_DEFAULT_READ_TABLES = {
    "sa_pattern",
    "sa_pattern_prepost_script",
    "sa_ci_to_pattern",
    "discovery_range_item",
}

_MAX_LIMIT = 100


def _allowed_tables() -> set:
    extra = os.getenv("MCP_READ_TABLES", "")
    tables = set(_DEFAULT_READ_TABLES)
    tables.update(t.strip() for t in extra.split(",") if t.strip())
    return tables


class GetTableRecordsParams(BaseModel):
    """Parameters for reading records from an allowlisted table."""

    table: str = Field(
        ...,
        description=(
            "Table to read. Allowed by default: sa_pattern, sa_pattern_prepost_script, "
            "sa_ci_to_pattern (extend via env MCP_READ_TABLES)."
        ),
    )
    query: Optional[str] = Field(
        default=None,
        description="Encoded query, e.g. 'name=Windows OS - Servers' or 'nameLIKEApache^active=true'.",
    )
    fields: Optional[List[str]] = Field(
        default=None,
        description="Fields to return (sysparm_fields). Omit for all fields.",
    )
    limit: int = Field(default=10, description="Maximum number of records (1-100).")
    offset: int = Field(default=0, description="Offset for pagination.")
    display_value: str = Field(
        default="false",
        description="sysparm_display_value: 'false' (raw), 'true' (display) or 'all'.",
    )
    max_field_chars: int = Field(
        default=0,
        description="Truncate string values longer than this (0 = no truncation).",
    )


def get_table_records(
    config: ServerConfig,
    auth_manager: AuthManager,
    params: GetTableRecordsParams,
) -> Dict[str, Any]:
    """
    Read records from an allowlisted table via the Table API (read-only).
    """
    allowed = _allowed_tables()
    if params.table not in allowed:
        return {
            "success": False,
            "message": f"Table '{params.table}' is not allowed. Allowed: {sorted(allowed)}",
            "records": [],
        }

    limit = max(1, min(params.limit, _MAX_LIMIT))
    query_params: Dict[str, Any] = {
        "sysparm_limit": limit,
        "sysparm_offset": max(0, params.offset),
        "sysparm_display_value": params.display_value,
        "sysparm_exclude_reference_link": "true",
    }
    if params.query:
        query_params["sysparm_query"] = params.query
    if params.fields:
        query_params["sysparm_fields"] = ",".join(params.fields)

    try:
        response = http_request(auth_manager, "GET",
            f"{config.api_url}/table/{params.table}",
            params=query_params,
            headers=auth_manager.get_headers(),
            timeout=config.timeout,
        )
        response.raise_for_status()
        records = response.json().get("result", [])
    except requests.RequestException as e:
        logger.error(f"Failed to read table {params.table}: {e}")
        return {"success": False, "message": f"Failed to read {params.table}: {e}", "records": []}

    truncated = 0
    if params.max_field_chars and params.max_field_chars > 0:
        for rec in records:
            for k, v in list(rec.items()):
                if isinstance(v, str) and len(v) > params.max_field_chars:
                    rec[k] = v[: params.max_field_chars] + f"... [truncated, {len(v)} chars]"
                    truncated += 1

    return {
        "success": True,
        "message": f"Found {len(records)} records in {params.table}"
        + (f" ({truncated} values truncated)" if truncated else ""),
        "table": params.table,
        "count": len(records),
        "records": records,
    }
