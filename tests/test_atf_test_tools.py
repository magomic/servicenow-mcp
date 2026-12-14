"""Tests for the ATF test tools (sys_atf_test, sys_atf_step, sys_atf_test_result)."""

from contextlib import ExitStack
from unittest.mock import MagicMock, patch

import pytest

from servicenow_mcp.tools import atf_test_tools as at
from servicenow_mcp.utils.config import AuthConfig, AuthType, BasicAuthConfig, ServerConfig

TID = "a" * 32
SUITE = "b" * 32


@pytest.fixture
def config():
    return ServerConfig(
        instance_url="https://example.service-now.com",
        auth=AuthConfig(type=AuthType.BASIC, basic=BasicAuthConfig(username="u", password="p")),
    )


class FakeApi:
    """Answers by table name in the path; records all calls."""

    def __init__(self, routes):
        self.routes = routes
        self.calls = []

    def __call__(self, config, auth, method, path, action, params=None, json=None, role_hint=None, headers=None):
        self.calls.append({"method": method, "path": path, "params": params or {}, "json": json})
        key = (method, path.split("/api/now/table/")[-1].split("/")[0])
        answer = self.routes.get(key)
        if callable(answer):
            return answer(params or {})
        return answer if answer is not None else (True, {"result": []})


def run(api, func, params, config):
    with ExitStack() as stack:
        for module in ("servicenow_mcp.tools.schema_tools", "servicenow_mcp.tools.platform_api_tools",
                       "servicenow_mcp.tools.atf_test_tools"):
            stack.enter_context(patch(f"{module}._call_api", api))
        return func(config, MagicMock(), params)


def test_list_by_name_and_active(config):
    api = FakeApi({("GET", "sys_atf_test"): (True, {"result": [{"sys_id": TID, "name": "T1", "active": "true",
                                                                 "description": ""}]})})
    out = run(api, at.list_atf_tests, at.ListAtfTestsParams(name="T", active=True), config)
    assert out["success"] and out["count"] == 1
    assert "description" not in out["tests"][0]
    query = api.calls[0]["params"]["sysparm_query"]
    assert query == "nameLIKET^active=true^ORDERBYname"


def test_list_by_suite(config):
    api = FakeApi({
        ("GET", "sys_atf_test_suite"): (True, {"result": [{"sys_id": SUITE}]}),
        ("GET", "sys_atf_test_suite_test"): (True, {"result": [{"test": TID}, {"test": "c" * 32}]}),
        ("GET", "sys_atf_test"): (True, {"result": [{"sys_id": TID, "name": "T1"}]}),
    })
    out = run(api, at.list_atf_tests, at.ListAtfTestsParams(suite="My Suite"), config)
    assert out["success"]
    assert api.calls[-1]["params"]["sysparm_query"].startswith(f"sys_idIN{TID},{'c' * 32}")


def test_list_by_empty_suite(config):
    api = FakeApi({("GET", "sys_atf_test_suite"): (True, {"result": [{"sys_id": SUITE}]})})
    out = run(api, at.list_atf_tests, at.ListAtfTestsParams(suite=SUITE), config)
    assert out["success"] and out["count"] == 0


def test_get_with_steps_suites_results(config):
    def results(params):
        return (True, {"result": [{"status": "failure", "output": "x" * 50}]})

    api = FakeApi({
        ("GET", "sys_atf_test"): (True, {"result": [{"sys_id": TID, "name": "T1"}]}),
        ("GET", "sys_atf_step"): (True, {"result": [{"order": "100", "step_config": "Open a New Form"},
                                                     {"order": "200", "step_config": "Submit a Form"}]}),
        ("GET", "sys_atf_test_suite_test"): (True, {"result": [{"test_suite": "Suite A"}]}),
        ("GET", "sys_atf_test_result"): results,
    })
    out = run(api, at.get_atf_test, at.GetAtfTestParams(test=TID, max_output_chars=10), config)
    assert out["success"]
    test = out["test"]
    assert [s["order"] for s in test["steps"]] == ["100", "200"]
    assert test["suites"] == ["Suite A"]
    assert test["recent_results"][0]["output"].startswith("xxxxxxxxxx... [truncated")
    step_call = next(c for c in api.calls if c["path"].endswith("sys_atf_step"))
    assert step_call["params"]["sysparm_query"] == f"test={TID}^ORDERBYorder"


def test_get_by_name_not_found(config):
    api = FakeApi({})
    out = run(api, at.get_atf_test, at.GetAtfTestParams(test="Missing"), config)
    assert not out["success"]
    assert "No sys_atf_test" in out["message"]


def test_create(config):
    api = FakeApi({("POST", "sys_atf_test"): (True, {"result": {"sys_id": TID, "name": "New",
                                                               "active": "true"}})})
    out = run(api, at.create_atf_test, at.CreateAtfTestParams(name="New", description="d"), config)
    assert out["success"]
    post = next(c for c in api.calls if c["method"] == "POST")
    assert post["json"] == {"name": "New", "description": "d", "active": "true"}


def test_create_duplicate(config):
    api = FakeApi({("GET", "sys_atf_test"): (True, {"result": [{"sys_id": TID}]})})
    out = run(api, at.create_atf_test, at.CreateAtfTestParams(name="New"), config)
    assert not out["success"]
    assert "already exists" in out["message"]
    assert all(c["method"] == "GET" for c in api.calls)


def test_update(config):
    api = FakeApi({("PATCH", "sys_atf_test"): (True, {"result": {"sys_id": TID, "active": "false"}})})
    out = run(api, at.update_atf_test, at.UpdateAtfTestParams(test=TID, active=False,
                                                               extra_fields={"test_origin": "x"}), config)
    assert out["success"]
    patch_call = next(c for c in api.calls if c["method"] == "PATCH")
    assert patch_call["path"].endswith(f"sys_atf_test/{TID}")
    assert patch_call["json"] == {"active": "false", "test_origin": "x"}


def test_update_nothing(config):
    api = FakeApi({})
    out = run(api, at.update_atf_test, at.UpdateAtfTestParams(test=TID), config)
    assert not out["success"]
    assert api.calls == []


def test_results_with_filters_and_counts(config):
    api = FakeApi({("GET", "sys_atf_test_result"): (True, {"result": [
        {"status": "success"}, {"status": "failure"}, {"status": "success"}]})})
    out = run(api, at.list_atf_test_results,
              at.ListAtfTestResultsParams(test=TID, status="success", since="2026-12-01 00:00:00"), config)
    assert out["success"] and out["count"] == 3
    assert "failure: 1, success: 2" in out["message"]
    assert api.calls[0]["params"]["sysparm_query"] == (
        f"test={TID}^status=success^sys_created_on>=2026-12-01 00:00:00^ORDERBYDESCsys_created_on"
    )


def test_role_hint_passed_on_error(config):
    api = FakeApi({("GET", "sys_atf_test"): (False, "Listing ATF tests failed (HTTP 403)")})
    out = run(api, at.list_atf_tests, at.ListAtfTestsParams(), config)
    assert not out["success"]
    assert api.calls[0]["params"]["sysparm_limit"] == 50
