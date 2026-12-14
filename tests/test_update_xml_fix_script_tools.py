"""Tests for the sys_update_xml read tool and the sys_script_fix CRUD tools."""

from contextlib import ExitStack
from unittest.mock import MagicMock, patch

import pytest

from servicenow_mcp.tools import fix_script_tools as fx
from servicenow_mcp.tools import update_xml_tools as ux
from servicenow_mcp.utils.config import AuthConfig, AuthType, BasicAuthConfig, ServerConfig

SET = "a" * 32
FIX = "b" * 32


@pytest.fixture
def config():
    return ServerConfig(
        instance_url="https://example.service-now.com",
        auth=AuthConfig(type=AuthType.BASIC, basic=BasicAuthConfig(username="u", password="p")),
    )


class FakeApi:
    def __init__(self, routes):
        self.routes = routes
        self.calls = []

    def __call__(self, config, auth, method, path, action, params=None, json=None, role_hint=None, headers=None):
        table = path.split("/api/now/table/")[-1].split("/")[0]
        self.calls.append({"method": method, "table": table, "path": path, "params": params or {}, "json": json})
        answer = self.routes.get((method, table))
        if isinstance(answer, list):
            return answer.pop(0) if answer else (True, {"result": []})
        return answer if answer is not None else (True, {"result": []})


def run(api, func, params, config):
    with ExitStack() as stack:
        for module in ("schema_tools", "platform_api_tools", "update_xml_tools", "fix_script_tools"):
            stack.enter_context(patch(f"servicenow_mcp.tools.{module}._call_api", api))
        return func(config, MagicMock(), params)


# --------------------------------------------------------------------------- sys_update_xml


def test_update_xml_filters_and_updated_by_kept(config):
    api = FakeApi({("GET", "sys_update_xml"): (True, {"result": [
        {"sys_id": "x", "name": f"sys_script_fix_{FIX}", "sys_updated_by": "admin", "sys_mod_count": "2",
         "comments": ""}]})})
    out = run(api, ux.list_update_xml,
              ux.ListUpdateXmlParams(update_set=SET, type="Fix Script", action="INSERT_OR_UPDATE",
                                     updated_by="admin", since="2026-12-14 00:00:00"), config)
    assert out["success"] and out["count"] == 1
    row = out["updates"][0]
    assert row["sys_updated_by"] == "admin"
    assert "sys_mod_count" not in row and "comments" not in row
    params = api.calls[0]["params"]
    assert params["sysparm_query"] == (
        f"update_set={SET}^type=Fix Script^action=INSERT_OR_UPDATE^sys_updated_by=admin"
        "^sys_updated_on>=2026-12-14 00:00:00^ORDERBYDESCsys_updated_on"
    )
    assert "payload" not in params["sysparm_fields"]


def test_update_xml_payload_truncated(config):
    api = FakeApi({("GET", "sys_update_xml"): (True, {"result": [{"sys_id": "x", "payload": "<xml>" * 10}]})})
    out = run(api, ux.list_update_xml, ux.ListUpdateXmlParams(include_payload=True, max_payload_chars=8), config)
    assert out["updates"][0]["payload"].startswith("<xml><xm... [truncated, 50 chars]")
    assert "payload" in api.calls[0]["params"]["sysparm_fields"]


def test_update_xml_ambiguous_update_set_name(config):
    api = FakeApi({("GET", "sys_update_set"): (True, {"result": [{"sys_id": SET}, {"sys_id": FIX}]})})
    out = run(api, ux.list_update_xml, ux.ListUpdateXmlParams(update_set="Default"), config)
    assert not out["success"] and "pass the sys_id" in out["message"]


# --------------------------------------------------------------------------- sys_script_fix


def test_list_fix_scripts_without_script(config):
    api = FakeApi({("GET", "sys_script_fix"): (True, {"result": [{"sys_id": FIX, "name": "F"}]})})
    out = run(api, fx.list_fix_scripts,
              fx.ListFixScriptsParams(name="F", script_contains="GlideRecord", scope="global"), config)
    assert out["success"] and out["count"] == 1
    params = api.calls[0]["params"]
    assert params["sysparm_query"] == "nameLIKEF^scriptLIKEGlideRecord^sys_scope.scope=global^ORDERBYDESCsys_updated_on"
    assert "script" not in params["sysparm_fields"].split(",")


def test_get_fix_script_by_name(config):
    api = FakeApi({("GET", "sys_script_fix"): [(True, {"result": [{"sys_id": FIX}]}),
                                               (True, {"result": [{"sys_id": FIX, "name": "F", "script": "x"}]})]})
    out = run(api, fx.get_fix_script, fx.GetFixScriptParams(fix_script="F"), config)
    assert out["success"] and out["fix_script"]["script"] == "x"


def test_create_fix_script(config):
    api = FakeApi({("POST", "sys_script_fix"): (True, {"result": {"sys_id": FIX, "name": "F", "script": "x"}})})
    out = run(api, fx.create_fix_script, fx.CreateFixScriptParams(name="F", script="gs.info(1);"), config)
    assert out["success"] and "not executed" in out["message"]
    assert "script" not in out["fix_script"]
    post = next(c for c in api.calls if c["method"] == "POST")
    assert post["json"] == {"name": "F", "script": "gs.info(1);", "record_for_rollback": "true"}


def test_create_fix_script_duplicate(config):
    api = FakeApi({("GET", "sys_script_fix"): (True, {"result": [{"sys_id": FIX}]})})
    out = run(api, fx.create_fix_script, fx.CreateFixScriptParams(name="F", script="x"), config)
    assert not out["success"] and "already exists" in out["message"]


def test_update_fix_script(config):
    api = FakeApi({("PATCH", "sys_script_fix"): (True, {"result": {"sys_id": FIX}})})
    out = run(api, fx.update_fix_script,
              fx.UpdateFixScriptParams(fix_script=FIX, script="y", record_for_rollback=False), config)
    assert out["success"]
    patch_call = next(c for c in api.calls if c["method"] == "PATCH")
    assert patch_call["path"].endswith(f"sys_script_fix/{FIX}")
    assert patch_call["json"] == {"script": "y", "record_for_rollback": "false"}


def test_update_fix_script_nothing(config):
    api = FakeApi({})
    out = run(api, fx.update_fix_script, fx.UpdateFixScriptParams(fix_script=FIX), config)
    assert not out["success"] and api.calls == []


def test_delete_requires_confirm(config):
    api = FakeApi({})
    out = run(api, fx.delete_fix_script, fx.DeleteFixScriptParams(fix_script=FIX), config)
    assert not out["success"] and "confirm" in out["message"]
    assert not any(c["method"] == "DELETE" for c in api.calls)


def test_delete_fix_script(config):
    api = FakeApi({("DELETE", "sys_script_fix"): (True, {})})
    out = run(api, fx.delete_fix_script, fx.DeleteFixScriptParams(fix_script=FIX, confirm=True), config)
    assert out["success"] and out["deleted_sys_id"] == FIX
    delete = next(c for c in api.calls if c["method"] == "DELETE")
    assert delete["path"].endswith(f"sys_script_fix/{FIX}")
