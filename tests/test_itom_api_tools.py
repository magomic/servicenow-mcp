"""
Tests for the CMDB REST API, CI Lifecycle and Application Service tools
(cmdb_api_tools, ci_lifecycle_tools, app_service_tools). requests is mocked.
"""

from unittest.mock import MagicMock, patch

import pytest

from servicenow_mcp.auth.auth_manager import AuthManager
from servicenow_mcp.tools import app_service_tools as app
from servicenow_mcp.tools import ci_lifecycle_tools as life
from servicenow_mcp.tools import cmdb_api_tools as cmdb
from servicenow_mcp.utils.config import AuthConfig, AuthType, BasicAuthConfig, ServerConfig

INSTANCE = "https://dev12345.service-now.com"
CI = "a" * 32
OTHER = "b" * 32
REL = "c" * 32
TYPE = "d" * 32


def resp(json_data=None, status=200):
    r = MagicMock()
    r.status_code = status
    r.json.return_value = json_data if json_data is not None else {}
    return r


@pytest.fixture
def config():
    return ServerConfig(
        instance_url=INSTANCE,
        auth=AuthConfig(type=AuthType.BASIC, basic=BasicAuthConfig(username="u", password="p")),
    )


@pytest.fixture
def auth():
    manager = MagicMock(spec=AuthManager)
    manager.get_headers.return_value = {"Authorization": "Basic x"}
    return manager


ANCESTORS = {
    "cmdb_ci_appl": ["cmdb_ci_appl", "cmdb_ci"],
    "cmdb_ci_win_server": ["cmdb_ci_win_server", "cmdb_ci_server", "cmdb_ci_computer", "cmdb_ci_hardware", "cmdb_ci"],
}


@pytest.fixture(autouse=True)
def valid_lookups():
    """Table and source validation succeed unless a test overrides them."""
    with patch.object(cmdb, "_validate_cmdb_table", return_value=None), patch.object(
        cmdb, "_get_discovery_source_choices", return_value=["ServiceNow", "SG-SCCM"]
    ), patch.object(
        cmdb, "_get_class_ancestors", side_effect=lambda c, a, cls: ANCESTORS.get(cls, [cls, "cmdb_ci"])
    ):
        yield


# ---------------------------------------------------------------------------
# CI relationships
# ---------------------------------------------------------------------------


@patch("requests.get")
def test_get_relations_flattens_inbound_and_outbound(mock_get, config, auth):
    mock_get.return_value = resp({"result": {
        "attributes": {"name": "web01", "sys_class_name": "cmdb_ci_linux_server"},
        "outbound_relations": [{"sys_id": REL, "type": {"display_value": "Runs on::Runs", "value": TYPE},
                                "target": {"display_value": "app01", "value": OTHER}}],
        "inbound_relations": [],
    }})

    result = cmdb.get_cmdb_ci_relations(config, auth, cmdb.GetCmdbCiRelationsParams(
        class_name="cmdb_ci_linux_server", sys_id=CI))

    assert result["success"]
    assert mock_get.call_args.args[0] == f"{INSTANCE}/api/now/cmdb/instance/cmdb_ci_linux_server/{CI}"
    rel = result["outbound_relations"][0]
    assert rel == {"rel_sys_id": REL, "direction": "outbound", "type": "Runs on::Runs", "type_sys_id": TYPE,
                   "target_name": "app01", "target_sys_id": OTHER, "target_role": "child"}
    assert "attributes" not in result


def test_get_relations_rejects_invalid_sys_id(config, auth):
    result = cmdb.get_cmdb_ci_relations(config, auth, cmdb.GetCmdbCiRelationsParams(
        class_name="cmdb_ci", sys_id="web01"))
    assert not result["success"]


@patch("requests.get")
def test_get_relations_reports_http_error_with_role_hint(mock_get, config, auth):
    mock_get.return_value = resp({"error": {"message": "User Not Authenticated"}}, status=403)
    result = cmdb.get_cmdb_ci_relations(config, auth, cmdb.GetCmdbCiRelationsParams(
        class_name="cmdb_ci", sys_id=CI))
    assert not result["success"]
    assert "403" in result["message"] and "itil" in result["message"]


@patch("requests.post")
@patch("requests.get")
def test_add_relation_resolves_type_name_and_posts_body(mock_get, mock_post, config, auth):
    mock_get.return_value = resp({"result": [{"sys_id": TYPE, "name": "Runs on::Runs"}]})
    mock_post.return_value = resp({"result": {"outbound_relations": [
        {"sys_id": REL, "type": {"value": TYPE, "display_value": "Runs on::Runs"},
         "target": {"value": OTHER, "display_value": "app01"}}]}})

    result = cmdb.add_cmdb_ci_relation(config, auth, cmdb.AddCmdbCiRelationParams(
        class_name="cmdb_ci_linux_server", sys_id=CI, target_sys_id=OTHER,
        relation_type="Runs on::Runs", source="ServiceNow"))

    assert result["success"]
    assert result["relation"]["rel_sys_id"] == REL
    assert mock_post.call_args.args[0].endswith(f"/cmdb/instance/cmdb_ci_linux_server/{CI}/relation")
    assert mock_post.call_args.kwargs["json"] == {
        "outbound_relations": [{"target": OTHER, "type": TYPE}], "source": "ServiceNow"}


@patch("requests.post")
def test_add_relation_rejects_invalid_source_and_self_relation(mock_post, config, auth):
    bad_source = cmdb.add_cmdb_ci_relation(config, auth, cmdb.AddCmdbCiRelationParams(
        class_name="cmdb_ci", sys_id=CI, target_sys_id=OTHER, relation_type=TYPE, source="SCCM"))
    self_rel = cmdb.add_cmdb_ci_relation(config, auth, cmdb.AddCmdbCiRelationParams(
        class_name="cmdb_ci", sys_id=CI, target_sys_id=CI, relation_type=TYPE, source="ServiceNow"))
    assert not bad_source["success"] and "discovery_source" in bad_source["message"]
    assert not self_rel["success"]
    mock_post.assert_not_called()


RUNS_ON = "60bc4e22c0a8010e01f074cbe6bd73c3"
DEPENDS_ON = "1a9cb166f1571100a92eb60da2bce5c5"


def _rel_record(type_sys_id=RUNS_ON):
    """Application (CI, parent) -[type]-> Windows server (OTHER, child), as created live."""
    return resp({"result": {
        "parent": {"value": CI, "display_value": "mcp-test-app-01"},
        "child": {"value": OTHER, "display_value": "mcp-test-srv-01"},
        "type": {"value": type_sys_id, "display_value": "Runs on::Runs"},
        "parent.sys_class_name": {"value": "cmdb_ci_appl", "display_value": "Application"},
        "child.sys_class_name": {"value": "cmdb_ci_win_server", "display_value": "Windows Server"},
    }})


# Meta API answers as seen live: Application Rule is dependent and depends on
# cmdb_ci_appl -[Runs on]-> cmdb_ci_hardware; the Hardware Rule is independent.
APPL_META = resp({"result": {"identification_rules": {
    "name": "Application Rule", "is_independent": False,
    "depends_on": [{"parent": "cmdb_ci_appl", "relation_type": RUNS_ON, "child": "cmdb_ci_hardware"}]}}})
SERVER_META = resp({"result": {"identification_rules": {"name": "Hardware Rule", "is_independent": True}}})


@patch("requests.delete")
@patch("requests.get")
def test_delete_relation_refuses_dependent_relationship_where_parent_is_dependent(mock_get, mock_delete, config, auth):
    """Regression (found live): for 'Runs on' the dependent CI is the PARENT, not the child."""
    mock_get.side_effect = [_rel_record(), APPL_META, SERVER_META]
    result = cmdb.delete_cmdb_ci_relation(config, auth, cmdb.DeleteCmdbCiRelationParams(
        class_name="cmdb_ci_appl", sys_id=CI, rel_sys_id=REL))

    assert not result["success"]
    assert "dependent relationship" in result["message"] and "Application Rule" in result["message"]
    mock_delete.assert_not_called()


@patch("requests.delete")
@patch("requests.get")
def test_delete_relation_deletes_non_dependent_relationship(mock_get, mock_delete, config, auth):
    mock_get.side_effect = [_rel_record(type_sys_id=DEPENDS_ON), APPL_META, SERVER_META]
    mock_delete.return_value = resp({})
    result = cmdb.delete_cmdb_ci_relation(config, auth, cmdb.DeleteCmdbCiRelationParams(
        class_name="cmdb_ci_appl", sys_id=CI, rel_sys_id=REL))

    assert result["success"]
    assert mock_delete.call_args.args[0].endswith(f"/cmdb/instance/cmdb_ci_appl/{CI}/relation/{REL}")


@patch("requests.delete")
@patch("requests.get")
def test_delete_relation_refuses_when_check_fails(mock_get, mock_delete, config, auth):
    mock_get.side_effect = [_rel_record(), resp({"error": {"message": "boom"}}, status=500)]
    result = cmdb.delete_cmdb_ci_relation(config, auth, cmdb.DeleteCmdbCiRelationParams(
        class_name="cmdb_ci_appl", sys_id=CI, rel_sys_id=REL))
    assert not result["success"] and "Could not verify" in result["message"]
    mock_delete.assert_not_called()


@patch("requests.delete")
@patch("requests.get")
def test_delete_relation_allow_dependent_skips_check(mock_get, mock_delete, config, auth):
    mock_get.return_value = _rel_record()
    mock_delete.return_value = resp({})
    result = cmdb.delete_cmdb_ci_relation(config, auth, cmdb.DeleteCmdbCiRelationParams(
        class_name="cmdb_ci_appl", sys_id=CI, rel_sys_id=REL, allow_dependent=True))
    assert result["success"]
    assert mock_get.call_count == 1  # no identification rule lookup


@patch("requests.delete")
@patch("requests.get")
def test_delete_relation_rejects_relation_of_other_ci(mock_get, mock_delete, config, auth):
    mock_get.return_value = _rel_record()
    result = cmdb.delete_cmdb_ci_relation(config, auth, cmdb.DeleteCmdbCiRelationParams(
        class_name="cmdb_ci_appl", sys_id="e" * 32, rel_sys_id=REL, allow_dependent=True))
    assert not result["success"]
    mock_delete.assert_not_called()


@patch("requests.post")
def test_missing_api_gets_plugin_hint(mock_post, config, auth):
    """Seen live: SG Services API without the sn_service_graph plugin."""
    mock_post.return_value = resp({"error": {"message": "Requested URI does not represent any resource"}}, status=400)
    result = app.find_app_service(config, auth, app.FindAppServiceParams(
        service=app.AppServiceIdentifier(ire_fields={"name": "Shop"})))
    assert not result["success"] and "plugin" in result["message"]


# ---------------------------------------------------------------------------
# Class meta, IRE, payload tables, Discovery results
# ---------------------------------------------------------------------------


@patch("requests.get")
def test_get_class_meta(mock_get, config, auth):
    rel_rule = {"parent": "cmdb_ci_linux_server", "relation_type": RUNS_ON, "child": "cmdb_ci_appl"}
    mock_get.return_value = resp({"result": {
        "name": "cmdb_ci_linux_server", "label": "Linux Server", "parent": "cmdb_ci_server",
        "children": ["x", "y"],
        "identification_rules": {"name": "Hardware Rule", "is_independent": True,
                                 "identifiers": [{"order": 100, "attributes": "serial_number", "extra": 1}],
                                 "related_rules": [{"table": "cmdb_key_value"}]},
        "relationship_rules": [rel_rule, dict(rel_rule)],
        "attributes": [{"element": "name"}, {"element": "serial_number"}]}})

    compact = cmdb.get_cmdb_class_meta(config, auth, cmdb.GetCmdbClassMetaParams(class_name="cmdb_ci_linux_server"))
    meta = compact["class_meta"]
    assert compact["success"]
    assert mock_get.call_args.args[0] == f"{INSTANCE}/api/now/cmdb/meta/cmdb_ci_linux_server"
    assert meta["attribute_count"] == 2 and meta["child_class_count"] == 2
    assert meta["relationship_rule_count"] == 1  # duplicates removed
    assert meta["identification_rule"]["identifiers"][0]["attributes"] == "serial_number"
    assert meta["identification_rule"]["related_rule_count"] == 1
    assert "children" not in meta and "relationship_rules" not in meta and "attributes" not in meta

    detailed = cmdb.get_cmdb_class_meta(config, auth, cmdb.GetCmdbClassMetaParams(
        class_name="cmdb_ci_linux_server", include_details=True))["class_meta"]
    assert detailed["children"] == ["x", "y"] and detailed["relationship_rules"] == [rel_rule]


@pytest.mark.parametrize("simulate,enhanced,suffix", [
    (False, False, "/identifyreconcile"),
    (False, True, "/identifyreconcile/enhanced"),
    (True, False, "/identifyreconcile/query"),
    (True, True, "/identifyreconcile/queryEnhanced"),
])
@patch("requests.post")
def test_identify_reconcile_endpoint_selection(mock_post, simulate, enhanced, suffix, config, auth):
    mock_post.return_value = resp({"result": {"items": [
        {"className": "cmdb_ci_linux_server", "operation": "INSERT", "sysId": CI}], "hasError": False}})
    result = cmdb.identify_reconcile_cis(config, auth, cmdb.IdentifyReconcileCisParams(
        items=[{"className": "cmdb_ci_linux_server", "values": {"name": "web01"}}],
        data_source="ServiceNow", simulate=simulate, enhanced=enhanced))

    assert result["success"]
    assert mock_post.call_args.args[0] == f"{INSTANCE}/api/now{suffix}"
    assert mock_post.call_args.kwargs["params"]["sysparm_data_source"] == "ServiceNow"
    assert result["items"][0]["operation"] == "INSERT"


@patch("requests.post")
def test_identify_reconcile_validation_and_errors(mock_post, config, auth):
    no_class = cmdb.identify_reconcile_cis(config, auth, cmdb.IdentifyReconcileCisParams(
        items=[{"values": {"name": "x"}}], data_source="ServiceNow"))
    options_without_enhanced = cmdb.identify_reconcile_cis(config, auth, cmdb.IdentifyReconcileCisParams(
        items=[{"className": "cmdb_ci"}], data_source="ServiceNow", options="generate_summary:true"))
    assert not no_class["success"] and not options_without_enhanced["success"]
    mock_post.assert_not_called()

    mock_post.return_value = resp({"result": {"items": [{"className": "cmdb_ci", "operation": "NO_CHANGE",
                                                         "errors": [{"error": "MULTI_MATCH"}]}], "hasError": True}})
    with_error = cmdb.identify_reconcile_cis(config, auth, cmdb.IdentifyReconcileCisParams(
        items=[{"className": "cmdb_ci"}], data_source="ServiceNow", enhanced=True, options="generate_summary:true"))
    assert not with_error["success"] and with_error["has_error"]
    assert mock_post.call_args.kwargs["params"]["options"] == "generate_summary:true"


@patch("requests.get")
def test_list_partial_payloads_truncates_and_strips_sys_fields(mock_get, config, auth):
    mock_get.return_value = resp({"result": [
        {"sys_id": "1", "sys_created_on": "2026-11-27", "sys_mod_count": "3", "payload": "x" * 50}]})
    result = cmdb.list_ire_partial_payloads(config, auth, cmdb.ListIrePayloadsParams(max_field_chars=10))
    record = result["records"][0]
    assert "sys_mod_count" not in record and record["sys_id"] == "1"
    assert record["payload"].startswith("x" * 10 + "... [truncated, 50 chars]")
    assert mock_get.call_args.args[0].endswith("/table/cmdb_ire_partial_payloads")


@patch("requests.get")
def test_get_discovery_ci_results_counts_and_filters(mock_get, config, auth):
    with patch.object(cmdb, "_resolve_record", return_value={"sys_id": "f" * 32, "number": "DIS001", "state": "Completed"}):
        mock_get.return_value = resp({"result": [
            {"source": "10.0.0.1", "cmdb_ci": "win01", "last_state": "Created CI", "issues": "0"},
            {"source": "10.0.0.2", "cmdb_ci": "", "last_state": "Classify failed", "issues": "2"},
        ]})
        result = cmdb.get_discovery_ci_results(config, auth, cmdb.GetDiscoveryCiResultsParams(
            status_id="DIS001", only_problems=True))

    assert result["success"]
    assert result["last_state_counts"] == {"Created CI": 1, "Classify failed": 1}
    assert [d["ip"] for d in result["devices"]] == ["10.0.0.2"]
    assert mock_get.call_args.kwargs["params"]["sysparm_query"].startswith("status=" + "f" * 32)


# ---------------------------------------------------------------------------
# CI Lifecycle
# ---------------------------------------------------------------------------


@patch("requests.post")
def test_set_ci_action_sends_query_parameters(mock_post, config, auth):
    mock_post.return_value = resp({"result": {"result": "true", "errors": []}})
    result = life.set_ci_action(config, auth, life.SetCiActionParams(
        sys_ids=[CI, OTHER], action_name="Patching", requestor_id="req1", lease_time="02:00:00"))

    assert result["success"]
    assert mock_post.call_args.args[0] == f"{INSTANCE}/api/now/cilifecyclemgmt/actions"
    assert mock_post.call_args.kwargs["params"] == {
        "sysIds": f"{CI},{OTHER}", "actionName": "Patching", "requestorId": "req1", "leaseTime": "02:00:00"}


@patch("requests.post")
def test_set_ci_action_validation_and_platform_errors(mock_post, config, auth):
    bad_lease = life.set_ci_action(config, auth, life.SetCiActionParams(
        sys_ids=[CI], action_name="Patching", requestor_id="r", lease_time="2h"))
    assert not bad_lease["success"]
    mock_post.assert_not_called()

    mock_post.return_value = resp({"result": {"result": "false", "errors": [
        {"error": "NOT_ALLOWED_CI_ACTION", "message": "Patching not allowed in DR Standby"}]}})
    blocked = life.set_ci_action(config, auth, life.SetCiActionParams(
        sys_ids=[CI], action_name="Patching", requestor_id="r"))
    assert not blocked["success"] and "NOT_ALLOWED_CI_ACTION" in blocked["message"]
    assert "Hint" not in blocked["message"]

    # Seen live: action not configured on the instance -> hint
    mock_post.return_value = resp({"result": {"result": False, "errors": [
        {"error": "INVALID_CI_ACTION", "message": "Invalid CI Action [Patching]"}]}})
    unconfigured = life.set_ci_action(config, auth, life.SetCiActionParams(
        sys_ids=[CI], action_name="Patching", requestor_id="r"))
    assert "Hint" in unconfigured["message"] and "not defined" in unconfigured["message"]


@patch("requests.get")
def test_get_ci_lifecycle_state(mock_get, config, auth):
    mock_get.side_effect = [
        resp({"result": {"operationalState": "Repair in Progress", "result": True}}),
        resp({"result": {"ciActions": ["no_active_action"], "result": True}}),
    ]
    result = life.get_ci_lifecycle_state(config, auth, life.GetCiLifecycleStateParams(sys_id=CI))
    assert result["operational_state"] == "Repair in Progress"
    assert result["active_actions"] == []


@patch("requests.get")
def test_check_lifecycle_rule(mock_get, config, auth):
    missing = life.check_ci_lifecycle_rule(config, auth, life.CheckCiLifecycleRuleParams(
        check="transition_not_allowed", ci_class="cmdb_ci_computer", ops_label="Retired"))
    assert not missing["success"]

    mock_get.return_value = resp({"result": True})
    result = life.check_ci_lifecycle_rule(config, auth, life.CheckCiLifecycleRuleParams(
        check="transition_not_allowed", ci_class="cmdb_ci_computer", ops_label="Retired",
        transition_ops_label="DR Standby"))
    assert result["result"] is True and "NOT allowed" in result["message"]
    assert mock_get.call_args.args[0].endswith("/cilifecyclemgmt/notAllowedOpsTransition")


@patch("requests.post")
def test_register_operator_returns_requestor_id(mock_post, config, auth):
    mock_post.return_value = resp({"result": {"result": True, "requestorId": "6f99"}})
    result = life.register_ci_lifecycle_operator(config, auth, life.RegisterCiLifecycleOperatorParams())
    assert result["success"] and result["requestor_id"] == "6f99"


# ---------------------------------------------------------------------------
# Application Services
# ---------------------------------------------------------------------------


@patch("requests.post")
def test_register_app_service_body_and_limit(mock_post, config, auth):
    too_many = app.register_app_service(config, auth, app.RegisterAppServiceParams(
        name="Shop", relationships={"business_app": [{"number": f"APM{i}"} for i in range(26)]}))
    assert not too_many["success"]
    mock_post.assert_not_called()

    mock_post.return_value = resp({"result": {"status": "Insert", "message": "Service registered successfully",
                                              "app_service": {"name": "Shop", "sys_id": CI}}})
    result = app.register_app_service(config, auth, app.RegisterAppServiceParams(
        name="Shop", ire_fields={"environment": "Test"}, tags=[{"key": "app", "value": "shop"}]))
    assert result["success"] and result["status"] == "Insert"
    assert mock_post.call_args.args[0] == f"{INSTANCE}/api/sn_service_graph/sg_services/app_service/register"
    assert mock_post.call_args.kwargs["json"] == {
        "environment": "Test", "name": "Shop", "tags": [{"key": "app", "value": "shop"}]}


@patch("requests.post")
def test_populate_requires_companion_field(mock_post, config, auth):
    missing = app.populate_app_service(config, auth, app.PopulateAppServiceParams(
        service=app.AppServiceIdentifier(number="SNSVC1"), population_type="cmdb_group"))
    assert not missing["success"]
    mock_post.assert_not_called()

    mock_post.return_value = resp({"result": {"status": "success"}})
    result = app.populate_app_service(config, auth, app.PopulateAppServiceParams(
        service=app.AppServiceIdentifier(number="SNSVC1"), population_type="cmdb_group", group_id="g1"))
    assert result["success"]
    assert mock_post.call_args.kwargs["json"] == {
        "number": "SNSVC1", "population_method": {"type": "cmdb_group", "group_id": "g1"}}


@patch("requests.post")
def test_find_app_service_returns_key_fields_by_default(mock_post, config, auth):
    record = {"sys_id": CI, "number": "SNSVC0001001", "name": "Shop", "invoice_number": None,
              "cost_cc": "USD", "relationships": []}
    mock_post.return_value = resp({"result": record})
    ident = app.AppServiceIdentifier(number="SNSVC0001001")

    compact = app.find_app_service(config, auth, app.FindAppServiceParams(service=ident))
    full = app.find_app_service(config, auth, app.FindAppServiceParams(service=ident, include_all_fields=True))

    assert compact["app_service"] == {"sys_id": CI, "number": "SNSVC0001001", "name": "Shop", "relationships": []}
    assert full["app_service"] == record


@patch("requests.post")
def test_set_state_and_find_need_identifier(mock_post, config, auth):
    no_id = app.find_app_service(config, auth, app.FindAppServiceParams(service=app.AppServiceIdentifier()))
    assert not no_id["success"]

    mock_post.return_value = resp({"result": {"status": "success"}})
    result = app.set_app_service_state(config, auth, app.SetAppServiceStateParams(
        service=app.AppServiceIdentifier(sys_id=CI, number="ignored-by-platform"), state="RETIRE"))
    assert result["success"]
    assert mock_post.call_args.kwargs["json"] == {"number": "ignored-by-platform", "sys_id": CI, "state": "RETIRE"}
