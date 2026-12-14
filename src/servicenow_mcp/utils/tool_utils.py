from typing import Any, Callable, Dict, Tuple, Type

# Import all necessary tool implementation functions and params models
# (This list needs to be kept complete and up-to-date)
from servicenow_mcp.tools.catalog_optimization import (
    OptimizationRecommendationsParams,
    UpdateCatalogItemParams,
)
from servicenow_mcp.tools.catalog_optimization import (
    get_optimization_recommendations as get_optimization_recommendations_tool,
)
from servicenow_mcp.tools.catalog_optimization import (
    update_catalog_item as update_catalog_item_tool,
)
from servicenow_mcp.tools.catalog_tools import (
    CreateCatalogCategoryParams,
    GetCatalogItemParams,
    ListCatalogCategoriesParams,
    ListCatalogItemsParams,
    MoveCatalogItemsParams,
    UpdateCatalogCategoryParams,
)
from servicenow_mcp.tools.catalog_tools import (
    create_catalog_category as create_catalog_category_tool,
)
from servicenow_mcp.tools.catalog_tools import (
    get_catalog_item as get_catalog_item_tool,
)
from servicenow_mcp.tools.catalog_tools import (
    list_catalog_categories as list_catalog_categories_tool,
)
from servicenow_mcp.tools.catalog_tools import (
    list_catalog_items as list_catalog_items_tool,
)
from servicenow_mcp.tools.catalog_tools import (
    move_catalog_items as move_catalog_items_tool,
)
from servicenow_mcp.tools.catalog_tools import (
    update_catalog_category as update_catalog_category_tool,
)
from servicenow_mcp.tools.catalog_variables import (
    CreateCatalogItemVariableParams,
    ListCatalogItemVariablesParams,
    UpdateCatalogItemVariableParams,
)
from servicenow_mcp.tools.catalog_variables import (
    create_catalog_item_variable as create_catalog_item_variable_tool,
)
from servicenow_mcp.tools.catalog_variables import (
    list_catalog_item_variables as list_catalog_item_variables_tool,
)
from servicenow_mcp.tools.catalog_variables import (
    update_catalog_item_variable as update_catalog_item_variable_tool,
)
from servicenow_mcp.tools.change_tools import (
    AddChangeTaskParams,
    ApproveChangeParams,
    CreateChangeRequestParams,
    GetChangeRequestDetailsParams,
    ListChangeRequestsParams,
    RejectChangeParams,
    SubmitChangeForApprovalParams,
    UpdateChangeRequestParams,
)
from servicenow_mcp.tools.change_tools import (
    add_change_task as add_change_task_tool,
)
from servicenow_mcp.tools.change_tools import (
    approve_change as approve_change_tool,
)
from servicenow_mcp.tools.change_tools import (
    create_change_request as create_change_request_tool,
)
from servicenow_mcp.tools.change_tools import (
    get_change_request_details as get_change_request_details_tool,
)
from servicenow_mcp.tools.change_tools import (
    list_change_requests as list_change_requests_tool,
)
from servicenow_mcp.tools.change_tools import (
    reject_change as reject_change_tool,
)
from servicenow_mcp.tools.change_tools import (
    submit_change_for_approval as submit_change_for_approval_tool,
)
from servicenow_mcp.tools.change_tools import (
    update_change_request as update_change_request_tool,
)
from servicenow_mcp.tools.changeset_tools import (
    AddFileToChangesetParams,
    CommitChangesetParams,
    CreateChangesetParams,
    GetChangesetDetailsParams,
    ListChangesetsParams,
    PublishChangesetParams,
    UpdateChangesetParams,
)
from servicenow_mcp.tools.changeset_tools import (
    add_file_to_changeset as add_file_to_changeset_tool,
)
from servicenow_mcp.tools.changeset_tools import (
    commit_changeset as commit_changeset_tool,
)
from servicenow_mcp.tools.changeset_tools import (
    create_changeset as create_changeset_tool,
)
from servicenow_mcp.tools.changeset_tools import (
    get_changeset_details as get_changeset_details_tool,
)
from servicenow_mcp.tools.changeset_tools import (
    list_changesets as list_changesets_tool,
)
from servicenow_mcp.tools.changeset_tools import (
    publish_changeset as publish_changeset_tool,
)
from servicenow_mcp.tools.changeset_tools import (
    update_changeset as update_changeset_tool,
)
from servicenow_mcp.tools.incident_tools import (
    AddCommentParams,
    CreateIncidentParams,
    ListIncidentsParams,
    ResolveIncidentParams,
    UpdateIncidentParams,
    GetIncidentByNumberParams,
)
from servicenow_mcp.tools.incident_tools import (
    add_comment as add_comment_tool,
)
from servicenow_mcp.tools.incident_tools import (
    create_incident as create_incident_tool,
)
from servicenow_mcp.tools.incident_tools import (
    list_incidents as list_incidents_tool,
)
from servicenow_mcp.tools.incident_tools import (
    resolve_incident as resolve_incident_tool,
)
from servicenow_mcp.tools.incident_tools import (
    update_incident as update_incident_tool,
)
from servicenow_mcp.tools.incident_tools import (
    get_incident_by_number as get_incident_by_number_tool,
)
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
    SimulateCmdbIdentificationParams,
    UpdateCmdbClassInfoParams,
    UpdateCmdbDataRefreshRuleParams,
    UpdateCmdbDynamicReconciliationRuleParams,
    UpdateCmdbIreDataSourceRuleParams,
    UpdateCmdbReconciliationRuleParams,
)
from servicenow_mcp.tools.itom_tools import (
    create_cmdb_class_info as create_cmdb_class_info_tool,
)
from servicenow_mcp.tools.itom_tools import (
    create_cmdb_data_refresh_rule as create_cmdb_data_refresh_rule_tool,
)
from servicenow_mcp.tools.itom_tools import (
    create_cmdb_dynamic_reconciliation_rule as create_cmdb_dynamic_reconciliation_rule_tool,
)
from servicenow_mcp.tools.itom_tools import (
    create_cmdb_identification_rule as create_cmdb_identification_rule_tool,
)
from servicenow_mcp.tools.itom_tools import (
    create_cmdb_ire_data_source_rule as create_cmdb_ire_data_source_rule_tool,
)
from servicenow_mcp.tools.itom_tools import (
    create_cmdb_multisource_recompute_task as create_cmdb_multisource_recompute_task_tool,
)
from servicenow_mcp.tools.itom_tools import (
    create_cmdb_reconciliation_rule as create_cmdb_reconciliation_rule_tool,
)
from servicenow_mcp.tools.itom_tools import (
    get_cmdb_class_info as get_cmdb_class_info_tool,
)
from servicenow_mcp.tools.itom_tools import (
    get_cmdb_multisource_column_mapping as get_cmdb_multisource_column_mapping_tool,
)
from servicenow_mcp.tools.itom_tools import (
    get_cmdb_multisource_recompute_task as get_cmdb_multisource_recompute_task_tool,
)
from servicenow_mcp.tools.itom_tools import (
    get_multisource_cmdb_status as get_multisource_cmdb_status_tool,
)
from servicenow_mcp.tools.itom_tools import (
    list_cmdb_ci_tables as list_cmdb_ci_tables_tool,
)
from servicenow_mcp.tools.itom_tools import (
    list_cmdb_data_refresh_rules as list_cmdb_data_refresh_rules_tool,
)
from servicenow_mcp.tools.itom_tools import (
    list_cmdb_datasource_last_update as list_cmdb_datasource_last_update_tool,
)
from servicenow_mcp.tools.itom_tools import (
    list_cmdb_dynamic_reconciliation_rules as list_cmdb_dynamic_reconciliation_rules_tool,
)
from servicenow_mcp.tools.itom_tools import (
    list_cmdb_ire_data_source_rules as list_cmdb_ire_data_source_rules_tool,
)
from servicenow_mcp.tools.itom_tools import (
    list_cmdb_multisource_data as list_cmdb_multisource_data_tool,
)
from servicenow_mcp.tools.itom_tools import (
    list_cmdb_multisource_recompute_tasks as list_cmdb_multisource_recompute_tasks_tool,
)
from servicenow_mcp.tools.itom_tools import (
    list_cmdb_multisource_value_conflicts as list_cmdb_multisource_value_conflicts_tool,
)
from servicenow_mcp.tools.itom_tools import (
    list_cmdb_principal_classes as list_cmdb_principal_classes_tool,
)
from servicenow_mcp.tools.itom_tools import (
    list_cmdb_reconciliation_rules as list_cmdb_reconciliation_rules_tool,
)
from servicenow_mcp.tools.itom_tools import (
    list_itom_table_fields as list_itom_table_fields_tool,
)
from servicenow_mcp.tools.discovery_schedule_tools import (
    CreateDiscoveryScheduleParams,
    create_discovery_schedule as create_discovery_schedule_tool,
)
from servicenow_mcp.tools.cmdb_api_tools import (
    AddCmdbCiRelationParams,
    DeleteCmdbCiRelationParams,
    GetCmdbCiRelationsParams,
    GetCmdbClassMetaParams,
    GetDiscoveryCiResultsParams,
    IdentifyReconcileCisParams,
    ListIrePayloadsParams,
    get_cmdb_ci_relations as get_cmdb_ci_relations_tool,
    add_cmdb_ci_relation as add_cmdb_ci_relation_tool,
    delete_cmdb_ci_relation as delete_cmdb_ci_relation_tool,
    get_cmdb_class_meta as get_cmdb_class_meta_tool,
    identify_reconcile_cis as identify_reconcile_cis_tool,
    list_ire_partial_payloads as list_ire_partial_payloads_tool,
    list_ire_incomplete_payloads as list_ire_incomplete_payloads_tool,
    get_discovery_ci_results as get_discovery_ci_results_tool,
)
from servicenow_mcp.tools.ci_lifecycle_tools import (
    CheckCiLifecycleRuleParams,
    GetCiLifecycleStateParams,
    RegisterCiLifecycleOperatorParams,
    RemoveCiActionParams,
    SetCiActionParams,
    SetCiOperationalStateParams,
    get_ci_lifecycle_state as get_ci_lifecycle_state_tool,
    check_ci_lifecycle_rule as check_ci_lifecycle_rule_tool,
    register_ci_lifecycle_operator as register_ci_lifecycle_operator_tool,
    set_ci_operational_state as set_ci_operational_state_tool,
    set_ci_action as set_ci_action_tool,
    remove_ci_action as remove_ci_action_tool,
)
from servicenow_mcp.tools.app_service_tools import (
    FindAppServiceParams,
    PopulateAppServiceParams,
    RegisterAppServiceParams,
    SetAppServiceStateParams,
    find_app_service as find_app_service_tool,
    register_app_service as register_app_service_tool,
    populate_app_service as populate_app_service_tool,
    set_app_service_state as set_app_service_state_tool,
)
from servicenow_mcp.tools.table_read_tools import (
    GetTableRecordsParams,
    get_table_records as get_table_records_tool,
)
from servicenow_mcp.tools.itom_tools import (
    post_cmdb_ci as post_cmdb_ci_tool,
)
from servicenow_mcp.tools.itom_tools import (
    simulate_cmdb_identification as simulate_cmdb_identification_tool,
)
from servicenow_mcp.tools.itom_tools import (
    update_cmdb_class_info as update_cmdb_class_info_tool,
)
from servicenow_mcp.tools.itom_tools import (
    update_cmdb_data_refresh_rule as update_cmdb_data_refresh_rule_tool,
)
from servicenow_mcp.tools.itom_tools import (
    update_cmdb_dynamic_reconciliation_rule as update_cmdb_dynamic_reconciliation_rule_tool,
)
from servicenow_mcp.tools.itom_tools import (
    update_cmdb_ire_data_source_rule as update_cmdb_ire_data_source_rule_tool,
)
from servicenow_mcp.tools.itom_tools import (
    update_cmdb_reconciliation_rule as update_cmdb_reconciliation_rule_tool,
)
from servicenow_mcp.tools.itom_tools import (
    get_cmdb_ci as get_cmdb_ci_tool,
)
from servicenow_mcp.tools.itom_tools import (
    get_discovery_schedule as get_discovery_schedule_tool,
)
from servicenow_mcp.tools.itom_tools import (
    get_discovery_status as get_discovery_status_tool,
)
from servicenow_mcp.tools.itom_tools import (
    get_mid_server as get_mid_server_tool,
)
from servicenow_mcp.tools.itom_tools import (
    list_cmdb_cis as list_cmdb_cis_tool,
)
from servicenow_mcp.tools.itom_tools import (
    list_discovery_logs as list_discovery_logs_tool,
)
from servicenow_mcp.tools.itom_tools import (
    list_discovery_schedules as list_discovery_schedules_tool,
)
from servicenow_mcp.tools.itom_tools import (
    list_discovery_status as list_discovery_status_tool,
)
from servicenow_mcp.tools.itom_tools import (
    list_mid_servers as list_mid_servers_tool,
)
from servicenow_mcp.tools.knowledge_base import (
    CreateArticleParams,
    CreateKnowledgeBaseParams,
    GetArticleParams,
    ListArticlesParams,
    ListKnowledgeBasesParams,
    PublishArticleParams,
    UpdateArticleParams,
)
from servicenow_mcp.tools.knowledge_base import (
    CreateCategoryParams as CreateKBCategoryParams,  # Aliased
)
from servicenow_mcp.tools.knowledge_base import (
    ListCategoriesParams as ListKBCategoriesParams,  # Aliased
)
from servicenow_mcp.tools.knowledge_base import (
    create_article as create_article_tool,
)
from servicenow_mcp.tools.knowledge_base import (
    # create_category aliased in function call
    create_knowledge_base as create_knowledge_base_tool,
)
from servicenow_mcp.tools.knowledge_base import (
    get_article as get_article_tool,
)
from servicenow_mcp.tools.knowledge_base import (
    list_articles as list_articles_tool,
)
from servicenow_mcp.tools.knowledge_base import (
    # list_categories aliased in function call
    list_knowledge_bases as list_knowledge_bases_tool,
)
from servicenow_mcp.tools.knowledge_base import (
    publish_article as publish_article_tool,
)
from servicenow_mcp.tools.knowledge_base import (
    update_article as update_article_tool,
)
from servicenow_mcp.tools.platform_api_tools import (
    AggregateRecordsParams,
    GetAttachmentParams,
    GetSystemPropertyParams,
    GetUserRoleInheritanceParams,
    ListAttachmentsParams,
    RenameAttachmentParams,
    SearchKnowledgeParams,
    SetSystemPropertyParams,
    UploadAttachmentParams,
)
from servicenow_mcp.tools.platform_api_tools import (
    aggregate_records as aggregate_records_tool,
)
from servicenow_mcp.tools.platform_api_tools import (
    list_attachments as list_attachments_tool,
)
from servicenow_mcp.tools.platform_api_tools import (
    get_attachment as get_attachment_tool,
)
from servicenow_mcp.tools.platform_api_tools import (
    upload_attachment as upload_attachment_tool,
)
from servicenow_mcp.tools.platform_api_tools import (
    rename_attachment as rename_attachment_tool,
)
from servicenow_mcp.tools.platform_api_tools import (
    get_user_role_inheritance as get_user_role_inheritance_tool,
)
from servicenow_mcp.tools.platform_api_tools import (
    get_system_property as get_system_property_tool,
)
from servicenow_mcp.tools.platform_api_tools import (
    set_system_property as set_system_property_tool,
)
from servicenow_mcp.tools.platform_api_tools import (
    search_knowledge as search_knowledge_tool,
)
from servicenow_mcp.tools.change_api_tools import (
    CheckChangeConflictsParams,
    CreateStandardChangeParams,
    FindChangeWindowParams,
    GetChangeWorkerParams,
    ListChangeModelsParams,
    ListStandardChangeTemplatesParams,
)
from servicenow_mcp.tools.change_api_tools import (
    list_change_models as list_change_models_tool,
)
from servicenow_mcp.tools.change_api_tools import (
    list_standard_change_templates as list_standard_change_templates_tool,
)
from servicenow_mcp.tools.change_api_tools import (
    create_standard_change as create_standard_change_tool,
)
from servicenow_mcp.tools.change_api_tools import (
    check_change_conflicts as check_change_conflicts_tool,
)
from servicenow_mcp.tools.change_api_tools import (
    find_change_window as find_change_window_tool,
)
from servicenow_mcp.tools.change_api_tools import (
    get_change_worker as get_change_worker_tool,
)
from servicenow_mcp.tools.catalog_order_tools import (
    GetCatalogItemDetailsParams,
    OrderCatalogItemParams,
    SubmitRecordProducerParams,
)
from servicenow_mcp.tools.catalog_order_tools import (
    get_catalog_item_details as get_catalog_item_details_tool,
)
from servicenow_mcp.tools.catalog_order_tools import (
    order_catalog_item as order_catalog_item_tool,
)
from servicenow_mcp.tools.catalog_order_tools import (
    submit_record_producer as submit_record_producer_tool,
)
from servicenow_mcp.tools.cicd_tools import (
    BackOutUpdateSetParams,
    CommitUpdateSetParams,
    GetAtfCodeCoverageParams,
    GetAtfSuiteResultParams,
    GetCicdProgressParams,
    GetInstanceScanResultParams,
    PreviewUpdateSetParams,
    RetrieveUpdateSetParams,
    RunAtfSuiteParams,
    RunInstanceScanParams,
)
from servicenow_mcp.tools.cicd_tools import (
    run_atf_suite as run_atf_suite_tool,
)
from servicenow_mcp.tools.cicd_tools import (
    get_atf_suite_result as get_atf_suite_result_tool,
)
from servicenow_mcp.tools.cicd_tools import (
    get_atf_code_coverage as get_atf_code_coverage_tool,
)
from servicenow_mcp.tools.cicd_tools import (
    get_cicd_progress as get_cicd_progress_tool,
)
from servicenow_mcp.tools.cicd_tools import (
    run_instance_scan as run_instance_scan_tool,
)
from servicenow_mcp.tools.cicd_tools import (
    get_instance_scan_result as get_instance_scan_result_tool,
)
from servicenow_mcp.tools.cicd_tools import (
    retrieve_update_set as retrieve_update_set_tool,
)
from servicenow_mcp.tools.cicd_tools import (
    preview_update_set as preview_update_set_tool,
)
from servicenow_mcp.tools.cicd_tools import (
    commit_update_set as commit_update_set_tool,
)
from servicenow_mcp.tools.cicd_tools import (
    back_out_update_set as back_out_update_set_tool,
)
from servicenow_mcp.tools.itom_ingest_tools import (
    AccAgentParams,
    ImportRecordsParams,
    ListAccAgentsParams,
    SendEventsParams,
    SetAccDataCollectionParams,
)
from servicenow_mcp.tools.itom_ingest_tools import (
    send_events as send_events_tool,
)
from servicenow_mcp.tools.itom_ingest_tools import (
    import_records as import_records_tool,
)
from servicenow_mcp.tools.itom_ingest_tools import (
    list_acc_agents as list_acc_agents_tool,
)
from servicenow_mcp.tools.itom_ingest_tools import (
    get_acc_agent as get_acc_agent_tool,
)
from servicenow_mcp.tools.itom_ingest_tools import (
    restart_acc_agent as restart_acc_agent_tool,
)
from servicenow_mcp.tools.itom_ingest_tools import (
    set_acc_data_collection as set_acc_data_collection_tool,
)
from servicenow_mcp.tools.itom_ingest_tools import (
    run_acc_discovery as run_acc_discovery_tool,
)
from servicenow_mcp.tools.schema_tools import (
    CreateAclParams,
    CreateChoiceParams,
    CreateDictionaryEntryParams,
    CreateFieldLabelParams,
    CreateSchemaAttributeParams,
    GetAclParams,
    ListAclsParams,
    ListChoicesParams,
    ListDictionaryEntriesParams,
    ListFieldLabelsParams,
    ListSchemaAttributesParams,
    UpdateAclParams,
    UpdateChoiceParams,
    UpdateDictionaryEntryParams,
    UpdateFieldLabelParams,
    UpdateSchemaAttributeParams,
)
from servicenow_mcp.tools.schema_tools import (
    list_dictionary_entries as list_dictionary_entries_tool,
)
from servicenow_mcp.tools.schema_tools import (
    create_dictionary_entry as create_dictionary_entry_tool,
)
from servicenow_mcp.tools.schema_tools import (
    update_dictionary_entry as update_dictionary_entry_tool,
)
from servicenow_mcp.tools.schema_tools import (
    list_schema_attributes as list_schema_attributes_tool,
)
from servicenow_mcp.tools.schema_tools import (
    create_schema_attribute as create_schema_attribute_tool,
)
from servicenow_mcp.tools.schema_tools import (
    update_schema_attribute as update_schema_attribute_tool,
)
from servicenow_mcp.tools.schema_tools import (
    list_choices as list_choices_tool,
)
from servicenow_mcp.tools.schema_tools import (
    create_choice as create_choice_tool,
)
from servicenow_mcp.tools.schema_tools import (
    update_choice as update_choice_tool,
)
from servicenow_mcp.tools.schema_tools import (
    list_field_labels as list_field_labels_tool,
)
from servicenow_mcp.tools.schema_tools import (
    create_field_label as create_field_label_tool,
)
from servicenow_mcp.tools.schema_tools import (
    update_field_label as update_field_label_tool,
)
from servicenow_mcp.tools.schema_tools import (
    list_acls as list_acls_tool,
)
from servicenow_mcp.tools.schema_tools import (
    get_acl as get_acl_tool,
)
from servicenow_mcp.tools.schema_tools import (
    create_acl as create_acl_tool,
)
from servicenow_mcp.tools.schema_tools import (
    update_acl as update_acl_tool,
)
from servicenow_mcp.tools.audit_tools import GetAuditHistoryParams
from servicenow_mcp.tools.script_runner_tools import RunBackgroundScriptParams
from servicenow_mcp.tools.update_xml_tools import (
    ListUpdateXmlParams,
    list_update_xml as list_update_xml_tool,
)
from servicenow_mcp.tools.fix_script_tools import (
    ListFixScriptsParams,
    GetFixScriptParams,
    CreateFixScriptParams,
    UpdateFixScriptParams,
    DeleteFixScriptParams,
    list_fix_scripts as list_fix_scripts_tool,
    get_fix_script as get_fix_script_tool,
    create_fix_script as create_fix_script_tool,
    update_fix_script as update_fix_script_tool,
    delete_fix_script as delete_fix_script_tool,
)
from servicenow_mcp.tools.atf_suite_tools import (
    ListAtfTestSuitesParams,
    GetAtfTestSuiteParams,
    CreateAtfTestSuiteParams,
    UpdateAtfTestSuiteParams,
    AddAtfTestToSuiteParams,
    RemoveAtfTestFromSuiteParams,
    ListAtfSuiteResultsParams,
    GetAtfTestResultParams,
    ListAtfTestRunnersParams,
    ListAtfStepConfigsParams,
    ListAtfSchedulesParams,
    list_atf_test_suites as list_atf_test_suites_tool,
    get_atf_test_suite as get_atf_test_suite_tool,
    create_atf_test_suite as create_atf_test_suite_tool,
    update_atf_test_suite as update_atf_test_suite_tool,
    add_atf_test_to_suite as add_atf_test_to_suite_tool,
    remove_atf_test_from_suite as remove_atf_test_from_suite_tool,
    list_atf_suite_results as list_atf_suite_results_tool,
    get_atf_test_result as get_atf_test_result_tool,
    list_atf_test_runners as list_atf_test_runners_tool,
    list_atf_step_configs as list_atf_step_configs_tool,
    list_atf_schedules as list_atf_schedules_tool,
)
from servicenow_mcp.tools.atf_test_tools import (
    ListAtfTestsParams,
    GetAtfTestParams,
    CreateAtfTestParams,
    UpdateAtfTestParams,
    ListAtfTestResultsParams,
    list_atf_tests as list_atf_tests_tool,
    get_atf_test as get_atf_test_tool,
    create_atf_test as create_atf_test_tool,
    update_atf_test as update_atf_test_tool,
    list_atf_test_results as list_atf_test_results_tool,
)
from servicenow_mcp.tools.script_runner_tools import (
    run_background_script as run_background_script_tool,
)
from servicenow_mcp.tools.audit_tools import (
    get_audit_history as get_audit_history_tool,
)
from servicenow_mcp.tools.business_rule_tools import (
    CreateBusinessRuleParams,
    GetBusinessRuleParams,
    ListBusinessRulesParams,
    UpdateBusinessRuleParams,
)
from servicenow_mcp.tools.business_rule_tools import (
    create_business_rule as create_business_rule_tool,
)
from servicenow_mcp.tools.business_rule_tools import (
    get_business_rule as get_business_rule_tool,
)
from servicenow_mcp.tools.business_rule_tools import (
    list_business_rules as list_business_rules_tool,
)
from servicenow_mcp.tools.business_rule_tools import (
    update_business_rule as update_business_rule_tool,
)
from servicenow_mcp.tools.script_include_tools import (
    CreateScriptIncludeParams,
    DeleteScriptIncludeParams,
    GetScriptIncludeParams,
    ListScriptIncludesParams,
    ScriptIncludeResponse,
    UpdateScriptIncludeParams,
)
from servicenow_mcp.tools.script_include_tools import (
    create_script_include as create_script_include_tool,
)
from servicenow_mcp.tools.script_include_tools import (
    delete_script_include as delete_script_include_tool,
)
from servicenow_mcp.tools.script_include_tools import (
    get_script_include as get_script_include_tool,
)
from servicenow_mcp.tools.script_include_tools import (
    list_script_includes as list_script_includes_tool,
)
from servicenow_mcp.tools.script_include_tools import (
    update_script_include as update_script_include_tool,
)
from servicenow_mcp.tools.user_tools import (
    AddGroupMembersParams,
    CreateGroupParams,
    CreateUserParams,
    GetUserParams,
    ListGroupsParams,
    ListUsersParams,
    RemoveGroupMembersParams,
    UpdateGroupParams,
    UpdateUserParams,
)
from servicenow_mcp.tools.user_tools import (
    add_group_members as add_group_members_tool,
)
from servicenow_mcp.tools.user_tools import (
    create_group as create_group_tool,
)
from servicenow_mcp.tools.user_tools import (
    create_user as create_user_tool,
)
from servicenow_mcp.tools.user_tools import (
    get_user as get_user_tool,
)
from servicenow_mcp.tools.user_tools import (
    list_groups as list_groups_tool,
)
from servicenow_mcp.tools.user_tools import (
    list_users as list_users_tool,
)
from servicenow_mcp.tools.user_tools import (
    remove_group_members as remove_group_members_tool,
)
from servicenow_mcp.tools.user_tools import (
    update_group as update_group_tool,
)
from servicenow_mcp.tools.user_tools import (
    update_user as update_user_tool,
)
from servicenow_mcp.tools.workflow_tools import (
    ActivateWorkflowParams,
    AddWorkflowActivityParams,
    CreateWorkflowParams,
    DeactivateWorkflowParams,
    DeleteWorkflowActivityParams,
    GetWorkflowActivitiesParams,
    GetWorkflowDetailsParams,
    ListWorkflowsParams,
    ListWorkflowVersionsParams,
    ReorderWorkflowActivitiesParams,
    UpdateWorkflowActivityParams,
    UpdateWorkflowParams,
)
from servicenow_mcp.tools.workflow_tools import (
    activate_workflow as activate_workflow_tool,
)
from servicenow_mcp.tools.workflow_tools import (
    add_workflow_activity as add_workflow_activity_tool,
)
from servicenow_mcp.tools.workflow_tools import (
    create_workflow as create_workflow_tool,
)
from servicenow_mcp.tools.workflow_tools import (
    deactivate_workflow as deactivate_workflow_tool,
)
from servicenow_mcp.tools.workflow_tools import (
    delete_workflow_activity as delete_workflow_activity_tool,
)
from servicenow_mcp.tools.workflow_tools import (
    get_workflow_activities as get_workflow_activities_tool,
)
from servicenow_mcp.tools.workflow_tools import (
    get_workflow_details as get_workflow_details_tool,
)
from servicenow_mcp.tools.workflow_tools import (
    list_workflow_versions as list_workflow_versions_tool,
)
from servicenow_mcp.tools.workflow_tools import (
    list_workflows as list_workflows_tool,
)
from servicenow_mcp.tools.workflow_tools import (
    reorder_workflow_activities as reorder_workflow_activities_tool,
)
from servicenow_mcp.tools.workflow_tools import (
    update_workflow as update_workflow_tool,
)
from servicenow_mcp.tools.workflow_tools import (
    update_workflow_activity as update_workflow_activity_tool,
)
from servicenow_mcp.tools.story_tools import (
    CreateStoryParams,
    UpdateStoryParams,
    ListStoriesParams,
    ListStoryDependenciesParams,
    CreateStoryDependencyParams,
    DeleteStoryDependencyParams,
)
from servicenow_mcp.tools.story_tools import (
    create_story as create_story_tool,
    update_story as update_story_tool,
    list_stories as list_stories_tool,
    list_story_dependencies as list_story_dependencies_tool,
    create_story_dependency as create_story_dependency_tool,
    delete_story_dependency as delete_story_dependency_tool,
)
from servicenow_mcp.tools.epic_tools import (
    CreateEpicParams,
    UpdateEpicParams,
    ListEpicsParams,
)
from servicenow_mcp.tools.epic_tools import (
    create_epic as create_epic_tool,
    update_epic as update_epic_tool,
    list_epics as list_epics_tool,
)
from servicenow_mcp.tools.scrum_task_tools import (
    CreateScrumTaskParams,
    UpdateScrumTaskParams,
    ListScrumTasksParams,
)
from servicenow_mcp.tools.scrum_task_tools import (
    create_scrum_task as create_scrum_task_tool,
    update_scrum_task as update_scrum_task_tool,
    list_scrum_tasks as list_scrum_tasks_tool,
)
from servicenow_mcp.tools.project_tools import (
    CreateProjectParams,
    UpdateProjectParams,
    ListProjectsParams,
)
from servicenow_mcp.tools.project_tools import (
    create_project as create_project_tool,
    update_project as update_project_tool,
    list_projects as list_projects_tool,
)

# Define a type alias for the Pydantic models or dataclasses used for params
ParamsModel = Type[Any]  # Use Type[Any] for broader compatibility initially

# Define the structure of the tool definition tuple
ToolDefinition = Tuple[
    Callable,  # Implementation function
    ParamsModel,  # Pydantic model for parameters
    Type,  # Return type annotation (used for hints, not strictly enforced by low-level server)
    str,  # Description
    str,  # Serialization method ('str', 'json', 'dict', 'model_dump', etc.)
]


def get_tool_definitions(
    create_kb_category_tool_impl: Callable, list_kb_categories_tool_impl: Callable
) -> Dict[str, ToolDefinition]:
    """
    Returns a dictionary containing definitions for all available ServiceNow tools.

    This centralizes the tool definitions for use in the server implementation.
    Pass aliased functions for KB categories directly.

    Returns:
        Dict[str, ToolDefinition]: A dictionary mapping tool names to their definitions.
    """
    tool_definitions: Dict[str, ToolDefinition] = {
        # Incident Tools
        "create_incident": (
            create_incident_tool,
            CreateIncidentParams,
            str,
            "Create a new incident in ServiceNow",
            "str",
        ),
        "update_incident": (
            update_incident_tool,
            UpdateIncidentParams,
            str,
            "Update an existing incident in ServiceNow",
            "str",
        ),
        "add_comment": (
            add_comment_tool,
            AddCommentParams,
            str,
            "Add a comment to an incident in ServiceNow",
            "str",
        ),
        "resolve_incident": (
            resolve_incident_tool,
            ResolveIncidentParams,
            str,
            "Resolve an incident in ServiceNow",
            "str",
        ),
        "list_incidents": (
            list_incidents_tool,
            ListIncidentsParams,
            str,  # Expects JSON string
            "List incidents from ServiceNow",
            "json",  # Tool returns list/dict, needs JSON dump
        ),
        "get_incident_by_number":(
            get_incident_by_number_tool,
            GetIncidentByNumberParams,
            str,
            "Incident details from ServiceNow",
            "json_dict"
        ),
        # ITOM Tools - CMDB
        "list_cmdb_cis": (
            list_cmdb_cis_tool,
            ListCmdbCisParams,
            Dict[str, Any],
            "Search/list configuration items in the CMDB base table (cmdb_ci)",
            "json",
        ),
        "get_cmdb_ci": (
            get_cmdb_ci_tool,
            GetCmdbCiParams,
            Dict[str, Any],
            "Get a single configuration item from the CMDB base table (cmdb_ci)",
            "json_dict",
        ),
        # ITOM Tools - Discovery Schedules
        "list_discovery_schedules": (
            list_discovery_schedules_tool,
            ListDiscoveryScheduleParams,
            Dict[str, Any],
            "List Discovery schedules",
            "json",
        ),
        "get_discovery_schedule": (
            get_discovery_schedule_tool,
            GetDiscoveryScheduleParams,
            Dict[str, Any],
            "Get a single Discovery schedule",
            "json_dict",
        ),
        # ITOM Tools - Discovery Status
        "list_discovery_status": (
            list_discovery_status_tool,
            ListDiscoveryStatusParams,
            Dict[str, Any],
            "List Discovery run status records",
            "json",
        ),
        "get_discovery_status": (
            get_discovery_status_tool,
            GetDiscoveryStatusParams,
            Dict[str, Any],
            "Get a single Discovery run status record",
            "json_dict",
        ),
        # ITOM Tools - Discovery Logs
        "list_discovery_logs": (
            list_discovery_logs_tool,
            ListDiscoveryLogsParams,
            Dict[str, Any],
            "List Discovery log entries",
            "json",
        ),
        # ITOM Tools - MID Servers
        "list_mid_servers": (
            list_mid_servers_tool,
            ListMidServersParams,
            Dict[str, Any],
            "List MID Servers",
            "json",
        ),
        "get_mid_server": (
            get_mid_server_tool,
            GetMidServerParams,
            Dict[str, Any],
            "Get a single MID Server",
            "json_dict",
        ),
        # ITOM Tools - Schema Introspection
        "list_itom_table_fields": (
            list_itom_table_fields_tool,
            ListItomTableFieldsParams,
            Dict[str, Any],
            "List the available fields on an ITOM or CMDB table (cmdb_ci, "
            "discovery_schedule, discovery_status, discovery_log, ecc_agent, or any "
            "table extending cmdb_ci)",
            "json",
        ),
        "create_discovery_schedule": (
            create_discovery_schedule_tool,
            CreateDiscoveryScheduleParams,
            Dict[str, Any],
            "Create (write) a Discovery schedule with IP address/range/network items; "
            "create-only, supports dry_run",
            "json",
        ),
        "get_table_records": (
            get_table_records_tool,
            GetTableRecordsParams,
            Dict[str, Any],
            "Read records (read-only) from an allowlisted table such as sa_pattern "
            "(Discovery pattern definitions incl. NDL); extend allowlist via MCP_READ_TABLES",
            "json",
        ),
        "list_cmdb_ci_tables": (
            list_cmdb_ci_tables_tool,
            ListCmdbCiTablesParams,
            Dict[str, Any],
            "List cmdb_ci and every CMDB table that extends it",
            "json",
        ),
        "post_cmdb_ci": (
            post_cmdb_ci_tool,
            PostCmdbCiParams,
            Dict[str, Any],
            "Update a CMDB configuration item identified by its exact sys_id",
            "json_dict",
        ),
        # ITOM Tools - CMDB Identification Rules
        "create_cmdb_identification_rule": (
            create_cmdb_identification_rule_tool,
            CreateCmdbIdentificationRuleParams,
            Dict[str, Any],
            "Create a CMDB Identification Rule with its Identifier Entries for a target class",
            "json_dict",
        ),
        "simulate_cmdb_identification": (
            simulate_cmdb_identification_tool,
            SimulateCmdbIdentificationParams,
            Dict[str, Any],
            "Simulate CI identification for candidate attribute values without committing "
            "anything (Identification and Reconciliation Engine)",
            "json_dict",
        ),
        # ITOM Tools - CMDB Reconciliation Rules
        "list_cmdb_reconciliation_rules": (
            list_cmdb_reconciliation_rules_tool,
            ListCmdbReconciliationRulesParams,
            Dict[str, Any],
            "List/search CMDB Reconciliation Rules (which data source may write which "
            "class attributes, and at what priority)",
            "json",
        ),
        "create_cmdb_reconciliation_rule": (
            create_cmdb_reconciliation_rule_tool,
            CreateCmdbReconciliationRuleParams,
            Dict[str, Any],
            "Create one or more CMDB Reconciliation Rule rows (class+attributes+source+"
            "priority) forming a data-source priority ladder",
            "json_dict",
        ),
        "update_cmdb_reconciliation_rule": (
            update_cmdb_reconciliation_rule_tool,
            UpdateCmdbReconciliationRuleParams,
            Dict[str, Any],
            "Update a single CMDB Reconciliation Rule row's priority/active/condition/"
            "null_update by sys_id",
            "json_dict",
        ),
        "list_cmdb_datasource_last_update": (
            list_cmdb_datasource_last_update_tool,
            ListCmdbDatasourceLastUpdateParams,
            Dict[str, Any],
            "List CMDB Data Source History records (cmdb_datasource_last_update) to "
            "verify which source's writes are winning for a class+attribute",
            "json",
        ),
        # ITOM Tools - CMDB Data Refresh Rules
        "list_cmdb_data_refresh_rules": (
            list_cmdb_data_refresh_rules_tool,
            ListCmdbDataRefreshRulesParams,
            Dict[str, Any],
            "List/search CMDB Data Refresh Rules (how many days a class+source's "
            "silence is tolerated before lower-priority sources are let through)",
            "json",
        ),
        "create_cmdb_data_refresh_rule": (
            create_cmdb_data_refresh_rule_tool,
            CreateCmdbDataRefreshRuleParams,
            Dict[str, Any],
            "Create a CMDB Data Refresh Rule row (class+source+tolerance window in days) "
            "on top of an existing Reconciliation Rule priority ladder",
            "json_dict",
        ),
        "update_cmdb_data_refresh_rule": (
            update_cmdb_data_refresh_rule_tool,
            UpdateCmdbDataRefreshRuleParams,
            Dict[str, Any],
            "Update a single CMDB Data Refresh Rule row's duration_days/active by sys_id",
            "json_dict",
        ),
        # ITOM Tools - CMDB IRE Data Source Rules
        "list_cmdb_ire_data_source_rules": (
            list_cmdb_ire_data_source_rules_tool,
            ListCmdbIreDataSourceRulesParams,
            Dict[str, Any],
            "List/search CMDB IRE Data Source Rules (which data sources are blocked from "
            "inserting new CIs into a class)",
            "json",
        ),
        "create_cmdb_ire_data_source_rule": (
            create_cmdb_ire_data_source_rule_tool,
            CreateCmdbIreDataSourceRuleParams,
            Dict[str, Any],
            "Create a CMDB IRE Data Source Rule row (class+source+insert_not_allowed) to "
            "block a source from inserting new CIs into a class",
            "json_dict",
        ),
        "update_cmdb_ire_data_source_rule": (
            update_cmdb_ire_data_source_rule_tool,
            UpdateCmdbIreDataSourceRuleParams,
            Dict[str, Any],
            "Update a single CMDB IRE Data Source Rule row's insert_not_allowed/active by sys_id",
            "json_dict",
        ),
        # ITOM Tools - CMDB Class Manager Basics
        "get_cmdb_class_info": (
            get_cmdb_class_info_tool,
            GetCmdbClassInfoParams,
            Dict[str, Any],
            "Get the CMDB Class Manager Basic Info row for a class (principal_class, "
            "managed_by_group, default_model, description)",
            "json_dict",
        ),
        "list_cmdb_principal_classes": (
            list_cmdb_principal_classes_tool,
            ListCmdbPrincipalClassesParams,
            Dict[str, Any],
            "List CMDB classes flagged as Principal Class — governance audit of what "
            "appears in ITSM Configuration Item pickers",
            "json",
        ),
        "create_cmdb_class_info": (
            create_cmdb_class_info_tool,
            CreateCmdbClassInfoParams,
            Dict[str, Any],
            "Create a CMDB Class Manager Basic Info row for a class not yet covered",
            "json_dict",
        ),
        "update_cmdb_class_info": (
            update_cmdb_class_info_tool,
            UpdateCmdbClassInfoParams,
            Dict[str, Any],
            "Update a single CMDB Class Manager Basic Info row's principal_class/"
            "managed_by_group/default_model/description by sys_id",
            "json_dict",
        ),
        # ITOM Tools - CMDB Multisource Recompute
        "list_cmdb_multisource_recompute_tasks": (
            list_cmdb_multisource_recompute_tasks_tool,
            ListCmdbMultisourceRecomputeTasksParams,
            Dict[str, Any],
            "List CMDB Multisource Recompute Tasks (cmdb_multisource_recomp_task) — "
            "the CI Class Manager 'Recompute' queue",
            "json",
        ),
        "get_cmdb_multisource_recompute_task": (
            get_cmdb_multisource_recompute_task_tool,
            GetCmdbMultisourceRecomputeTaskParams,
            Dict[str, Any],
            "Get a CMDB Multisource Recompute Task by sys_id, with a per-CI "
            "ready/processed/skipped status breakdown",
            "json_dict",
        ),
        "create_cmdb_multisource_recompute_task": (
            create_cmdb_multisource_recompute_task_tool,
            CreateCmdbMultisourceRecomputeTaskParams,
            Dict[str, Any],
            "Trigger a CMDB Multisource Recompute Task for a class, applying current "
            "reconciliation/data-refresh/IRE rules to CIs that already exist",
            "json_dict",
        ),
        # ITOM Tools - Multisource CMDB Status
        "get_multisource_cmdb_status": (
            get_multisource_cmdb_status_tool,
            GetMultisourceCmdbStatusParams,
            Dict[str, Any],
            "Check whether Multisource CMDB (CMDB 360) is enabled — a prerequisite for "
            "Dynamic Reconciliation Rules to have any effect",
            "json_dict",
        ),
        # ITOM Tools - CMDB Dynamic Reconciliation Rules
        "list_cmdb_dynamic_reconciliation_rules": (
            list_cmdb_dynamic_reconciliation_rules_tool,
            ListCmdbDynamicReconciliationRulesParams,
            Dict[str, Any],
            "List/search CMDB Dynamic Reconciliation Rules (data-driven value selection "
            "from Multisource CMDB data, by class+attribute)",
            "json",
        ),
        "create_cmdb_dynamic_reconciliation_rule": (
            create_cmdb_dynamic_reconciliation_rule_tool,
            CreateCmdbDynamicReconciliationRuleParams,
            Dict[str, Any],
            "Create a CMDB Dynamic Reconciliation Rule (rule_type: first/most/last "
            "reported or largest/smallest value) for a class+attribute(s)",
            "json_dict",
        ),
        "update_cmdb_dynamic_reconciliation_rule": (
            update_cmdb_dynamic_reconciliation_rule_tool,
            UpdateCmdbDynamicReconciliationRuleParams,
            Dict[str, Any],
            "Update a single CMDB Dynamic Reconciliation Rule's rule_type/active/"
            "condition/name by sys_id",
            "json_dict",
        ),
        # ITOM Tools - CMDB Multisource Data
        "get_cmdb_multisource_column_mapping": (
            get_cmdb_multisource_column_mapping_tool,
            GetCmdbMultisourceColumnMappingParams,
            Dict[str, Any],
            "Get the attribute -> cmdb_multisource_data column mapping for a class, "
            "merged across its class hierarchy",
            "json_dict",
        ),
        "list_cmdb_multisource_data": (
            list_cmdb_multisource_data_tool,
            ListCmdbMultisourceDataParams,
            Dict[str, Any],
            "List CMDB 360 (Multisource) data for a CI/class (cmdb_multisource_data), "
            "decoded into real attribute names where a mapping is known",
            "json",
        ),
        "list_cmdb_multisource_value_conflicts": (
            list_cmdb_multisource_value_conflicts_tool,
            ListCmdbMultisourceValueConflictsParams,
            Dict[str, Any],
            "Find attributes where different data sources report different values "
            "for one CI (cmdb_multisource_data)",
            "json",
        ),
        # ITOM Tools - CMDB REST APIs, CI Lifecycle, Application Services
        "get_cmdb_ci_relations": (
            get_cmdb_ci_relations_tool,
            GetCmdbCiRelationsParams,
            Dict[str, Any],
            "Read the inbound and outbound relationships of a CI (CMDB Instance API)",
            "json_dict",
        ),
        "add_cmdb_ci_relation": (
            add_cmdb_ci_relation_tool,
            AddCmdbCiRelationParams,
            Dict[str, Any],
            "Add one inbound or outbound relationship to a CI (CMDB Instance API, write)",
            "json_dict",
        ),
        "delete_cmdb_ci_relation": (
            delete_cmdb_ci_relation_tool,
            DeleteCmdbCiRelationParams,
            Dict[str, Any],
            "Delete one relationship of a CI; refuses dependent relationships unless allow_dependent=true (write)",
            "json_dict",
        ),
        "get_cmdb_class_meta": (
            get_cmdb_class_meta_tool,
            GetCmdbClassMetaParams,
            Dict[str, Any],
            "Read CMDB class metadata incl. identification and relationship rules (CMDB Meta API)",
            "json_dict",
        ),
        "identify_reconcile_cis": (
            identify_reconcile_cis_tool,
            IdentifyReconcileCisParams,
            Dict[str, Any],
            "Create or update CIs through the Identification and Reconciliation Engine, or simulate it (write unless simulate=true)",
            "json_dict",
        ),
        "list_ire_partial_payloads": (
            list_ire_partial_payloads_tool,
            ListIrePayloadsParams,
            Dict[str, Any],
            "List IRE partial payloads waiting to be merged (cmdb_ire_partial_payloads)",
            "json_dict",
        ),
        "list_ire_incomplete_payloads": (
            list_ire_incomplete_payloads_tool,
            ListIrePayloadsParams,
            Dict[str, Any],
            "List IRE incomplete payloads that could not be identified (cmdb_ire_incomplete_payloads)",
            "json_dict",
        ),
        "get_discovery_ci_results": (
            get_discovery_ci_results_tool,
            GetDiscoveryCiResultsParams,
            Dict[str, Any],
            "Show per IP what a Discovery run did: classification, CI, last state, issues (discovery_device_history)",
            "json_dict",
        ),
        "get_ci_lifecycle_state": (
            get_ci_lifecycle_state_tool,
            GetCiLifecycleStateParams,
            Dict[str, Any],
            "Read the operational state and active CI actions of a CI (CI Lifecycle Management API)",
            "json_dict",
        ),
        "check_ci_lifecycle_rule": (
            check_ci_lifecycle_rule_tool,
            CheckCiLifecycleRuleParams,
            Dict[str, Any],
            "Check whether a CI action or state transition is allowed, or two actions are compatible",
            "json_dict",
        ),
        "register_ci_lifecycle_operator": (
            register_ci_lifecycle_operator_tool,
            RegisterCiLifecycleOperatorParams,
            Dict[str, Any],
            "Register an operator and get the requestor_id needed for lifecycle changes (write)",
            "json_dict",
        ),
        "set_ci_operational_state": (
            set_ci_operational_state_tool,
            SetCiOperationalStateParams,
            Dict[str, Any],
            "Set the operational state of one or more CIs (write)",
            "json_dict",
        ),
        "set_ci_action": (
            set_ci_action_tool,
            SetCiActionParams,
            Dict[str, Any],
            "Add a CI action such as Patching (optionally with lease) to one or more CIs (write)",
            "json_dict",
        ),
        "remove_ci_action": (
            remove_ci_action_tool,
            RemoveCiActionParams,
            Dict[str, Any],
            "Remove a CI action from one or more CIs (write)",
            "json_dict",
        ),
        "find_app_service": (
            find_app_service_tool,
            FindAppServiceParams,
            Dict[str, Any],
            "Find an Application Service incl. upstream relationships (SG Services API)",
            "json_dict",
        ),
        "register_app_service": (
            register_app_service_tool,
            RegisterAppServiceParams,
            Dict[str, Any],
            "Register an Application Service with tags and upstream relationships (write)",
            "json_dict",
        ),
        "populate_app_service": (
            populate_app_service_tool,
            PopulateAppServiceParams,
            Dict[str, Any],
            "Populate an Application Service with CIs via CMDB group, hierarchy, tags or service candidate (write)",
            "json_dict",
        ),
        "set_app_service_state": (
            set_app_service_state_tool,
            SetAppServiceStateParams,
            Dict[str, Any],
            "Activate, deactivate or retire an Application Service (write)",
            "json_dict",
        ),
        # Catalog Tools
        "list_catalog_items": (
            list_catalog_items_tool,
            ListCatalogItemsParams,
            str,  # Expects JSON string
            "List service catalog items.",
            "json",  # Tool returns list/dict
        ),
        "get_catalog_item": (
            get_catalog_item_tool,
            GetCatalogItemParams,
            str,  # Expects JSON string
            "Get a specific service catalog item.",
            "json_dict",  # Tool returns Pydantic model
        ),
        "list_catalog_categories": (
            list_catalog_categories_tool,
            ListCatalogCategoriesParams,
            str,  # Expects JSON string
            "List service catalog categories.",
            "json",  # Tool returns list/dict
        ),
        "create_catalog_category": (
            create_catalog_category_tool,
            CreateCatalogCategoryParams,
            str,  # Expects JSON string
            "Create a new service catalog category.",
            "json_dict",  # Tool returns Pydantic model
        ),
        "update_catalog_category": (
            update_catalog_category_tool,
            UpdateCatalogCategoryParams,
            str,  # Expects JSON string
            "Update an existing service catalog category.",
            "json_dict",  # Tool returns Pydantic model
        ),
        "move_catalog_items": (
            move_catalog_items_tool,
            MoveCatalogItemsParams,
            str,  # Expects JSON string
            "Move catalog items to a different category.",
            "json_dict",  # Tool returns Pydantic model
        ),
        "get_optimization_recommendations": (
            get_optimization_recommendations_tool,
            OptimizationRecommendationsParams,
            str,  # Expects JSON string
            "Get optimization recommendations for the service catalog.",
            "json",  # Tool returns list/dict
        ),
        "update_catalog_item": (
            update_catalog_item_tool,
            UpdateCatalogItemParams,
            str,  # Expects JSON string
            "Update a service catalog item.",
            "json",  # Tool returns Pydantic model
        ),
        # Catalog Variables
        "create_catalog_item_variable": (
            create_catalog_item_variable_tool,
            CreateCatalogItemVariableParams,
            Dict[str, Any],  # Expects dict
            "Create a new catalog item variable",
            "dict",  # Tool returns Pydantic model
        ),
        "list_catalog_item_variables": (
            list_catalog_item_variables_tool,
            ListCatalogItemVariablesParams,
            Dict[str, Any],  # Expects dict
            "List catalog item variables",
            "dict",  # Tool returns Pydantic model
        ),
        "update_catalog_item_variable": (
            update_catalog_item_variable_tool,
            UpdateCatalogItemVariableParams,
            Dict[str, Any],  # Expects dict
            "Update a catalog item variable",
            "dict",  # Tool returns Pydantic model
        ),
        # Change Management Tools
        "create_change_request": (
            create_change_request_tool,
            CreateChangeRequestParams,
            str,
            "Create a new change request in ServiceNow",
            "str",
        ),
        "update_change_request": (
            update_change_request_tool,
            UpdateChangeRequestParams,
            str,
            "Update an existing change request in ServiceNow",
            "str",
        ),
        "list_change_requests": (
            list_change_requests_tool,
            ListChangeRequestsParams,
            str,  # Expects JSON string
            "List change requests from ServiceNow",
            "json",  # Tool returns list/dict
        ),
        "get_change_request_details": (
            get_change_request_details_tool,
            GetChangeRequestDetailsParams,
            str,  # Expects JSON string
            "Get detailed information about a specific change request",
            "json",  # Tool returns list/dict
        ),
        "add_change_task": (
            add_change_task_tool,
            AddChangeTaskParams,
            str,  # Expects JSON string
            "Add a task to a change request",
            "json_dict",  # Tool returns Pydantic model
        ),
        "submit_change_for_approval": (
            submit_change_for_approval_tool,
            SubmitChangeForApprovalParams,
            str,
            "Submit a change request for approval",
            "str",  # Tool returns simple message
        ),
        "approve_change": (
            approve_change_tool,
            ApproveChangeParams,
            str,
            "Approve a change request",
            "str",  # Tool returns simple message
        ),
        "reject_change": (
            reject_change_tool,
            RejectChangeParams,
            str,
            "Reject a change request",
            "str",  # Tool returns simple message
        ),
        # Workflow Management Tools
        "list_workflows": (
            list_workflows_tool,
            ListWorkflowsParams,
            str,  # Expects JSON string
            "List workflows from ServiceNow",
            "json",  # Tool returns list/dict
        ),
        "get_workflow_details": (
            get_workflow_details_tool,
            GetWorkflowDetailsParams,
            str,  # Expects JSON string
            "Get detailed information about a specific workflow",
            "json",  # Tool returns list/dict
        ),
        "list_workflow_versions": (
            list_workflow_versions_tool,
            ListWorkflowVersionsParams,
            str,  # Expects JSON string
            "List workflow versions from ServiceNow",
            "json",  # Tool returns list/dict
        ),
        "get_workflow_activities": (
            get_workflow_activities_tool,
            GetWorkflowActivitiesParams,
            str,  # Expects JSON string
            "Get activities for a specific workflow",
            "json",  # Tool returns list/dict
        ),
        "create_workflow": (
            create_workflow_tool,
            CreateWorkflowParams,
            str,  # Expects JSON string
            "Create a new workflow in ServiceNow",
            "json_dict",  # Tool returns Pydantic model
        ),
        "update_workflow": (
            update_workflow_tool,
            UpdateWorkflowParams,
            str,  # Expects JSON string
            "Update an existing workflow in ServiceNow",
            "json_dict",  # Tool returns Pydantic model
        ),
        "activate_workflow": (
            activate_workflow_tool,
            ActivateWorkflowParams,
            str,
            "Activate a workflow in ServiceNow",
            "str",  # Tool returns simple message
        ),
        "deactivate_workflow": (
            deactivate_workflow_tool,
            DeactivateWorkflowParams,
            str,
            "Deactivate a workflow in ServiceNow",
            "str",  # Tool returns simple message
        ),
        "add_workflow_activity": (
            add_workflow_activity_tool,
            AddWorkflowActivityParams,
            str,  # Expects JSON string
            "Add a new activity to a workflow in ServiceNow",
            "json_dict",  # Tool returns Pydantic model
        ),
        "update_workflow_activity": (
            update_workflow_activity_tool,
            UpdateWorkflowActivityParams,
            str,  # Expects JSON string
            "Update an existing activity in a workflow",
            "json_dict",  # Tool returns Pydantic model
        ),
        "delete_workflow_activity": (
            delete_workflow_activity_tool,
            DeleteWorkflowActivityParams,
            str,
            "Delete an activity from a workflow",
            "str",  # Tool returns simple message
        ),
        "reorder_workflow_activities": (
            reorder_workflow_activities_tool,
            ReorderWorkflowActivitiesParams,
            str,
            "Reorder activities in a workflow",
            "str",  # Tool returns simple message
        ),
        # Changeset Management Tools
        "list_changesets": (
            list_changesets_tool,
            ListChangesetsParams,
            str,  # Expects JSON string
            "List changesets from ServiceNow",
            "json",  # Tool returns list/dict
        ),
        "get_changeset_details": (
            get_changeset_details_tool,
            GetChangesetDetailsParams,
            str,  # Expects JSON string
            "Get detailed information about a specific changeset",
            "json",  # Tool returns list/dict
        ),
        "create_changeset": (
            create_changeset_tool,
            CreateChangesetParams,
            str,  # Expects JSON string
            "Create a new changeset in ServiceNow",
            "json_dict",  # Tool returns Pydantic model
        ),
        "update_changeset": (
            update_changeset_tool,
            UpdateChangesetParams,
            str,  # Expects JSON string
            "Update an existing changeset in ServiceNow",
            "json_dict",  # Tool returns Pydantic model
        ),
        "commit_changeset": (
            commit_changeset_tool,
            CommitChangesetParams,
            str,
            "Commit a changeset in ServiceNow",
            "str",  # Tool returns simple message
        ),
        "publish_changeset": (
            publish_changeset_tool,
            PublishChangesetParams,
            str,
            "Publish a changeset in ServiceNow",
            "str",  # Tool returns simple message
        ),
        "add_file_to_changeset": (
            add_file_to_changeset_tool,
            AddFileToChangesetParams,
            str,
            "Add a file to a changeset in ServiceNow",
            "str",  # Tool returns simple message
        ),
        # Script Include Tools
        "list_script_includes": (
            list_script_includes_tool,
            ListScriptIncludesParams,
            Dict[str, Any],  # Expects dict
            "List script includes from ServiceNow",
            "raw_dict",  # Tool returns raw dict
        ),
        "get_script_include": (
            get_script_include_tool,
            GetScriptIncludeParams,
            Dict[str, Any],  # Expects dict
            "Get a specific script include from ServiceNow",
            "raw_dict",  # Tool returns raw dict
        ),
        "create_script_include": (
            create_script_include_tool,
            CreateScriptIncludeParams,
            ScriptIncludeResponse,  # Expects Pydantic model
            "Create a new script include in ServiceNow",
            "raw_pydantic",  # Tool returns Pydantic model
        ),
        "update_script_include": (
            update_script_include_tool,
            UpdateScriptIncludeParams,
            ScriptIncludeResponse,  # Expects Pydantic model
            "Update an existing script include in ServiceNow",
            "raw_pydantic",  # Tool returns Pydantic model
        ),
        "delete_script_include": (
            delete_script_include_tool,
            DeleteScriptIncludeParams,
            str,  # Expects JSON string
            "Delete a script include in ServiceNow",
            "json_dict",  # Tool returns Pydantic model
        ),
        # Platform REST APIs, Change Management API, Catalog ordering, CI/CD, ITOM ingestion
        "aggregate_records": (
            aggregate_records_tool,
            AggregateRecordsParams,
            str,
            "Count, group and aggregate records of any table (avg/min/max/sum, group_by, having) via the Aggregate API",
            "json_dict",
        ),
        "list_attachments": (
            list_attachments_tool,
            ListAttachmentsParams,
            str,
            "List attachment metadata, e.g. of one record (Attachment API)",
            "json_dict",
        ),
        "get_attachment": (
            get_attachment_tool,
            GetAttachmentParams,
            str,
            "Read attachment metadata and optionally its content (inline or saved to a local file)",
            "json_dict",
        ),
        "upload_attachment": (
            upload_attachment_tool,
            UploadAttachmentParams,
            str,
            "Upload a local file or text/base64 content as attachment to a record (write)",
            "json_dict",
        ),
        "rename_attachment": (
            rename_attachment_tool,
            RenameAttachmentParams,
            str,
            "Rename an attachment (write)",
            "json_dict",
        ),
        "get_user_role_inheritance": (
            get_user_role_inheritance_tool,
            GetUserRoleInheritanceParams,
            str,
            "Direct and inherited roles of a user (from roles and groups)",
            "json_dict",
        ),
        "get_system_property": (
            get_system_property_tool,
            GetSystemPropertyParams,
            str,
            "Read a system property (sys_properties) by name, or list properties by name fragment",
            "json_dict",
        ),
        "set_system_property": (
            set_system_property_tool,
            SetSystemPropertyParams,
            str,
            "Set or create a system property (write; flushes the cache cluster-wide, needs acknowledge_cache_flush=true)",
            "json_dict",
        ),
        "search_knowledge": (
            search_knowledge_tool,
            SearchKnowledgeParams,
            str,
            "Ranked knowledge search with snippets, featured or most viewed articles (Knowledge API sn_km_api)",
            "json_dict",
        ),
        "list_change_models": (
            list_change_models_tool,
            ListChangeModelsParams,
            str,
            "List change models (Change Management API)",
            "json_dict",
        ),
        "list_standard_change_templates": (
            list_standard_change_templates_tool,
            ListStandardChangeTemplatesParams,
            str,
            "List published standard change templates",
            "json_dict",
        ),
        "create_standard_change": (
            create_standard_change_tool,
            CreateStandardChangeParams,
            str,
            "Create a standard change from a published template (write)",
            "json_dict",
        ),
        "check_change_conflicts": (
            check_change_conflicts_tool,
            CheckChangeConflictsParams,
            str,
            "Run, read or cancel the conflict check of a change",
            "json_dict",
        ),
        "find_change_window": (
            find_change_window_tool,
            FindChangeWindowParams,
            str,
            "Find free schedule windows for a CI or change, optionally apply the first one (asynchronous)",
            "json_dict",
        ),
        "get_change_worker": (
            get_change_worker_tool,
            GetChangeWorkerParams,
            str,
            "Read state and result of an asynchronous change worker (e.g. schedule search)",
            "json_dict",
        ),
        "get_catalog_item_details": (
            get_catalog_item_details_tool,
            GetCatalogItemDetailsParams,
            str,
            "Catalog item or record producer with its variables (mandatory, type, choices) via the Service Catalog API",
            "json_dict",
        ),
        "order_catalog_item": (
            order_catalog_item_tool,
            OrderCatalogItemParams,
            str,
            "Order a catalog item directly (order_now) as the API user (write)",
            "json_dict",
        ),
        "submit_record_producer": (
            submit_record_producer_tool,
            SubmitRecordProducerParams,
            str,
            "Submit a record producer and return the created record (write)",
            "json_dict",
        ),
        "run_atf_suite": (
            run_atf_suite_tool,
            RunAtfSuiteParams,
            str,
            "Start an ATF test suite (asynchronous; CICD API)",
            "json_dict",
        ),
        "get_atf_suite_result": (
            get_atf_suite_result_tool,
            GetAtfSuiteResultParams,
            str,
            "Result of an ATF suite run (success/failure/error/skip counts)",
            "json_dict",
        ),
        "get_atf_code_coverage": (
            get_atf_code_coverage_tool,
            GetAtfCodeCoverageParams,
            str,
            "Code coverage of ATF test or suite runs",
            "json_dict",
        ),
        # ATF tests (sys_atf_test, sys_atf_step, sys_atf_test_result)
        "list_atf_tests": (
            list_atf_tests_tool,
            ListAtfTestsParams,
            str,
            "List ATF tests (sys_atf_test), filterable by name, active flag or suite",
            "json_dict",
        ),
        "get_atf_test": (
            get_atf_test_tool,
            GetAtfTestParams,
            str,
            "Get one ATF test by sys_id or name, incl. steps (sys_atf_step), suites and recent results",
            "json_dict",
        ),
        "create_atf_test": (
            create_atf_test_tool,
            CreateAtfTestParams,
            str,
            "Create an ATF test record (steps are added in the ATF test designer)",
            "json_dict",
        ),
        "update_atf_test": (
            update_atf_test_tool,
            UpdateAtfTestParams,
            str,
            "Update an ATF test (name, description, active, fail_on_server_error, further fields)",
            "json_dict",
        ),
        "list_atf_test_results": (
            list_atf_test_results_tool,
            ListAtfTestResultsParams,
            str,
            "Check ATF test results (sys_atf_test_result) by test, status or time, newest first",
            "json_dict",
        ),
        # ATF suites, results, runners, step configs, schedules
        "list_atf_test_suites": (
            list_atf_test_suites_tool,
            ListAtfTestSuitesParams,
            str,
            "List ATF test suites (sys_atf_test_suite) by name, active flag or parent",
            "json_dict",
        ),
        "get_atf_test_suite": (
            get_atf_test_suite_tool,
            GetAtfTestSuiteParams,
            str,
            "Get one ATF test suite with its tests in execution order, child suites, schedules and recent results",
            "json_dict",
        ),
        "create_atf_test_suite": (
            create_atf_test_suite_tool,
            CreateAtfTestSuiteParams,
            str,
            "Create an ATF test suite (optionally with parent suite or dynamic test filter)",
            "json_dict",
        ),
        "update_atf_test_suite": (
            update_atf_test_suite_tool,
            UpdateAtfTestSuiteParams,
            str,
            "Update an ATF test suite (name, description, active, parent, test filter)",
            "json_dict",
        ),
        "add_atf_test_to_suite": (
            add_atf_test_to_suite_tool,
            AddAtfTestToSuiteParams,
            str,
            "Add an ATF test to a suite (sys_atf_test_suite_test) with execution order and abort on failure",
            "json_dict",
        ),
        "remove_atf_test_from_suite": (
            remove_atf_test_from_suite_tool,
            RemoveAtfTestFromSuiteParams,
            str,
            "Remove an ATF test from a suite (deletes only the membership, not the test)",
            "json_dict",
        ),
        "list_atf_suite_results": (
            list_atf_suite_results_tool,
            ListAtfSuiteResultsParams,
            str,
            "Check ATF suite results (sys_atf_test_suite_result) with rolled-up counts, newest first",
            "json_dict",
        ),
        "get_atf_test_result": (
            get_atf_test_result_tool,
            GetAtfTestResultParams,
            str,
            "Get one ATF test result with step results (sys_atf_test_result_step) and optional test log",
            "json_dict",
        ),
        "list_atf_test_runners": (
            list_atf_test_runners_tool,
            ListAtfTestRunnersParams,
            str,
            "List ATF client test runners (sys_atf_agent); UI steps wait until a runner is online",
            "json_dict",
        ),
        "list_atf_step_configs": (
            list_atf_step_configs_tool,
            ListAtfStepConfigsParams,
            str,
            "List available ATF step types (sys_atf_step_config)",
            "json_dict",
        ),
        "list_atf_schedules": (
            list_atf_schedules_tool,
            ListAtfSchedulesParams,
            str,
            "List ATF suite schedules (sys_atf_schedule) with scheduled suite runs (read-only)",
            "json_dict",
        ),
        "get_cicd_progress": (
            get_cicd_progress_tool,
            GetCicdProgressParams,
            str,
            "Progress of an asynchronous CI/CD operation, optionally waiting for completion",
            "json_dict",
        ),
        "run_instance_scan": (
            run_instance_scan_tool,
            RunInstanceScanParams,
            str,
            "Start an Instance Scan (full, point, suite or combo)",
            "json_dict",
        ),
        "get_instance_scan_result": (
            get_instance_scan_result_tool,
            GetInstanceScanResultParams,
            str,
            "Result and findings of an Instance Scan",
            "json_dict",
        ),
        "retrieve_update_set": (
            retrieve_update_set_tool,
            RetrieveUpdateSetParams,
            str,
            "Retrieve an update set from a source instance (write; CICD Update Set API)",
            "json_dict",
        ),
        "preview_update_set": (
            preview_update_set_tool,
            PreviewUpdateSetParams,
            str,
            "Preview a retrieved update set (conflict check)",
            "json_dict",
        ),
        "commit_update_set": (
            commit_update_set_tool,
            CommitUpdateSetParams,
            str,
            "Commit one or several retrieved update sets in order (write)",
            "json_dict",
        ),
        "back_out_update_set": (
            back_out_update_set_tool,
            BackOutUpdateSetParams,
            str,
            "Back out a committed update set (write)",
            "json_dict",
        ),
        "send_events": (
            send_events_tool,
            SendEventsParams,
            str,
            "Send events to Event Management (jsonv2 web service; bypasses em_event business rules)",
            "json_dict",
        ),
        "import_records": (
            import_records_tool,
            ImportRecordsParams,
            str,
            "Load rows into an import set staging table and transform them (Import Set API; write)",
            "json_dict",
        ),
        "list_acc_agents": (
            list_acc_agents_tool,
            ListAccAgentsParams,
            str,
            "List Agent Client Collector agents with status, data collection and duplicates",
            "json_dict",
        ),
        "get_acc_agent": (
            get_acc_agent_tool,
            AccAgentParams,
            str,
            "Status of one Agent Client Collector agent",
            "json_dict",
        ),
        "restart_acc_agent": (
            restart_acc_agent_tool,
            AccAgentParams,
            str,
            "Restart an Agent Client Collector agent (Linux with systemd, Windows)",
            "json_dict",
        ),
        "set_acc_data_collection": (
            set_acc_data_collection_tool,
            SetAccDataCollectionParams,
            str,
            "Switch data collection of an Agent Client Collector agent on or off",
            "json_dict",
        ),
        "run_acc_discovery": (
            run_acc_discovery_tool,
            AccAgentParams,
            str,
            "Run the discovery check for the CIs of an Agent Client Collector agent",
            "json_dict",
        ),
        # Schema and security metadata (dictionary, attributes, choices, labels, ACLs)
        "list_dictionary_entries": (
            list_dictionary_entries_tool,
            ListDictionaryEntriesParams,
            str,
            "List dictionary entries (sys_dictionary) of a table: columns with type, length, reference, choice and attributes",
            "json_dict",
        ),
        "create_dictionary_entry": (
            create_dictionary_entry_tool,
            CreateDictionaryEntryParams,
            str,
            "Create a column on a table (sys_dictionary; schema change, hard to undo)",
            "json_dict",
        ),
        "update_dictionary_entry": (
            update_dictionary_entry_tool,
            UpdateDictionaryEntryParams,
            str,
            "Modify a dictionary entry (sys_dictionary); applies to all extending tables",
            "json_dict",
        ),
        "list_schema_attributes": (
            list_schema_attributes_tool,
            ListSchemaAttributesParams,
            str,
            "List dictionary attribute definitions (sys_schema_attribute)",
            "json_dict",
        ),
        "create_schema_attribute": (
            create_schema_attribute_tool,
            CreateSchemaAttributeParams,
            str,
            "Create a dictionary attribute definition (sys_schema_attribute)",
            "json_dict",
        ),
        "update_schema_attribute": (
            update_schema_attribute_tool,
            UpdateSchemaAttributeParams,
            str,
            "Modify a dictionary attribute definition (sys_schema_attribute)",
            "json_dict",
        ),
        "list_choices": (
            list_choices_tool,
            ListChoicesParams,
            str,
            "List choice values of a field (sys_choice) incl. sequence, language and inactive flag",
            "json_dict",
        ),
        "create_choice": (
            create_choice_tool,
            CreateChoiceParams,
            str,
            "Create a choice value for a field (sys_choice)",
            "json_dict",
        ),
        "update_choice": (
            update_choice_tool,
            UpdateChoiceParams,
            str,
            "Modify or deactivate a choice value (sys_choice)",
            "json_dict",
        ),
        "list_field_labels": (
            list_field_labels_tool,
            ListFieldLabelsParams,
            str,
            "List field and table labels, hints and help per language (sys_documentation)",
            "json_dict",
        ),
        "create_field_label": (
            create_field_label_tool,
            CreateFieldLabelParams,
            str,
            "Create a label record for a table or column and language, e.g. a translation (sys_documentation)",
            "json_dict",
        ),
        "update_field_label": (
            update_field_label_tool,
            UpdateFieldLabelParams,
            str,
            "Modify a label, plural, hint or help text (sys_documentation)",
            "json_dict",
        ),
        "list_acls": (
            list_acls_tool,
            ListAclsParams,
            str,
            "List ACLs (sys_security_acl) of a table with operation, type, condition and required roles",
            "json_dict",
        ),
        "get_acl": (
            get_acl_tool,
            GetAclParams,
            str,
            "Get one ACL incl. script, condition and required roles",
            "json_dict",
        ),
        "create_acl": (
            create_acl_tool,
            CreateAclParams,
            str,
            "Create an ACL with roles (sys_security_acl); inactive unless active=true; needs elevated security_admin",
            "json_dict",
        ),
        "update_acl": (
            update_acl_tool,
            UpdateAclParams,
            str,
            "Modify an ACL or add roles (sys_security_acl); needs elevated security_admin",
            "json_dict",
        ),
        # Audit (sys_audit, read-only)
        "get_audit_history": (
            get_audit_history_tool,
            GetAuditHistoryParams,
            str,
            "Read field changes from sys_audit for a record or time window (who changed what, old/new value; read-only)",
            "json_dict",
        ),
        # Customer updates (sys_update_xml, read-only) and fix scripts (sys_script_fix)
        "list_update_xml": (
            list_update_xml_tool,
            ListUpdateXmlParams,
            str,
            "Read customer updates (sys_update_xml) by update set, name, type, table, user or time; optional XML payload",
            "json_dict",
        ),
        "list_fix_scripts": (
            list_fix_scripts_tool,
            ListFixScriptsParams,
            str,
            "List fix scripts (sys_script_fix) by name, script text or scope, without the script body",
            "json_dict",
        ),
        "get_fix_script": (
            get_fix_script_tool,
            GetFixScriptParams,
            str,
            "Get one fix script by sys_id or name, incl. script",
            "json_dict",
        ),
        "create_fix_script": (
            create_fix_script_tool,
            CreateFixScriptParams,
            str,
            "Create a fix script (it is not executed)",
            "json_dict",
        ),
        "update_fix_script": (
            update_fix_script_tool,
            UpdateFixScriptParams,
            str,
            "Update a fix script (name, script, description, flags; it is not executed)",
            "json_dict",
        ),
        "delete_fix_script": (
            delete_fix_script_tool,
            DeleteFixScriptParams,
            str,
            "Delete a fix script; requires confirm=true, cannot be undone",
            "json_dict",
        ),
        # Background scripts (custom Scripted REST API 'MCP Script Runner')
        "run_background_script": (
            run_background_script_tool,
            RunBackgroundScriptParams,
            str,
            "Run a server-side background script via the MCP Script Runner endpoint (needs confirm=true "
            "after user approval; output via log(), result via return)",
            "json_dict",
        ),
        # Business Rule Tools (sys_script)
        "list_business_rules": (
            list_business_rules_tool,
            ListBusinessRulesParams,
            str,
            "List server-side business rules (sys_script), filterable by table, active, when, name or script text",
            "json_dict",
        ),
        "get_business_rule": (
            get_business_rule_tool,
            GetBusinessRuleParams,
            str,
            "Get one business rule (sys_script) by sys_id or name, incl. script and conditions",
            "json_dict",
        ),
        "create_business_rule": (
            create_business_rule_tool,
            CreateBusinessRuleParams,
            str,
            "Create a business rule (sys_script); created inactive unless active=true",
            "json_dict",
        ),
        "update_business_rule": (
            update_business_rule_tool,
            UpdateBusinessRuleParams,
            str,
            "Modify a business rule (sys_script); only the given fields change, incl. activate/deactivate",
            "json_dict",
        ),
        # Knowledge Base Tools
        "create_knowledge_base": (
            create_knowledge_base_tool,
            CreateKnowledgeBaseParams,
            str,  # Expects JSON string
            "Create a new knowledge base in ServiceNow",
            "json_dict",  # Tool returns Pydantic model
        ),
        "list_knowledge_bases": (
            list_knowledge_bases_tool,
            ListKnowledgeBasesParams,
            Dict[str, Any],  # Expects dict
            "List knowledge bases from ServiceNow",
            "raw_dict",  # Tool returns raw dict
        ),
        # Use the passed-in implementations for aliased KB category tools
        "create_category": (
            create_kb_category_tool_impl,  # Use passed function
            CreateKBCategoryParams,
            str,  # Expects JSON string
            "Create a new category in a knowledge base",
            "json_dict",  # Tool returns Pydantic model
        ),
        "create_article": (
            create_article_tool,
            CreateArticleParams,
            str,  # Expects JSON string
            "Create a new knowledge article",
            "json_dict",  # Tool returns Pydantic model
        ),
        "update_article": (
            update_article_tool,
            UpdateArticleParams,
            str,  # Expects JSON string
            "Update an existing knowledge article",
            "json_dict",  # Tool returns Pydantic model
        ),
        "publish_article": (
            publish_article_tool,
            PublishArticleParams,
            str,  # Expects JSON string
            "Publish a knowledge article",
            "json_dict",  # Tool returns Pydantic model
        ),
        "list_articles": (
            list_articles_tool,
            ListArticlesParams,
            Dict[str, Any],  # Expects dict
            "List knowledge articles",
            "raw_dict",  # Tool returns raw dict
        ),
        "get_article": (
            get_article_tool,
            GetArticleParams,
            Dict[str, Any],  # Expects dict
            "Get a specific knowledge article by ID",
            "raw_dict",  # Tool returns raw dict
        ),
        # Use the passed-in implementations for aliased KB category tools
        "list_categories": (
            list_kb_categories_tool_impl,  # Use passed function
            ListKBCategoriesParams,
            Dict[str, Any],  # Expects dict
            "List categories in a knowledge base",
            "raw_dict",  # Tool returns raw dict
        ),
        # User Management Tools
        "create_user": (
            create_user_tool,
            CreateUserParams,
            Dict[str, Any],  # Expects dict
            "Create a new user in ServiceNow",
            "raw_dict",  # Tool returns raw dict
        ),
        "update_user": (
            update_user_tool,
            UpdateUserParams,
            Dict[str, Any],  # Expects dict
            "Update an existing user in ServiceNow",
            "raw_dict",
        ),
        "get_user": (
            get_user_tool,
            GetUserParams,
            Dict[str, Any],  # Expects dict
            "Get a specific user in ServiceNow",
            "raw_dict",
        ),
        "list_users": (
            list_users_tool,
            ListUsersParams,
            Dict[str, Any],  # Expects dict
            "List users in ServiceNow",
            "raw_dict",
        ),
        "create_group": (
            create_group_tool,
            CreateGroupParams,
            Dict[str, Any],  # Expects dict
            "Create a new group in ServiceNow",
            "raw_dict",
        ),
        "update_group": (
            update_group_tool,
            UpdateGroupParams,
            Dict[str, Any],  # Expects dict
            "Update an existing group in ServiceNow",
            "raw_dict",
        ),
        "add_group_members": (
            add_group_members_tool,
            AddGroupMembersParams,
            Dict[str, Any],  # Expects dict
            "Add members to an existing group in ServiceNow",
            "raw_dict",
        ),
        "remove_group_members": (
            remove_group_members_tool,
            RemoveGroupMembersParams,
            Dict[str, Any],  # Expects dict
            "Remove members from an existing group in ServiceNow",
            "raw_dict",
        ),
        "list_groups": (
            list_groups_tool,
            ListGroupsParams,
            Dict[str, Any],  # Expects dict
            "List groups from ServiceNow with optional filtering",
            "raw_dict",
        ),
        # Story Management Tools
        "create_story": (
            create_story_tool,
            CreateStoryParams,
            str,
            "Create a new story in ServiceNow",
            "str",
        ),
        "update_story": (
            update_story_tool,
            UpdateStoryParams,
            str,
            "Update an existing story in ServiceNow",
            "str",
        ),
        "list_stories": (
            list_stories_tool,
            ListStoriesParams,
            str,  # Expects JSON string
            "List stories from ServiceNow",
            "json",  # Tool returns list/dict
        ),
        "list_story_dependencies": (
            list_story_dependencies_tool,
            ListStoryDependenciesParams,
            str,  # Expects JSON string
            "List story dependencies from ServiceNow",
            "json",  # Tool returns list/dict
        ),
        "create_story_dependency": (
            create_story_dependency_tool,
            CreateStoryDependencyParams,
            str,
            "Create a dependency between two stories in ServiceNow",
            "str",
        ),
        "delete_story_dependency": (
            delete_story_dependency_tool,
            DeleteStoryDependencyParams,
            str,
            "Delete a story dependency in ServiceNow",
            "str",
        ),
        # Epic Management Tools
        "create_epic": (
            create_epic_tool,
            CreateEpicParams,
            str,
            "Create a new epic in ServiceNow",
            "str",
        ),
        "update_epic": (
            update_epic_tool,
            UpdateEpicParams,
            str,
            "Update an existing epic in ServiceNow",
            "str",
        ),
        "list_epics": (
            list_epics_tool,
            ListEpicsParams,
            str,  # Expects JSON string
            "List epics from ServiceNow",
            "json",  # Tool returns list/dict
        ),
        # Scrum Task Management Tools
        "create_scrum_task": (
            create_scrum_task_tool,
            CreateScrumTaskParams,
            str,
            "Create a new scrum task in ServiceNow",
            "str",
        ),
        "update_scrum_task": (
            update_scrum_task_tool,
            UpdateScrumTaskParams,
            str,
            "Update an existing scrum task in ServiceNow",
            "str",
        ),
        "list_scrum_tasks": (
            list_scrum_tasks_tool,
            ListScrumTasksParams,
            str,  # Expects JSON string
            "List scrum tasks from ServiceNow",
            "json",  # Tool returns list/dict
        ),
        # Project Management Tools
        "create_project": (
            create_project_tool,
            CreateProjectParams,
            str,
            "Create a new project in ServiceNow",
            "str",
        ),
        "update_project": (
            update_project_tool,
            UpdateProjectParams,
            str,
            "Update an existing project in ServiceNow",
            "str",
        ),
        "list_projects": (
            list_projects_tool,
            ListProjectsParams,
            str,  # Expects JSON string
            "List projects from ServiceNow",
            "json",  # Tool returns list/dict
        ),
    }
    return tool_definitions
