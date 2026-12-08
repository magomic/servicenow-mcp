"""Tests for the platform, change, catalog ordering, CI/CD and ITOM ingestion REST tools."""

import json
from unittest.mock import MagicMock, patch

import pytest

from servicenow_mcp.tools import catalog_order_tools as cat
from servicenow_mcp.tools import change_api_tools as chg
from servicenow_mcp.tools import cicd_tools as cicd
from servicenow_mcp.tools import itom_ingest_tools as ing
from servicenow_mcp.tools import platform_api_tools as plat
from servicenow_mcp.utils.config import AuthConfig, AuthType, BasicAuthConfig, ServerConfig

SID = "a" * 32
SID2 = "b" * 32


@pytest.fixture
def config():
    return ServerConfig(
        instance_url="https://example.service-now.com",
        auth=AuthConfig(type=AuthType.BASIC, basic=BasicAuthConfig(username="u", password="p")),
    )


@pytest.fixture
def auth():
    manager = MagicMock()
    manager.get_headers.return_value = {"Authorization": "Basic x", "Content-Type": "application/json"}
    return manager


class FakeApi:
    def __init__(self, *responses):
        self.responses = list(responses)
        self.calls = []

    def __call__(self, config, auth, method, path, action, params=None, json=None, role_hint=None, headers=None):
        self.calls.append({"method": method, "path": path, "params": params, "json": json, "headers": headers})
        return self.responses.pop(0)


def patched(api, *modules):
    """Patch _call_api in the given modules (and in platform_api_tools, used by _lookup_sys_id)."""
    targets = set(modules) | {plat}
    patches = [patch.object(m, "_call_api", api) for m in targets]
    for p in patches:
        p.start()
    return patches


@pytest.fixture
def stop_patches():
    started = []
    yield started
    for p in started:
        p.stop()


def use(api, stop_patches, *modules):
    stop_patches.extend(patched(api, *modules))
    return api


# --------------------------------------------------------------------------- platform


def test_aggregate_requires_count_or_aggregate(config, auth, stop_patches):
    api = use(FakeApi(), stop_patches)
    result = plat.aggregate_records(config, auth, plat.AggregateRecordsParams(table="incident", count=False))
    assert result["success"] is False and not api.calls


def test_aggregate_builds_stats_query(config, auth, stop_patches):
    api = use(FakeApi((True, {"result": [{"stats": {"count": "3"}, "groupby_fields": []}]})), stop_patches)
    result = plat.aggregate_records(
        config, auth,
        plat.AggregateRecordsParams(table="incident", query="active=true", group_by=["priority", "state"],
                                    having="count^priority^>^3"),
    )
    call = api.calls[0]
    assert call["path"] == "/api/now/stats/incident"
    assert call["params"]["sysparm_count"] == "true"
    assert call["params"]["sysparm_group_by"] == "priority,state"
    assert call["params"]["sysparm_having"] == "count^priority^>^3"
    assert "1 groups" in result["message"]


def test_upload_attachment_sends_binary_with_content_type(config, auth):
    response = MagicMock(status_code=201)
    response.json.return_value = {"result": {"sys_id": SID, "file_name": "notes.txt"}}
    with patch.object(plat, "http_request", return_value=response) as http:
        result = plat.upload_attachment(
            config, auth,
            plat.UploadAttachmentParams(table_name="incident", table_sys_id=SID2, content_text="hi", file_name="notes.txt"),
        )
    assert result["success"] is True
    kwargs = http.call_args.kwargs
    assert kwargs["data"] == b"hi"
    assert kwargs["headers"]["Content-Type"] == "text/plain"
    assert kwargs["params"] == {"table_name": "incident", "table_sys_id": SID2, "file_name": "notes.txt"}


def test_upload_attachment_needs_exactly_one_source(config, auth):
    result = plat.upload_attachment(
        config, auth, plat.UploadAttachmentParams(table_name="incident", table_sys_id=SID, file_name="x")
    )
    assert result["success"] is False


def test_get_attachment_inline_text(config, auth, stop_patches):
    use(FakeApi((True, {"result": {"sys_id": SID, "file_name": "a.json", "content_type": "application/json"}})),
        stop_patches)
    response = MagicMock(status_code=200, content=b'{"a": 1}')
    with patch.object(plat, "http_request", return_value=response):
        result = plat.get_attachment(config, auth, plat.GetAttachmentParams(sys_id=SID, download=True))
    assert result["content_text"] == '{"a": 1}'


def test_set_system_property_requires_acknowledgement(config, auth, stop_patches):
    api = use(FakeApi(), stop_patches)
    result = plat.set_system_property(config, auth, plat.SetSystemPropertyParams(name="x.y", value="1"))
    assert result["success"] is False and "cache" in result["message"] and not api.calls


def test_set_system_property_patches_existing(config, auth, stop_patches):
    api = use(FakeApi((True, {"result": [{"sys_id": SID, "value": "0"}]}), (True, {"result": {}})), stop_patches)
    result = plat.set_system_property(
        config, auth, plat.SetSystemPropertyParams(name="x.y", value="1", acknowledge_cache_flush=True)
    )
    assert result["success"] is True and result["old_value"] == "0"
    assert api.calls[1]["method"] == "PATCH" and api.calls[1]["json"] == {"value": "1"}


def test_set_system_property_does_not_create_without_flag(config, auth, stop_patches):
    use(FakeApi((True, {"result": []})), stop_patches)
    result = plat.set_system_property(
        config, auth, plat.SetSystemPropertyParams(name="x.y", value="1", acknowledge_cache_flush=True)
    )
    assert result["success"] is False and "create_if_missing" in result["message"]


def test_role_inheritance_resolves_user_name(config, auth, stop_patches):
    api = use(FakeApi((True, {"result": [{"sys_id": SID}]}),
                      (True, {"result": {"user_name": "abel", "from_role": [], "from_group": []}})), stop_patches)
    result = plat.get_user_role_inheritance(config, auth, plat.GetUserRoleInheritanceParams(user="abel"))
    assert result["success"] is True
    assert api.calls[1]["params"] == {"user_sysid": SID}


def test_search_knowledge_featured_path(config, auth, stop_patches):
    api = use(FakeApi((True, {"result": {"articles": [{"number": "KB1"}], "meta": {"count": 1}}})), stop_patches)
    result = plat.search_knowledge(config, auth, plat.SearchKnowledgeParams(mode="featured", limit=5))
    assert api.calls[0]["path"].endswith("/knowledge/articles/featured")
    assert result["articles"][0]["number"] == "KB1"


# --------------------------------------------------------------------------- change


def test_conflict_status_with_empty_list_means_no_conflicts(config, auth, stop_patches):
    use(FakeApi((True, {}), (True, {"result": {"conflicts": [], "status": "Conflict", "job_status": "complete"}})),
        stop_patches, chg)
    result = chg.check_change_conflicts(config, auth, chg.CheckChangeConflictsParams(change=SID))
    assert result["has_conflicts"] is False and "No conflicts" in result["message"]


def test_find_change_window_polls_worker(config, auth, stop_patches):
    api = use(FakeApi(
        (True, {"result": {"worker": {"sysId": {"value": SID2, "display_value": SID2}}}}),
        (True, {"result": {"state": {"value": "complete", "display_value": "Complete"},
                           "payload": {"spans": [{"start": "2026-12-04 10:00:00", "end": "2026-12-04 11:00:00"}]}}}),
    ), stop_patches, chg)
    result = chg.find_change_window(config, auth, chg.FindChangeWindowParams(ci=SID, duration_in_seconds=3600))
    assert api.calls[0]["path"].endswith(f"/change/ci/{SID}/schedule")
    assert result["worker_id"] == SID2 and len(result["spans"]) == 1


def test_find_change_window_needs_exactly_one_target(config, auth):
    result = chg.find_change_window(config, auth, chg.FindChangeWindowParams(duration_in_seconds=60))
    assert result["success"] is False


def test_create_standard_change_resolves_template_name(config, auth, stop_patches):
    api = use(FakeApi(
        (True, {"result": [{"sys_id": SID}]}),
        (True, {"result": {"number": {"value": "CHG1", "display_value": "CHG1"},
                           "__meta": {"ignoredFields": ["description"]}}}),
    ), stop_patches, chg)
    result = chg.create_standard_change(
        config, auth, chg.CreateStandardChangeParams(template="Reboot server", fields={"short_description": "x"})
    )
    assert api.calls[1]["path"].endswith(f"/change/standard/{SID}")
    assert result["change"]["number"] == "CHG1" and result["ignored_fields"] == ["description"]


# --------------------------------------------------------------------------- catalog


ITEM = {"result": {"sys_id": SID, "name": "Laptop", "variables": [
    {"name": "model", "label": "Model", "mandatory": True, "value": ""},
    {"name": "set", "children": [{"name": "justification", "mandatory": True, "value": ""}]},
]}}


def test_order_refuses_missing_mandatory_variables(config, auth, stop_patches):
    api = use(FakeApi((True, ITEM)), stop_patches, cat)
    result = cat.order_catalog_item(config, auth, cat.OrderCatalogItemParams(item=SID, variables={"model": "X1"}))
    assert result["success"] is False and "justification" in result["message"]
    assert len(api.calls) == 1


def test_order_posts_order_now(config, auth, stop_patches):
    api = use(FakeApi((True, ITEM), (True, {"result": {"request_number": "REQ1", "request_id": SID2}})),
              stop_patches, cat)
    result = cat.order_catalog_item(
        config, auth, cat.OrderCatalogItemParams(item=SID, quantity=2, variables={"model": "X1", "justification": "y"})
    )
    assert api.calls[1]["path"].endswith(f"/items/{SID}/order_now")
    assert api.calls[1]["json"]["sysparm_quantity"] == "2"
    assert result["request_number"] == "REQ1"


def test_item_details_flattens_variable_sets(config, auth, stop_patches):
    use(FakeApi((True, ITEM)), stop_patches, cat)
    result = cat.get_catalog_item_details(config, auth, cat.GetCatalogItemDetailsParams(item=SID))
    assert result["item"]["mandatory_variables"] == ["model", "justification"]


# --------------------------------------------------------------------------- CI/CD


def test_run_atf_suite_requires_one_identifier(config, auth):
    result = cicd.run_atf_suite(config, auth, cicd.RunAtfSuiteParams())
    assert result["success"] is False


def test_run_atf_suite_returns_progress(config, auth, stop_patches):
    api = use(FakeApi((True, {"result": {"links": {"progress": {"id": "p1"}}, "status": "0"}})), stop_patches, cicd)
    result = cicd.run_atf_suite(config, auth, cicd.RunAtfSuiteParams(test_suite_name="Smoke", browser_name="chrome"))
    assert api.calls[0]["params"] == {"test_suite_name": "Smoke", "browser_name": "chrome"}
    assert result["progress_id"] == "p1" and result["status_label"] == "Pending"


def test_commit_several_update_sets_uses_commit_multiple(config, auth, stop_patches):
    api = use(FakeApi((True, {"result": {"status": "1", "links": {"progress": {"id": "p"}}}})), stop_patches, cicd)
    cicd.commit_update_set(config, auth, cicd.CommitUpdateSetParams(remote_update_set_ids=[SID, SID2]))
    assert api.calls[0]["path"].endswith("/update_set/commitMultiple")
    assert api.calls[0]["params"]["remote_update_set_ids"] == f"{SID},{SID2}"


def test_point_scan_needs_target(config, auth):
    result = cicd.run_instance_scan(config, auth, cicd.RunInstanceScanParams(scan_type="point"))
    assert result["success"] is False


def test_progress_failed_is_not_success(config, auth, stop_patches):
    use(FakeApi((True, {"result": {"status": "3", "status_message": "boom"}})), stop_patches, cicd)
    result = cicd.back_out_update_set(config, auth, cicd.BackOutUpdateSetParams(update_set_id=SID))
    assert result["success"] is False and "boom" in result["message"]


# --------------------------------------------------------------------------- ITOM ingestion


def test_send_events_stringifies_additional_info(config, auth, stop_patches):
    api = use(FakeApi((True, {})), stop_patches, ing)
    ing.send_events(config, auth, ing.SendEventsParams(events=[
        ing.EventRecord(source="MCP", node="web01", severity="2", additional_info={"cpu": 97})
    ]))
    record = api.calls[0]["json"]["records"][0]
    assert api.calls[0]["path"] == "/api/global/em/jsonv2"
    assert json.loads(record["additional_info"]) == {"cpu": 97} and "type" not in record


def test_import_single_record_is_synchronous_and_stringified(config, auth, stop_patches):
    api = use(FakeApi((True, {"import_set": "ISET1", "result": [{"table": "cmdb_ci", "status": "inserted"}]})),
              stop_patches, ing)
    result = ing.import_records(config, auth, ing.ImportRecordsParams(staging_table="u_imp", records=[{"cpu": 4, "on": True}]))
    assert api.calls[0]["json"] == {"cpu": "4", "on": "true"}
    assert result["success"] is True and result["import_set"] == "ISET1"


def test_import_several_records_uses_insert_multiple(config, auth, stop_patches):
    api = use(FakeApi((True, {"import_set_id": "I1"})), stop_patches, ing)
    result = ing.import_records(config, auth, ing.ImportRecordsParams(staging_table="u_imp", records=[{"a": 1}, {"a": 2}]))
    assert api.calls[0]["path"].endswith("/insertMultiple") and result["import_set_id"] == "I1"


def test_list_acc_agents_uses_headers_and_labels(config, auth, stop_patches):
    api = use(FakeApi((True, {"result": [{"agent_id": "ag1", "status": "2", "data_collection": "2",
                                          "is_duplicate": "true"}]})), stop_patches, ing)
    result = ing.list_acc_agents(config, auth, ing.ListAccAgentsParams(query="status=2", limit=50))
    assert api.calls[0]["headers"] == {"X-Limit": "50", "X-Enc-Query": "status=2"}
    agent = result["agents"][0]
    assert agent["status_label"] == "Down" and agent["data_collection_label"].startswith("Off (auto")
    assert result["duplicates"] == ["ag1"]


def test_tools_are_registered():
    from servicenow_mcp.utils.tool_utils import get_tool_definitions

    defs = get_tool_definitions(None, None)
    for name in ("aggregate_records", "upload_attachment", "check_change_conflicts", "order_catalog_item",
                 "run_atf_suite", "commit_update_set", "send_events", "run_acc_discovery", "search_knowledge"):
        assert name in defs


# --------------------------------------------------------------------------- regressions from the live test


def test_get_attachment_binary_declared_as_text_is_base64(config, auth, stop_patches):
    use(FakeApi((True, {"result": {"sys_id": SID, "file_name": "x.crl", "content_type": "text/plain"}})),
        stop_patches)
    response = MagicMock(status_code=200, content=b"\x30\x82\xff\xfe")
    with patch.object(plat, "http_request", return_value=response):
        result = plat.get_attachment(config, auth, plat.GetAttachmentParams(sys_id=SID, download=True))
    assert "content_text" not in result and result["content_base64"] == "MIL//g=="


def test_role_inheritance_is_compact_by_default(config, auth, stop_patches):
    use(FakeApi((True, {"result": {"user_name": "admin",
                                    "from_role": ["/admin", "/admin/itil", "/security_admin"],
                                    "from_group": ["[CAB]/approver_user"]}})), stop_patches)
    result = plat.get_user_role_inheritance(config, auth, plat.GetUserRoleInheritanceParams(user=SID))
    assert result["direct_roles"] == ["admin", "security_admin"]
    assert result["effective_roles"] == ["admin", "approver_user", "itil", "security_admin"]
    assert result["roles_from_groups"] == {"CAB": ["approver_user"]}
    assert "from_role" not in result


def test_change_lists_drop_empty_entries(config, auth, stop_patches):
    use(FakeApi((True, {"result": [{"sys_id": {"value": SID, "display_value": SID}, "name": "Normal"}, {}]})),
        stop_patches, chg)
    result = chg.list_change_models(config, auth, chg.ListChangeModelsParams())
    assert len(result["models"]) == 1


def test_rename_rereads_metadata_when_patch_returns_nothing(config, auth, stop_patches):
    use(FakeApi((True, {}), (True, {"result": {"sys_id": SID, "file_name": "new.txt"}})), stop_patches)
    result = plat.rename_attachment(config, auth, plat.RenameAttachmentParams(sys_id=SID, file_name="new.txt"))
    assert result["attachment"]["file_name"] == "new.txt"


def test_call_api_uses_result_status_message_as_error_detail(config, auth):
    from servicenow_mcp.tools import cmdb_api_tools

    response = MagicMock(status_code=400)
    response.json.return_value = {"result": {"status": "3", "status_message": "ATF disabled"}}
    with patch.object(cmdb_api_tools, "http_request", return_value=response):
        ok, message = cmdb_api_tools._call_api(config, auth, "POST", "/api/sn_cicd/testsuite/run", "Running")
    assert ok is False and "ATF disabled" in message
