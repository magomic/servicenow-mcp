"""
Write tool: create a Discovery schedule with IP ranges.

Creates one record in discovery_schedule and one discovery_range_item per
IP entry. Choice and reference values are sent as display values
(sysparm_input_display_value=true), so labels such as "Configuration items",
"Specific MID Server" or the MID Server name can be used directly.
Create-only: the tool never updates or deletes existing records.
"""

import ipaddress
import logging
from typing import Any, Dict, List, Optional

import requests
from servicenow_mcp.utils.http import request as http_request
from pydantic import BaseModel, Field

from servicenow_mcp.auth.auth_manager import AuthManager
from servicenow_mcp.utils.config import ServerConfig

logger = logging.getLogger(__name__)

_RANGE_TABLE = "discovery_range_item"
_FIELD_CACHE: Dict[str, List[str]] = {}


class CreateDiscoveryScheduleParams(BaseModel):
    """Parameters for creating a Discovery schedule."""

    name: str = Field(..., description="Name of the new Discovery schedule (must not exist yet).")
    ip_addresses: List[str] = Field(
        ...,
        description=(
            "IP entries: single IP ('192.168.56.101'), range ('192.168.56.10-192.168.56.20') "
            "or network in CIDR ('192.168.56.0/24')."
        ),
    )
    mid_server: Optional[str] = Field(
        default=None,
        description="MID Server name. If set, selection method 'Specific MID Server' is used; otherwise auto-select.",
    )
    discover: str = Field(
        default="Configuration items",
        description="Discover type (display value), e.g. 'Configuration items', 'IP addresses', 'Networks'.",
    )
    run: str = Field(
        default="On demand",
        description="Run type (display value of field 'Run'), e.g. 'On demand', 'Daily', 'Weekly', 'Once'.",
    )
    active: bool = Field(default=True, description="Activate the schedule.")
    description: Optional[str] = Field(default=None, description="Optional description.")
    dry_run: bool = Field(default=False, description="Only return the payloads, create nothing.")


def _post(config: ServerConfig, auth_manager: AuthManager, table: str, body: Dict[str, Any]) -> Dict[str, Any]:
    response = http_request(auth_manager, "POST",
        f"{config.api_url}/table/{table}",
        params={"sysparm_input_display_value": "true", "sysparm_exclude_reference_link": "true"},
        json=body,
        headers=auth_manager.get_headers(),
        timeout=config.timeout,
    )
    response.raise_for_status()
    return response.json().get("result", {})


def _fields(config: ServerConfig, auth_manager: AuthManager, table: str) -> List[str]:
    if table in _FIELD_CACHE:
        return _FIELD_CACHE[table]
    response = http_request(auth_manager, "GET",
        f"{config.api_url}/table/sys_dictionary",
        params={"sysparm_query": f"name={table}^elementISNOTEMPTY", "sysparm_fields": "element", "sysparm_limit": 300},
        headers=auth_manager.get_headers(),
        timeout=config.timeout,
    )
    response.raise_for_status()
    _FIELD_CACHE[table] = [r["element"] for r in response.json().get("result", [])]
    return _FIELD_CACHE[table]


def _range_body(entry: str, schedule_sys_id: str, available: List[str]) -> Dict[str, Any]:
    """Build a discovery_range_item body for one IP entry."""
    entry = entry.strip()
    body: Dict[str, Any] = {"schedule": schedule_sys_id, "active": "true"}
    if "/" in entry:
        net = ipaddress.ip_network(entry, strict=False)
        body.update({"type": "IP Network", "network_ip": str(net.network_address), "netmask": str(net.prefixlen)})
    elif "-" in entry:
        start, end = [p.strip() for p in entry.split("-", 1)]
        ipaddress.ip_address(start)
        ipaddress.ip_address(end)
        body.update({"type": "IP Address Range", "start_ip_address": start, "end_ip_address": end})
    else:
        ipaddress.ip_address(entry)
        # single IP as range start=end (IP Address List would need child list items)
        body.update({"type": "IP Address Range", "start_ip_address": entry, "end_ip_address": entry})
    if "name" in available:
        body["name"] = entry
    return {k: v for k, v in body.items() if k in available or k == "schedule"}


def create_discovery_schedule(
    config: ServerConfig,
    auth_manager: AuthManager,
    params: CreateDiscoveryScheduleParams,
) -> Dict[str, Any]:
    """Create a Discovery schedule and its IP range items (create-only)."""
    # refuse duplicates
    try:
        check = http_request(auth_manager, "GET",
            f"{config.api_url}/table/discovery_schedule",
            params={"sysparm_query": f"name={params.name}", "sysparm_fields": "sys_id", "sysparm_limit": 1},
            headers=auth_manager.get_headers(),
            timeout=config.timeout,
        )
        check.raise_for_status()
        if check.json().get("result"):
            return {"success": False, "message": f"Schedule '{params.name}' already exists; nothing created."}
        available = _fields(config, auth_manager, _RANGE_TABLE)
    except requests.RequestException as e:
        return {"success": False, "message": f"Pre-check failed: {e}"}

    schedule_body: Dict[str, Any] = {
        "name": params.name,
        "discover": params.discover,
        "disco_run_type": params.run,
        "active": str(params.active).lower(),
        "mid_select_method": "Specific MID Server" if params.mid_server else "Auto-Select MID Server",
    }
    if params.mid_server:
        schedule_body["mid_server"] = params.mid_server
    if params.description:
        schedule_body["description"] = params.description

    try:
        range_preview = [_range_body(e, "<new schedule sys_id>", available) for e in params.ip_addresses]
    except ValueError as e:
        return {"success": False, "message": f"Invalid IP entry: {e}"}

    if params.dry_run:
        return {"success": True, "dry_run": True, "schedule": schedule_body, "ranges": range_preview,
                "range_table_fields": available}

    try:
        sched = _post(config, auth_manager, "discovery_schedule", schedule_body)
        sid = sched.get("sys_id")
        ranges = [_post(config, auth_manager, _RANGE_TABLE, _range_body(e, sid, available)) for e in params.ip_addresses]
    except requests.RequestException as e:
        logger.error(f"Failed to create Discovery schedule: {e}")
        return {"success": False, "message": f"Creation failed: {e}"}

    return {
        "success": True,
        "message": f"Created Discovery schedule '{params.name}' with {len(ranges)} range item(s).",
        "schedule": {k: sched.get(k) for k in ("sys_id", "name", "discover", "disco_run_type", "mid_select_method", "mid_server", "active")},
        "ranges": [{k: r.get(k) for k in ("sys_id", "type", "name", "ip_address", "start_ip_address", "end_ip_address", "network_ip", "netmask", "summary") if k in r} for r in ranges],
        "next_step": "Open the schedule in the instance and select 'Discover now' (run type On demand).",
    }
