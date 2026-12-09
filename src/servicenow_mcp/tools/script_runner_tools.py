"""
Background script tool for the ServiceNow MCP server.

ServiceNow has no official REST API for "Scripts - Background"
(``sys.scripts.do`` is a UI page). This tool therefore calls a custom
Scripted REST API that has to exist on the instance (Global scope):

- ``POST <api_path>`` with body ``{"script": "<javascript>"}``
- Response ``{"result": {"success", "result", "output", "output_truncated",
  "error", "duration_ms"}}``
- Protected on the instance by the ACL/role ``u_mcp_script_runner`` and the
  kill switch property ``u_mcp.script_runner.enabled``.

The script runs server-side with the rights of the integration user; plain
GlideRecord ignores ACLs. Output is collected with ``log(...)`` inside the
script, the value of a top-level ``return`` is returned as ``result``.

The endpoint path comes from the ``api_path`` parameter or the environment
variable ``SERVICENOW_SCRIPT_RUNNER_PATH``; there is no built-in default
because the namespace differs per instance.
"""

import logging
import os
from typing import Any, Dict, Optional

from pydantic import BaseModel, Field

from servicenow_mcp.auth.auth_manager import AuthManager
from servicenow_mcp.tools.cmdb_api_tools import _call_api
from servicenow_mcp.utils.config import ServerConfig

logger = logging.getLogger(__name__)

_ROLE_HINT = (
    "The script runner endpoint requires the role u_mcp_script_runner, and the system property "
    "u_mcp.script_runner.enabled must be true."
)


def _default_path() -> str:
    return os.getenv("SERVICENOW_SCRIPT_RUNNER_PATH", "").strip()


class RunBackgroundScriptParams(BaseModel):
    """Parameters for running a server-side background script."""

    script: str = Field(
        ...,
        description=(
            "Server-side JavaScript (Global scope). Use log(...) for output (gs.print/gs.info are not "
            "returned); a top-level 'return <value>' is returned as result. Runs with the integration "
            "user's rights; GlideRecord ignores ACLs, so writes take effect immediately and are not undone."
        ),
    )
    confirm: bool = Field(
        False,
        description="Must be true to execute. Only set it after the user has approved this exact script.",
    )
    api_path: Optional[str] = Field(
        None,
        description=(
            "Path of the Scripted REST resource, e.g. '/api/<namespace>/mcp_script/run'. Default: "
            "environment variable SERVICENOW_SCRIPT_RUNNER_PATH"
        ),
    )


def run_background_script(
    config: ServerConfig, auth_manager: AuthManager, params: RunBackgroundScriptParams
) -> Dict[str, Any]:
    """Run a server-side script through the MCP Script Runner Scripted REST API."""
    script = params.script or ""
    if not script.strip():
        return {"success": False, "message": "script is empty."}
    if not params.confirm:
        return {
            "success": False,
            "message": (
                "Not executed: confirm must be true. Show the script to the user and run it only "
                "after explicit approval."
            ),
            "script_length": len(script),
        }

    path = (params.api_path or _default_path()).strip()
    if not path:
        return {
            "success": False,
            "message": (
                "No script runner endpoint configured: set SERVICENOW_SCRIPT_RUNNER_PATH (e.g. "
                "'/api/<namespace>/mcp_script/run') in the MCP server environment or pass api_path."
            ),
        }
    if not path.startswith("/api/"):
        return {"success": False, "message": f"api_path must start with /api/, got '{path}'."}

    logger.info(f"Running background script via {path} (length {len(script)})")
    ok, body = _call_api(
        config,
        auth_manager,
        "POST",
        path,
        "Running background script",
        json={"script": script},
        role_hint=_ROLE_HINT,
    )
    if not ok:
        message = body
        if "does not represent any resource" in str(body):
            message += (
                " Check that the Scripted REST API 'MCP Script Runner' exists and api_path / "
                "SERVICENOW_SCRIPT_RUNNER_PATH points to it."
            )
        return {"success": False, "message": message}

    result = body.get("result", body) if isinstance(body, dict) else {}
    if not isinstance(result, dict) or "success" not in result:
        return {
            "success": False,
            "message": "Unexpected response from the script runner endpoint.",
            "response": body,
        }

    script_ok = bool(result.get("success"))
    response: Dict[str, Any] = {
        "success": script_ok,
        "message": (
            f"Script executed in {result.get('duration_ms')} ms"
            if script_ok
            else f"Script failed: {result.get('error')}"
        ),
        "result": result.get("result"),
        "output": result.get("output") or [],
        "duration_ms": result.get("duration_ms"),
    }
    if result.get("error"):
        response["error"] = result.get("error")
    if result.get("output_truncated"):
        response["output_truncated"] = True
        response["message"] += "; output truncated by the endpoint (line limit)"
    return response
