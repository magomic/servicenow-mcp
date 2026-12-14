[![MseeP.ai Security Assessment Badge](https://mseep.net/pr/osomai-servicenow-mcp-badge.png)](https://mseep.ai/app/osomai-servicenow-mcp)

# ServiceNow MCP Server

A Model Completion Protocol (MCP) server implementation for ServiceNow, allowing Claude to interact with ServiceNow instances.

<a href="https://glama.ai/mcp/servers/@osomai/servicenow-mcp">
  <img width="380" height="200" src="https://glama.ai/mcp/servers/@osomai/servicenow-mcp/badge" alt="ServiceNow Server MCP server" />
</a>

## Overview

This project implements an MCP server that enables Claude to connect to ServiceNow instances, retrieve data, and perform actions through the ServiceNow API. It serves as a bridge between Claude and ServiceNow, allowing for seamless integration.

## Features

- Connect to ServiceNow instances using various authentication methods (Basic, OAuth, API Key)
- Query ServiceNow records and tables
- Create, update, and delete ServiceNow records
- Execute ServiceNow scripts and workflows
- Access and query the ServiceNow Service Catalog
- Analyze and optimize the ServiceNow Service Catalog
- Search and update the CMDB (any class table), manage CMDB Identification Rules and simulate identification, and query Discovery schedules, status, logs, and MID Servers (ITOM)
- Debug mode for troubleshooting
- Support for both stdio and Server-Sent Events (SSE) communication

## Installation

### Prerequisites

- Python 3.11 or higher
- A ServiceNow instance with appropriate access credentials

### Setup

1. Clone this repository:
   ```
   git clone https://github.com/echelon-ai-labs/servicenow-mcp.git
   cd servicenow-mcp
   ```

2. Create a virtual environment and install the package:
   ```
   python -m venv .venv
   source .venv/bin/activate  # On Windows: .venv\Scripts\activate
   pip install -e .
   ```

3. Create a `.env` file with your ServiceNow credentials:
   ```
   SERVICENOW_INSTANCE_URL=https://your-instance.service-now.com
   SERVICENOW_USERNAME=your-username
   SERVICENOW_PASSWORD=your-password
   SERVICENOW_AUTH_TYPE=basic  # or oauth, api_key
   ```

## Usage

### Standard (stdio) Mode

To start the MCP server:

```
python -m servicenow_mcp.cli
```

Or with environment variables:

```
SERVICENOW_INSTANCE_URL=https://your-instance.service-now.com SERVICENOW_USERNAME=your-username SERVICENOW_PASSWORD=your-password SERVICENOW_AUTH_TYPE=basic python -m servicenow_mcp.cli
```

### Server-Sent Events (SSE) Mode

The ServiceNow MCP server can also run as a web server using Server-Sent Events (SSE) for communication, which allows for more flexible integration options.

#### Starting the SSE Server

You can start the SSE server using the provided CLI:

```
servicenow-mcp-sse --instance-url=https://your-instance.service-now.com --username=your-username --password=your-password
```

By default, the server will listen on `0.0.0.0:8080`. You can customize the host and port:

```
servicenow-mcp-sse --host=127.0.0.1 --port=8000
```

#### Connecting to the SSE Server

The SSE server exposes two main endpoints:

- `/sse` - The SSE connection endpoint
- `/messages/` - The endpoint for sending messages to the server

#### Example

See the `examples/sse_server_example.py` file for a complete example of setting up and running the SSE server.

```python
from servicenow_mcp.server import ServiceNowMCP
from servicenow_mcp.server_sse import create_starlette_app
from servicenow_mcp.utils.config import ServerConfig, AuthConfig, AuthType, BasicAuthConfig
import uvicorn

# Create server configuration
config = ServerConfig(
    instance_url="https://your-instance.service-now.com",
    auth=AuthConfig(
        type=AuthType.BASIC,
        config=BasicAuthConfig(
            username="your-username",
            password="your-password"
        )
    ),
    debug=True,
)

# Create ServiceNow MCP server
servicenow_mcp = ServiceNowMCP(config)

# Create Starlette app with SSE transport
app = create_starlette_app(servicenow_mcp, debug=True)

# Start the web server
uvicorn.run(app, host="0.0.0.0", port=8080)
```

## Tool Packaging (Optional)

To manage the number of tools exposed to the language model (especially in environments with limits), the ServiceNow MCP server supports loading subsets of tools called "packages". This is controlled via the `MCP_TOOL_PACKAGE` environment variable.

### Configuration

1.  **Environment Variable:** Set the `MCP_TOOL_PACKAGE` environment variable to the name of the desired package.
    ```bash
    export MCP_TOOL_PACKAGE=catalog_builder
    ```
2.  **Package Definitions:** The available packages and the tools they include are defined in `config/tool_packages.yaml`. You can customize this file to create your own packages.

### Behavior

-   If `MCP_TOOL_PACKAGE` is set to a valid package name defined in `config/tool_packages.yaml`, only the tools listed in that package will be loaded.
-   If `MCP_TOOL_PACKAGE` is **not set** or is empty, the `full` package (containing all tools) is loaded by default.
-   If `MCP_TOOL_PACKAGE` is set to an invalid package name, the `none` package is loaded (no tools except `list_tool_packages`), and a warning is logged.
-   Setting `MCP_TOOL_PACKAGE=none` explicitly loads no tools (except `list_tool_packages`).

### Available Packages (Default)

The default `config/tool_packages.yaml` includes the following role-based packages:

-   `service_desk`: Tools for incident handling and basic user/knowledge lookup.
-   `catalog_builder`: Tools for creating and managing service catalog items, categories, variables, and related scripting (UI Policies, User Criteria).
-   `change_coordinator`: Tools for managing the change request lifecycle, including tasks and approvals.
-   `knowledge_author`: Tools for creating and managing knowledge bases, categories, and articles.
-   `platform_developer`: Tools for server-side scripting (Business Rules, Script Includes), workflow development, and deployment (Changesets).
-   `system_administrator`: Tools for user/group management and viewing system logs.
-   `agile_management`: Tools for managing user stories, epics, scrum tasks, and projects.
-   `itom`: Mostly read-only tools for CMDB search, CMDB Identification Rules (create + simulate), and Discovery schedules/status/logs/MID Servers.
-   `full`: Includes all available tools (default).
-   `none`: Includes no tools (except `list_tool_packages`).

### Introspection Tool

-   **`list_tool_packages`**: Lists all available tool package names defined in the configuration and shows the currently loaded package. This tool is available in all packages except `none`.

## Available Tools

**Note:** The availability of the following tools depends on the loaded tool package (see Tool Packaging section above). By default (`full` package), all tools are available.

#### Incident Management Tools

1. **create_incident** - Create a new incident in ServiceNow
2. **update_incident** - Update an existing incident in ServiceNow
3. **add_comment** - Add a comment to an incident in ServiceNow
4. **resolve_incident** - Resolve an incident in ServiceNow
5. **list_incidents** - List incidents from ServiceNow

#### Service Catalog Tools

1. **list_catalog_items** - List service catalog items from ServiceNow
2. **get_catalog_item** - Get a specific service catalog item from ServiceNow
3. **list_catalog_categories** - List service catalog categories from ServiceNow
4. **create_catalog_category** - Create a new service catalog category in ServiceNow
5. **update_catalog_category** - Update an existing service catalog category in ServiceNow
6. **move_catalog_items** - Move catalog items between categories in ServiceNow
7. **create_catalog_item_variable** - Create a new variable (form field) for a catalog item
8. **list_catalog_item_variables** - List all variables for a catalog item
9. **update_catalog_item_variable** - Update an existing variable for a catalog item
10. **list_catalogs** - List service catalogs from ServiceNow

#### Catalog Optimization Tools

1. **get_optimization_recommendations** - Get recommendations for optimizing the service catalog
2. **update_catalog_item** - Update a service catalog item

#### Change Management Tools

1. **create_change_request** - Create a new change request in ServiceNow
2. **update_change_request** - Update an existing change request
3. **list_change_requests** - List change requests with filtering options
4. **get_change_request_details** - Get detailed information about a specific change request
5. **add_change_task** - Add a task to a change request
6. **submit_change_for_approval** - Submit a change request for approval
7. **approve_change** - Approve a change request
8. **reject_change** - Reject a change request

#### Agile Management Tools

##### Story Management
1. **create_story** - Create a new user story in ServiceNow
2. **update_story** - Update an existing user story in ServiceNow
3. **list_stories** - List user stories with filtering options
4. **create_story_dependency** - Create a dependency between two stories
5. **delete_story_dependency** - Delete a dependency between stories

##### Epic Management
1. **create_epic** - Create a new epic in ServiceNow
2. **update_epic** - Update an existing epic in ServiceNow
3. **list_epics** - List epics from ServiceNow with filtering options

##### Scrum Task Management
1. **create_scrum_task** - Create a new scrum task in ServiceNow
2. **update_scrum_task** - Update an existing scrum task in ServiceNow
3. **list_scrum_tasks** - List scrum tasks from ServiceNow with filtering options

##### Project Management
1. **create_project** - Create a new project in ServiceNow
2. **update_project** - Update an existing project in ServiceNow
3. **list_projects** - List projects from ServiceNow with filtering options

#### Workflow Management Tools

1. **list_workflows** - List workflows from ServiceNow
2. **get_workflow** - Get a specific workflow from ServiceNow
3. **create_workflow** - Create a new workflow in ServiceNow
4. **update_workflow** - Update an existing workflow in ServiceNow
5. **delete_workflow** - Delete a workflow from ServiceNow

#### Platform REST API Tools

1. **aggregate_records** - Count, group and aggregate records of any table (Aggregate API `/api/now/stats`)
2. **list_attachments** / **get_attachment** / **upload_attachment** / **rename_attachment** - Attachments of any record (Attachment API); downloads inline or to a local file, uploads from a local file or text/base64
3. **get_user_role_inheritance** - Direct and inherited roles of a user
4. **get_system_property** / **set_system_property** - Read and set `sys_properties`; setting requires `acknowledge_cache_flush=true` because every change flushes the cache cluster-wide
5. **search_knowledge** - Ranked knowledge search with snippets, featured and most viewed articles (Knowledge API `sn_km_api`)

#### Change Management API Tools (`/api/sn_chg_rest`)

1. **list_change_models** / **list_standard_change_templates** - Change models and published standard change templates
2. **create_standard_change** - Standard change from a template (description and plans come from the template)
3. **check_change_conflicts** - Run, read or cancel the conflict check; only the empty `conflicts` list means "no conflicts"
4. **find_change_window** / **get_change_worker** - Free schedule windows for a CI or change (asynchronous worker), optionally apply the first one

#### Service Catalog Ordering Tools (`/api/sn_sc`)

1. **get_catalog_item_details** - Item or record producer with variables (mandatory, type, choices)
2. **order_catalog_item** - Order directly (`order_now`); checks mandatory variables first
3. **submit_record_producer** - Submit a record producer, returns the created record

#### CI/CD Tools (`/api/sn_cicd`, role `sn_cicd.sys_ci_automation`)

1. **run_atf_suite** / **get_atf_suite_result** / **get_atf_code_coverage** - ATF runs and code coverage
2. **run_instance_scan** / **get_instance_scan_result** - Full, point, suite and combo scans with findings
3. **retrieve_update_set** / **preview_update_set** / **commit_update_set** / **back_out_update_set** - Move update sets between instances
4. **get_cicd_progress** - Progress of any asynchronous CI/CD operation (optionally waits)

#### ATF Test Tools (Table API, role `atf_test_designer` or `atf_test_admin`)

1. **list_atf_tests** - List ATF tests (`sys_atf_test`) by name, active flag or suite
2. **get_atf_test** - One test by sys_id or name, incl. steps (`sys_atf_step`), suites and recent results
3. **create_atf_test** / **update_atf_test** - Create or change the test record. Steps are read-only here, because step inputs are variables (`glide_var`) that the Table API cannot write reliably; build steps in the ATF test designer
4. **list_atf_test_results** - Check results (`sys_atf_test_result`) by test, status or time. A single test cannot be run via REST; run it through a suite (`run_atf_suite`)
5. **list_atf_test_suites** / **get_atf_test_suite** / **create_atf_test_suite** / **update_atf_test_suite** - Suites (`sys_atf_test_suite`) incl. tests in execution order, child suites, schedules and recent results
6. **add_atf_test_to_suite** / **remove_atf_test_from_suite** - Suite membership (`sys_atf_test_suite_test`); removing deletes only the membership
7. **list_atf_suite_results** / **get_atf_test_result** - Suite results (`sys_atf_test_suite_result`) and one test result with step results (`sys_atf_test_result_step`) and test log (`sys_atf_test_result_item`)
8. **list_atf_test_runners** - Client test runners (`sys_atf_agent`); tests with UI steps wait until a runner is online
9. **list_atf_step_configs** - Available step types (`sys_atf_step_config`)
10. **list_atf_schedules** - Suite schedules (`sys_atf_schedule`, `sys_atf_schedule_run`), read-only because an active schedule starts runs

Verified live (2026-12-03): aggregate, attachments (list, read, upload, rename), role inheritance, property read, change models/templates, standard change, conflict check, schedule windows, catalog item details, business rules (list, get, create, update), point Instance Scan. Not verified: `search_knowledge`, `send_events` and the ACC tools (plugins not installed on the test instance), ATF runs (`sn_atf.runner.enabled` is false there), ordering, update set transfer, setting properties, `import_records` with a real staging table. Note: windows from `find_change_window` are in the API user's time zone, dates passed to `create_standard_change` are UTC.

#### Schema and Security Metadata Tools

Read, create and modify (no delete) via the Table API. Module `schema_tools.py`.

1. **list_dictionary_entries** / **create_dictionary_entry** / **update_dictionary_entry** - Columns in `sys_dictionary`. Creating an entry creates a real column (custom prefix `u_`/`x_` enforced unless `allow_unprefixed_name`); changes on `sys_*` tables need `allow_system_table=true`
2. **list_schema_attributes** / **create_schema_attribute** / **update_schema_attribute** - Dictionary attribute definitions in `sys_schema_attribute`
3. **list_choices** / **create_choice** / **update_choice** - Choice values in `sys_choice` (value max. 40 characters; deactivate instead of deleting)
4. **list_field_labels** / **create_field_label** / **update_field_label** - Labels, plurals, hints and help per language in `sys_documentation` (empty element = label of the table)
5. **list_acls** / **get_acl** / **create_acl** / **update_acl** - ACLs in `sys_security_acl` incl. roles (`sys_security_acl_role`). New ACLs are inactive unless `active=true`; roles can be added but not removed. Writing needs the elevated role `security_admin`

#### Audit Tool

1. **get_audit_history** - Field changes from `sys_audit` for a record (sys_id or number) or a time window: user, time (UTC), field, old and new value; grouped per update by default. Read-only. Requires `record` or `since` because `sys_audit` is very large. Reference values are sys_ids. Role `audit_viewer` or `admin`

#### Customer Update and Fix Script Tools

1. **list_update_xml** - Read customer updates (`sys_update_xml`) by update set, update name, target name, type, table, action, user or time; the XML payload only on request (truncated). Read-only
2. **list_fix_scripts** / **get_fix_script** - Fix scripts (`sys_script_fix`); the list omits the script body
3. **create_fix_script** / **update_fix_script** - Create or change a fix script. Nothing is executed; changes are captured in the API user's current update set
4. **delete_fix_script** - Delete a fix script; requires `confirm=true` because it cannot be undone

#### Background Script Tool

1. **run_background_script** - Runs server-side JavaScript like "Scripts - Background". ServiceNow has no REST API for that, so the tool calls a custom Scripted REST API in the Global scope (`POST /api/<namespace>/mcp_script/run`, body `{"script": "..."}`), protected by the role `u_mcp_script_runner` and the kill switch property `u_mcp.script_runner.enabled`. Output via `log(...)` in the script, return value via a top-level `return`. Executes only with `confirm=true`. Endpoint path: parameter `api_path`, else env `SERVICENOW_SCRIPT_RUNNER_PATH` (required, no built-in default). The script runs with the integration user's rights; use on development instances only

#### Business Rule Management Tools

1. **list_business_rules** - List business rules (`sys_script`), filterable by table, active, when, name or script text
2. **get_business_rule** - Get one business rule by sys_id or name, incl. script and conditions
3. **create_business_rule** - Create a business rule; created inactive unless `active=true`
4. **update_business_rule** - Modify a business rule (only the given fields change), incl. activate/deactivate

#### Script Include Management Tools

1. **list_script_includes** - List script includes from ServiceNow
2. **get_script_include** - Get a specific script include from ServiceNow
3. **create_script_include** - Create a new script include in ServiceNow
4. **update_script_include** - Update an existing script include in ServiceNow
5. **delete_script_include** - Delete a script include from ServiceNow

#### Changeset Management Tools

1. **list_changesets** - List changesets from ServiceNow with filtering options
2. **get_changeset_details** - Get detailed information about a specific changeset
3. **create_changeset** - Create a new changeset in ServiceNow
4. **update_changeset** - Update an existing changeset
5. **commit_changeset** - Commit a changeset
6. **publish_changeset** - Publish a changeset
7. **add_file_to_changeset** - Add a file to a changeset

#### Knowledge Base Management Tools

1. **create_knowledge_base** - Create a new knowledge base in ServiceNow
2. **list_knowledge_bases** - List knowledge bases with filtering options
3. **create_category** - Create a new category in a knowledge base
4. **create_article** - Create a new knowledge article in ServiceNow
5. **update_article** - Update an existing knowledge article in ServiceNow
6. **publish_article** - Publish a knowledge article in ServiceNow
7. **list_articles** - List knowledge articles with filtering options
8. **get_article** - Get a specific knowledge article by ID

#### User Management Tools

1. **create_user** - Create a new user in ServiceNow
2. **update_user** - Update an existing user in ServiceNow
3. **get_user** - Get a specific user by ID, username, or email
4. **list_users** - List users with filtering options
5. **create_group** - Create a new group in ServiceNow
6. **update_group** - Update an existing group in ServiceNow
7. **add_group_members** - Add members to a group in ServiceNow
8. **remove_group_members** - Remove members from a group in ServiceNow
9. **list_groups** - List groups with filtering options

#### ITOM Tools

See [docs/itom_management.md](docs/itom_management.md) for full parameter details.

1. **list_cmdb_cis** - Search configuration items in the CMDB base table (`cmdb_ci`)
2. **get_cmdb_ci** - Get a single configuration item, optionally from a specific CMDB subtype table
3. **post_cmdb_ci** - Update a single configuration item by its exact sys_id (write)
4. **list_cmdb_ci_tables** - List `cmdb_ci` and every table that extends it
5. **list_discovery_schedules** - List Discovery schedules
6. **get_discovery_schedule** - Get a single Discovery schedule
7. **list_discovery_status** - List Discovery run status records
8. **get_discovery_status** - Get a single Discovery run status record
9. **list_discovery_logs** - List Discovery log entries
10. **list_mid_servers** - List MID Servers
11. **get_mid_server** - Get a single MID Server
12. **list_itom_table_fields** - List the real fields on an ITOM/CMDB table (for `get_cmdb_ci`'s `field` and `post_cmdb_ci`'s `fields` parameters)
13. **create_cmdb_identification_rule** - Create a CMDB Identification Rule with its Identifier Entries (write)
14. **simulate_cmdb_identification** - Simulate CI identification for candidate values without committing anything (Identification and Reconciliation Engine)
15. **get_cmdb_ci_relations** - Inbound and outbound relationships of a CI (CMDB Instance API)
16. **add_cmdb_ci_relation** / **delete_cmdb_ci_relation** - Add or delete a CI relationship; dependent relationships are protected (write)
17. **get_cmdb_class_meta** - Class metadata incl. identification and relationship rules (CMDB Meta API)
18. **identify_reconcile_cis** - Create/update CIs through the IRE incl. Enhanced IRE, or simulate (write)
19. **list_ire_partial_payloads** / **list_ire_incomplete_payloads** - IRE payloads that were not (yet) committed
20. **get_discovery_ci_results** - Per-IP results of a Discovery run
21. **get_ci_lifecycle_state** / **check_ci_lifecycle_rule** - Operational state, CI actions and lifecycle rules (CI Lifecycle Management API)
22. **register_ci_lifecycle_operator** / **set_ci_operational_state** / **set_ci_action** / **remove_ci_action** - Change operational states and CI actions (write)
23. **find_app_service** / **register_app_service** / **populate_app_service** / **set_app_service_state** - Application Services via the SG Services API (write except find)

#### UI Policy Tools

1. **create_ui_policy** - Creates a ServiceNow UI Policy, typically for a Catalog Item.
2. **create_ui_policy_action** - Creates an action associated with a UI Policy to control variable states (visibility, mandatory, etc.).

### Using the MCP CLI

The ServiceNow MCP server can be installed with the MCP CLI, which provides a convenient way to register the server with Claude.

```bash
# Install the ServiceNow MCP server with environment variables from .env file
mcp install src/servicenow_mcp/server.py -f .env
```

This command will register the ServiceNow MCP server with Claude and configure it to use the environment variables from the .env file.

### Integration with Claude Desktop

To configure the ServiceNow MCP server in Claude Desktop:

1. Edit the Claude Desktop configuration file at `~/Library/Application Support/Claude/claude_desktop_config.json` (macOS) or the appropriate path for your OS:

```json
{
  "mcpServers": {
    "ServiceNow": {
      "command": "/Users/yourusername/dev/servicenow-mcp/.venv/bin/python",
      "args": [
        "-m",
        "servicenow_mcp.cli"
      ],
      "env": {
        "SERVICENOW_INSTANCE_URL": "https://your-instance.service-now.com",
        "SERVICENOW_USERNAME": "your-username",
        "SERVICENOW_PASSWORD": "your-password",
        "SERVICENOW_AUTH_TYPE": "basic"
      }
    }
  }
}
```

2. Restart Claude Desktop to apply the changes

### Example Usage with Claude

Below are some example natural language queries you can use with Claude to interact with ServiceNow via the MCP server:

#### Incident Management Examples
- "Create a new incident for a network outage in the east region"
- "Update the priority of incident INC0010001 to high"
- "Add a comment to incident INC0010001 saying the issue is being investigated"
- "Resolve incident INC0010001 with a note that the server was restarted"
- "List all high priority incidents assigned to the Network team"
- "List all active P1 incidents assigned to the Network team."

#### Service Catalog Examples
- "Show me all items in the service catalog"
- "List all service catalog categories"
- "Get details about the laptop request catalog item"
- "Show me all catalog items in the Hardware category"
- "Search for 'software' in the service catalog"
- "Create a new category called 'Cloud Services' in the service catalog"
- "Update the 'Hardware' category to rename it to 'IT Equipment'"
- "Move the 'Virtual Machine' catalog item to the 'Cloud Services' category"
- "Create a subcategory called 'Monitors' under the 'IT Equipment' category"
- "Reorganize our catalog by moving all software items to the 'Software' category"
- "Create a description field for the laptop request catalog item"
- "Add a dropdown field for selecting laptop models to catalog item"
- "List all form fields for the VPN access request catalog item"
- "Make the department field mandatory in the software request form"
- "Update the help text for the cost center field"
- "Show me all service catalogs in the system"
- "List all hardware catalog items."
- "Find the catalog item for 'New Laptop Request'."
- "Show me the variables for the 'New Laptop Request' item."
- "Create a new variable named 'department_code' for the 'New Hire Setup' catalog item. Make it a mandatory string field."

#### Catalog Optimization Examples
- "Analyze our service catalog and identify opportunities for improvement"
- "Find catalog items with poor descriptions that need improvement"
- "Identify catalog items with low usage that we might want to retire"
- "Find catalog items with high abandonment rates"
- "Optimize our Hardware category to improve user experience"

#### Change Management Examples
- "Create a change request for server maintenance to apply security patches tomorrow night"
- "Schedule a database upgrade for next Tuesday from 2 AM to 4 AM"
- "Add a task to the server maintenance change for pre-implementation checks"
- "Submit the server maintenance change for approval"
- "Approve the database upgrade change with comment: implementation plan looks thorough"
- "Show me all emergency changes scheduled for this week"
- "List all changes assigned to the Network team"
- "Create a normal change request to upgrade the production database server."
- "Update change CHG0012345, set the state to 'Implement'."

#### Agile Management Examples
- "Create a new user story for implementing a new reporting dashboard"
- "Update the 'Implement a new reporting dashboard' story to set it as blocked"
- "List all user stories assigned to the Data Analytics team"
- "Create a dependency between the 'Implement a new reporting dashboard' story and the 'Develop data extraction pipeline' story"
- "Delete the dependency between the 'Implement a new reporting dashboard' story and the 'Develop data extraction pipeline' story"
- "Create a new epic called 'Data Analytics Initiatives'"
- "Update the 'Data Analytics Initiatives' epic to set it as completed"
- "List all epics in the 'Data Analytics' project"
- "Create a new scrum task for the 'Implement a new reporting dashboard' story"
- "Update the 'Develop data extraction pipeline' scrum task to set it as completed"
- "List all scrum tasks in the 'Implement a new reporting dashboard' story"
- "Create a new project called 'Data Analytics Initiatives'"
- "Update the 'Data Analytics Initiatives' project to set it as completed"
- "List all projects in the 'Data Analytics' epic"

#### Workflow Management Examples
- "Show me all active workflows in ServiceNow"
- "Get details about the incident approval workflow"
- "List all versions of the change request workflow"
- "Show me all activities in the service catalog request workflow"
- "Create a new workflow for handling software license requests"
- "Update the description of the incident escalation workflow"
- "Activate the new employee onboarding workflow"
- "Deactivate the old password reset workflow"
- "Add an approval activity to the software license request workflow"
- "Update the notification activity in the incident escalation workflow"
- "Delete the unnecessary activity from the change request workflow"
- "Reorder the activities in the service catalog request workflow"

#### Changeset Management Examples
- "List all changesets in ServiceNow"
- "Show me all changesets created by developer 'john.doe'"
- "Get details about changeset 'sys_update_set_123'"
- "Create a new changeset for the 'HR Portal' application"
- "Update the description of changeset 'sys_update_set_123'"
- "Commit changeset 'sys_update_set_123' with message 'Fixed login issue'"
- "Publish changeset 'sys_update_set_123' to production"
- "Add a file to changeset 'sys_update_set_123'"
- "Show me all changes in changeset 'sys_update_set_123'"

#### ITOM Examples
- "Search the CMDB for configuration items with 'sql' in the name"
- "List all servers (cmdb_ci_server) that are non-operational"
- "Which CMDB tables/classes exist?"
- "Show me the OS/CPU details for CI 'enas' as a Linux Server"
- "Set the comments field on CI &lt;sys_id&gt; to 'Scheduled for decommission'"
- "What Discovery schedules are currently active?"
- "Show me the most recent Discovery runs and their state"
- "Show me the Discovery log entries for run DSTAT0001"
- "List all MID Servers and their status"
- "Create an Identification Rule for cmdb_ci_linux_server based on serial_number"
- "Simulate identifying a cmdb_ci_linux_server with name=web01 and serial_number=ABC123"
- "Show all relationships of CI web01 (cmdb_ci_linux_server)"
- "Which attributes identify cmdb_ci_linux_server?"
- "Simulate, then commit, a Linux server web02 with serial number XYZ through the IRE with data source ServiceNow"
- "Which IP addresses of Discovery run DIS0010004 had problems?"
- "Set CI &lt;sys_id&gt; to Patching for 2 hours"
- "Register the application service 'Web Shop' (Test) and populate it from CMDB group &lt;group_id&gt;"

#### Platform REST API Examples

- "How many active incidents are there per priority?"
- "Show the attachments of INC0010001 and attach this log file"
- "Which roles does user abel.tuter have, and where do they come from?"
- "Is there a free 2-hour window next week for CI web01?"
- "Order a standard laptop for abel.tuter"
- "Run the ATF suite 'Smoke Tests' and show the result"
- "Scan business rule <sys_id> with Instance Scan"

#### Knowledge Base Examples
- "Create a new knowledge base for the IT department"
- "List all knowledge bases in the organization"
- "Create a category called 'Network Troubleshooting' in the IT knowledge base"
- "Write an article about VPN setup in the Network Troubleshooting category"
- "Update the VPN setup article to include mobile device instructions"
- "Publish the VPN setup article so it's visible to all users"
- "List all articles in the Network Troubleshooting category"
- "Show me the details of the VPN setup article"
- "Find knowledge articles containing 'password reset' in the IT knowledge base"
- "Create a subcategory called 'Wireless Networks' under the Network Troubleshooting category"

#### User Management Examples
- "Create a new user Dr. Alice Radiology in the Radiology department"
- "Update Bob's user record to make him the manager of Alice"
- "Assign the ITIL role to Bob so he can approve change requests"
- "List all users in the Radiology department"
- "Create a new group called 'Biomedical Engineering' for managing medical devices"
- "Add an admin user to the Biomedical Engineering group as a member"
- "Update the Biomedical Engineering group to change its manager"
- "Remove a user from the Biomedical Engineering group"
- "Find all active users in the system with 'doctor' in their title"
- "Create a user that will act as an approver for the Radiology department"
- "List all IT support groups in the system"

#### UI Policy Examples
- "Create a UI policy for the 'Software Request' item (sys_id: abc...) named 'Show Justification' that applies when 'software_cost' is greater than 100."
- "For the UI policy 'Show Justification' (sys_id: def...), add an action to make the 'business_justification' variable visible and mandatory."
- "Create another action for policy 'Show Justification' to hide the 'alternative_software' variable."

### Example Scripts

The repository includes example scripts that demonstrate how to use the tools:

- **examples/catalog_optimization_example.py**: Demonstrates how to analyze and improve the ServiceNow Service Catalog
- **examples/change_management_demo.py**: Shows how to create and manage change requests in ServiceNow

## Authentication Methods

### Basic Authentication

```
SERVICENOW_AUTH_TYPE=basic
SERVICENOW_USERNAME=your-username
SERVICENOW_PASSWORD=your-password
```

### OAuth Authentication

```
SERVICENOW_AUTH_TYPE=oauth
SERVICENOW_CLIENT_ID=your-client-id
SERVICENOW_CLIENT_SECRET=your-client-secret
SERVICENOW_TOKEN_URL=https://your-instance.service-now.com/oauth_token.do
```

### API Key Authentication

```
SERVICENOW_AUTH_TYPE=api_key
SERVICENOW_API_KEY=your-api-key
```

## Development

### Documentation

Additional documentation is available in the `docs` directory:

- [Catalog Integration](docs/catalog.md) - Detailed information about the Service Catalog integration
- [Catalog Optimization](docs/catalog_optimization_plan.md) - Detailed plan for catalog optimization features
- [Change Management](docs/change_management.md) - Detailed information about the Change Management tools
- [Workflow Management](docs/workflow_management.md) - Detailed information about the Workflow Management tools
- [Changeset Management](docs/changeset_management.md) - Detailed information about the Changeset Management tools
- [ITOM](docs/itom_management.md) - Detailed information about the CMDB, Discovery, and MID Server tools

### Troubleshooting

#### Common Errors with Change Management Tools

1. **Error: `argument after ** must be a mapping, not CreateChangeRequestParams`**
   - This error occurs when you pass a `CreateChangeRequestParams` object instead of a dictionary to the `create_change_request` function.
   - Solution: Make sure you're passing a dictionary with the parameters, not a Pydantic model object.
   - Note: The change management tools have been updated to handle this error automatically. The functions will now attempt to unwrap parameters if they're incorrectly wrapped or passed as a Pydantic model object.

2. **Error: `Missing required parameter 'type'`**
   - This error occurs when you don't provide all required parameters for creating a change request.
   - Solution: Make sure to include all required parameters. For `create_change_request`, both `short_description` and `type` are required.

3. **Error: `Invalid value for parameter 'type'`**
   - This error occurs when you provide an invalid value for the `type` parameter.
   - Solution: Use one of the valid values: "normal", "standard", or "emergency".

4. **Error: `Cannot find get_headers method in either auth_manager or server_config`**
   - This error occurs when the parameters are passed in the wrong order or when using objects that don't have the required methods.
   - Solution: Make sure you're passing the `auth_manager` and `server_config` parameters in the correct order. The functions have been updated to handle parameter swapping automatically.

### Contributing

Contributions are welcome! Please feel free to submit a Pull Request.

1. Fork the repository
2. Create your feature branch (`git checkout -b feature/amazing-feature`)
3. Commit your changes (`git commit -m 'Add some amazing feature'`)
4. Push to the branch (`git push origin feature/amazing-feature`)
5. Open a Pull Request

### License

This project is licensed under the MIT License - see the LICENSE file for details.
