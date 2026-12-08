"""
ITOM ingestion and agent tools for the ServiceNow MCP server.

- ``send_events``: Event Management web service ``POST /api/global/em/jsonv2``
  (role evt_mgmt_integration). This endpoint does NOT run business rules on
  em_event; it is the fast path. Extra fields belong in ``additional_info``.
- ``import_records``: Import Set API ``/api/now/import/{staging_table}``;
  a single record is transformed synchronously, ``insertMultiple`` runs
  asynchronously by default. Only string values should be sent.
- Agent Client Collector API ``/api/sn_agent/agents`` (store app sn_agent;
  role agent_client_collector_admin, read also agent_client_collector_user).

Reference: ITOM documentation (Australia/Brazil), API Reference (Brazil).
"""

import json as jsonlib
import logging
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field

from servicenow_mcp.auth.auth_manager import AuthManager
from servicenow_mcp.tools.cmdb_api_tools import _call_api
from servicenow_mcp.utils.config import ServerConfig

logger = logging.getLogger(__name__)


def _result(body: Any) -> Any:
    return body.get("result", body) if isinstance(body, dict) else body


# --------------------------------------------------------------------------- Events


class EventRecord(BaseModel):
    """One event for Event Management."""

    source: str = Field(..., description="Event source, e.g. 'MCP'")
    node: str = Field(..., description="Name, FQDN, IP or MAC of the affected node (used for CI binding)")
    type: Optional[str] = Field(None, description="Event type, e.g. 'High CPU'")
    resource: Optional[str] = Field(None, description="Affected resource, e.g. 'CPU' or 'C:'")
    metric_name: Optional[str] = Field(None, description="Metric name")
    event_class: Optional[str] = Field(None, description="Concrete source instance, e.g. the monitoring server")
    severity: Literal["0", "1", "2", "3", "4", "5"] = Field(
        ..., description="1 Critical, 2 Major, 3 Minor, 4 Warning, 5 OK, 0 Clear"
    )
    description: Optional[str] = Field(None, description="Event text")
    message_key: Optional[str] = Field(
        None, description="De-duplication key; empty = source+node+type+resource+metric_name"
    )
    time_of_event: Optional[str] = Field(None, description="'yyyy-MM-dd HH:mm:ss' in GMT")
    resolution_state: Optional[Literal["New", "Closing"]] = Field(None, description="New or Closing")
    additional_info: Optional[Dict[str, Any]] = Field(None, description="Further fields (sent as stringified JSON)")


class SendEventsParams(BaseModel):
    """Parameters for sending events to Event Management."""

    events: List[EventRecord] = Field(..., min_length=1, max_length=500, description="Events to send")


def send_events(
    config: ServerConfig, auth_manager: AuthManager, params: SendEventsParams
) -> Dict[str, Any]:
    """Send events to Event Management (``POST /api/global/em/jsonv2``; bypasses em_event business rules)."""
    records = []
    for event in params.events:
        record = event.model_dump(exclude_none=True)
        if "additional_info" in record:
            record["additional_info"] = jsonlib.dumps(record["additional_info"])
        records.append(record)
    ok, body = _call_api(
        config, auth_manager, "POST", "/api/global/em/jsonv2", "Sending events",
        json={"records": records}, role_hint="Requires the role evt_mgmt_integration.",
    )
    if not ok:
        return {"success": False, "message": body}
    return {
        "success": True,
        "message": f"Sent {len(records)} events (processed asynchronously into em_event/em_alert)",
        "response": _result(body) if body else None,
    }


# --------------------------------------------------------------------------- Import sets


class ImportRecordsParams(BaseModel):
    """Parameters for loading records into an import set staging table."""

    staging_table: str = Field(..., description="Import set staging table, e.g. 'u_imp_servers'")
    records: List[Dict[str, Any]] = Field(
        ..., min_length=1, max_length=1000, description="Rows by staging column name; values are sent as strings"
    )
    multi_import_set_id: Optional[str] = Field(None, description="insertMultiple: add to this multi import set")
    run_after: Optional[str] = Field(None, description="insertMultiple: run after this import set (asynchronous only)")


def _stringify(row: Dict[str, Any]) -> Dict[str, str]:
    return {k: ("" if v is None else v if isinstance(v, str) else jsonlib.dumps(v) if isinstance(v, (dict, list))
                else str(v).lower() if isinstance(v, bool) else str(v)) for k, v in row.items()}


def import_records(
    config: ServerConfig, auth_manager: AuthManager, params: ImportRecordsParams
) -> Dict[str, Any]:
    """
    Load rows into a staging table and transform them (Import Set API). One row:
    synchronous with the transform result; several rows: ``insertMultiple``
    (asynchronous by default, returns the import set id).
    """
    path = f"/api/now/import/{params.staging_table}"
    rows = [_stringify(r) for r in params.records]
    if len(rows) == 1 and not params.multi_import_set_id and not params.run_after:
        ok, body = _call_api(config, auth_manager, "POST", path, "Importing record", json=rows[0])
        if not ok:
            return {"success": False, "message": body}
        response = body if isinstance(body, dict) else {}
        results = response.get("result") or []
        errors = [r for r in results if str(r.get("status", "")).lower() == "error"]
        return {
            "success": not errors,
            "message": f"Imported into {response.get('import_set') or params.staging_table}: "
                       + ", ".join(f"{r.get('table')} {r.get('status')}" for r in results),
            "import_set": response.get("import_set"),
            "results": results,
        }

    query: Dict[str, Any] = {}
    if params.multi_import_set_id:
        query["multi_import_set_id"] = params.multi_import_set_id
    if params.run_after:
        query["run_after"] = params.run_after
    ok, body = _call_api(config, auth_manager, "POST", f"{path}/insertMultiple", "Importing records",
                         params=query or None, json={"records": rows})
    if not ok:
        return {"success": False, "message": body}
    result = body if isinstance(body, dict) else {}
    return {
        "success": True,
        "message": f"Queued {len(rows)} rows (asynchronous transform)",
        "import_set_id": result.get("import_set_id"),
        "multi_import_set_id": result.get("multi_import_set_id"),
        "response": result,
    }


# --------------------------------------------------------------------------- Agent Client Collector

_ACC_BASE = "/api/sn_agent/agents"
_ACC_ROLE_HINT = (
    "Requires the Agent Client Collector Framework (sn_agent) and the role agent_client_collector_admin "
    "(read: agent_client_collector_user)."
)
_ACC_STATUS = {"0": "Up", "1": "Warning", "2": "Down", "3": "Restarting"}
_ACC_DATA = {"0": "On", "1": "Off (manual)", "2": "Off (auto, high CPU)"}


def _agent_summary(agent: Dict[str, Any]) -> Dict[str, Any]:
    summary = dict(agent)
    status = str(agent.get("status", ""))
    data = str(agent.get("data_collection", ""))
    if status in _ACC_STATUS:
        summary["status_label"] = _ACC_STATUS[status]
    if data in _ACC_DATA:
        summary["data_collection_label"] = _ACC_DATA[data]
    return summary


class ListAccAgentsParams(BaseModel):
    """Parameters for listing ACC agents."""

    query: Optional[str] = Field(None, description="Encoded query on sn_agent_cmdb_ci_agent, e.g. 'status=2'")
    limit: int = Field(100, ge=1, le=20000, description="Maximum number of agents (X-Limit, max. 20000)")


def list_acc_agents(
    config: ServerConfig, auth_manager: AuthManager, params: ListAccAgentsParams
) -> Dict[str, Any]:
    """List Agent Client Collector agents (``GET /agents/list``)."""
    headers = {"X-Limit": str(params.limit)}
    if params.query:
        headers["X-Enc-Query"] = params.query
    ok, body = _call_api(config, auth_manager, "GET", f"{_ACC_BASE}/list", "Listing ACC agents",
                         headers=headers, role_hint=_ACC_ROLE_HINT)
    if not ok:
        return {"success": False, "message": body, "agents": []}
    result = _result(body)
    agents = result if isinstance(result, list) else (result or {}).get("agents", []) if isinstance(result, dict) else []
    agents = [_agent_summary(a) for a in agents if isinstance(a, dict)]
    duplicates = [a.get("agent_id") or a.get("name") for a in agents if str(a.get("is_duplicate")).lower() == "true"]
    return {
        "success": True,
        "message": f"Found {len(agents)} agents" + (f", {len(duplicates)} duplicates" if duplicates else ""),
        "agents": agents,
        "duplicates": duplicates or None,
        "raw": None if agents else result,
    }


class AccAgentParams(BaseModel):
    """Parameters identifying one ACC agent."""

    agent_id: str = Field(..., description="Agent id (agent_id in sn_agent_cmdb_ci_agent)")


def get_acc_agent(
    config: ServerConfig, auth_manager: AuthManager, params: AccAgentParams
) -> Dict[str, Any]:
    """Status of one agent incl. data collection and duplicate flag (``GET /agents/{agent_id}``)."""
    ok, body = _call_api(config, auth_manager, "GET", f"{_ACC_BASE}/{params.agent_id}", "Reading ACC agent",
                         role_hint=_ACC_ROLE_HINT)
    if not ok:
        return {"success": False, "message": body}
    agent = _agent_summary(_result(body) or {})
    return {"success": True, "message": f"Agent {params.agent_id}: {agent.get('status_label', agent.get('status'))}",
            "agent": agent}


def _agent_action(config, auth_manager, agent_id: str, suffix: str, action: str) -> Dict[str, Any]:
    ok, body = _call_api(config, auth_manager, "GET", f"{_ACC_BASE}/{agent_id}/{suffix}", action,
                         role_hint=_ACC_ROLE_HINT)
    if not ok:
        hint = " The agent must be Up/Alive." if "404" in str(body) else ""
        return {"success": False, "message": f"{body}{hint}"}
    return {"success": True, "message": f"{action}: requested", "response": _result(body)}


def restart_acc_agent(
    config: ServerConfig, auth_manager: AuthManager, params: AccAgentParams
) -> Dict[str, Any]:
    """Restart an agent (``GET /agents/{id}/restart``; only Linux with systemd and Windows)."""
    return _agent_action(config, auth_manager, params.agent_id, "restart", "Restarting ACC agent")


class SetAccDataCollectionParams(AccAgentParams):
    """Parameters for switching data collection of an agent."""

    enabled: bool = Field(..., description="true: data collection on; false: off")


def set_acc_data_collection(
    config: ServerConfig, auth_manager: AuthManager, params: SetAccDataCollectionParams
) -> Dict[str, Any]:
    """Switch data collection on or off (``GET /agents/{id}/data/on|off``; agent must be Up)."""
    suffix = "data/on" if params.enabled else "data/off"
    return _agent_action(config, auth_manager, params.agent_id, suffix,
                         f"Switching ACC data collection {'on' if params.enabled else 'off'}")


def run_acc_discovery(
    config: ServerConfig, auth_manager: AuthManager, params: AccAgentParams
) -> Dict[str, Any]:
    """Run the discovery check for the agent's CIs (``GET /agents/{id}/discovery``; agent must be Up)."""
    return _agent_action(config, auth_manager, params.agent_id, "discovery", "Running ACC discovery")
