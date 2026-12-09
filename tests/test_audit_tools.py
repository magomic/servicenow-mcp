"""Tests for the sys_audit tool."""

from unittest.mock import MagicMock, patch

import pytest

from servicenow_mcp.tools import audit_tools as at
from servicenow_mcp.utils.config import AuthConfig, AuthType, BasicAuthConfig, ServerConfig

SID = "a" * 32


@pytest.fixture
def config():
    return ServerConfig(
        instance_url="https://example.service-now.com",
        auth=AuthConfig(type=AuthType.BASIC, basic=BasicAuthConfig(username="u", password="p")),
    )


class FakeApi:
    def __init__(self, *responses):
        self.responses = list(responses)
        self.calls = []

    def __call__(self, config, auth, method, path, action, params=None, json=None, role_hint=None, headers=None):
        self.calls.append({"method": method, "path": path, "params": params})
        return self.responses.pop(0)


ROWS = [
    {"documentkey": SID, "user": "admin", "sys_created_on": "2026-12-09 10:00:00", "record_checkpoint": "3",
     "fieldname": "state", "oldvalue": "1", "newvalue": "2", "reason": ""},
    {"documentkey": SID, "user": "admin", "sys_created_on": "2026-12-09 10:00:00", "record_checkpoint": "3",
     "fieldname": "assigned_to", "oldvalue": "", "newvalue": "b" * 32, "reason": ""},
    {"documentkey": SID, "user": "abel", "sys_created_on": "2026-12-08 09:00:00", "record_checkpoint": "2",
     "fieldname": "priority", "oldvalue": "4", "newvalue": "3", "reason": ""},
]


def test_requires_record_or_since(config):
    api = FakeApi()
    with patch.object(at, "_call_api", api):
        result = at.get_audit_history(config, MagicMock(), at.GetAuditHistoryParams(table="incident"))
    assert result["success"] is False and not api.calls


def test_resolves_number_and_groups_changes(config):
    api = FakeApi((True, {"result": [{"sys_id": SID}]}), (True, {"result": ROWS}))
    with patch.object(at, "_call_api", api):
        result = at.get_audit_history(
            config, MagicMock(), at.GetAuditHistoryParams(table="incident", record="INC0010001", fields=["state", "assigned_to", "priority"])
        )
    query = api.calls[1]["params"]["sysparm_query"]
    assert query == (f"tablename=incident^documentkey={SID}^fieldnameINstate,assigned_to,priority"
                     "^ORDERBYDESCsys_created_on")
    assert len(result["entries"]) == 2
    assert [c["field"] for c in result["entries"][0]["changes"]] == ["state", "assigned_to"]
    assert result["message"].startswith("3 field changes in 2 updates")


def test_time_window_without_grouping(config):
    api = FakeApi((True, {"result": ROWS[:1]}))
    with patch.object(at, "_call_api", api):
        result = at.get_audit_history(
            config, MagicMock(),
            at.GetAuditHistoryParams(table="incident", since="2026-12-01 00:00:00", until="2026-12-10 00:00:00",
                                     user="admin", include_deletions=False, group_by_change=False, limit=1),
        )
    query = api.calls[0]["params"]["sysparm_query"]
    assert "sys_created_on>=2026-12-01 00:00:00^sys_created_on<2026-12-10 00:00:00" in query
    assert "user=admin" in query and "fieldname!=DELETED" in query
    assert result["entries"] == ROWS[:1] and "limit reached" in result["message"]


def test_registered():
    from servicenow_mcp.utils.tool_utils import get_tool_definitions

    assert "get_audit_history" in get_tool_definitions(None, None)
