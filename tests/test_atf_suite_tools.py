"""Tests for the ATF suite, result, runner, step configuration and schedule tools."""

from contextlib import ExitStack
from unittest.mock import MagicMock, patch

import pytest

from servicenow_mcp.tools import atf_suite_tools as st
from servicenow_mcp.utils.config import AuthConfig, AuthType, BasicAuthConfig, ServerConfig

SUITE = "a" * 32
TEST = "b" * 32
LINK = "c" * 32
RES = "d" * 32


@pytest.fixture
def config():
    return ServerConfig(
        instance_url="https://example.service-now.com",
        auth=AuthConfig(type=AuthType.BASIC, basic=BasicAuthConfig(username="u", password="p")),
    )


class FakeApi:
    """Answers by (method, table); a list answer is consumed call by call."""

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
        for module in ("schema_tools", "platform_api_tools", "atf_suite_tools"):
            stack.enter_context(patch(f"servicenow_mcp.tools.{module}._call_api", api))
        return func(config, MagicMock(), params)


def query_of(api, method, table, index=0):
    calls = [c for c in api.calls if c["method"] == method and c["table"] == table]
    return calls[index]["params"].get("sysparm_query")


def test_list_suites_with_parent(config):
    api = FakeApi({("GET", "sys_atf_test_suite"): [
        (True, {"result": [{"sys_id": SUITE}]}),
        (True, {"result": [{"sys_id": "e" * 32, "name": "Child"}]}),
    ]})
    out = run(api, st.list_atf_test_suites, st.ListAtfTestSuitesParams(parent="Parent", active=True), config)
    assert out["success"] and out["count"] == 1
    assert query_of(api, "GET", "sys_atf_test_suite", 1) == f"active=true^parent={SUITE}^ORDERBYname"


def test_get_suite(config):
    api = FakeApi({
        ("GET", "sys_atf_test_suite"): [(True, {"result": [{"sys_id": SUITE, "name": "S"}]}),
                                        (True, {"result": [{"sys_id": "e" * 32, "name": "Child"}]})],
        ("GET", "sys_atf_test_suite_test"): (True, {"result": [
            {"sys_id": LINK, "order": "100", "test": "T1", "abort_on_failure": "false"}]}),
        ("GET", "sys_atf_schedule_run"): (True, {"result": [{"schedule": "Nightly", "active": "true"}]}),
        ("GET", "sys_atf_test_suite_result"): (True, {"result": [{"number": "SR1", "status": "Success"}]}),
    })
    out = run(api, st.get_atf_test_suite, st.GetAtfTestSuiteParams(suite=SUITE), config)
    suite = out["suite"]
    assert out["success"] and suite["tests"][0] == {"test": "T1", "order": "100", "abort_on_failure": "false",
                                                    "link_sys_id": LINK}
    assert suite["child_suites"][0]["name"] == "Child"
    assert suite["schedules"][0]["schedule"] == "Nightly"
    assert suite["recent_results"][0]["number"] == "SR1"
    assert query_of(api, "GET", "sys_atf_test_suite_test") == f"test_suite={SUITE}^ORDERBYorder"


def test_create_suite_with_parent(config):
    api = FakeApi({
        ("GET", "sys_atf_test_suite"): [(True, {"result": []}), (True, {"result": [{"sys_id": SUITE}]})],
        ("POST", "sys_atf_test_suite"): (True, {"result": {"sys_id": "e" * 32, "name": "New"}}),
    })
    out = run(api, st.create_atf_test_suite, st.CreateAtfTestSuiteParams(name="New", parent="Parent"), config)
    assert out["success"]
    post = next(c for c in api.calls if c["method"] == "POST")
    assert post["json"] == {"name": "New", "active": "true", "parent": SUITE}


def test_create_suite_duplicate(config):
    api = FakeApi({("GET", "sys_atf_test_suite"): (True, {"result": [{"sys_id": SUITE}]})})
    out = run(api, st.create_atf_test_suite, st.CreateAtfTestSuiteParams(name="New"), config)
    assert not out["success"] and "already exists" in out["message"]


def test_update_suite_own_parent_rejected(config):
    api = FakeApi({})
    out = run(api, st.update_atf_test_suite, st.UpdateAtfTestSuiteParams(suite=SUITE, parent=SUITE), config)
    assert not out["success"] and "own parent" in out["message"]
    assert all(c["method"] == "GET" for c in api.calls)


def test_update_suite_clear_parent(config):
    api = FakeApi({("PATCH", "sys_atf_test_suite"): (True, {"result": {"sys_id": SUITE}})})
    out = run(api, st.update_atf_test_suite, st.UpdateAtfTestSuiteParams(suite=SUITE, parent="", active=False), config)
    assert out["success"]
    patch_call = next(c for c in api.calls if c["method"] == "PATCH")
    assert patch_call["json"] == {"active": "false", "parent": ""}


def test_update_suite_nothing(config):
    api = FakeApi({})
    out = run(api, st.update_atf_test_suite, st.UpdateAtfTestSuiteParams(suite=SUITE), config)
    assert not out["success"] and api.calls == []


def test_add_test_to_suite(config):
    api = FakeApi({("POST", "sys_atf_test_suite_test"): (True, {"result": {"test": "T1", "test_suite": "S"}})})
    out = run(api, st.add_atf_test_to_suite,
              st.AddAtfTestToSuiteParams(suite=SUITE, test=TEST, order=300, abort_on_failure=True), config)
    assert out["success"]
    post = next(c for c in api.calls if c["method"] == "POST")
    assert post["json"] == {"test_suite": SUITE, "test": TEST, "abort_on_failure": "true", "order": 300}


def test_add_test_already_in_suite(config):
    api = FakeApi({("GET", "sys_atf_test_suite_test"): (True, {"result": [{"sys_id": LINK}]})})
    out = run(api, st.add_atf_test_to_suite, st.AddAtfTestToSuiteParams(suite=SUITE, test=TEST), config)
    assert not out["success"] and "already" in out["message"]


def test_remove_test_from_suite(config):
    api = FakeApi({
        ("GET", "sys_atf_test_suite_test"): (True, {"result": [{"sys_id": LINK}]}),
        ("DELETE", "sys_atf_test_suite_test"): (True, {}),
    })
    out = run(api, st.remove_atf_test_from_suite, st.RemoveAtfTestFromSuiteParams(suite=SUITE, test=TEST), config)
    assert out["success"] and out["removed_link_sys_id"] == LINK
    delete = next(c for c in api.calls if c["method"] == "DELETE")
    assert delete["path"].endswith(f"sys_atf_test_suite_test/{LINK}")


def test_remove_test_not_in_suite(config):
    api = FakeApi({})
    out = run(api, st.remove_atf_test_from_suite, st.RemoveAtfTestFromSuiteParams(suite=SUITE, test=TEST), config)
    assert not out["success"]
    assert not any(c["method"] == "DELETE" for c in api.calls)


def test_suite_results_filters(config):
    api = FakeApi({("GET", "sys_atf_test_suite_result"): (True, {"result": [{"number": "SR1"}]})})
    out = run(api, st.list_atf_suite_results,
              st.ListAtfSuiteResultsParams(suite=SUITE, status="failure", since="2026-12-01 00:00:00"), config)
    assert out["success"] and out["count"] == 1
    assert query_of(api, "GET", "sys_atf_test_suite_result") == (
        f"test_suite={SUITE}^status=failure^sys_created_on>=2026-12-01 00:00:00^parentISEMPTY^ORDERBYDESCsys_created_on"
    )


def test_get_test_result_with_steps_and_log(config):
    api = FakeApi({
        ("GET", "sys_atf_test_result"): (True, {"result": [{"sys_id": RES, "test": "T1", "status": "Failure",
                                                            "output": "o" * 20}]}),
        ("GET", "sys_atf_test_result_step"): (True, {"result": [{"order": "1", "status": "Failure",
                                                                 "output": "x" * 20}]}),
        ("GET", "sys_atf_test_result_item"): (True, {"result": [{"type": "step_result", "status": "failure"}]}),
    })
    out = run(api, st.get_atf_test_result,
              st.GetAtfTestResultParams(result_id=RES, include_log=True, max_output_chars=5), config)
    result = out["result"]
    assert out["success"] and "T1: Failure" in out["message"]
    assert result["step_results"][0]["output"].startswith("xxxxx... [truncated")
    assert result["log"][0]["type"] == "step_result"
    assert query_of(api, "GET", "sys_atf_test_result_item") == f"test_result={RES}^ORDERBYrecorded_at"


def test_get_test_result_missing(config):
    api = FakeApi({})
    out = run(api, st.get_atf_test_result, st.GetAtfTestResultParams(result_id=RES), config)
    assert not out["success"]


def test_runners_empty_hint(config):
    api = FakeApi({})
    out = run(api, st.list_atf_test_runners, st.ListAtfTestRunnersParams(status="online"), config)
    assert out["success"] and "Waiting" in out["message"]
    assert query_of(api, "GET", "sys_atf_agent") == "status=online^ORDERBYDESClast_checkin"


def test_step_configs_default_active_only(config):
    api = FakeApi({("GET", "sys_atf_step_config"): (True, {"result": [{"name": "Run Server Side Script"}]})})
    out = run(api, st.list_atf_step_configs, st.ListAtfStepConfigsParams(category="Server"), config)
    assert out["success"] and out["count"] == 1
    assert query_of(api, "GET", "sys_atf_step_config") == (
        "category.nameLIKEServer^active=true^deprecated=false^ORDERBYcategory^ORDERBYname"
    )


def test_schedules_grouped_by_sys_id_not_name(config):
    # both schedules have the same name, as CI/CD adhoc schedules do
    api = FakeApi({
        ("GET", "sys_atf_schedule"): (True, {"result": [{"sys_id": SUITE, "name": "CICD adhoc schedule"},
                                                        {"sys_id": TEST, "name": "CICD adhoc schedule"}]}),
        ("GET", "sys_atf_schedule_run"): (True, {"result": [
            {"schedule": {"value": SUITE, "display_value": "CICD adhoc schedule"},
             "test_suite": {"value": "x", "display_value": "S1"}, "os_name": {"value": "", "display_value": ""}},
        ]}),
    })
    out = run(api, st.list_atf_schedules, st.ListAtfSchedulesParams(), config)
    assert out["schedules"][0]["suite_runs"] == [{"test_suite": "S1"}]
    assert out["schedules"][1]["suite_runs"] == []
    call = next(c for c in api.calls if c["table"] == "sys_atf_schedule_run")
    assert call["params"]["sysparm_query"] == f"scheduleIN{SUITE},{TEST}^ORDERBYorder"
    assert call["params"]["sysparm_display_value"] == "all"


def test_get_test_result_deleted_test_and_duplicate_summary(config):
    api = FakeApi({
        ("GET", "sys_atf_test_result"): (True, {"result": [{"sys_id": RES, "test_name": "Old test",
                                                            "status": "Failure"}]}),
        ("GET", "sys_atf_test_result_step"): (True, {"result": [{"order": "1", "summary": "same", "output": "same"},
                                                                 {"order": "2", "summary": "short", "output": "long"}]}),
    })
    out = run(api, st.get_atf_test_result, st.GetAtfTestResultParams(result_id=RES), config)
    result = out["result"]
    assert result["test"] == "Old test (test record no longer exists)"
    assert "test_name" not in result
    assert "summary" not in result["step_results"][0]
    assert result["step_results"][1]["summary"] == "short"
