"""Tests for the Business Rule tools (sys_script)."""

from unittest.mock import patch

import pytest

from servicenow_mcp.tools import business_rule_tools as br
from servicenow_mcp.utils.config import AuthConfig, AuthType, BasicAuthConfig, ServerConfig

SYS_ID = "a" * 32


@pytest.fixture
def config():
    return ServerConfig(
        instance_url="https://example.service-now.com",
        auth=AuthConfig(type=AuthType.BASIC, basic=BasicAuthConfig(username="u", password="p")),
    )


def _field(value, display=None):
    return {"value": value, "display_value": display if display is not None else value}


def _record(**overrides):
    record = {
        "sys_id": _field(SYS_ID),
        "name": _field("Set priority"),
        "collection": _field("incident"),
        "when": _field("before"),
        "order": _field("100"),
        "active": _field("false"),
        "advanced": _field("true"),
        "action_insert": _field("true"),
        "action_update": _field("false"),
        "action_delete": _field("false"),
        "action_query": _field("false"),
        "script": _field("(function executeRule(current, previous) {})(current, previous);"),
        "sys_scope": _field("global_sys_id", "Global"),
        "abort_action": _field("false"),
        "add_message": _field("false"),
        "message": _field(""),
    }
    record.update({k: _field(v) for k, v in overrides.items()})
    return record


class FakeApi:
    """Records _call_api calls and answers from a list of responses."""

    def __init__(self, *responses):
        self.responses = list(responses)
        self.calls = []

    def __call__(self, config, auth, method, path, action, params=None, json=None, role_hint=None):
        self.calls.append({"method": method, "path": path, "params": params, "json": json})
        return self.responses.pop(0)


def test_list_builds_query_and_hides_script(config):
    api = FakeApi((True, {"result": [_record()]}))
    with patch.object(br, "_call_api", api):
        result = br.list_business_rules(
            config, None, br.ListBusinessRulesParams(table="incident", active=True, when="before", name_contains="prio")
        )
    assert result["success"] is True
    query = api.calls[0]["params"]["sysparm_query"]
    assert query.startswith("collection=incident^active=true^when=before^nameLIKEprio")
    assert "script" not in api.calls[0]["params"]["sysparm_fields"].split(",")
    rule = result["business_rules"][0]
    assert rule["table"] == "incident" and rule["on_insert"] is True and rule["scope"] == "Global"
    assert "script" not in rule


def test_get_by_name_ambiguous_lists_candidates(config):
    other = _record(collection="problem")
    other["sys_id"] = _field("b" * 32)
    api = FakeApi((True, {"result": [_record(), other]}))
    with patch.object(br, "_call_api", api):
        result = br.get_business_rule(config, None, br.GetBusinessRuleParams(business_rule="Set priority"))
    assert result["success"] is False
    assert "Pass the sys_id or the table" in result["message"] and "problem" in result["message"]


def test_get_by_sys_id_returns_script(config):
    api = FakeApi((True, {"result": _record()}))
    with patch.object(br, "_call_api", api):
        result = br.get_business_rule(config, None, br.GetBusinessRuleParams(business_rule=SYS_ID))
    assert result["success"] is True
    assert api.calls[0]["path"].endswith(f"/sys_script/{SYS_ID}")
    assert "executeRule" in result["business_rule"]["script"]


def test_create_defaults_inactive_and_sets_advanced(config):
    api = FakeApi((True, {"result": [{"name": "incident"}]}), (True, {"result": _record()}))
    with patch.object(br, "_call_api", api):
        result = br.create_business_rule(
            config, None,
            br.CreateBusinessRuleParams(name="Set priority", table="incident", when="before",
                                        on_insert=True, script="gs.info('x');"),
        )
    assert result["success"] is True and "inactive" in result["message"]
    body = api.calls[1]["json"]
    assert body["active"] == "false" and body["advanced"] == "true"
    assert body["collection"] == "incident" and body["action_insert"] == "true"
    assert api.calls[1]["method"] == "POST"


def test_create_requires_an_action_except_display(config):
    with patch.object(br, "_call_api", FakeApi()):
        result = br.create_business_rule(
            config, None, br.CreateBusinessRuleParams(name="x", table="incident", when="after")
        )
    assert result["success"] is False and "on_insert" in result["message"]


def test_create_rejects_query_on_after_rule(config):
    with patch.object(br, "_call_api", FakeApi()):
        result = br.create_business_rule(
            config, None, br.CreateBusinessRuleParams(name="x", table="incident", when="after", on_query=True)
        )
    assert result["success"] is False and "before" in result["message"]


def test_create_rejects_unknown_table(config):
    api = FakeApi((True, {"result": []}))
    with patch.object(br, "_call_api", api):
        result = br.create_business_rule(
            config, None, br.CreateBusinessRuleParams(name="x", table="no_such", when="after", on_update=True)
        )
    assert result["success"] is False and "does not exist" in result["message"]
    assert len(api.calls) == 1


def test_update_patches_only_given_fields(config):
    api = FakeApi((True, {"result": _record()}), (True, {"result": _record(active="true")}))
    with patch.object(br, "_call_api", api):
        result = br.update_business_rule(
            config, None, br.UpdateBusinessRuleParams(business_rule=SYS_ID, active=True, order=50)
        )
    assert result["success"] is True
    assert api.calls[1]["method"] == "PATCH"
    assert api.calls[1]["json"] == {"active": "true", "order": 50}


def test_update_rejects_when_change_that_breaks_abort_action(config):
    api = FakeApi((True, {"result": _record(abort_action="true")}))
    with patch.object(br, "_call_api", api):
        result = br.update_business_rule(
            config, None, br.UpdateBusinessRuleParams(business_rule=SYS_ID, when="after")
        )
    assert result["success"] is False and "abort_action" in result["message"]


def test_update_without_fields_does_not_call_api(config):
    api = FakeApi()
    with patch.object(br, "_call_api", api):
        result = br.update_business_rule(config, None, br.UpdateBusinessRuleParams(business_rule=SYS_ID))
    assert result["success"] is False and not api.calls


def test_tools_are_registered():
    from servicenow_mcp.utils.tool_utils import get_tool_definitions

    defs = get_tool_definitions(None, None)
    for name in ("list_business_rules", "get_business_rule", "create_business_rule", "update_business_rule"):
        assert name in defs
