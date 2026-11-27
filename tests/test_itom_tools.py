import unittest
from unittest.mock import MagicMock, patch

import requests

from servicenow_mcp.auth.auth_manager import AuthManager
from servicenow_mcp.tools import itom_tools
from servicenow_mcp.tools.itom_tools import (
    CreateCmdbClassInfoParams,
    CreateCmdbDataRefreshRuleParams,
    CreateCmdbDynamicReconciliationRuleParams,
    CreateCmdbIdentificationRuleParams,
    CreateCmdbIreDataSourceRuleParams,
    CreateCmdbMultisourceRecomputeTaskParams,
    CreateCmdbReconciliationRuleParams,
    GetCmdbCiParams,
    GetCmdbClassInfoParams,
    GetCmdbMultisourceColumnMappingParams,
    GetCmdbMultisourceRecomputeTaskParams,
    GetDiscoveryScheduleParams,
    GetDiscoveryStatusParams,
    GetMidServerParams,
    GetMultisourceCmdbStatusParams,
    IdentifierEntryParams,
    ListCmdbCiTablesParams,
    ListCmdbCisParams,
    ListCmdbDataRefreshRulesParams,
    ListCmdbDatasourceLastUpdateParams,
    ListCmdbDynamicReconciliationRulesParams,
    ListCmdbIreDataSourceRulesParams,
    ListCmdbMultisourceDataParams,
    ListCmdbMultisourceRecomputeTasksParams,
    ListCmdbMultisourceValueConflictsParams,
    ListCmdbPrincipalClassesParams,
    ListCmdbReconciliationRulesParams,
    ListDiscoveryLogsParams,
    ListDiscoveryScheduleParams,
    ListDiscoveryStatusParams,
    ListItomTableFieldsParams,
    ListMidServersParams,
    PostCmdbCiParams,
    ReconciliationEntryParams,
    SimulateCmdbIdentificationParams,
    UpdateCmdbClassInfoParams,
    UpdateCmdbDataRefreshRuleParams,
    UpdateCmdbDynamicReconciliationRuleParams,
    UpdateCmdbIreDataSourceRuleParams,
    UpdateCmdbReconciliationRuleParams,
    create_cmdb_class_info,
    create_cmdb_data_refresh_rule,
    create_cmdb_dynamic_reconciliation_rule,
    create_cmdb_identification_rule,
    create_cmdb_ire_data_source_rule,
    create_cmdb_multisource_recompute_task,
    create_cmdb_reconciliation_rule,
    get_cmdb_ci,
    get_cmdb_class_info,
    get_cmdb_multisource_column_mapping,
    get_cmdb_multisource_recompute_task,
    get_discovery_schedule,
    get_discovery_status,
    get_mid_server,
    get_multisource_cmdb_status,
    list_cmdb_ci_tables,
    list_cmdb_cis,
    list_cmdb_data_refresh_rules,
    list_cmdb_datasource_last_update,
    list_cmdb_dynamic_reconciliation_rules,
    list_cmdb_ire_data_source_rules,
    list_cmdb_multisource_data,
    list_cmdb_multisource_recompute_tasks,
    list_cmdb_multisource_value_conflicts,
    list_cmdb_principal_classes,
    list_cmdb_reconciliation_rules,
    list_discovery_logs,
    list_discovery_schedules,
    list_discovery_status,
    list_itom_table_fields,
    list_mid_servers,
    post_cmdb_ci,
    simulate_cmdb_identification,
    update_cmdb_class_info,
    update_cmdb_data_refresh_rule,
    update_cmdb_dynamic_reconciliation_rule,
    update_cmdb_ire_data_source_rule,
    update_cmdb_reconciliation_rule,
)
from servicenow_mcp.utils.config import AuthConfig, AuthType, BasicAuthConfig, ServerConfig


class TestItomTools(unittest.TestCase):
    def setUp(self):
        auth_config = AuthConfig(
            type=AuthType.BASIC, basic=BasicAuthConfig(username="test", password="test")
        )
        self.config = ServerConfig(
            instance_url="https://dev12345.service-now.com", auth=auth_config
        )
        itom_tools._TABLE_FIELDS_CACHE.clear()
        itom_tools._CMDB_TABLES_CACHE = None
        itom_tools._DISCOVERY_SOURCE_CHOICES_CACHE = None
        itom_tools._MULTISOURCE_COLUMN_METADATA_CACHE = None
        self.auth_manager = MagicMock(spec=AuthManager)
        self.auth_manager.get_headers.return_value = {"Authorization": "Bearer FAKE_TOKEN"}

    def _discovery_source_choices_response(self):
        return self._mock_response(
            [{"value": "ServiceNow"}, {"value": "OpenView"}, {"value": "Altiris"}]
        )

    def _mock_response(self, result):
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {"result": result}
        return mock_response

    # --- CMDB CI ---

    @patch("requests.get")
    def test_list_cmdb_cis_success(self, mock_get):
        mock_get.return_value = self._mock_response(
            [
                {
                    "sys_id": "abc123",
                    "name": "web-server-01",
                    "sys_class_name": "cmdb_ci_server",
                    "operational_status": "Operational",
                    "install_status": "Installed",
                    "ip_address": "10.0.0.5",
                }
            ]
        )

        result = list_cmdb_cis(self.config, self.auth_manager, ListCmdbCisParams(limit=5))

        self.assertTrue(result["success"])
        self.assertEqual(len(result["configuration_items"]), 1)
        self.assertEqual(result["configuration_items"][0]["name"], "web-server-01")

    @patch("requests.get")
    def test_get_cmdb_ci_by_sys_id_found(self, mock_get):
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "result": {
                "sys_id": "a" * 32,
                "name": "web-server-01",
                "sys_class_name": "cmdb_ci_server",
                "operational_status": "Operational",
            }
        }
        mock_get.return_value = mock_response

        result = get_cmdb_ci(self.config, self.auth_manager, GetCmdbCiParams(ci_id="a" * 32))

        self.assertTrue(result["success"])
        self.assertEqual(result["configuration_item"]["name"], "web-server-01")

    @patch("requests.get")
    def test_list_cmdb_cis_filters_by_serial_number(self, mock_get):
        mock_get.return_value = self._mock_response(
            [{"sys_id": "abc123", "name": "web-server-01", "serial_number": "SN-12345"}]
        )

        result = list_cmdb_cis(
            self.config, self.auth_manager, ListCmdbCisParams(serial_number="SN-12345")
        )

        self.assertTrue(result["success"])
        self.assertEqual(result["configuration_items"][0]["serial_number"], "SN-12345")
        sysparm_query = mock_get.call_args.kwargs["params"]["sysparm_query"]
        self.assertIn("serial_numberLIKESN-12345", sysparm_query)

    @patch("requests.get")
    def test_get_cmdb_ci_by_serial_number_found(self, mock_get):
        mock_get.return_value = self._mock_response(
            [{"sys_id": "abc123", "name": "web-server-01", "serial_number": "SN-12345"}]
        )

        result = get_cmdb_ci(self.config, self.auth_manager, GetCmdbCiParams(ci_id="SN-12345"))

        self.assertTrue(result["success"])
        self.assertEqual(result["configuration_item"]["serial_number"], "SN-12345")
        sysparm_query = mock_get.call_args.kwargs["params"]["sysparm_query"]
        self.assertIn("name=SN-12345", sysparm_query)
        self.assertIn("serial_number=SN-12345", sysparm_query)

    @patch("requests.get")
    def test_get_cmdb_ci_by_name_not_found(self, mock_get):
        mock_get.return_value = self._mock_response([])

        result = get_cmdb_ci(self.config, self.auth_manager, GetCmdbCiParams(ci_id="no-such-ci"))

        self.assertFalse(result["success"])
        self.assertIn("not found", result["message"])

    # --- Discovery Schedule ---

    @patch("requests.get")
    def test_list_discovery_schedules_success(self, mock_get):
        mock_get.return_value = self._mock_response(
            [{"sys_id": "sched1", "name": "Nightly Scan", "active": "true"}]
        )

        result = list_discovery_schedules(
            self.config, self.auth_manager, ListDiscoveryScheduleParams(limit=5)
        )

        self.assertTrue(result["success"])
        self.assertEqual(result["discovery_schedules"][0]["name"], "Nightly Scan")
        self.assertTrue(result["discovery_schedules"][0]["active"])

    @patch("requests.get")
    def test_get_discovery_schedule_not_found(self, mock_get):
        mock_get.return_value = self._mock_response([])

        result = get_discovery_schedule(
            self.config, self.auth_manager, GetDiscoveryScheduleParams(schedule_id="missing")
        )

        self.assertFalse(result["success"])

    # --- Discovery Status ---

    @patch("requests.get")
    def test_list_discovery_status_success(self, mock_get):
        mock_get.return_value = self._mock_response(
            [{"sys_id": "st1", "number": "DSTAT0001", "state": "Complete"}]
        )

        result = list_discovery_status(
            self.config, self.auth_manager, ListDiscoveryStatusParams(limit=5)
        )

        self.assertTrue(result["success"])
        self.assertEqual(result["discovery_status_records"][0]["state"], "Complete")

    @patch("requests.get")
    def test_get_discovery_status_by_number(self, mock_get):
        mock_get.return_value = self._mock_response(
            [{"sys_id": "st1", "number": "DSTAT0001", "state": "Complete"}]
        )

        result = get_discovery_status(
            self.config, self.auth_manager, GetDiscoveryStatusParams(status_id="DSTAT0001")
        )

        self.assertTrue(result["success"])
        self.assertEqual(result["discovery_status"]["number"], "DSTAT0001")

    # --- Discovery Log ---

    @patch("requests.get")
    def test_list_discovery_logs_success(self, mock_get):
        mock_get.return_value = self._mock_response(
            [{"sys_id": "log1", "short_message": "Shazzam probe complete"}]
        )

        result = list_discovery_logs(
            self.config, self.auth_manager, ListDiscoveryLogsParams(limit=5)
        )

        self.assertTrue(result["success"])
        self.assertEqual(len(result["discovery_logs"]), 1)

    # --- MID Server ---

    @patch("requests.get")
    def test_list_mid_servers_success(self, mock_get):
        mock_get.return_value = self._mock_response(
            [{"sys_id": "mid1", "name": "MID01", "status": "Up", "validated": "Validated"}]
        )

        result = list_mid_servers(
            self.config, self.auth_manager, ListMidServersParams(limit=5)
        )

        self.assertTrue(result["success"])
        self.assertEqual(result["mid_servers"][0]["status"], "Up")

    @patch("requests.get")
    def test_get_mid_server_by_name_found(self, mock_get):
        mock_get.return_value = self._mock_response(
            [{"sys_id": "mid1", "name": "MID01", "status": "Up"}]
        )

        result = get_mid_server(
            self.config, self.auth_manager, GetMidServerParams(mid_server_id="MID01")
        )

        self.assertTrue(result["success"])
        self.assertEqual(result["mid_server"]["name"], "MID01")

    @patch("requests.get")
    def test_list_itom_table_fields_success_and_cached(self, mock_get):
        mock_get.return_value = self._mock_response(
            [
                {"element": "name", "column_label": "Name", "internal_type": "string"},
                {"element": "ip_address", "column_label": "IP Address", "internal_type": "string"},
            ]
        )

        result = list_itom_table_fields(
            self.config, self.auth_manager, ListItomTableFieldsParams(table="cmdb_ci")
        )

        self.assertTrue(result["success"])
        self.assertEqual(len(result["fields"]), 2)
        self.assertEqual(mock_get.call_count, 1)

        # second call for the same table should be served from cache, no new request
        list_itom_table_fields(
            self.config, self.auth_manager, ListItomTableFieldsParams(table="cmdb_ci")
        )
        self.assertEqual(mock_get.call_count, 1)

    @patch("requests.get")
    def test_get_cmdb_ci_with_valid_field(self, mock_get):
        dictionary_response = self._mock_response(
            [{"element": "ip_address", "column_label": "IP Address", "internal_type": "string"}]
        )
        ci_response = self._mock_response(
            [{"sys_id": "abc123", "name": "web-server-01", "ip_address": "10.0.0.5"}]
        )
        mock_get.side_effect = [dictionary_response, ci_response]

        result = get_cmdb_ci(
            self.config, self.auth_manager, GetCmdbCiParams(ci_id="10.0.0.5", field="ip_address")
        )

        self.assertTrue(result["success"])
        self.assertEqual(result["configuration_item"]["ip_address"], "10.0.0.5")
        ci_query = mock_get.call_args_list[1].kwargs["params"]["sysparm_query"]
        self.assertEqual(ci_query, "ip_address=10.0.0.5")

    @patch("requests.get")
    def test_get_cmdb_ci_with_invalid_field(self, mock_get):
        mock_get.return_value = self._mock_response(
            [{"element": "ip_address", "column_label": "IP Address", "internal_type": "string"}]
        )

        result = get_cmdb_ci(
            self.config,
            self.auth_manager,
            GetCmdbCiParams(ci_id="whatever", field="not_a_real_field"),
        )

        self.assertFalse(result["success"])
        self.assertIn("Unknown field", result["message"])
        # only the sys_dictionary lookup should have happened, not a cmdb_ci query
        self.assertEqual(mock_get.call_count, 1)

    @patch("requests.get")
    def test_list_cmdb_cis_request_failure(self, mock_get):
        import requests

        mock_get.side_effect = requests.RequestException("boom")

        result = list_cmdb_cis(self.config, self.auth_manager, ListCmdbCisParams())

        self.assertFalse(result["success"])
        self.assertEqual(result["configuration_items"], [])

    # --- CMDB table hierarchy (list_cmdb_ci_tables) ---

    @patch("requests.get")
    def test_list_cmdb_ci_tables_walks_hierarchy(self, mock_get):
        root_id = "a" * 32
        child_id = "b" * 32
        grandchild_id = "c" * 32
        root_response = self._mock_response(
            [{"sys_id": root_id, "name": "cmdb_ci", "label": "Configuration Item"}]
        )
        level1_response = self._mock_response(
            [
                {
                    "sys_id": child_id,
                    "name": "cmdb_ci_hardware",
                    "label": "Hardware",
                    "super_class": {"value": root_id},
                }
            ]
        )
        level2_response = self._mock_response(
            [
                {
                    "sys_id": grandchild_id,
                    "name": "cmdb_ci_computer",
                    "label": "Computer",
                    "super_class": {"value": child_id},
                }
            ]
        )
        level3_response = self._mock_response([])
        mock_get.side_effect = [root_response, level1_response, level2_response, level3_response]

        result = list_cmdb_ci_tables(self.config, self.auth_manager, ListCmdbCiTablesParams())

        self.assertTrue(result["success"])
        by_name = {t["name"]: t for t in result["tables"]}
        self.assertEqual(set(by_name), {"cmdb_ci", "cmdb_ci_hardware", "cmdb_ci_computer"})
        self.assertIsNone(by_name["cmdb_ci"]["parent_table"])
        self.assertEqual(by_name["cmdb_ci_hardware"]["parent_table"], "cmdb_ci")
        self.assertEqual(by_name["cmdb_ci_computer"]["parent_table"], "cmdb_ci_hardware")
        self.assertEqual(mock_get.call_count, 4)

        # second call should be served entirely from cache
        list_cmdb_ci_tables(self.config, self.auth_manager, ListCmdbCiTablesParams())
        self.assertEqual(mock_get.call_count, 4)

    # --- get_cmdb_ci with `table` ---

    @patch("requests.get")
    def test_get_cmdb_ci_with_table_surfaces_additional_fields(self, mock_get):
        itom_tools._CMDB_TABLES_CACHE = [
            {"name": "cmdb_ci", "label": "Configuration Item"},
            {"name": "cmdb_ci_server", "label": "Server"},
        ]
        mock_get.return_value = self._mock_response(
            {
                "sys_id": "a" * 32,
                "name": "web-server-01",
                "sys_class_name": "cmdb_ci_server",
                "cpu_count": "4",
                "ram": "16384",
            }
        )

        result = get_cmdb_ci(
            self.config,
            self.auth_manager,
            GetCmdbCiParams(ci_id="a" * 32, table="cmdb_ci_server"),
        )

        self.assertTrue(result["success"])
        self.assertEqual(result["configuration_item"]["queried_table"], "cmdb_ci_server")
        self.assertEqual(result["configuration_item"]["additional_fields"]["cpu_count"], "4")
        self.assertEqual(result["configuration_item"]["additional_fields"]["ram"], "16384")

    def test_get_cmdb_ci_rejects_unknown_table(self):
        itom_tools._CMDB_TABLES_CACHE = [{"name": "cmdb_ci", "label": "Configuration Item"}]

        result = get_cmdb_ci(
            self.config,
            self.auth_manager,
            GetCmdbCiParams(ci_id="whatever", table="not_a_cmdb_table"),
        )

        self.assertFalse(result["success"])
        self.assertIn("Unknown or non-CMDB table", result["message"])

    # --- post_cmdb_ci ---

    @patch("requests.put")
    @patch("requests.get")
    def test_post_cmdb_ci_success(self, mock_get, mock_put):
        mock_get.return_value = self._mock_response(
            [{"element": "comments", "column_label": "Comments", "internal_type": "string"}]
        )
        mock_put_response = MagicMock()
        mock_put_response.status_code = 200
        mock_put_response.json.return_value = {
            "result": {
                "sys_id": "a" * 32,
                "name": "web-server-01",
                "sys_updated_on": "2026-09-11 10:00:00",
            }
        }
        mock_put.return_value = mock_put_response

        result = post_cmdb_ci(
            self.config,
            self.auth_manager,
            PostCmdbCiParams(sys_id="a" * 32, fields={"comments": "test"}),
        )

        self.assertTrue(result["success"])
        self.assertEqual(result["configuration_item"]["name"], "web-server-01")
        self.assertEqual(result["configuration_item"]["updated_fields"], ["comments"])
        mock_put.assert_called_once()
        self.assertEqual(mock_put.call_args.kwargs["json"], {"comments": "test"})

    def test_post_cmdb_ci_rejects_invalid_sys_id(self):
        result = post_cmdb_ci(
            self.config,
            self.auth_manager,
            PostCmdbCiParams(sys_id="not-a-sys-id", fields={"comments": "x"}),
        )

        self.assertFalse(result["success"])
        self.assertIn("not a valid sys_id", result["message"])

    def test_post_cmdb_ci_rejects_empty_fields(self):
        result = post_cmdb_ci(
            self.config, self.auth_manager, PostCmdbCiParams(sys_id="a" * 32, fields={})
        )

        self.assertFalse(result["success"])
        self.assertIn("No fields", result["message"])

    def test_post_cmdb_ci_rejects_protected_field(self):
        result = post_cmdb_ci(
            self.config,
            self.auth_manager,
            PostCmdbCiParams(sys_id="a" * 32, fields={"sys_created_by": "hacker"}),
        )

        self.assertFalse(result["success"])
        self.assertIn("protected", result["message"])

    @patch("requests.get")
    def test_post_cmdb_ci_rejects_unknown_field(self, mock_get):
        mock_get.return_value = self._mock_response(
            [{"element": "comments", "column_label": "Comments", "internal_type": "string"}]
        )

        result = post_cmdb_ci(
            self.config,
            self.auth_manager,
            PostCmdbCiParams(sys_id="a" * 32, fields={"not_a_real_field": "x"}),
        )

        self.assertFalse(result["success"])
        self.assertIn("Unknown field", result["message"])

    def test_post_cmdb_ci_rejects_invalid_table(self):
        itom_tools._CMDB_TABLES_CACHE = [{"name": "cmdb_ci", "label": "Configuration Item"}]

        result = post_cmdb_ci(
            self.config,
            self.auth_manager,
            PostCmdbCiParams(sys_id="a" * 32, fields={"comments": "x"}, table="not_a_table"),
        )

        self.assertFalse(result["success"])
        self.assertIn("Unknown or non-CMDB table", result["message"])

    @patch("requests.put")
    @patch("requests.get")
    def test_post_cmdb_ci_not_found(self, mock_get, mock_put):
        mock_get.return_value = self._mock_response(
            [{"element": "comments", "column_label": "Comments", "internal_type": "string"}]
        )
        mock_put_response = MagicMock()
        mock_put_response.status_code = 404
        mock_put.return_value = mock_put_response

        result = post_cmdb_ci(
            self.config,
            self.auth_manager,
            PostCmdbCiParams(sys_id="a" * 32, fields={"comments": "x"}),
        )

        self.assertFalse(result["success"])
        self.assertIn("not found", result["message"])

    # --- create_cmdb_identification_rule ---

    @patch("requests.post")
    @patch("requests.get")
    def test_create_cmdb_identification_rule_success(self, mock_get, mock_post):
        itom_tools._CMDB_TABLES_CACHE = [
            {"name": "cmdb_ci", "label": "Configuration Item"},
            {"name": "cmdb_ci_linux_server", "label": "Linux Server"},
        ]
        mock_get.return_value = self._mock_response(
            [
                {"element": "serial_number", "column_label": "Serial number", "internal_type": "string"},
                {"element": "name", "column_label": "Name", "internal_type": "string"},
            ]
        )
        rule_response = self._mock_response(
            {
                "sys_id": "a" * 32,
                "name": "Linux Server Rule",
                "applies_to": "cmdb_ci_linux_server",
                "independent": "true",
                "active": "true",
            }
        )
        entry_response = self._mock_response(
            {
                "sys_id": "b" * 32,
                "table": "cmdb_ci_linux_server",
                "attributes": "serial_number",
                "order": "100",
                "allow_null_attribute": "false",
            }
        )
        mock_post.side_effect = [rule_response, entry_response]

        result = create_cmdb_identification_rule(
            self.config,
            self.auth_manager,
            CreateCmdbIdentificationRuleParams(
                table="cmdb_ci_linux_server",
                entries=[IdentifierEntryParams(attributes=["serial_number"])],
                name="Linux Server Rule",
            ),
        )

        self.assertTrue(result["success"])
        self.assertEqual(result["identification_rule"]["sys_id"], "a" * 32)
        self.assertEqual(len(result["identification_rule"]["entries"]), 1)
        self.assertEqual(mock_post.call_count, 2)

    def test_create_cmdb_identification_rule_rejects_invalid_table(self):
        itom_tools._CMDB_TABLES_CACHE = [{"name": "cmdb_ci", "label": "Configuration Item"}]

        result = create_cmdb_identification_rule(
            self.config,
            self.auth_manager,
            CreateCmdbIdentificationRuleParams(
                table="not_a_cmdb_table",
                entries=[IdentifierEntryParams(attributes=["name"])],
            ),
        )

        self.assertFalse(result["success"])
        self.assertIn("Unknown or non-CMDB table", result["message"])

    @patch("requests.get")
    def test_create_cmdb_identification_rule_rejects_unknown_attribute(self, mock_get):
        itom_tools._CMDB_TABLES_CACHE = [
            {"name": "cmdb_ci", "label": "Configuration Item"},
            {"name": "cmdb_ci_linux_server", "label": "Linux Server"},
        ]
        mock_get.return_value = self._mock_response(
            [{"element": "name", "column_label": "Name", "internal_type": "string"}]
        )

        result = create_cmdb_identification_rule(
            self.config,
            self.auth_manager,
            CreateCmdbIdentificationRuleParams(
                table="cmdb_ci_linux_server",
                entries=[IdentifierEntryParams(attributes=["not_a_real_field"])],
            ),
        )

        self.assertFalse(result["success"])
        self.assertIn("Unknown attribute", result["message"])

    @patch("requests.delete")
    @patch("requests.post")
    @patch("requests.get")
    def test_create_cmdb_identification_rule_rolls_back_on_entry_failure(
        self, mock_get, mock_post, mock_delete
    ):
        itom_tools._CMDB_TABLES_CACHE = [
            {"name": "cmdb_ci", "label": "Configuration Item"},
            {"name": "cmdb_ci_linux_server", "label": "Linux Server"},
        ]
        mock_get.return_value = self._mock_response(
            [{"element": "name", "column_label": "Name", "internal_type": "string"}]
        )
        rule_response = self._mock_response({"sys_id": "a" * 32, "name": "Linux Server Rule"})
        mock_post.side_effect = [rule_response, requests.RequestException("boom")]

        result = create_cmdb_identification_rule(
            self.config,
            self.auth_manager,
            CreateCmdbIdentificationRuleParams(
                table="cmdb_ci_linux_server",
                entries=[IdentifierEntryParams(attributes=["name"])],
            ),
        )

        self.assertFalse(result["success"])
        self.assertIn("rolled back", result["message"])
        mock_delete.assert_called_once()
        self.assertIn("a" * 32, mock_delete.call_args.args[0])

    # --- list_cmdb_reconciliation_rules ---

    @patch("requests.get")
    def test_list_cmdb_reconciliation_rules_success(self, mock_get):
        mock_get.return_value = self._mock_response(
            [
                {
                    "sys_id": "a" * 32,
                    "name": "Hardware Rule - Discovery",
                    "applies_to": "cmdb_ci_hardware",
                    "attributes": "ram,cpu_count",
                    "discovery_source": "ServiceNow Discovery",
                    "priority": "100",
                    "active": "true",
                    "condition": "",
                    "null_update": "",
                    "sys_overrides": "",
                }
            ]
        )

        result = list_cmdb_reconciliation_rules(
            self.config, self.auth_manager, ListCmdbReconciliationRulesParams(table="cmdb_ci")
        )

        self.assertTrue(result["success"])
        self.assertEqual(len(result["reconciliation_rules"]), 1)
        rule = result["reconciliation_rules"][0]
        self.assertEqual(rule["attributes"], ["ram", "cpu_count"])
        self.assertEqual(rule["scope"], "attribute_specific")
        self.assertTrue(rule["active"])

    @patch("requests.get")
    def test_list_cmdb_reconciliation_rules_filters_by_attribute_includes_whole_class_rows(
        self, mock_get
    ):
        mock_get.return_value = self._mock_response(
            [
                {
                    "sys_id": "a" * 32,
                    "name": "ram rule",
                    "applies_to": "cmdb_ci_hardware",
                    "attributes": "ram",
                    "discovery_source": "ServiceNow Discovery",
                    "priority": "100",
                    "active": "true",
                },
                {
                    "sys_id": "b" * 32,
                    "name": "cpu rule",
                    "applies_to": "cmdb_ci_hardware",
                    "attributes": "cpu_count",
                    "discovery_source": "ServiceNow Discovery",
                    "priority": "100",
                    "active": "true",
                },
                {
                    "sys_id": "c" * 32,
                    "name": "whole class rule",
                    "applies_to": "cmdb_ci_hardware",
                    "attributes": "",
                    "discovery_source": "Manual",
                    "priority": "200",
                    "active": "true",
                },
            ]
        )

        result = list_cmdb_reconciliation_rules(
            self.config,
            self.auth_manager,
            ListCmdbReconciliationRulesParams(table="cmdb_ci", attribute="ram"),
        )

        self.assertTrue(result["success"])
        names = {r["name"] for r in result["reconciliation_rules"]}
        self.assertEqual(names, {"ram rule", "whole class rule"})

    @patch("requests.get")
    def test_list_cmdb_reconciliation_rules_warns_when_attribute_fetch_hits_cap(self, mock_get):
        # attribute filtering fetches an unpaginated (sysparm_limit=1000) set
        # and filters client-side — if the raw fetch itself hit that cap,
        # matches beyond it could have been silently dropped before
        # filtering ever ran, so the tool must say so rather than imply
        # completeness.
        mock_get.return_value = self._mock_response(
            [
                {
                    "sys_id": f"{i:032x}",
                    "name": f"rule {i}",
                    "applies_to": "cmdb_ci_hardware",
                    "attributes": "",
                    "discovery_source": "ServiceNow",
                    "priority": str(i),
                    "active": "true",
                }
                for i in range(1000)
            ]
        )

        result = list_cmdb_reconciliation_rules(
            self.config,
            self.auth_manager,
            ListCmdbReconciliationRulesParams(table="cmdb_ci", attribute="ram"),
        )

        self.assertTrue(result["success"])
        self.assertIn("1000-row cap", result["message"])

    def test_list_cmdb_reconciliation_rules_rejects_invalid_table(self):
        itom_tools._CMDB_TABLES_CACHE = [
            {"name": "cmdb_ci", "label": "Configuration Item", "parent_table": None}
        ]

        result = list_cmdb_reconciliation_rules(
            self.config,
            self.auth_manager,
            ListCmdbReconciliationRulesParams(table="not_a_cmdb_table"),
        )

        self.assertFalse(result["success"])
        self.assertIn("Unknown or non-CMDB table", result["message"])

    # --- create_cmdb_reconciliation_rule ---

    @patch("requests.post")
    @patch("requests.get")
    def test_create_cmdb_reconciliation_rule_success(self, mock_get, mock_post):
        itom_tools._CMDB_TABLES_CACHE = [
            {"name": "cmdb_ci", "label": "Configuration Item", "parent_table": None},
            {"name": "cmdb_ci_hardware", "label": "Hardware", "parent_table": "cmdb_ci"},
        ]
        mock_get.side_effect = [
            self._discovery_source_choices_response(),
            self._mock_response(
                [{"element": "ram", "column_label": "RAM", "internal_type": "integer"}]
            ),
        ]
        row1 = self._mock_response(
            {
                "sys_id": "a" * 32,
                "applies_to": "cmdb_ci_hardware",
                "attributes": "ram",
                "discovery_source": "ServiceNow",
                "priority": "100",
                "active": "true",
            }
        )
        row2 = self._mock_response(
            {
                "sys_id": "b" * 32,
                "applies_to": "cmdb_ci_hardware",
                "attributes": "ram",
                "discovery_source": "OpenView",
                "priority": "200",
                "active": "true",
            }
        )
        mock_post.side_effect = [row1, row2]

        result = create_cmdb_reconciliation_rule(
            self.config,
            self.auth_manager,
            CreateCmdbReconciliationRuleParams(
                table="cmdb_ci_hardware",
                attributes=["ram"],
                entries=[
                    ReconciliationEntryParams(discovery_source="ServiceNow", priority=100),
                    ReconciliationEntryParams(discovery_source="OpenView", priority=200),
                ],
            ),
        )

        self.assertTrue(result["success"])
        self.assertEqual(len(result["reconciliation_rules"]), 2)
        self.assertEqual(mock_post.call_count, 2)

    def test_create_cmdb_reconciliation_rule_rejects_invalid_table(self):
        itom_tools._CMDB_TABLES_CACHE = [
            {"name": "cmdb_ci", "label": "Configuration Item", "parent_table": None}
        ]

        result = create_cmdb_reconciliation_rule(
            self.config,
            self.auth_manager,
            CreateCmdbReconciliationRuleParams(
                table="not_a_cmdb_table",
                entries=[ReconciliationEntryParams(discovery_source="Discovery")],
            ),
        )

        self.assertFalse(result["success"])
        self.assertIn("Unknown or non-CMDB table", result["message"])

    @patch("requests.get")
    def test_create_cmdb_reconciliation_rule_rejects_unknown_attribute(self, mock_get):
        itom_tools._CMDB_TABLES_CACHE = [
            {"name": "cmdb_ci", "label": "Configuration Item", "parent_table": None},
            {"name": "cmdb_ci_hardware", "label": "Hardware", "parent_table": "cmdb_ci"},
        ]
        mock_get.side_effect = [
            self._discovery_source_choices_response(),
            self._mock_response(
                [{"element": "ram", "column_label": "RAM", "internal_type": "integer"}]
            ),
        ]

        result = create_cmdb_reconciliation_rule(
            self.config,
            self.auth_manager,
            CreateCmdbReconciliationRuleParams(
                table="cmdb_ci_hardware",
                attributes=["not_a_real_field"],
                entries=[ReconciliationEntryParams(discovery_source="ServiceNow")],
            ),
        )

        self.assertFalse(result["success"])
        self.assertIn("Unknown attribute", result["message"])

    def test_create_cmdb_reconciliation_rule_rejects_duplicate_discovery_source(self):
        itom_tools._CMDB_TABLES_CACHE = [
            {"name": "cmdb_ci", "label": "Configuration Item", "parent_table": None}
        ]

        result = create_cmdb_reconciliation_rule(
            self.config,
            self.auth_manager,
            CreateCmdbReconciliationRuleParams(
                table="cmdb_ci",
                entries=[
                    ReconciliationEntryParams(discovery_source="Discovery", priority=100),
                    ReconciliationEntryParams(discovery_source="Discovery", priority=200),
                ],
            ),
        )

        self.assertFalse(result["success"])
        self.assertIn("Duplicate discovery_source", result["message"])

    def test_create_cmdb_reconciliation_rule_rejects_priority_tie(self):
        itom_tools._CMDB_TABLES_CACHE = [
            {"name": "cmdb_ci", "label": "Configuration Item", "parent_table": None}
        ]

        result = create_cmdb_reconciliation_rule(
            self.config,
            self.auth_manager,
            CreateCmdbReconciliationRuleParams(
                table="cmdb_ci",
                entries=[
                    ReconciliationEntryParams(discovery_source="Discovery", priority=100),
                    ReconciliationEntryParams(discovery_source="Service Mapping", priority=100),
                ],
            ),
        )

        self.assertFalse(result["success"])
        self.assertIn("priority tie", result["message"])

    @patch("requests.post")
    @patch("requests.get")
    def test_create_cmdb_reconciliation_rule_rejects_unknown_discovery_source(
        self, mock_get, mock_post
    ):
        # discovery_source is a plain String field in sys_dictionary (no
        # reference/choice type) but the platform silently blanks it on write
        # unless it matches cmdb_ci's discovery_source choice list — confirmed
        # live. The tool validates against that list up front instead of
        # relying only on the after-the-fact read-back-and-rollback guard.
        itom_tools._CMDB_TABLES_CACHE = [
            {"name": "cmdb_ci", "label": "Configuration Item", "parent_table": None}
        ]
        mock_get.return_value = self._discovery_source_choices_response()

        result = create_cmdb_reconciliation_rule(
            self.config,
            self.auth_manager,
            CreateCmdbReconciliationRuleParams(
                table="cmdb_ci",
                entries=[ReconciliationEntryParams(discovery_source="SCCM", priority=100)],
            ),
        )

        self.assertFalse(result["success"])
        self.assertIn("Unknown discovery_source value(s): SCCM", result["message"])
        mock_post.assert_not_called()

    @patch("requests.post")
    @patch("requests.get")
    def test_create_cmdb_reconciliation_rule_retries_after_empty_choices_response(
        self, mock_get, mock_post
    ):
        # A transient/empty sys_choice response must not be cached as if it
        # were the real choice list — that would permanently block every
        # future discovery_source validation for the life of the process.
        itom_tools._CMDB_TABLES_CACHE = [
            {"name": "cmdb_ci", "label": "Configuration Item", "parent_table": None}
        ]
        mock_get.side_effect = [
            self._mock_response([]),
            self._discovery_source_choices_response(),
        ]
        mock_post.return_value = self._mock_response(
            {"sys_id": "a" * 32, "applies_to": "cmdb_ci", "discovery_source": "ServiceNow"}
        )

        first = create_cmdb_reconciliation_rule(
            self.config,
            self.auth_manager,
            CreateCmdbReconciliationRuleParams(
                table="cmdb_ci",
                entries=[ReconciliationEntryParams(discovery_source="ServiceNow", priority=100)],
            ),
        )
        self.assertFalse(first["success"])
        self.assertIn("Unknown discovery_source value(s): ServiceNow", first["message"])

        second = create_cmdb_reconciliation_rule(
            self.config,
            self.auth_manager,
            CreateCmdbReconciliationRuleParams(
                table="cmdb_ci",
                entries=[ReconciliationEntryParams(discovery_source="ServiceNow", priority=100)],
            ),
        )
        self.assertTrue(second["success"])

    @patch("requests.delete")
    @patch("requests.post")
    @patch("requests.get")
    def test_create_cmdb_reconciliation_rule_rolls_back_on_entry_failure(
        self, mock_get, mock_post, mock_delete
    ):
        itom_tools._CMDB_TABLES_CACHE = [
            {"name": "cmdb_ci", "label": "Configuration Item", "parent_table": None}
        ]
        mock_get.return_value = self._discovery_source_choices_response()
        row1 = self._mock_response(
            {"sys_id": "a" * 32, "applies_to": "cmdb_ci", "discovery_source": "ServiceNow"}
        )
        mock_post.side_effect = [row1, requests.RequestException("boom")]

        result = create_cmdb_reconciliation_rule(
            self.config,
            self.auth_manager,
            CreateCmdbReconciliationRuleParams(
                table="cmdb_ci",
                entries=[
                    ReconciliationEntryParams(discovery_source="ServiceNow", priority=100),
                    ReconciliationEntryParams(discovery_source="OpenView", priority=200),
                ],
            ),
        )

        self.assertFalse(result["success"])
        self.assertIn("rolled back", result["message"])
        mock_delete.assert_called_once()
        self.assertIn("a" * 32, mock_delete.call_args.args[0])

    @patch("requests.delete")
    @patch("requests.post")
    @patch("requests.get")
    def test_create_cmdb_reconciliation_rule_detects_discovery_source_not_persisted(
        self, mock_get, mock_post, mock_delete
    ):
        # Defense-in-depth: even a discovery_source that passes the proactive
        # choice-list check could in principle still fail to persist (the
        # live instance quirk that motivated this guard in the first place,
        # before the choice-list validation was added) — the tool must catch
        # that too and treat it as a failure, not report success.
        itom_tools._CMDB_TABLES_CACHE = [
            {"name": "cmdb_ci", "label": "Configuration Item", "parent_table": None}
        ]
        mock_get.return_value = self._discovery_source_choices_response()
        row1 = self._mock_response(
            {"sys_id": "a" * 32, "applies_to": "cmdb_ci", "discovery_source": ""}
        )
        mock_post.return_value = row1

        result = create_cmdb_reconciliation_rule(
            self.config,
            self.auth_manager,
            CreateCmdbReconciliationRuleParams(
                table="cmdb_ci",
                entries=[ReconciliationEntryParams(discovery_source="ServiceNow", priority=100)],
            ),
        )

        self.assertFalse(result["success"])
        self.assertIn("did not persist", result["message"])
        mock_delete.assert_called_once()
        self.assertIn("a" * 32, mock_delete.call_args.args[0])

    # --- update_cmdb_reconciliation_rule ---

    @patch("requests.put")
    def test_update_cmdb_reconciliation_rule_success(self, mock_put):
        mock_put_response = MagicMock()
        mock_put_response.status_code = 200
        mock_put_response.json.return_value = {
            "result": {
                "sys_id": "a" * 32,
                "name": "Hardware Rule - Discovery",
                "sys_updated_on": "2026-09-12 10:00:00",
            }
        }
        mock_put.return_value = mock_put_response

        result = update_cmdb_reconciliation_rule(
            self.config,
            self.auth_manager,
            UpdateCmdbReconciliationRuleParams(sys_id="a" * 32, priority=50, active=False),
        )

        self.assertTrue(result["success"])
        self.assertEqual(
            sorted(result["reconciliation_rule"]["updated_fields"]), ["active", "priority"]
        )
        self.assertEqual(mock_put.call_args.kwargs["json"], {"priority": 50, "active": "false"})

    def test_update_cmdb_reconciliation_rule_rejects_invalid_sys_id(self):
        result = update_cmdb_reconciliation_rule(
            self.config,
            self.auth_manager,
            UpdateCmdbReconciliationRuleParams(sys_id="not-a-sys-id", priority=50),
        )

        self.assertFalse(result["success"])
        self.assertIn("not a valid sys_id", result["message"])

    def test_update_cmdb_reconciliation_rule_rejects_no_fields(self):
        result = update_cmdb_reconciliation_rule(
            self.config, self.auth_manager, UpdateCmdbReconciliationRuleParams(sys_id="a" * 32)
        )

        self.assertFalse(result["success"])
        self.assertIn("No fields", result["message"])

    @patch("requests.get")
    def test_update_cmdb_reconciliation_rule_rejects_null_update_not_subset(self, mock_get):
        mock_get.return_value = self._mock_response(
            {"sys_id": "a" * 32, "applies_to": "cmdb_ci_hardware", "attributes": "ram"}
        )

        result = update_cmdb_reconciliation_rule(
            self.config,
            self.auth_manager,
            UpdateCmdbReconciliationRuleParams(sys_id="a" * 32, null_update=["cpu_count"]),
        )

        self.assertFalse(result["success"])
        self.assertIn("null_update field(s)", result["message"])

    @patch("requests.put")
    def test_update_cmdb_reconciliation_rule_not_found(self, mock_put):
        mock_put_response = MagicMock()
        mock_put_response.status_code = 404
        mock_put.return_value = mock_put_response

        result = update_cmdb_reconciliation_rule(
            self.config,
            self.auth_manager,
            UpdateCmdbReconciliationRuleParams(sys_id="a" * 32, priority=50),
        )

        self.assertFalse(result["success"])
        self.assertIn("not found", result["message"])

    # --- list_cmdb_datasource_last_update ---

    @patch("requests.get")
    def test_list_cmdb_datasource_last_update_success(self, mock_get):
        mock_get.return_value = self._mock_response(
            [
                {
                    "sys_id": "a" * 32,
                    "class": "cmdb_ci_hardware",
                    "attribute": "ram",
                    "discovery_source": "ServiceNow Discovery",
                    "record": "b" * 32,
                    "updated_on": "2026-09-12 10:00:00",
                }
            ]
        )

        result = list_cmdb_datasource_last_update(
            self.config, self.auth_manager, ListCmdbDatasourceLastUpdateParams()
        )

        self.assertTrue(result["success"])
        self.assertEqual(len(result["datasource_updates"]), 1)
        self.assertEqual(result["datasource_updates"][0]["table"], "cmdb_ci_hardware")
        self.assertEqual(result["datasource_updates"][0]["discovery_source"], "ServiceNow Discovery")

    @patch("requests.get")
    def test_list_cmdb_datasource_last_update_filters_by_table_and_attribute(self, mock_get):
        itom_tools._CMDB_TABLES_CACHE = [
            {"name": "cmdb_ci", "label": "Configuration Item", "parent_table": None},
            {"name": "cmdb_ci_hardware", "label": "Hardware", "parent_table": "cmdb_ci"},
        ]
        mock_get.return_value = self._mock_response([])

        result = list_cmdb_datasource_last_update(
            self.config,
            self.auth_manager,
            ListCmdbDatasourceLastUpdateParams(table="cmdb_ci_hardware", attribute="ram"),
        )

        self.assertTrue(result["success"])
        sysparm_query = mock_get.call_args.kwargs["params"]["sysparm_query"]
        self.assertIn("class=cmdb_ci_hardware", sysparm_query)
        self.assertIn("attribute=ram", sysparm_query)

    # --- list_cmdb_data_refresh_rules ---

    @patch("requests.get")
    def test_list_cmdb_data_refresh_rules_success(self, mock_get):
        mock_get.return_value = self._mock_response(
            [
                {
                    "sys_id": "a" * 32,
                    "name": "Windows Server staleness rule by ServiceNow",
                    "applies_to": "cmdb_ci_win_server",
                    "discovery_source": "ServiceNow",
                    "duration": "1970-01-15 00:00:00",
                    "active": "true",
                    "sys_created_on": "2026-09-13 07:00:00",
                    "sys_updated_on": "2026-09-13 07:00:00",
                }
            ]
        )

        result = list_cmdb_data_refresh_rules(
            self.config, self.auth_manager, ListCmdbDataRefreshRulesParams()
        )

        self.assertTrue(result["success"])
        self.assertEqual(len(result["data_refresh_rules"]), 1)
        rule = result["data_refresh_rules"][0]
        self.assertEqual(rule["table"], "cmdb_ci_win_server")
        self.assertEqual(rule["discovery_source"], "ServiceNow")
        self.assertEqual(rule["duration_days"], 14)
        self.assertTrue(rule["active"])
        # duration must be readable in its raw, parseable form, not a
        # locale-rendered display string like "14 Days" — so this list call
        # must not request sysparm_display_value.
        self.assertNotIn("sysparm_display_value", mock_get.call_args.kwargs["params"])

    @patch("requests.get")
    def test_list_cmdb_data_refresh_rules_filters_by_table_and_source(self, mock_get):
        itom_tools._CMDB_TABLES_CACHE = [
            {"name": "cmdb_ci", "label": "Configuration Item", "parent_table": None},
            {"name": "cmdb_ci_win_server", "label": "Windows Server", "parent_table": "cmdb_ci"},
        ]
        mock_get.return_value = self._mock_response([])

        result = list_cmdb_data_refresh_rules(
            self.config,
            self.auth_manager,
            ListCmdbDataRefreshRulesParams(table="cmdb_ci_win_server", discovery_source="ServiceNow"),
        )

        self.assertTrue(result["success"])
        sysparm_query = mock_get.call_args.kwargs["params"]["sysparm_query"]
        self.assertIn("applies_to=cmdb_ci_win_server", sysparm_query)
        self.assertIn("discovery_source=ServiceNow", sysparm_query)

    def test_list_cmdb_data_refresh_rules_rejects_invalid_table(self):
        itom_tools._CMDB_TABLES_CACHE = [
            {"name": "cmdb_ci", "label": "Configuration Item", "parent_table": None}
        ]

        result = list_cmdb_data_refresh_rules(
            self.config,
            self.auth_manager,
            ListCmdbDataRefreshRulesParams(table="not_a_cmdb_table"),
        )

        self.assertFalse(result["success"])
        self.assertIn("Unknown or non-CMDB table", result["message"])

    # --- create_cmdb_data_refresh_rule ---

    @patch("requests.post")
    @patch("requests.get")
    def test_create_cmdb_data_refresh_rule_success(self, mock_get, mock_post):
        itom_tools._CMDB_TABLES_CACHE = [
            {"name": "cmdb_ci", "label": "Configuration Item", "parent_table": None},
            {"name": "cmdb_ci_win_server", "label": "Windows Server", "parent_table": "cmdb_ci"},
        ]
        mock_get.return_value = self._discovery_source_choices_response()
        mock_post.return_value = self._mock_response(
            {
                "sys_id": "a" * 32,
                "name": "Windows Server staleness rule by ServiceNow",
                "applies_to": "cmdb_ci_win_server",
                "discovery_source": "ServiceNow",
                "duration": "1970-01-15 00:00:00",
                "active": "true",
            }
        )

        result = create_cmdb_data_refresh_rule(
            self.config,
            self.auth_manager,
            CreateCmdbDataRefreshRuleParams(
                table="cmdb_ci_win_server", discovery_source="ServiceNow", duration_days=14
            ),
        )

        self.assertTrue(result["success"])
        self.assertEqual(result["data_refresh_rule"]["duration_days"], 14)
        self.assertEqual(
            mock_post.call_args.kwargs["json"]["duration"], "1970-01-15 00:00:00"
        )

    @patch("requests.post")
    @patch("requests.get")
    def test_create_cmdb_data_refresh_rule_converts_duration_across_month_boundary(
        self, mock_get, mock_post
    ):
        itom_tools._CMDB_TABLES_CACHE = [
            {"name": "cmdb_ci", "label": "Configuration Item", "parent_table": None}
        ]
        mock_get.return_value = self._discovery_source_choices_response()
        mock_post.return_value = self._mock_response(
            {
                "sys_id": "a" * 32,
                "applies_to": "cmdb_ci",
                "discovery_source": "ServiceNow",
                "duration": "1970-02-10 00:00:00",
                "active": "true",
            }
        )

        result = create_cmdb_data_refresh_rule(
            self.config,
            self.auth_manager,
            CreateCmdbDataRefreshRuleParams(
                table="cmdb_ci", discovery_source="ServiceNow", duration_days=40
            ),
        )

        self.assertTrue(result["success"])
        self.assertEqual(
            mock_post.call_args.kwargs["json"]["duration"], "1970-02-10 00:00:00"
        )
        self.assertEqual(result["data_refresh_rule"]["duration_days"], 40)

    def test_create_cmdb_data_refresh_rule_rejects_invalid_table(self):
        itom_tools._CMDB_TABLES_CACHE = [
            {"name": "cmdb_ci", "label": "Configuration Item", "parent_table": None}
        ]

        result = create_cmdb_data_refresh_rule(
            self.config,
            self.auth_manager,
            CreateCmdbDataRefreshRuleParams(
                table="not_a_cmdb_table", discovery_source="ServiceNow", duration_days=14
            ),
        )

        self.assertFalse(result["success"])
        self.assertIn("Unknown or non-CMDB table", result["message"])

    @patch("requests.get")
    def test_create_cmdb_data_refresh_rule_rejects_unknown_discovery_source(self, mock_get):
        itom_tools._CMDB_TABLES_CACHE = [
            {"name": "cmdb_ci", "label": "Configuration Item", "parent_table": None}
        ]
        mock_get.return_value = self._discovery_source_choices_response()

        result = create_cmdb_data_refresh_rule(
            self.config,
            self.auth_manager,
            CreateCmdbDataRefreshRuleParams(
                table="cmdb_ci", discovery_source="SCCM", duration_days=14
            ),
        )

        self.assertFalse(result["success"])
        self.assertIn("Unknown discovery_source value: 'SCCM'", result["message"])

    @patch("requests.delete")
    @patch("requests.post")
    @patch("requests.get")
    def test_create_cmdb_data_refresh_rule_detects_discovery_source_not_persisted(
        self, mock_get, mock_post, mock_delete
    ):
        # Same live-confirmed silent-blank behavior as
        # cmdb_reconciliation_definition — defense-in-depth read-back check
        # even though the value already passed the proactive choice-list check.
        itom_tools._CMDB_TABLES_CACHE = [
            {"name": "cmdb_ci", "label": "Configuration Item", "parent_table": None}
        ]
        mock_get.return_value = self._discovery_source_choices_response()
        mock_post.return_value = self._mock_response(
            {"sys_id": "a" * 32, "applies_to": "cmdb_ci", "discovery_source": ""}
        )

        result = create_cmdb_data_refresh_rule(
            self.config,
            self.auth_manager,
            CreateCmdbDataRefreshRuleParams(
                table="cmdb_ci", discovery_source="ServiceNow", duration_days=14
            ),
        )

        self.assertFalse(result["success"])
        self.assertIn("did not persist", result["message"])
        mock_delete.assert_called_once()
        self.assertIn("a" * 32, mock_delete.call_args.args[0])

    # --- update_cmdb_data_refresh_rule ---

    @patch("requests.put")
    def test_update_cmdb_data_refresh_rule_success(self, mock_put):
        mock_put.return_value = self._mock_response(
            {
                "sys_id": "a" * 32,
                "name": "Windows Server staleness rule by ServiceNow",
                "applies_to": "cmdb_ci_win_server",
                "discovery_source": "ServiceNow",
                "duration": "1970-01-08 00:00:00",
                "active": "false",
            }
        )

        result = update_cmdb_data_refresh_rule(
            self.config,
            self.auth_manager,
            UpdateCmdbDataRefreshRuleParams(sys_id="a" * 32, duration_days=7, active=False),
        )

        self.assertTrue(result["success"])
        self.assertEqual(result["data_refresh_rule"]["duration_days"], 7)
        self.assertEqual(
            mock_put.call_args.kwargs["json"],
            {"duration": "1970-01-08 00:00:00", "active": "false"},
        )

    def test_update_cmdb_data_refresh_rule_rejects_invalid_sys_id(self):
        result = update_cmdb_data_refresh_rule(
            self.config,
            self.auth_manager,
            UpdateCmdbDataRefreshRuleParams(sys_id="not-a-sys-id", duration_days=7),
        )

        self.assertFalse(result["success"])
        self.assertIn("not a valid sys_id", result["message"])

    def test_update_cmdb_data_refresh_rule_rejects_no_fields(self):
        result = update_cmdb_data_refresh_rule(
            self.config, self.auth_manager, UpdateCmdbDataRefreshRuleParams(sys_id="a" * 32)
        )

        self.assertFalse(result["success"])
        self.assertIn("No fields", result["message"])

    @patch("requests.put")
    def test_update_cmdb_data_refresh_rule_not_found(self, mock_put):
        mock_put_response = MagicMock()
        mock_put_response.status_code = 404
        mock_put.return_value = mock_put_response

        result = update_cmdb_data_refresh_rule(
            self.config,
            self.auth_manager,
            UpdateCmdbDataRefreshRuleParams(sys_id="a" * 32, active=False),
        )

        self.assertFalse(result["success"])
        self.assertIn("not found", result["message"])

    # --- list_cmdb_ire_data_source_rules ---

    @patch("requests.get")
    def test_list_cmdb_ire_data_source_rules_success(self, mock_get):
        mock_get.return_value = self._mock_response(
            [
                {
                    "sys_id": "a" * 32,
                    "applies_to": "cmdb_ci_linux_server",
                    "discovery_source": "Altiris",
                    "insert_not_allowed": "true",
                    "active": "true",
                    "sys_created_on": "2026-09-13 08:00:00",
                    "sys_updated_on": "2026-09-13 08:00:00",
                }
            ]
        )

        result = list_cmdb_ire_data_source_rules(
            self.config, self.auth_manager, ListCmdbIreDataSourceRulesParams()
        )

        self.assertTrue(result["success"])
        self.assertEqual(len(result["ire_data_source_rules"]), 1)
        rule = result["ire_data_source_rules"][0]
        self.assertEqual(rule["table"], "cmdb_ci_linux_server")
        self.assertEqual(rule["discovery_source"], "Altiris")
        self.assertTrue(rule["insert_not_allowed"])
        self.assertTrue(rule["active"])

    @patch("requests.get")
    def test_list_cmdb_ire_data_source_rules_filters_by_table_and_source(self, mock_get):
        itom_tools._CMDB_TABLES_CACHE = [
            {"name": "cmdb_ci", "label": "Configuration Item", "parent_table": None},
            {"name": "cmdb_ci_linux_server", "label": "Linux Server", "parent_table": "cmdb_ci"},
        ]
        mock_get.return_value = self._mock_response([])

        result = list_cmdb_ire_data_source_rules(
            self.config,
            self.auth_manager,
            ListCmdbIreDataSourceRulesParams(table="cmdb_ci_linux_server", discovery_source="Altiris"),
        )

        self.assertTrue(result["success"])
        sysparm_query = mock_get.call_args.kwargs["params"]["sysparm_query"]
        self.assertIn("applies_to=cmdb_ci_linux_server", sysparm_query)
        self.assertIn("discovery_source=Altiris", sysparm_query)

    def test_list_cmdb_ire_data_source_rules_rejects_invalid_table(self):
        itom_tools._CMDB_TABLES_CACHE = [
            {"name": "cmdb_ci", "label": "Configuration Item", "parent_table": None}
        ]

        result = list_cmdb_ire_data_source_rules(
            self.config,
            self.auth_manager,
            ListCmdbIreDataSourceRulesParams(table="not_a_cmdb_table"),
        )

        self.assertFalse(result["success"])
        self.assertIn("Unknown or non-CMDB table", result["message"])

    # --- create_cmdb_ire_data_source_rule ---

    @patch("requests.post")
    @patch("requests.get")
    def test_create_cmdb_ire_data_source_rule_success(self, mock_get, mock_post):
        itom_tools._CMDB_TABLES_CACHE = [
            {"name": "cmdb_ci", "label": "Configuration Item", "parent_table": None},
            {"name": "cmdb_ci_linux_server", "label": "Linux Server", "parent_table": "cmdb_ci"},
        ]
        mock_get.side_effect = [
            self._discovery_source_choices_response(),
            self._mock_response([]),  # no existing active duplicate
        ]
        mock_post.return_value = self._mock_response(
            {
                "sys_id": "a" * 32,
                "applies_to": "cmdb_ci_linux_server",
                "discovery_source": "Altiris",
                "insert_not_allowed": "true",
                "active": "true",
            }
        )

        result = create_cmdb_ire_data_source_rule(
            self.config,
            self.auth_manager,
            CreateCmdbIreDataSourceRuleParams(
                table="cmdb_ci_linux_server", discovery_source="Altiris"
            ),
        )

        self.assertTrue(result["success"])
        self.assertEqual(result["ire_data_source_rule"]["discovery_source"], "Altiris")
        self.assertTrue(result["ire_data_source_rule"]["insert_not_allowed"])

    def test_create_cmdb_ire_data_source_rule_rejects_invalid_table(self):
        itom_tools._CMDB_TABLES_CACHE = [
            {"name": "cmdb_ci", "label": "Configuration Item", "parent_table": None}
        ]

        result = create_cmdb_ire_data_source_rule(
            self.config,
            self.auth_manager,
            CreateCmdbIreDataSourceRuleParams(table="not_a_cmdb_table", discovery_source="ServiceNow"),
        )

        self.assertFalse(result["success"])
        self.assertIn("Unknown or non-CMDB table", result["message"])

    @patch("requests.get")
    def test_create_cmdb_ire_data_source_rule_rejects_unknown_discovery_source(self, mock_get):
        itom_tools._CMDB_TABLES_CACHE = [
            {"name": "cmdb_ci", "label": "Configuration Item", "parent_table": None}
        ]
        mock_get.return_value = self._discovery_source_choices_response()

        result = create_cmdb_ire_data_source_rule(
            self.config,
            self.auth_manager,
            CreateCmdbIreDataSourceRuleParams(table="cmdb_ci", discovery_source="SCCM"),
        )

        self.assertFalse(result["success"])
        self.assertIn("Unknown discovery_source value: 'SCCM'", result["message"])

    @patch("requests.get")
    def test_create_cmdb_ire_data_source_rule_rejects_existing_active_duplicate(self, mock_get):
        itom_tools._CMDB_TABLES_CACHE = [
            {"name": "cmdb_ci", "label": "Configuration Item", "parent_table": None}
        ]
        mock_get.side_effect = [
            self._discovery_source_choices_response(),
            self._mock_response([{"sys_id": "a" * 32}]),
        ]

        result = create_cmdb_ire_data_source_rule(
            self.config,
            self.auth_manager,
            CreateCmdbIreDataSourceRuleParams(table="cmdb_ci", discovery_source="ServiceNow"),
        )

        self.assertFalse(result["success"])
        self.assertIn("already exists", result["message"])
        self.assertIn("a" * 32, result["message"])

    @patch("requests.post")
    @patch("requests.get")
    def test_create_cmdb_ire_data_source_rule_translates_uniqueness_business_rule_error(
        self, mock_get, mock_post
    ):
        # The platform enforces uniqueness on (applies_to, discovery_source)
        # via a hard-blocking business rule (HTTP 403) rather than silently —
        # if the proactive duplicate check is somehow bypassed (e.g. a race),
        # the tool must still surface the platform's own error detail instead
        # of a generic HTTPError string.
        itom_tools._CMDB_TABLES_CACHE = [
            {"name": "cmdb_ci", "label": "Configuration Item", "parent_table": None}
        ]
        mock_get.side_effect = [
            self._discovery_source_choices_response(),
            self._mock_response([]),
        ]
        error_response = MagicMock()
        error_response.status_code = 403
        error_response.json.return_value = {
            "error": {
                "message": "Operation Failed",
                "detail": (
                    "Operation against file 'cmdb_ire_data_source_rule' was aborted by "
                    "Business Rule 'Verify Uniqueness with source and class'."
                ),
            },
            "status": "failure",
        }
        error_response.raise_for_status.side_effect = requests.HTTPError(response=error_response)
        mock_post.return_value = error_response

        result = create_cmdb_ire_data_source_rule(
            self.config,
            self.auth_manager,
            CreateCmdbIreDataSourceRuleParams(table="cmdb_ci", discovery_source="ServiceNow"),
        )

        self.assertFalse(result["success"])
        self.assertIn("Verify Uniqueness with source and class", result["message"])

    @patch("requests.delete")
    @patch("requests.post")
    @patch("requests.get")
    def test_create_cmdb_ire_data_source_rule_detects_discovery_source_not_persisted(
        self, mock_get, mock_post, mock_delete
    ):
        itom_tools._CMDB_TABLES_CACHE = [
            {"name": "cmdb_ci", "label": "Configuration Item", "parent_table": None}
        ]
        mock_get.side_effect = [
            self._discovery_source_choices_response(),
            self._mock_response([]),
        ]
        mock_post.return_value = self._mock_response(
            {"sys_id": "a" * 32, "applies_to": "cmdb_ci", "discovery_source": ""}
        )

        result = create_cmdb_ire_data_source_rule(
            self.config,
            self.auth_manager,
            CreateCmdbIreDataSourceRuleParams(table="cmdb_ci", discovery_source="ServiceNow"),
        )

        self.assertFalse(result["success"])
        self.assertIn("did not persist", result["message"])
        mock_delete.assert_called_once()
        self.assertIn("a" * 32, mock_delete.call_args.args[0])

    # --- update_cmdb_ire_data_source_rule ---

    @patch("requests.put")
    def test_update_cmdb_ire_data_source_rule_success(self, mock_put):
        mock_put.return_value = self._mock_response(
            {
                "sys_id": "a" * 32,
                "applies_to": "cmdb_ci_linux_server",
                "discovery_source": "Altiris",
                "insert_not_allowed": "false",
                "active": "false",
            }
        )

        result = update_cmdb_ire_data_source_rule(
            self.config,
            self.auth_manager,
            UpdateCmdbIreDataSourceRuleParams(sys_id="a" * 32, insert_not_allowed=False, active=False),
        )

        self.assertTrue(result["success"])
        self.assertFalse(result["ire_data_source_rule"]["insert_not_allowed"])
        self.assertFalse(result["ire_data_source_rule"]["active"])
        self.assertEqual(
            mock_put.call_args.kwargs["json"],
            {"insert_not_allowed": "false", "active": "false"},
        )

    def test_update_cmdb_ire_data_source_rule_rejects_invalid_sys_id(self):
        result = update_cmdb_ire_data_source_rule(
            self.config,
            self.auth_manager,
            UpdateCmdbIreDataSourceRuleParams(sys_id="not-a-sys-id", active=False),
        )

        self.assertFalse(result["success"])
        self.assertIn("not a valid sys_id", result["message"])

    def test_update_cmdb_ire_data_source_rule_rejects_no_fields(self):
        result = update_cmdb_ire_data_source_rule(
            self.config, self.auth_manager, UpdateCmdbIreDataSourceRuleParams(sys_id="a" * 32)
        )

        self.assertFalse(result["success"])
        self.assertIn("No fields", result["message"])

    @patch("requests.put")
    def test_update_cmdb_ire_data_source_rule_not_found(self, mock_put):
        mock_put_response = MagicMock()
        mock_put_response.status_code = 404
        mock_put.return_value = mock_put_response

        result = update_cmdb_ire_data_source_rule(
            self.config,
            self.auth_manager,
            UpdateCmdbIreDataSourceRuleParams(sys_id="a" * 32, active=False),
        )

        self.assertFalse(result["success"])
        self.assertIn("not found", result["message"])

    # --- get_cmdb_class_info ---

    @patch("requests.get")
    def test_get_cmdb_class_info_success(self, mock_get):
        itom_tools._CMDB_TABLES_CACHE = [
            {"name": "cmdb_ci", "label": "Configuration Item", "parent_table": None},
            {"name": "cmdb_ci_linux_server", "label": "Linux Server", "parent_table": "cmdb_ci"},
        ]
        mock_get.return_value = self._mock_response(
            [
                {
                    "sys_id": "a" * 32,
                    "class": "cmdb_ci_linux_server",
                    "principal_class": "true",
                    "managed_by_group": "Server Team",
                    "default_model": "",
                    "description": "Linux servers",
                }
            ]
        )

        result = get_cmdb_class_info(
            self.config, self.auth_manager, GetCmdbClassInfoParams(table="cmdb_ci_linux_server")
        )

        self.assertTrue(result["success"])
        self.assertTrue(result["class_info"]["principal_class"])
        self.assertEqual(result["class_info"]["managed_by_group"], "Server Team")

    @patch("requests.get")
    def test_get_cmdb_class_info_no_row(self, mock_get):
        itom_tools._CMDB_TABLES_CACHE = [
            {"name": "cmdb_ci", "label": "Configuration Item", "parent_table": None},
            {"name": "cmdb_ci_ip_router", "label": "IP Router", "parent_table": "cmdb_ci"},
        ]
        mock_get.return_value = self._mock_response([])

        result = get_cmdb_class_info(
            self.config, self.auth_manager, GetCmdbClassInfoParams(table="cmdb_ci_ip_router")
        )

        self.assertTrue(result["success"])
        self.assertIsNone(result["class_info"])
        self.assertIn("No explicit Basic Info row", result["message"])

    def test_get_cmdb_class_info_rejects_invalid_table(self):
        itom_tools._CMDB_TABLES_CACHE = [
            {"name": "cmdb_ci", "label": "Configuration Item", "parent_table": None}
        ]

        result = get_cmdb_class_info(
            self.config, self.auth_manager, GetCmdbClassInfoParams(table="not_a_cmdb_table")
        )

        self.assertFalse(result["success"])
        self.assertIn("Unknown or non-CMDB table", result["message"])

    # --- list_cmdb_principal_classes ---

    @patch("requests.get")
    def test_list_cmdb_principal_classes_success(self, mock_get):
        mock_get.return_value = self._mock_response(
            [
                {
                    "sys_id": "a" * 32,
                    "class": "cmdb_ci_server",
                    "principal_class": "true",
                    "managed_by_group": "",
                    "default_model": "",
                    "description": "",
                }
            ]
        )

        result = list_cmdb_principal_classes(
            self.config, self.auth_manager, ListCmdbPrincipalClassesParams()
        )

        self.assertTrue(result["success"])
        self.assertEqual(len(result["principal_classes"]), 1)
        self.assertEqual(result["principal_classes"][0]["table"], "cmdb_ci_server")
        sysparm_query = mock_get.call_args.kwargs["params"]["sysparm_query"]
        self.assertIn("principal_class=true", sysparm_query)

    @patch("requests.get")
    def test_list_cmdb_principal_classes_filters_by_table(self, mock_get):
        itom_tools._CMDB_TABLES_CACHE = [
            {"name": "cmdb_ci", "label": "Configuration Item", "parent_table": None},
            {"name": "cmdb_ci_server", "label": "Server", "parent_table": "cmdb_ci"},
        ]
        mock_get.return_value = self._mock_response([])

        result = list_cmdb_principal_classes(
            self.config, self.auth_manager, ListCmdbPrincipalClassesParams(table="cmdb_ci_server")
        )

        self.assertTrue(result["success"])
        sysparm_query = mock_get.call_args.kwargs["params"]["sysparm_query"]
        self.assertIn("class=cmdb_ci_server", sysparm_query)

    def test_list_cmdb_principal_classes_rejects_invalid_table(self):
        itom_tools._CMDB_TABLES_CACHE = [
            {"name": "cmdb_ci", "label": "Configuration Item", "parent_table": None}
        ]

        result = list_cmdb_principal_classes(
            self.config,
            self.auth_manager,
            ListCmdbPrincipalClassesParams(table="not_a_cmdb_table"),
        )

        self.assertFalse(result["success"])
        self.assertIn("Unknown or non-CMDB table", result["message"])

    # --- create_cmdb_class_info ---

    @patch("requests.post")
    @patch("requests.get")
    def test_create_cmdb_class_info_success(self, mock_get, mock_post):
        itom_tools._CMDB_TABLES_CACHE = [
            {"name": "cmdb_ci", "label": "Configuration Item", "parent_table": None},
            {"name": "cmdb_ci_ip_router", "label": "IP Router", "parent_table": "cmdb_ci"},
        ]
        mock_get.return_value = self._mock_response([])  # no existing row
        mock_post.return_value = self._mock_response(
            {
                "sys_id": "a" * 32,
                "class": "cmdb_ci_ip_router",
                "principal_class": "true",
                "managed_by_group": "",
                "default_model": "",
                "description": "",
            }
        )

        result = create_cmdb_class_info(
            self.config,
            self.auth_manager,
            CreateCmdbClassInfoParams(table="cmdb_ci_ip_router", principal_class=True),
        )

        self.assertTrue(result["success"])
        self.assertTrue(result["class_info"]["principal_class"])
        self.assertEqual(mock_post.call_args.kwargs["json"]["class"], "cmdb_ci_ip_router")

    def test_create_cmdb_class_info_rejects_invalid_table(self):
        itom_tools._CMDB_TABLES_CACHE = [
            {"name": "cmdb_ci", "label": "Configuration Item", "parent_table": None}
        ]

        result = create_cmdb_class_info(
            self.config,
            self.auth_manager,
            CreateCmdbClassInfoParams(table="not_a_cmdb_table"),
        )

        self.assertFalse(result["success"])
        self.assertIn("Unknown or non-CMDB table", result["message"])

    def test_create_cmdb_class_info_rejects_managed_by_group_on_service_offering(self):
        itom_tools._CMDB_TABLES_CACHE = [
            {"name": "cmdb_ci", "label": "Configuration Item", "parent_table": None},
            {"name": "service_offering", "label": "Service Offering", "parent_table": "cmdb_ci"},
        ]

        result = create_cmdb_class_info(
            self.config,
            self.auth_manager,
            CreateCmdbClassInfoParams(table="service_offering", managed_by_group="a" * 32),
        )

        self.assertFalse(result["success"])
        self.assertIn("cannot be set on 'service_offering'", result["message"])

    @patch("requests.get")
    def test_create_cmdb_class_info_rejects_existing_row(self, mock_get):
        itom_tools._CMDB_TABLES_CACHE = [
            {"name": "cmdb_ci", "label": "Configuration Item", "parent_table": None},
            {"name": "cmdb_ci_server", "label": "Server", "parent_table": "cmdb_ci"},
        ]
        mock_get.return_value = self._mock_response([{"sys_id": "b" * 32}])

        result = create_cmdb_class_info(
            self.config,
            self.auth_manager,
            CreateCmdbClassInfoParams(table="cmdb_ci_server", principal_class=True),
        )

        self.assertFalse(result["success"])
        self.assertIn("already exists", result["message"])
        self.assertIn("b" * 32, result["message"])

    @patch("requests.post")
    @patch("requests.get")
    def test_create_cmdb_class_info_translates_business_rule_error(self, mock_get, mock_post):
        itom_tools._CMDB_TABLES_CACHE = [
            {"name": "cmdb_ci", "label": "Configuration Item", "parent_table": None}
        ]
        mock_get.return_value = self._mock_response([])
        error_response = MagicMock()
        error_response.status_code = 403
        error_response.json.return_value = {
            "error": {
                "message": "Operation Failed",
                "detail": (
                    "Operation against file 'cmdb_class_info' was aborted by Business Rule "
                    "'CSDM - Disable Managed By Group'."
                ),
            },
            "status": "failure",
        }
        error_response.raise_for_status.side_effect = requests.HTTPError(response=error_response)
        mock_post.return_value = error_response

        result = create_cmdb_class_info(
            self.config,
            self.auth_manager,
            CreateCmdbClassInfoParams(table="cmdb_ci", description="test"),
        )

        self.assertFalse(result["success"])
        self.assertIn("CSDM - Disable Managed By Group", result["message"])

    # --- update_cmdb_class_info ---

    @patch("requests.put")
    def test_update_cmdb_class_info_success(self, mock_put):
        mock_put.return_value = self._mock_response(
            {
                "sys_id": "a" * 32,
                "class": "cmdb_ci_linux_server",
                "principal_class": "false",
                "managed_by_group": "",
                "default_model": "",
                "description": "updated",
            }
        )

        result = update_cmdb_class_info(
            self.config,
            self.auth_manager,
            UpdateCmdbClassInfoParams(sys_id="a" * 32, principal_class=False, description="updated"),
        )

        self.assertTrue(result["success"])
        self.assertFalse(result["class_info"]["principal_class"])
        self.assertEqual(
            mock_put.call_args.kwargs["json"],
            {"principal_class": "false", "description": "updated"},
        )

    def test_update_cmdb_class_info_rejects_invalid_sys_id(self):
        result = update_cmdb_class_info(
            self.config,
            self.auth_manager,
            UpdateCmdbClassInfoParams(sys_id="not-a-sys-id", principal_class=True),
        )

        self.assertFalse(result["success"])
        self.assertIn("not a valid sys_id", result["message"])

    def test_update_cmdb_class_info_rejects_no_fields(self):
        result = update_cmdb_class_info(
            self.config, self.auth_manager, UpdateCmdbClassInfoParams(sys_id="a" * 32)
        )

        self.assertFalse(result["success"])
        self.assertIn("No fields", result["message"])

    @patch("requests.put")
    def test_update_cmdb_class_info_not_found(self, mock_put):
        mock_put_response = MagicMock()
        mock_put_response.status_code = 404
        mock_put.return_value = mock_put_response

        result = update_cmdb_class_info(
            self.config,
            self.auth_manager,
            UpdateCmdbClassInfoParams(sys_id="a" * 32, principal_class=True),
        )

        self.assertFalse(result["success"])
        self.assertIn("not found", result["message"])

    @patch("requests.get")
    def test_update_cmdb_class_info_rejects_managed_by_group_on_service_offering(self, mock_get):
        mock_get.return_value = self._mock_response({"class": "cmdb_ci_query_based_service"})

        result = update_cmdb_class_info(
            self.config,
            self.auth_manager,
            UpdateCmdbClassInfoParams(sys_id="a" * 32, managed_by_group="b" * 32),
        )

        self.assertFalse(result["success"])
        self.assertIn("cannot be set on 'cmdb_ci_query_based_service'", result["message"])

    # --- list_cmdb_multisource_recompute_tasks ---

    @patch("requests.get")
    def test_list_cmdb_multisource_recompute_tasks_success(self, mock_get):
        mock_get.return_value = self._mock_response(
            [
                {
                    "sys_id": "a" * 32,
                    "number": "RECOMP0001001",
                    "class_to_recompute": "cmdb_ci_linux_server",
                    "include_derived_classes": "false",
                    "hard_delete": "false",
                    "source_to_ignore": "",
                    "complete_percentage": "",
                    "state": "1",
                    "sys_created_on": "2026-09-14 11:00:00",
                    "sys_updated_on": "2026-09-14 11:00:00",
                }
            ]
        )

        result = list_cmdb_multisource_recompute_tasks(
            self.config, self.auth_manager, ListCmdbMultisourceRecomputeTasksParams()
        )

        self.assertTrue(result["success"])
        self.assertEqual(len(result["recompute_tasks"]), 1)
        self.assertEqual(result["recompute_tasks"][0]["state"], "Open")
        self.assertEqual(result["recompute_tasks"][0]["number"], "RECOMP0001001")

    @patch("requests.get")
    def test_list_cmdb_multisource_recompute_tasks_filters_by_table(self, mock_get):
        itom_tools._CMDB_TABLES_CACHE = [
            {"name": "cmdb_ci", "label": "Configuration Item", "parent_table": None},
            {"name": "cmdb_ci_linux_server", "label": "Linux Server", "parent_table": "cmdb_ci"},
        ]
        mock_get.return_value = self._mock_response([])

        result = list_cmdb_multisource_recompute_tasks(
            self.config,
            self.auth_manager,
            ListCmdbMultisourceRecomputeTasksParams(table="cmdb_ci_linux_server"),
        )

        self.assertTrue(result["success"])
        self.assertIn(
            "class_to_recompute=cmdb_ci_linux_server",
            mock_get.call_args.kwargs["params"]["sysparm_query"],
        )

    def test_list_cmdb_multisource_recompute_tasks_rejects_invalid_table(self):
        itom_tools._CMDB_TABLES_CACHE = [
            {"name": "cmdb_ci", "label": "Configuration Item", "parent_table": None}
        ]

        result = list_cmdb_multisource_recompute_tasks(
            self.config,
            self.auth_manager,
            ListCmdbMultisourceRecomputeTasksParams(table="not_a_cmdb_table"),
        )

        self.assertFalse(result["success"])
        self.assertIn("Unknown or non-CMDB table", result["message"])

    # --- get_cmdb_multisource_recompute_task ---

    @patch("requests.get")
    def test_get_cmdb_multisource_recompute_task_success(self, mock_get):
        task_response = self._mock_response(
            {
                "sys_id": "a" * 32,
                "number": "RECOMP0001001",
                "class_to_recompute": "cmdb_ci_linux_server",
                "include_derived_classes": "false",
                "hard_delete": "false",
                "source_to_ignore": "",
                "complete_percentage": "40",
                "state": "2",
                "sys_created_on": "2026-09-14 11:00:00",
                "sys_updated_on": "2026-09-14 11:05:00",
            }
        )
        ci_response = self._mock_response(
            [
                {"status": "processed"},
                {"status": "processed"},
                {"status": "ready"},
                {"status": "skipped"},
            ]
        )
        mock_get.side_effect = [task_response, ci_response]

        result = get_cmdb_multisource_recompute_task(
            self.config, self.auth_manager, GetCmdbMultisourceRecomputeTaskParams(sys_id="a" * 32)
        )

        self.assertTrue(result["success"])
        self.assertEqual(result["recompute_task"]["state"], "Work in Progress")
        self.assertEqual(
            result["recompute_task"]["ci_status_counts"],
            {"ready": 1, "processed": 2, "skipped": 1},
        )
        self.assertFalse(result["recompute_task"]["ci_status_counts_capped"])

    def test_get_cmdb_multisource_recompute_task_rejects_invalid_sys_id(self):
        result = get_cmdb_multisource_recompute_task(
            self.config,
            self.auth_manager,
            GetCmdbMultisourceRecomputeTaskParams(sys_id="not-a-sys-id"),
        )

        self.assertFalse(result["success"])
        self.assertIn("not a valid sys_id", result["message"])

    @patch("requests.get")
    def test_get_cmdb_multisource_recompute_task_not_found(self, mock_get):
        mock_response = MagicMock()
        mock_response.status_code = 404
        mock_get.return_value = mock_response

        result = get_cmdb_multisource_recompute_task(
            self.config, self.auth_manager, GetCmdbMultisourceRecomputeTaskParams(sys_id="a" * 32)
        )

        self.assertFalse(result["success"])
        self.assertIn("not found", result["message"])

    # --- create_cmdb_multisource_recompute_task ---

    @patch("requests.post")
    @patch("requests.get")
    def test_create_cmdb_multisource_recompute_task_success(self, mock_get, mock_post):
        itom_tools._CMDB_TABLES_CACHE = [
            {"name": "cmdb_ci", "label": "Configuration Item", "parent_table": None},
            {
                "name": "cmdb_ci_appl_ora_conc",
                "label": "Oracle Concurrent Manager",
                "parent_table": "cmdb_ci",
            },
        ]
        mock_get.return_value = self._mock_response({"stats": {"count": "0"}})
        mock_post.return_value = self._mock_response(
            {
                "sys_id": "a" * 32,
                "number": "RECOMP0001001",
                "class_to_recompute": "cmdb_ci_appl_ora_conc",
                "include_derived_classes": "false",
                "hard_delete": "false",
                "source_to_ignore": "",
                "complete_percentage": "",
                "state": "1",
            }
        )

        result = create_cmdb_multisource_recompute_task(
            self.config,
            self.auth_manager,
            CreateCmdbMultisourceRecomputeTaskParams(table="cmdb_ci_appl_ora_conc"),
        )

        self.assertTrue(result["success"])
        self.assertEqual(result["recompute_task"]["number"], "RECOMP0001001")
        self.assertEqual(result["estimated_ci_count"], 0)
        self.assertIsNone(result["warning"])
        self.assertEqual(
            mock_post.call_args.kwargs["json"]["class_to_recompute"], "cmdb_ci_appl_ora_conc"
        )
        self.assertEqual(
            mock_get.call_args.kwargs["params"]["sysparm_query"],
            "sys_class_name=cmdb_ci_appl_ora_conc",
        )

    def test_create_cmdb_multisource_recompute_task_rejects_invalid_table(self):
        itom_tools._CMDB_TABLES_CACHE = [
            {"name": "cmdb_ci", "label": "Configuration Item", "parent_table": None}
        ]

        result = create_cmdb_multisource_recompute_task(
            self.config,
            self.auth_manager,
            CreateCmdbMultisourceRecomputeTaskParams(table="not_a_cmdb_table"),
        )

        self.assertFalse(result["success"])
        self.assertIn("Unknown or non-CMDB table", result["message"])

    @patch("requests.get")
    def test_create_cmdb_multisource_recompute_task_rejects_unknown_source_to_ignore(
        self, mock_get
    ):
        itom_tools._CMDB_TABLES_CACHE = [
            {"name": "cmdb_ci", "label": "Configuration Item", "parent_table": None}
        ]
        mock_get.return_value = self._discovery_source_choices_response()

        result = create_cmdb_multisource_recompute_task(
            self.config,
            self.auth_manager,
            CreateCmdbMultisourceRecomputeTaskParams(
                table="cmdb_ci", source_to_ignore="NotARealSource"
            ),
        )

        self.assertFalse(result["success"])
        self.assertIn("not a known discovery_source value", result["message"])

    @patch("requests.post")
    @patch("requests.get")
    def test_create_cmdb_multisource_recompute_task_warns_above_limit(self, mock_get, mock_post):
        itom_tools._CMDB_TABLES_CACHE = [
            {"name": "cmdb_ci", "label": "Configuration Item", "parent_table": None},
            {"name": "cmdb_ci_server", "label": "Server", "parent_table": "cmdb_ci"},
        ]
        mock_get.return_value = self._mock_response({"stats": {"count": "150000"}})
        mock_post.return_value = self._mock_response(
            {
                "sys_id": "a" * 32,
                "number": "RECOMP0001002",
                "class_to_recompute": "cmdb_ci_server",
                "include_derived_classes": "false",
                "hard_delete": "false",
                "source_to_ignore": "",
                "complete_percentage": "",
                "state": "1",
            }
        )

        result = create_cmdb_multisource_recompute_task(
            self.config,
            self.auth_manager,
            CreateCmdbMultisourceRecomputeTaskParams(table="cmdb_ci_server"),
        )

        self.assertTrue(result["success"])
        self.assertEqual(result["estimated_ci_count"], 150000)
        self.assertIsNotNone(result["warning"])
        self.assertIn("100,000-CI recompute limit", result["warning"])

    @patch("requests.post")
    @patch("requests.get")
    def test_create_cmdb_multisource_recompute_task_estimate_failure_does_not_block(
        self, mock_get, mock_post
    ):
        itom_tools._CMDB_TABLES_CACHE = [
            {"name": "cmdb_ci", "label": "Configuration Item", "parent_table": None}
        ]
        mock_get.side_effect = requests.RequestException("stats endpoint down")
        mock_post.return_value = self._mock_response(
            {
                "sys_id": "a" * 32,
                "number": "RECOMP0001003",
                "class_to_recompute": "cmdb_ci",
                "include_derived_classes": "false",
                "hard_delete": "false",
                "source_to_ignore": "",
                "complete_percentage": "",
                "state": "1",
            }
        )

        result = create_cmdb_multisource_recompute_task(
            self.config,
            self.auth_manager,
            CreateCmdbMultisourceRecomputeTaskParams(table="cmdb_ci"),
        )

        self.assertTrue(result["success"])
        self.assertIsNone(result["estimated_ci_count"])
        self.assertIsNone(result["warning"])

    # --- simulate_cmdb_identification ---

    @patch("requests.post")
    def test_simulate_cmdb_identification_success(self, mock_post):
        itom_tools._CMDB_TABLES_CACHE = [
            {"name": "cmdb_ci", "label": "Configuration Item"},
            {"name": "cmdb_ci_linux_server", "label": "Linux Server"},
        ]
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "result": {
                "items": [
                    {
                        "className": "cmdb_ci_linux_server",
                        "operation": "INSERT",
                        "identificationAttempts": [
                            {"attributes": ["serial_number"], "attemptResult": "NO_MATCH"}
                        ],
                        "errorCount": 0,
                        "warningCount": 0,
                    }
                ],
                "hasError": False,
                "hasWarning": False,
            }
        }
        mock_post.return_value = mock_response

        result = simulate_cmdb_identification(
            self.config,
            self.auth_manager,
            SimulateCmdbIdentificationParams(
                class_name="cmdb_ci_linux_server",
                values={"serial_number": "ABC123"},
            ),
        )

        self.assertTrue(result["success"])
        self.assertEqual(result["simulation"]["operation"], "INSERT")
        self.assertEqual(len(result["simulation"]["identification_attempts"]), 1)
        posted_body = mock_post.call_args.kwargs["json"]
        self.assertEqual(posted_body["items"][0]["className"], "cmdb_ci_linux_server")
        self.assertEqual(posted_body["items"][0]["values"], {"serial_number": "ABC123"})

    def test_simulate_cmdb_identification_rejects_invalid_table(self):
        itom_tools._CMDB_TABLES_CACHE = [{"name": "cmdb_ci", "label": "Configuration Item"}]

        result = simulate_cmdb_identification(
            self.config,
            self.auth_manager,
            SimulateCmdbIdentificationParams(class_name="not_a_cmdb_table", values={"name": "x"}),
        )

        self.assertFalse(result["success"])
        self.assertIn("Unknown or non-CMDB table", result["message"])

    @patch("requests.post")
    def test_simulate_cmdb_identification_unauthorized(self, mock_post):
        itom_tools._CMDB_TABLES_CACHE = [{"name": "cmdb_ci", "label": "Configuration Item"}]
        mock_response = MagicMock()
        mock_response.status_code = 401
        mock_post.return_value = mock_response

        result = simulate_cmdb_identification(
            self.config,
            self.auth_manager,
            SimulateCmdbIdentificationParams(class_name="cmdb_ci", values={"name": "x"}),
        )

        self.assertFalse(result["success"])
        self.assertIn("itil", result["message"])

    # --- get_multisource_cmdb_status ---

    @patch("requests.get")
    def test_get_multisource_cmdb_status_both_enabled(self, mock_get):
        mock_get.return_value = self._mock_response(
            [
                {"name": "glide.identification_engine.multisource_enabled", "value": "true"},
                {
                    "name": "glide.identification_engine.multisource_cmdb_ci_enabled",
                    "value": "true",
                },
            ]
        )

        result = get_multisource_cmdb_status(
            self.config, self.auth_manager, GetMultisourceCmdbStatusParams()
        )

        self.assertTrue(result["success"])
        self.assertTrue(result["multisource_enabled"])
        self.assertTrue(result["multisource_cmdb_ci_enabled"])

    @patch("requests.get")
    def test_get_multisource_cmdb_status_disabled(self, mock_get):
        mock_get.return_value = self._mock_response([])

        result = get_multisource_cmdb_status(
            self.config, self.auth_manager, GetMultisourceCmdbStatusParams()
        )

        self.assertTrue(result["success"])
        self.assertFalse(result["multisource_enabled"])
        self.assertFalse(result["multisource_cmdb_ci_enabled"])

    # --- list_cmdb_dynamic_reconciliation_rules ---

    @patch("requests.get")
    def test_list_cmdb_dynamic_reconciliation_rules_success(self, mock_get):
        mock_get.return_value = self._mock_response(
            [
                {
                    "sys_id": "a" * 32,
                    "name": "Computer RAM largest",
                    "applies_to": "cmdb_ci_computer",
                    "attributes": "ram",
                    "rule_type": "largest_value",
                    "active": "true",
                    "condition": "",
                    "sys_overrides": "",
                }
            ]
        )

        result = list_cmdb_dynamic_reconciliation_rules(
            self.config,
            self.auth_manager,
            ListCmdbDynamicReconciliationRulesParams(table="cmdb_ci"),
        )

        self.assertTrue(result["success"])
        self.assertEqual(len(result["dynamic_reconciliation_rules"]), 1)
        rule = result["dynamic_reconciliation_rules"][0]
        self.assertEqual(rule["attributes"], ["ram"])
        self.assertEqual(rule["rule_type"], "largest_value")
        self.assertTrue(rule["active"])

    @patch("requests.get")
    def test_list_cmdb_dynamic_reconciliation_rules_filters_by_attribute(self, mock_get):
        mock_get.return_value = self._mock_response(
            [
                {
                    "sys_id": "a" * 32,
                    "name": "ram rule",
                    "applies_to": "cmdb_ci_computer",
                    "attributes": "ram",
                    "rule_type": "largest_value",
                    "active": "true",
                },
                {
                    "sys_id": "b" * 32,
                    "name": "cpu rule",
                    "applies_to": "cmdb_ci_computer",
                    "attributes": "cpu_count",
                    "rule_type": "most_reported",
                    "active": "true",
                },
            ]
        )

        result = list_cmdb_dynamic_reconciliation_rules(
            self.config,
            self.auth_manager,
            ListCmdbDynamicReconciliationRulesParams(table="cmdb_ci", attribute="ram"),
        )

        self.assertTrue(result["success"])
        names = {r["name"] for r in result["dynamic_reconciliation_rules"]}
        self.assertEqual(names, {"ram rule"})

    def test_list_cmdb_dynamic_reconciliation_rules_rejects_invalid_table(self):
        itom_tools._CMDB_TABLES_CACHE = [
            {"name": "cmdb_ci", "label": "Configuration Item", "parent_table": None}
        ]

        result = list_cmdb_dynamic_reconciliation_rules(
            self.config,
            self.auth_manager,
            ListCmdbDynamicReconciliationRulesParams(table="not_a_cmdb_table"),
        )

        self.assertFalse(result["success"])
        self.assertIn("Unknown or non-CMDB table", result["message"])

    # --- create_cmdb_dynamic_reconciliation_rule ---

    @patch("requests.post")
    @patch("requests.get")
    def test_create_cmdb_dynamic_reconciliation_rule_success(self, mock_get, mock_post):
        itom_tools._CMDB_TABLES_CACHE = [
            {"name": "cmdb_ci", "label": "Configuration Item", "parent_table": None},
            {"name": "cmdb_ci_computer", "label": "Computer", "parent_table": "cmdb_ci"},
        ]
        mock_get.return_value = self._mock_response(
            [{"element": "ram", "column_label": "RAM", "internal_type": "Integer"}]
        )
        mock_post.return_value = self._mock_response(
            {
                "sys_id": "a" * 32,
                "applies_to": "cmdb_ci_computer",
                "attributes": "ram",
                "rule_type": "largest_value",
                "active": "true",
            }
        )

        result = create_cmdb_dynamic_reconciliation_rule(
            self.config,
            self.auth_manager,
            CreateCmdbDynamicReconciliationRuleParams(
                table="cmdb_ci_computer", attributes=["ram"], rule_type="largest_value"
            ),
        )

        self.assertTrue(result["success"])
        self.assertEqual(result["dynamic_reconciliation_rule"]["rule_type"], "largest_value")
        mock_post.assert_called_once()

    def test_create_cmdb_dynamic_reconciliation_rule_rejects_invalid_table(self):
        itom_tools._CMDB_TABLES_CACHE = [
            {"name": "cmdb_ci", "label": "Configuration Item", "parent_table": None}
        ]

        result = create_cmdb_dynamic_reconciliation_rule(
            self.config,
            self.auth_manager,
            CreateCmdbDynamicReconciliationRuleParams(
                table="not_a_cmdb_table", attributes=["ram"], rule_type="most_reported"
            ),
        )

        self.assertFalse(result["success"])
        self.assertIn("Unknown or non-CMDB table", result["message"])

    @patch("requests.get")
    def test_create_cmdb_dynamic_reconciliation_rule_rejects_unknown_attribute(self, mock_get):
        itom_tools._CMDB_TABLES_CACHE = [
            {"name": "cmdb_ci", "label": "Configuration Item", "parent_table": None},
            {"name": "cmdb_ci_computer", "label": "Computer", "parent_table": "cmdb_ci"},
        ]
        mock_get.return_value = self._mock_response(
            [{"element": "ram", "column_label": "RAM", "internal_type": "Integer"}]
        )

        result = create_cmdb_dynamic_reconciliation_rule(
            self.config,
            self.auth_manager,
            CreateCmdbDynamicReconciliationRuleParams(
                table="cmdb_ci_computer",
                attributes=["not_a_real_field"],
                rule_type="most_reported",
            ),
        )

        self.assertFalse(result["success"])
        self.assertIn("Unknown attribute", result["message"])

    @patch("requests.get")
    def test_create_cmdb_dynamic_reconciliation_rule_rejects_non_numeric_for_largest_value(
        self, mock_get
    ):
        itom_tools._CMDB_TABLES_CACHE = [
            {"name": "cmdb_ci", "label": "Configuration Item", "parent_table": None},
            {"name": "cmdb_ci_computer", "label": "Computer", "parent_table": "cmdb_ci"},
        ]
        mock_get.return_value = self._mock_response(
            [{"element": "cpu_name", "column_label": "CPU Name", "internal_type": "String"}]
        )

        result = create_cmdb_dynamic_reconciliation_rule(
            self.config,
            self.auth_manager,
            CreateCmdbDynamicReconciliationRuleParams(
                table="cmdb_ci_computer", attributes=["cpu_name"], rule_type="largest_value"
            ),
        )

        self.assertFalse(result["success"])
        self.assertIn("only applies to numeric attributes", result["message"])

    @patch("requests.delete")
    @patch("requests.post")
    @patch("requests.get")
    def test_create_cmdb_dynamic_reconciliation_rule_detects_not_persisted(
        self, mock_get, mock_post, mock_delete
    ):
        itom_tools._CMDB_TABLES_CACHE = [
            {"name": "cmdb_ci", "label": "Configuration Item", "parent_table": None},
            {"name": "cmdb_ci_computer", "label": "Computer", "parent_table": "cmdb_ci"},
        ]
        mock_get.return_value = self._mock_response(
            [{"element": "ram", "column_label": "RAM", "internal_type": "Integer"}]
        )
        mock_post.return_value = self._mock_response(
            {
                "sys_id": "a" * 32,
                "applies_to": "cmdb_ci_computer",
                "attributes": "",
                "rule_type": "",
            }
        )

        result = create_cmdb_dynamic_reconciliation_rule(
            self.config,
            self.auth_manager,
            CreateCmdbDynamicReconciliationRuleParams(
                table="cmdb_ci_computer", attributes=["ram"], rule_type="largest_value"
            ),
        )

        self.assertFalse(result["success"])
        self.assertIn("did not persist", result["message"])
        mock_delete.assert_called_once()
        self.assertIn("a" * 32, mock_delete.call_args.args[0])

    # --- update_cmdb_dynamic_reconciliation_rule ---

    @patch("requests.put")
    def test_update_cmdb_dynamic_reconciliation_rule_success(self, mock_put):
        mock_put_response = MagicMock()
        mock_put_response.status_code = 200
        mock_put_response.json.return_value = {
            "result": {
                "sys_id": "a" * 32,
                "name": "Computer RAM largest",
                "sys_updated_on": "2026-09-12 15:00:00",
            }
        }
        mock_put.return_value = mock_put_response

        result = update_cmdb_dynamic_reconciliation_rule(
            self.config,
            self.auth_manager,
            UpdateCmdbDynamicReconciliationRuleParams(sys_id="a" * 32, active=False),
        )

        self.assertTrue(result["success"])
        self.assertEqual(result["dynamic_reconciliation_rule"]["updated_fields"], ["active"])
        self.assertEqual(mock_put.call_args.kwargs["json"], {"active": "false"})

    def test_update_cmdb_dynamic_reconciliation_rule_rejects_invalid_sys_id(self):
        result = update_cmdb_dynamic_reconciliation_rule(
            self.config,
            self.auth_manager,
            UpdateCmdbDynamicReconciliationRuleParams(sys_id="not-a-sys-id", active=True),
        )

        self.assertFalse(result["success"])
        self.assertIn("not a valid sys_id", result["message"])

    def test_update_cmdb_dynamic_reconciliation_rule_rejects_no_fields(self):
        result = update_cmdb_dynamic_reconciliation_rule(
            self.config,
            self.auth_manager,
            UpdateCmdbDynamicReconciliationRuleParams(sys_id="a" * 32),
        )

        self.assertFalse(result["success"])
        self.assertIn("No fields", result["message"])

    @patch("requests.get")
    def test_update_cmdb_dynamic_reconciliation_rule_rejects_non_numeric_for_largest_value(
        self, mock_get
    ):
        mock_get.side_effect = [
            self._mock_response(
                {"sys_id": "a" * 32, "applies_to": "cmdb_ci_computer", "attributes": "cpu_name"}
            ),
            self._mock_response(
                [{"element": "cpu_name", "column_label": "CPU Name", "internal_type": "String"}]
            ),
        ]

        result = update_cmdb_dynamic_reconciliation_rule(
            self.config,
            self.auth_manager,
            UpdateCmdbDynamicReconciliationRuleParams(sys_id="a" * 32, rule_type="largest_value"),
        )

        self.assertFalse(result["success"])
        self.assertIn("only applies to numeric attributes", result["message"])

    @patch("requests.put")
    def test_update_cmdb_dynamic_reconciliation_rule_not_found(self, mock_put):
        mock_put_response = MagicMock()
        mock_put_response.status_code = 404
        mock_put.return_value = mock_put_response

        result = update_cmdb_dynamic_reconciliation_rule(
            self.config,
            self.auth_manager,
            UpdateCmdbDynamicReconciliationRuleParams(sys_id="a" * 32, active=True),
        )

        self.assertFalse(result["success"])
        self.assertIn("not found", result["message"])

    # --- get_cmdb_multisource_column_mapping ---

    def test_get_cmdb_multisource_column_mapping_success_merges_hierarchy(self):
        itom_tools._CMDB_TABLES_CACHE = [
            {"name": "cmdb_ci", "label": "Configuration Item", "parent_table": None},
            {"name": "cmdb_ci_computer", "label": "Computer", "parent_table": "cmdb_ci"},
            {
                "name": "cmdb_ci_linux_server",
                "label": "Linux Server",
                "parent_table": "cmdb_ci_computer",
            },
        ]
        itom_tools._MULTISOURCE_COLUMN_METADATA_CACHE = [
            {"table": "cmdb_ci", "field": "name", "ms_table_field": "Col 0"},
            {"table": "cmdb_ci", "field": "ip_address", "ms_table_field": "Col 11"},
            {"table": "cmdb_ci_computer", "field": "ram", "ms_table_field": "Col 36"},
            # A child class's mapping for the same attribute name must win.
            {"table": "cmdb_ci_linux_server", "field": "ram", "ms_table_field": "Col 40"},
        ]

        result = get_cmdb_multisource_column_mapping(
            self.config,
            self.auth_manager,
            GetCmdbMultisourceColumnMappingParams(table="cmdb_ci_linux_server"),
        )

        self.assertTrue(result["success"])
        self.assertEqual(
            result["column_mapping"],
            {"name": "col0", "ip_address": "col11", "ram": "col40"},
        )

    def test_get_cmdb_multisource_column_mapping_rejects_invalid_table(self):
        itom_tools._CMDB_TABLES_CACHE = [
            {"name": "cmdb_ci", "label": "Configuration Item", "parent_table": None}
        ]

        result = get_cmdb_multisource_column_mapping(
            self.config,
            self.auth_manager,
            GetCmdbMultisourceColumnMappingParams(table="not_a_cmdb_table"),
        )

        self.assertFalse(result["success"])
        self.assertIn("Unknown or non-CMDB table", result["message"])

    def test_get_cmdb_multisource_column_mapping_no_mapping_known(self):
        itom_tools._CMDB_TABLES_CACHE = [
            {"name": "cmdb_ci", "label": "Configuration Item", "parent_table": None},
            {"name": "cmdb_ci_ip_router", "label": "IP Router", "parent_table": "cmdb_ci"},
        ]
        itom_tools._MULTISOURCE_COLUMN_METADATA_CACHE = [
            {"table": "cmdb_ci_computer", "field": "ram", "ms_table_field": "Col 36"},
        ]

        result = get_cmdb_multisource_column_mapping(
            self.config,
            self.auth_manager,
            GetCmdbMultisourceColumnMappingParams(table="cmdb_ci_ip_router"),
        )

        self.assertTrue(result["success"])
        self.assertEqual(result["column_mapping"], {})
        self.assertIn("No CMDB 360 column mapping known", result["message"])

    # --- list_cmdb_multisource_data ---

    @patch("requests.get")
    def test_list_cmdb_multisource_data_success(self, mock_get):
        itom_tools._CMDB_TABLES_CACHE = [
            {"name": "cmdb_ci", "label": "Configuration Item", "parent_table": None},
            {"name": "cmdb_ci_computer", "label": "Computer", "parent_table": "cmdb_ci"},
        ]
        itom_tools._MULTISOURCE_COLUMN_METADATA_CACHE = [
            {"table": "cmdb_ci", "field": "name", "ms_table_field": "Col 0"},
            {"table": "cmdb_ci_computer", "field": "ram", "ms_table_field": "Col 36"},
        ]
        mock_get.return_value = self._mock_response(
            [
                {
                    "sys_id": "a" * 32,
                    "ci": "b" * 32,
                    "class": "cmdb_ci_computer",
                    "discovery_source": "ServiceNow",
                    "cmdb_reference": "",
                    "col0": "web01",
                    "col1": "",
                    "col36": "16384",
                    "col99": "mystery",
                }
            ]
        )

        result = list_cmdb_multisource_data(
            self.config, self.auth_manager, ListCmdbMultisourceDataParams()
        )

        self.assertTrue(result["success"])
        self.assertEqual(len(result["multisource_data"]), 1)
        record = result["multisource_data"][0]
        self.assertEqual(record["discovery_source"], "ServiceNow")
        self.assertEqual(record["values"], {"name": "web01", "ram": "16384"})
        self.assertEqual(record["unmapped_columns"], {"col99": "mystery"})

    @patch("requests.get")
    def test_list_cmdb_multisource_data_empty(self, mock_get):
        mock_get.return_value = self._mock_response([])

        result = list_cmdb_multisource_data(
            self.config, self.auth_manager, ListCmdbMultisourceDataParams(table="cmdb_ci")
        )

        self.assertTrue(result["success"])
        self.assertEqual(result["multisource_data"], [])

    # --- list_cmdb_multisource_value_conflicts ---

    @patch("requests.get")
    def test_list_cmdb_multisource_value_conflicts_detects_conflict(self, mock_get):
        itom_tools._CMDB_TABLES_CACHE = [
            {"name": "cmdb_ci", "label": "Configuration Item", "parent_table": None},
            {"name": "cmdb_ci_computer", "label": "Computer", "parent_table": "cmdb_ci"},
        ]
        itom_tools._MULTISOURCE_COLUMN_METADATA_CACHE = [
            {"table": "cmdb_ci_computer", "field": "ram", "ms_table_field": "Col 36"},
        ]
        mock_get.return_value = self._mock_response(
            [
                {
                    "sys_id": "a" * 32,
                    "class": "cmdb_ci_computer",
                    "discovery_source": "ServiceNow",
                    "col36": "16384",
                },
                {
                    "sys_id": "b" * 32,
                    "class": "cmdb_ci_computer",
                    "discovery_source": "SCCM",
                    "col36": "8192",
                },
            ]
        )

        result = list_cmdb_multisource_value_conflicts(
            self.config, self.auth_manager, ListCmdbMultisourceValueConflictsParams(ci="c" * 32)
        )

        self.assertTrue(result["success"])
        self.assertEqual(result["conflicts"], {"ram": {"ServiceNow": "16384", "SCCM": "8192"}})

    @patch("requests.get")
    def test_list_cmdb_multisource_value_conflicts_no_conflict_when_values_agree(self, mock_get):
        itom_tools._CMDB_TABLES_CACHE = [
            {"name": "cmdb_ci", "label": "Configuration Item", "parent_table": None},
            {"name": "cmdb_ci_computer", "label": "Computer", "parent_table": "cmdb_ci"},
        ]
        itom_tools._MULTISOURCE_COLUMN_METADATA_CACHE = [
            {"table": "cmdb_ci_computer", "field": "ram", "ms_table_field": "Col 36"},
        ]
        mock_get.return_value = self._mock_response(
            [
                {
                    "sys_id": "a" * 32,
                    "class": "cmdb_ci_computer",
                    "discovery_source": "ServiceNow",
                    "col36": "16384",
                },
                {
                    "sys_id": "b" * 32,
                    "class": "cmdb_ci_computer",
                    "discovery_source": "SCCM",
                    "col36": "16384",
                },
            ]
        )

        result = list_cmdb_multisource_value_conflicts(
            self.config, self.auth_manager, ListCmdbMultisourceValueConflictsParams(ci="c" * 32)
        )

        self.assertTrue(result["success"])
        self.assertEqual(result["conflicts"], {})
        self.assertIn("No value conflicts found", result["message"])

    @patch("requests.get")
    def test_list_cmdb_multisource_value_conflicts_single_source_no_comparison(self, mock_get):
        itom_tools._CMDB_TABLES_CACHE = [
            {"name": "cmdb_ci", "label": "Configuration Item", "parent_table": None},
            {"name": "cmdb_ci_computer", "label": "Computer", "parent_table": "cmdb_ci"},
        ]
        itom_tools._MULTISOURCE_COLUMN_METADATA_CACHE = [
            {"table": "cmdb_ci_computer", "field": "ram", "ms_table_field": "Col 36"},
        ]
        mock_get.return_value = self._mock_response(
            [
                {
                    "sys_id": "a" * 32,
                    "class": "cmdb_ci_computer",
                    "discovery_source": "ServiceNow",
                    "col36": "16384",
                }
            ]
        )

        result = list_cmdb_multisource_value_conflicts(
            self.config, self.auth_manager, ListCmdbMultisourceValueConflictsParams(ci="c" * 32)
        )

        self.assertTrue(result["success"])
        self.assertEqual(result["conflicts"], {})
        self.assertIn("no cross-source comparison is possible", result["message"])

    @patch("requests.get")
    def test_list_cmdb_multisource_value_conflicts_filters_by_attribute(self, mock_get):
        itom_tools._CMDB_TABLES_CACHE = [
            {"name": "cmdb_ci", "label": "Configuration Item", "parent_table": None},
            {"name": "cmdb_ci_computer", "label": "Computer", "parent_table": "cmdb_ci"},
        ]
        itom_tools._MULTISOURCE_COLUMN_METADATA_CACHE = [
            {"table": "cmdb_ci_computer", "field": "ram", "ms_table_field": "Col 36"},
            {"table": "cmdb_ci_computer", "field": "os", "ms_table_field": "Col 12"},
        ]
        mock_get.return_value = self._mock_response(
            [
                {
                    "sys_id": "a" * 32,
                    "class": "cmdb_ci_computer",
                    "discovery_source": "ServiceNow",
                    "col36": "16384",
                    "col12": "Linux",
                },
                {
                    "sys_id": "b" * 32,
                    "class": "cmdb_ci_computer",
                    "discovery_source": "SCCM",
                    "col36": "8192",
                    "col12": "Windows",
                },
            ]
        )

        result = list_cmdb_multisource_value_conflicts(
            self.config,
            self.auth_manager,
            ListCmdbMultisourceValueConflictsParams(ci="c" * 32, attribute="ram"),
        )

        self.assertTrue(result["success"])
        self.assertEqual(result["conflicts"], {"ram": {"ServiceNow": "16384", "SCCM": "8192"}})

    @patch("requests.get")
    def test_list_cmdb_multisource_value_conflicts_no_data_for_ci(self, mock_get):
        mock_get.return_value = self._mock_response([])

        result = list_cmdb_multisource_value_conflicts(
            self.config, self.auth_manager, ListCmdbMultisourceValueConflictsParams(ci="c" * 32)
        )

        self.assertTrue(result["success"])
        self.assertEqual(result["conflicts"], {})
        self.assertIn("nothing to compare", result["message"])


if __name__ == "__main__":
    unittest.main()
