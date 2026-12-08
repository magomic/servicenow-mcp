# ServiceNow MCP ITOM Tools

This document describes the IT Operations Management (ITOM) tools available in the ServiceNow MCP server: CMDB search, CMDB governance (Identification/Reconciliation/Dynamic Reconciliation/Data Refresh/IRE Data Source Rules, Class Manager Basics, Multisource Recompute), CMDB 360 (Multisource) data auditing, Discovery schedules, Discovery status, Discovery logs, and MID Servers.

## Overview

Most ITOM tools are read-only. The exceptions are `post_cmdb_ci` (updates a single CI by its exact sys_id), `create_cmdb_identification_rule` / `create_cmdb_reconciliation_rule` / `create_cmdb_dynamic_reconciliation_rule` / `create_cmdb_data_refresh_rule` / `create_cmdb_ire_data_source_rule` / `create_cmdb_class_info` / `create_cmdb_multisource_recompute_task` (create a CMDB Identification Rule / Reconciliation Rule row(s) / Dynamic Reconciliation Rule / Data Refresh Rule / IRE Data Source Rule / Class Manager Basic Info row / trigger a Multisource Recompute Task), and `update_cmdb_reconciliation_rule` / `update_cmdb_dynamic_reconciliation_rule` / `update_cmdb_data_refresh_rule` / `update_cmdb_ire_data_source_rule` / `update_cmdb_class_info` (update a single Reconciliation Rule / Dynamic Reconciliation Rule / Data Refresh Rule / IRE Data Source Rule / Class Manager Basic Info row by sys_id). `simulate_cmdb_identification` is a write-adjacent read: it calls ServiceNow's Identification and Reconciliation Engine but never commits anything. `list_cmdb_reconciliation_rules`, `list_cmdb_dynamic_reconciliation_rules`, `list_cmdb_data_refresh_rules`, `list_cmdb_ire_data_source_rules`, `get_cmdb_class_info`, `list_cmdb_principal_classes`, `list_cmdb_datasource_last_update`, `get_multisource_cmdb_status`, `get_cmdb_multisource_column_mapping`, `list_cmdb_multisource_data`, `list_cmdb_multisource_value_conflicts`, `list_cmdb_multisource_recompute_tasks`, and `get_cmdb_multisource_recompute_task` are plain read-only lookups. All are grouped in the `itom` tool package, and are also included in the `full` package. Set `MCP_TOOL_PACKAGE=itom` to expose only these tools.

CMDB access covers `cmdb_ci` (the base table every CI class inherits from) **and any table extending it** (e.g. `cmdb_ci_server`, `cmdb_ci_linux_server`). `list_cmdb_cis` (search/list) always queries the base table only — since every CI is visible there regardless of class, that's sufficient for finding records. `get_cmdb_ci` and `post_cmdb_ci` accept an optional `table` parameter to read/write class-specific fields that only exist on a subtype table (e.g. `cpu_core_thread` on `cmdb_ci_linux_server`), defaulting to `cmdb_ci` if omitted.

## Available Tools

### CMDB

1. **list_cmdb_cis** - Search configuration items in the CMDB base table (`cmdb_ci`)
   - Parameters:
     - `limit` (default 10), `offset` (default 0)
     - `name`: Filter by name (partial match)
     - `sys_class_name`: Filter by CI class, e.g. `cmdb_ci_server` (exact match)
     - `operational_status`: Filter by operational status
     - `ip_address`: Filter by IP address
     - `serial_number`: Filter by serial number (partial match)
     - `query`: Free-text search across name and short description

2. **get_cmdb_ci** - Get a single configuration item
   - Parameters:
     - `ci_id` (required): CI sys_id, or the value to look up in `field`
     - `field`: Which field to match `ci_id` against exactly, e.g. `ip_address`, `correlation_id`, `asset_tag`, `fqdn`. Validated dynamically against the target table's real field list — an unknown field returns a clear error instead of a silent empty result. If omitted, matches against `name` or `serial_number`.
     - `table`: Which CMDB table to query, e.g. `cmdb_ci_server` or `cmdb_ci_linux_server` to get a specific class's extended fields. Must be `cmdb_ci` or one of its extending tables (validated via `list_cmdb_ci_tables`). Defaults to `cmdb_ci`.
   - When `table` is a subtype (not `cmdb_ci`), the response includes `queried_table` and, if the class has fields beyond the common set already surfaced, an `additional_fields` dict with those extra values (e.g. `cpu_core_thread`, `os_address_width` for a Linux Server CI).
   - Note: matching is not guaranteed unique for every field. `ip_address`, for example, can be shared by more than one CI (e.g. a host CI and a separate discovered "IP Address" CI) — `get_cmdb_ci` returns the first match only. Use `list_cmdb_cis` (`ip_address` filter) if you need to see all matches.

3. **post_cmdb_ci** - Update a single configuration item, identified by its exact sys_id
   - Parameters:
     - `sys_id` (required): sys_id of the CI to update. Unlike `get_cmdb_ci`, there is **no** name/serial-number fallback here — an exact sys_id is required, so a write can never land on the wrong record via a fuzzy match.
     - `fields` (required): field name → new value pairs to set, e.g. `{"operational_status": "2", "comments": "Decommissioned"}`. Every key is validated against the target table's real field list before the update is sent; any `sys_*` field (including `sys_id` itself) is rejected as protected.
     - `table`: Which CMDB table the record lives on, e.g. `cmdb_ci_server` to set server-specific fields. Defaults to `cmdb_ci`.
   - Returns the updated `sys_id`, `name`, `updated_fields`, and `updated_on` on success.

4. **list_cmdb_ci_tables** - List `cmdb_ci` and every table that extends it (no parameters)
   - Discovers the full CMDB class hierarchy by walking `sys_db_object`'s `super_class` chain breadth-first (the REST equivalent of the server-side `TableUtils.getAllExtensions()` API, which isn't reachable from a plain Table API client). On a stock ServiceNow instance this returns 700+ tables.
   - Cached for the lifetime of the server process — the first call is a live lookup (~10-15s given the size of the hierarchy), subsequent calls are instant.
   - Use this to find the right `table` value for `get_cmdb_ci`/`post_cmdb_ci`, or to answer "which CMDB tables/classes exist?".

5. **list_itom_table_fields** - List the available fields on a table (via `sys_dictionary`)
   - Parameters:
     - `table` (required): `cmdb_ci`, `discovery_schedule`, `discovery_status`, `discovery_log`, `ecc_agent`, or any table returned by `list_cmdb_ci_tables`
   - Results are cached per table for the lifetime of the server process, so the first call per table is a live lookup (~1-2s) and subsequent calls are instant.
   - Use this to discover valid values for `get_cmdb_ci`'s/`post_cmdb_ci`'s `field`/`fields` parameters.

### CMDB Identification Rules (`cmdb_identifier` / `cmdb_identifier_entry`)

6. **create_cmdb_identification_rule** - Create a CMDB Identification Rule with its Identifier Entries
   - Parameters:
     - `table` (required): target CMDB class this rule identifies, e.g. `cmdb_ci_linux_server`. Must be `cmdb_ci` or one of its extending tables.
     - `entries` (required, at least one): each entry has `attributes` (list of criterion field names, validated live against the entry's target table), `order` (priority, lower runs first, default 100), `allow_null_attribute` (default false), optional `search_table` (if this entry matches on a different table than `table`, e.g. a hardware rule matching serial number on `cmdb_serial_number`), and optional `condition` (encoded query).
     - `independent` (default true): whether CIs of this class are identified on their own vs. dependent on a related/host CI.
     - `name`, `description`, `active`: optional; `name` defaults to `"<table> Rule"`.
   - Every attribute is validated against the real field list of its target table before anything is written. If any entry fails to write after the rule record itself was created, the rule is deleted again (rolled back) so no inert, entry-less rule is left behind.
   - Returns the created rule's `sys_id` plus its entries.

7. **simulate_cmdb_identification** - Simulate CI identification for candidate values without committing anything
   - The first tool in this module that does **not** use the Table API — it wraps `POST /api/now/identifyreconcile/query` (Identification and Reconciliation Engine).
   - Parameters:
     - `class_name` (required): CMDB class to test against, e.g. `cmdb_ci_linux_server`.
     - `values` (required): candidate attribute values, e.g. `{"name": "web01", "serial_number": "ABC123"}`.
     - `source_name`, `source_native_key`: optional, populate `sys_object_source_info` for traceability; has no effect on whether anything is committed (nothing ever is, by this tool).
   - Returns the predicted `operation` (`INSERT`/`UPDATE`/…) and the per-entry `identification_attempts` (which rule/table was tried, and whether it matched, was skipped, or had no match) — this is what actually answers "would this rule fire, and on what?".
   - Requires the `itil` or `asset` role on the authenticated ServiceNow user; a 401 is surfaced as a clear message rather than a generic HTTP error.

### CMDB Reconciliation Rules (`cmdb_reconciliation_definition`)

Reconciliation Rules (this section covers the **Static** variant) are a different mechanism from Identification Rules: Identification decides whether two records are the *same* CI; Reconciliation decides which data source is authorized to write which attribute(s) of a class, and at what priority, when several sources report values for the same attribute. Unlike `cmdb_identifier`/`cmdb_identifier_entry`, `cmdb_reconciliation_definition` is a **single flat table** — every row already carries class (`applies_to`) + attributes + `discovery_source` + `priority`. A "rule" is a conceptual grouping of rows sharing the same class+attributes, one row per data source, forming that class+attribute's priority ladder. A related-but-separate mechanism exists (`cmdb_datasource_precedence`, a coarser class-level-only ranking with no attribute field) — no tool is provided for it. **Dynamic** Reconciliation Rules (`cmdb_dynamic_reconciliation_definition`) are a different, data-driven mechanism with their own tools — see the section below — and always take precedence over a Static rule for the same class+attribute when both exist.

8. **list_cmdb_reconciliation_rules** - List/search Reconciliation Rule rows
   - Parameters:
     - `table`: Filter by `applies_to` (CMDB class)
     - `attribute`: Filter to rows governing this attribute — matched client-side against each row's `attributes` list (a comma-separated Field List, so a naive server-side `LIKE` would false-positive, e.g. `ram` matching `dram_size`); whole-class rows (empty `attributes`) are always included alongside attribute-specific matches
     - `discovery_source`: Filter by exact source string (must be a value from `cmdb_ci`'s discovery_source choice list, e.g. `ServiceNow`, `OpenView`, `Altiris` — see Field Notes)
     - `active`, `limit` (default 50), `offset`
   - Each returned row is tagged `scope: "whole_class"` or `"attribute_specific"` — a specific rule overrides a whole-class one for the same attribute on the same class.

9. **create_cmdb_reconciliation_rule** - Create one or more Reconciliation Rule rows
   - Parameters:
     - `table` (required): target CMDB class (`applies_to`)
     - `attributes`: list of attribute field names this rule governs; empty list (the default) means a whole-class rule
     - `entries` (required, at least one): each entry has `discovery_source` (required — must be a value from `cmdb_ci`'s discovery_source choice list, e.g. `ServiceNow`, `OpenView`, `Altiris`, `ServiceWatch`, `AgentClientCollector`; see Field Notes for the full list and why), `priority` (default 100 — lower is assumed to win, by analogy with `cmdb_identifier_entry.order`, **not empirically confirmed** for this table), `null_update` (fields this source may overwrite with null, validated as a subset of `attributes`/the table's real fields), optional `condition`, `active` (default true), `name`
   - Rejects the call outright (no writes) if two entries share a `discovery_source`, if two active entries share the same `priority` (ambiguous within a single call), or if a `discovery_source` isn't in the valid choice list (the error message lists every valid value). Does **not** check for conflicts against rows that already exist in ServiceNow from a previous call; use `list_cmdb_reconciliation_rules` first for that.
   - Writes one row per entry, then **reads each row back immediately** and confirms `discovery_source` actually persisted, as a defense-in-depth safety net beyond the proactive choice-list check above — if it didn't persist anyway, or if any entry fails to write, the rows already created earlier in the same call are rolled back (deleted); there's no parent record to delete instead, since the table is flat.

10. **update_cmdb_reconciliation_rule** - Update a single Reconciliation Rule row by sys_id
    - Parameters:
      - `sys_id` (required)
      - `priority`, `active`, `condition`, `null_update`, `name` — all optional, only provided fields are changed
    - Deliberately cannot change `table`/`applies_to`, `attributes`, or `discovery_source` — those define the row's identity; changing them would invalidate any conflict-check or verification already done against it. To point a ladder at a corrected source, create a new row and deactivate the old one instead.

11. **list_cmdb_datasource_last_update** - List CMDB Data Source History records (`cmdb_datasource_last_update`)
    - A read-only log the platform populates whenever the Identification and Reconciliation Engine actually writes an attribute on a **real, non-simulated** commit — records which source's write won, for which class+attribute+CI, and when. No create/update tool exists for it; it exists purely to verify Reconciliation Rules after the fact.
    - Parameters: `table` (the `class` field), `attribute`, `discovery_source`, `record` (CI sys_id), `limit` (default 20), `offset`
    - Ordered most-recent-write-first. Returns only a `limit`-bounded page — not a full historical distinct-source aggregate — so use a generous limit when checking for flapping-risk gaps (a source with write history here but no row in `list_cmdb_reconciliation_rules`).

### CMDB Data Refresh Rules (`cmdb_datasource_staleness`)

A Data Refresh Rule adds a tolerance window on top of a Reconciliation Rule priority ladder — it does not replace one. Course example: ServiceNow (higher priority) and Altiris (lower priority) both write `cmdb_ci_win_server`; a Data Refresh Rule with `discovery_source=ServiceNow`, `duration_days=14` means Altiris is allowed to update the class again once ServiceNow has gone 14 days without a write. The backing table (`cmdb_datasource_staleness`, labeled "Data Source Staleness Definition" in the UI) is a flat sibling of `cmdb_reconciliation_definition` — one row is one complete rule (`applies_to` + `discovery_source` + `duration`) — with **no** database-level reference between the two tables; they're only presented together in the CI Class Manager UI.

12. **list_cmdb_data_refresh_rules** - List/search Data Refresh Rules
    - Parameters: `table` (filter by `applies_to`), `discovery_source` (exact match), `active`, `limit` (default 50), `offset` — both filters are applied server-side (this table has no Field List column like Reconciliation Rules' `attributes`, so there's no client-side-filter truncation risk here)
    - Returns `duration_days` as a plain integer, decoded from the table's internal `glide_duration` value — see Field Notes for the write/read format.

13. **create_cmdb_data_refresh_rule** - Create a single Data Refresh Rule
    - Parameters:
      - `table` (required): target CMDB class (`applies_to`)
      - `discovery_source` (required): the higher-priority source whose silence is being tolerated, e.g. `ServiceNow` — must be a value from `cmdb_ci`'s discovery_source choice list, same validation and same silent-blank-on-write risk as `create_cmdb_reconciliation_rule` (confirmed live; see Field Notes)
      - `duration_days` (required, > 0): tolerance window in days, e.g. `14` (the course example)
      - `active` (default true)
    - Does not accept a `name` parameter — confirmed live that the platform recomputes this field from `applies_to`+`discovery_source` on every write regardless of what's sent, so exposing it would be misleading.
    - Writes a single row (no `entries` list — Data Refresh Rules have no per-source ladder, only one source per rule), then reads it back and rolls back if `discovery_source` didn't persist as sent, same defense-in-depth precaution as the Reconciliation Rule tools.

14. **update_cmdb_data_refresh_rule** - Update a single Data Refresh Rule by sys_id
    - Parameters: `sys_id` (required), `duration_days`, `active` — both optional
    - Deliberately cannot change `table`/`applies_to` or `discovery_source` — identity fields, same rationale as the other rule tools. To point a rule at a different class or source, create a new row and deactivate the old one instead.

### CMDB IRE Data Source Rules (`cmdb_ire_data_source_rule`)

An IRE Data Source Rule blocks a data source from **inserting** a brand-new CI into a class — a different concern from Reconciliation Rules, which only govern **updates** to CIs that already exist. Course text: *"Reconciliation rules help prevent updates from unauthorized sources... focusing specifically on updates. To further refine control and block inserts from a specific data source, a CMDB administrator can configure IRE Data Source Rules"* (Configuration > Identification/Reconciliation > IRE Data Source Rules). The backing table is the leanest of the four CMDB rule tables in this module — just `applies_to` + `discovery_source` + `insert_not_allowed` + `active`; no `name`, no `sys_overrides`, no priority/attributes/condition.

15. **list_cmdb_ire_data_source_rules** - List/search IRE Data Source Rules
    - Parameters: `table` (filter by `applies_to`), `discovery_source` (exact match), `insert_not_allowed`, `active`, `limit` (default 50), `offset` — all filters applied server-side (no Field List column here, so no client-side-filter truncation risk).

16. **create_cmdb_ire_data_source_rule** - Create a single IRE Data Source Rule
    - Parameters:
      - `table` (required): target CMDB class (`applies_to`)
      - `discovery_source` (required): the source whose inserts are being blocked, e.g. `Altiris` — must be a value from `cmdb_ci`'s discovery_source choice list, same validation and same silent-blank-on-write risk as the other rule tables (confirmed live; see Field Notes)
      - `insert_not_allowed` (default true — this is the tool's whole purpose)
      - `active` (default true)
    - Before writing, checks for an existing **active** row for the same table+discovery_source and rejects with that row's sys_id — the platform enforces uniqueness on this pair with a hard-blocking business rule (`HTTP 403`, "Verify Uniqueness with source and class") rather than silently, and this check avoids hitting it in the normal case. Confirmed live: the uniqueness check only blocks *active* duplicates — a deactivated row does not prevent a new one from being created for the same pair. If the business rule fires anyway (e.g. a race), its JSON error body is parsed into a clean message instead of a raw HTTP error string.
    - Writes a single row (no `entries`/`name` — this table has neither), then reads it back and rolls back if `discovery_source` didn't persist as sent, same defense-in-depth precaution as the other rule tools.

17. **update_cmdb_ire_data_source_rule** - Update a single IRE Data Source Rule by sys_id
    - Parameters: `sys_id` (required), `insert_not_allowed`, `active` — both optional
    - Deliberately cannot change `table`/`applies_to` or `discovery_source` — identity fields, same rationale as the other rule tools. To point a rule at a different class or source, create a new row and deactivate the old one instead — safe here since the uniqueness check only blocks active duplicates.

### CMDB Class Manager Basics (`cmdb_class_info`)

Covers the class-level governance settings from the CI Class Manager's "Basic Info" tab that actually live on `cmdb_class_info`: Principal Class, Managed By Group, default product model, description. Display Name, Extensible flag, Table Name, and Icon (also shown on that tab) live on the table definition itself (`sys_db_object`/`sys_documentation`), not here — deliberately out of scope, since editing a table's schema is a different, riskier kind of change than editing its class-level config. Not every class has a row (458 of 700+ on the verification instance) — a missing row means platform defaults apply.

18. **get_cmdb_class_info** - Get the Basic Info row for a class
    - Parameters: `table` (required)
    - Returns the row if one exists, or a clear "no explicit row — defaults apply" message if not.

19. **list_cmdb_principal_classes** - List classes flagged as Principal Class
    - Parameters: `table` (optional, exact filter), `limit` (default 50), `offset`
    - Principal Class controls which classes appear in the "Configuration Item" reference picker on Incident/Problem/Change. This is the governance audit the course explicitly recommends before adding more: "Building a comprehensive CMDB immediately is a common mistake."

20. **create_cmdb_class_info** - Create a Basic Info row for a class that doesn't have one yet
    - Parameters: `table` (required), `principal_class`, `managed_by_group` (sys_user_group sys_id), `default_model` (cmdb_model sys_id), `description` — all optional except `table`
    - Checks for an existing row first and rejects with its sys_id (pointing to `update_cmdb_class_info`) rather than writing a second, meaningless row. Setting `managed_by_group` is rejected up front on `service_offering`/`cmdb_ci_query_based_service` — see Field Notes.

21. **update_cmdb_class_info** - Update a single Basic Info row by sys_id
    - Parameters: `sys_id` (required), `principal_class`, `managed_by_group`, `default_model`, `description` — all optional except `sys_id`
    - Deliberately cannot change the class itself — identity field; create a new row for a different class instead. Same `managed_by_group` restriction as `create_cmdb_class_info` (looks up the row's class first, only when `managed_by_group` is actually being set to a non-empty value).

### CMDB Multisource Recompute (`cmdb_multisource_recomp_task`)

An action trigger, not a rule/config table — the same task queue the CI Class Manager's "Recompute" button writes to (confirmed live: no scripted REST endpoint behind that button, just a plain Table API insert into a table extending `task`, with a `RECOMPnnnnnnn` number). A rule change (Reconciliation/Dynamic Reconciliation/Data Refresh/IRE Data Source Rule) only affects *future* Discovery runs; recompute reapplies the *current* rule set to CIs that already exist. Processing is asynchronous inside a Java API (`SNC.MultiSourceScriptableApi`) not independently observable — the only visible processing job for this queue is a documented "backup job to cover the case when job-chaining fails" that only runs every 2 hours, so an empty `complete_percentage` right after triggering is normal.

22. **list_cmdb_multisource_recompute_tasks** - List recompute tasks, optionally filtered by class
    - Parameters: `table` (optional, filters `class_to_recompute`), `limit` (default 50), `offset`
    - Use to check whether a recompute is already running for a class before starting another — confirmed live that the platform does not itself guard against duplicate tasks for the same class (unlike the uniqueness business rule on `cmdb_ire_data_source_rule`).

23. **get_cmdb_multisource_recompute_task** - Get a single recompute task's progress
    - Parameters: `sys_id` (required)
    - Returns the task plus a per-CI `ci_status_counts` breakdown (`ready`/`processed`/`skipped`) from its child `cmdb_multisource_recomp_task_ci` rows (capped at 1000 children; `ci_status_counts_capped` flags when the real count may be higher).

24. **create_cmdb_multisource_recompute_task** - Trigger a recompute for a class
    - Parameters: `table` (required), `include_derived_classes` (default `false` — the course's recommended default, scoping to the exact class rather than higher in the hierarchy), `hard_delete` (default `false`, advanced/passthrough), `source_to_ignore` (optional, e.g. when a Discovery source is found to be invalid — validated against `cmdb_ci`'s discovery_source choice list)
    - `table` is validated up front (confirmed live: the platform itself accepts an invented table name with HTTP 201 — no business rule catches it, unlike every rule table above). Before writing, estimates the candidate CI count via the Stats API and returns an **advisory** (non-blocking) warning if it exceeds the course's documented 100,000-CI limit — see Field Notes for why this can only warn, not enforce.

### Multisource CMDB Status

25. **get_multisource_cmdb_status** - Check whether Multisource CMDB (CMDB 360) is enabled (no parameters)
    - Reads exactly two named `sys_properties` (`glide.identification_engine.multisource_enabled`, `glide.identification_engine.multisource_cmdb_ci_enabled`) — not a generic property reader, to avoid opening up arbitrary property access.
    - Returns `multisource_enabled` and `multisource_cmdb_ci_enabled` as booleans. **Call this before creating a Dynamic Reconciliation Rule** — without both enabled, a Dynamic Rule can still be created but has no effect.

### CMDB Dynamic Reconciliation Rules (`cmdb_dynamic_reconciliation_definition`)

Dynamic Reconciliation Rules are a *data-driven* alternative to Static Reconciliation Rules: instead of a fixed source-priority ladder, they pick a class+attribute's value from Multisource CMDB data using a rule type (e.g. "the largest RAM value any source reported"). They only have any effect when Multisource CMDB is enabled (see above). Unlike `cmdb_reconciliation_definition`, this table has no `discovery_source`/`priority` — each row is already the complete rule for a class+attribute(s), since there's no source ladder to build. **A Dynamic Rule always takes precedence over a Static Reconciliation Rule for the same class+attribute when both exist** (confirmed in ServiceNow's own course material), and the same parent/child class-hierarchy cascade applies as for Static Rules.

26. **list_cmdb_dynamic_reconciliation_rules** - List/search Dynamic Reconciliation Rules
    - Parameters: `table` (filter by `applies_to`), `attribute` (client-side Field List filter, same reasoning as the static tool's `attribute` filter), `active`, `limit` (default 50), `offset`

27. **create_cmdb_dynamic_reconciliation_rule** - Create a single Dynamic Reconciliation Rule
    - Parameters:
      - `table` (required): target CMDB class (`applies_to`)
      - `attributes` (required, at least one): unlike Static Reconciliation Rules, there is no documented whole-class case for Dynamic Rules, so this is mandatory
      - `rule_type` (required): one of `first_reported`, `most_reported`, `last_reported`, `largest_value`, `smallest_value` — these are the *exact* internal values confirmed live via `sys_choice` (Pydantic enforces the closed set, so there's no analogue to the `discovery_source` free-text problem below)
      - `condition`, `active` (default true), `name` — optional
    - `largest_value`/`smallest_value` only apply to **numeric** attributes (`Integer`/`Decimal`/`Long`/`Floating Point Number` field types, confirmed against real fields like `cmdb_ci_computer.ram`/`.cpu_speed`) — rejected up front, before any write, if a non-numeric attribute is given.
    - Writes a single row (no `entries` list — Dynamic Rules have no per-source concept at all), then reads it back and rolls back if `rule_type`/`attributes` didn't persist as sent, as the same defense-in-depth precaution taken for Static Rules.

28. **update_cmdb_dynamic_reconciliation_rule** - Update a single Dynamic Reconciliation Rule by sys_id
    - Parameters: `sys_id` (required), `rule_type`, `condition`, `active`, `name` — all optional except `sys_id`
    - Deliberately cannot change `table`/`applies_to` or `attributes` — identity fields, same rationale as the static tool. If `rule_type` is changed to `largest_value`/`smallest_value`, the rule's existing attributes are re-validated as numeric.

### CMDB Multisource Data (`cmdb_multisource_data`), decoded via `cmdb_multisource_column_metadata`

`cmdb_multisource_data` stores every source's independently reported value for a CI through a generic `col0`..`col54` schema. Which real attribute each column represents is defined per-class in `cmdb_multisource_column_metadata` — an out-of-box, plugin-shipped mapping table (`table` + `field` + `ms_table_field`, e.g. `cmdb_ci_computer`/`ram`/`"Col 36"`) confirmed live to exist and be fully populated (134 rows) independent of whether any real Multisource data has ever been captured. The mapping is merged across the class hierarchy exactly like the platform's own `MultiSourceQueryProcessor` script include does: a more specific (child) class's mapping for an attribute wins over a more general (ancestor) class's mapping for that same attribute name. See Field Notes for how this was found.

29. **get_cmdb_multisource_column_mapping** - Get the attribute -> column mapping for a class
    - Parameters: `table` (required)
    - Returns `{attribute: "colN"}`, merged across the class hierarchy. Call this before the two tools below to know which attributes CMDB 360 can even report for a class — one with no entry here (for the class or any ancestor) will never show up decoded, regardless of whether Multisource data exists for it.

30. **list_cmdb_multisource_data** - List Multisource (CMDB 360) data for a CI/class, decoded
    - Parameters: `ci` (CI sys_id), `table` (class), `limit` (default 20), `offset`
    - Each row is one source's reported values for one CI. Populated columns are decoded into `values: {attribute: value}` via the mapping above; any populated column with no known mapping is still returned, under `unmapped_columns: {colN: value}`, rather than silently dropped. `discovery_source` is included per row.

31. **list_cmdb_multisource_value_conflicts** - Find attributes where sources disagree, for one CI
    - Parameters: `ci` (required), `attribute` (optional, restrict to one field)
    - Fetches every source's row for the CI, decodes each, and groups values by attribute across sources — returning only attributes where 2+ sources report a *different* value (agreement is not a conflict and is omitted). With 0 or 1 source reporting data, there is nothing to compare; this is stated plainly, not treated as a clean/conflict-free result.

### Discovery Schedules (`discovery_schedule`)

32. **list_discovery_schedules** - List Discovery schedules
    - Parameters: `limit`, `offset`, `active`, `name` (partial match)

33. **get_discovery_schedule** - Get a single Discovery schedule
    - Parameters:
      - `schedule_id` (required): Schedule sys_id or exact name

> Note: this table only exists once the Discovery plugin's scheduling component is activated. On instances without it, calls will fail with an "Invalid table" error from ServiceNow — this is an instance configuration issue, not a bug in the tool.

### Discovery Status (`discovery_status`)

34. **list_discovery_status** - List Discovery run status records, most recent first
    - Parameters: `limit`, `offset`, `state` (real values seen: `Starting`, `Completed`, not `Active`/`Complete`), `source`

35. **get_discovery_status** - Get a single Discovery run status record
    - Parameters:
      - `status_id` (required): sys_id or status number (e.g. `DIS0010001`)

### Discovery Logs (`discovery_log`)

36. **list_discovery_logs** - List Discovery log entries, most recent first
    - Parameters:
      - `limit`, `offset`
      - `status_id`: Filter by parent Discovery status sys_id (a single Discovery run)
      - `ci_id`: Filter by related CI sys_id
      - `query`: Free-text search in the log message (e.g. `"error"`)

### MID Servers (`ecc_agent`)

37. **list_mid_servers** - List MID Servers
    - Parameters: `limit`, `offset`, `status` (e.g. Up, Down), `validated`, `name` (partial match)

38. **get_mid_server** - Get a single MID Server
    - Parameters:
      - `mid_server_id` (required): sys_id or exact name

### CI Relationships (CMDB Instance API, `/api/now/cmdb/instance`)

Role `itil`. Module `cmdb_api_tools.py`.

39. **get_cmdb_ci_relations** - Read the inbound and outbound relationships of a CI
    - Parameters: `class_name` (required), `sys_id` (required), `include_attributes` (default `false`)
    - Outbound: the CI is the parent, `target` is the child. Inbound: `target` is the parent.

40. **add_cmdb_ci_relation** - Add one relationship to a CI (write)
    - Parameters: `class_name`, `sys_id`, `target_sys_id`, `relation_type` (exact `cmdb_rel_type` name such as `Runs on::Runs`, or sys_id), `direction` (`outbound` = CI is parent, `inbound` = CI is child), `source` (required by the API, a `cmdb_ci.discovery_source` choice value; validated up front)

41. **delete_cmdb_ci_relation** - Delete one relationship of a CI (write)
    - Parameters: `class_name`, `sys_id`, `rel_sys_id` (from `get_cmdb_ci_relations`), `allow_dependent` (default `false`)
    - Dependent relationships are used by the IRE to identify a CI and should not be deleted directly. The tool reads the identification rules of both ends via the CMDB Meta API; if a dependent rule (`is_independent=false`) lists this relationship in `depends_on` (same relationship type, parent and child classes matching incl. ancestors), it refuses to delete unless `allow_dependent=true`. If the check itself fails, it also refuses.
    - Confirmed live: for an application that *Runs on* a server, the dependent CI is the **parent** (Application Rule: `cmdb_ci_appl -[Runs on]-> cmdb_ci_hardware`). A first version that only checked the child class would have missed this; it was caught in live testing before anything was deleted.

### CMDB Class Metadata (CMDB Meta API, `/api/now/cmdb/meta`)

42. **get_cmdb_class_meta** - Parent, child classes, identification rules, relationship rules of a class
    - Parameters: `class_name` (required), `include_attributes` (default `false`, returns only the attribute count), `include_details` (default `false`: child classes, related-entry rules and relationship rules only as counts; the Meta API returns relationship rules with many duplicates, which are removed)
    - Useful before building an IRE payload (which attributes identify the class?).

### Identification and Reconciliation (`/api/now/identifyreconcile`)

43. **identify_reconcile_cis** - Create or update CIs through the IRE, or simulate it (write unless `simulate=true`)
    - Parameters: `items` (IRE items with `className`, `values`, optional `internal_id`, `lookup`, `related`, `settings`, `sys_object_source_info`), `data_source` (required), `relations`, `reference_items`, `simulate` (default `false`), `enhanced` (default `false`), `options` (only with `enhanced`, e.g. `partial_payloads:false,generate_summary:true`)
    - Endpoint: `/identifyreconcile`, `/enhanced`, `/query` (simulate) or `/queryEnhanced` (simulate enhanced).
    - Confirmed live: simulate and commit of a Windows server plus a dependent application with a *Runs on* relation; a missing criterion attribute is reported as `MISSING_MATCHING_ATTRIBUTES` (use `get_cmdb_class_meta` to see the identifier attributes).
    - `data_source` is required by this tool because without `sysparm_data_source` the API puts the payload into the incomplete payloads table.
    - While `partial_payloads` is on (default), `partial_commits` and `deduplicate_payloads` are always on.
    - Unlike `simulate_cmdb_identification` (one item, simulate only) this tool accepts several items plus relations.

### IRE Partial and Incomplete Payloads

44. **list_ire_partial_payloads** - Items waiting to be merged with a later payload (`cmdb_ire_partial_payloads`, deleted after 90 days)
45. **list_ire_incomplete_payloads** - Items that could not be identified; logged only, never processed again (`cmdb_ire_incomplete_payloads`)
    - Parameters (both): `limit` (1-100), `offset`, `query` (encoded query), `max_field_chars` (default 1000, truncates the JSON payload; 0 = no truncation)
    - Field names of these two tables were not verified live (no read access in the verification setup), so the tools return all non-system fields generically.

### Discovery Results per Device (`discovery_device_history`)

46. **get_discovery_ci_results** - What a Discovery run did per IP address
    - Parameters: `status_id` (required, sys_id or number such as `DIS0010004`), `limit` (1-500), `only_problems` (only devices with issues or without a CI)
    - Returns per device: IP, CI, `classified_as`, classification probe, `last_state`, issues, scan status, plus counts per `last_state`. Field names confirmed live.

### CI Lifecycle Management (`/api/now/cilifecyclemgmt`)

Module `ci_lifecycle_tools.py`. All parameters are query parameters. Changing calls need a `requestor_id`: a workflow context sys_id or an operator registered with `register_ci_lifecycle_operator` (stored in `statemgmt_register_users`). The platform blocks not-allowed actions and state transitions and reports them in `errors` (e.g. `NOT_ALLOWED_CI_ACTION`, `INVALID_OPS_STATE_TRANSITION`); the tools then return `success: false`. Confirmed live on an instance without CI Lifecycle configuration: `INVALID_CI_ACTION` (action not defined) and `UNPRIORITIZED_OPS_STATE` (state without priority); the tools add a hint that this is instance configuration.

47. **get_ci_lifecycle_state** - Operational state and active CI actions of a CI
    - Parameters: `sys_id`

48. **check_ci_lifecycle_rule** - Check a rule without changing anything
    - Parameters: `check` (`action_not_allowed`: `action_name`, `ci_class`, `ops_label`; `transition_not_allowed`: `ci_class`, `ops_label`, `transition_ops_label`; `actions_compatible`: `action_name`, `other_action_name`)

49. **register_ci_lifecycle_operator** - Register the authenticated user as operator, returns `requestor_id` (write)

50. **set_ci_operational_state** - Set the operational state of CIs (write)
    - Parameters: `sys_ids`, `ops_label` (e.g. `Repair in Progress`), `requestor_id`, `old_ops_labels` (only if all CIs are in one of these states)

51. **set_ci_action** - Add a CI action such as `Patching` (write)
    - Parameters: `sys_ids`, `action_name`, `requestor_id`, `lease_time` (`HH:MM:SS`), `old_action_names`

52. **remove_ci_action** - Remove a CI action (write)
    - Parameters: `sys_ids`, `action_name`, `requestor_id`

### Application Services (SG Services API, `/api/sn_service_graph/sg_services/app_service`)

Module `app_service_tools.py`. Verified live after installing the plugin (register, find, populate via `service_hierarchy`, ACTIVATE, RETIRE). Without the plugin the API returns `Requested URI does not represent any resource`; the tools then add a plugin hint. Requires the plugin *CMDB Application API and CLI* (`sn_service_graph`). `app_service_user` sees only Operational services, `app_service_admin` sees all. A service is identified by `sys_id` > `number` > IRE fields (e.g. `name`, `environment`, `version`); if a higher-ranked key is given, the platform ignores the others.

53. **find_app_service** - Details and upstream relationships of a service
    - Parameters: `service` (`sys_id`, `number` or `ire_fields`), `include_all_fields` (default `false`: key fields only; the record has ~150 fields)
    - Not found: HTTP 400 `SGERROR014: Could not locate record with the given details`.

54. **register_app_service** - Create a service (write); status `Insert` or `No action` if it exists (live: `INSERT` in upper case)
    - Parameters: `name`, `ire_fields`, `number`, `tags` (`[{key, value}]`), `relationships` (by type, max. 25 in total)
    - Relationship type keys per API reference: `business_app`, `business_service_offering`, `parent_app_service`, `technical_service_offering`. The reference's own example uses `business_application`, so the keys are passed through unchanged.

55. **populate_app_service** - Fill a service with CIs (write)
    - **`service_relations` takes CI sys_ids, not names** (confirmed live: names fail with `SGERROR501: Unknown Error`, although the API reference says "Name of a child CI"). Entry point: `{"parent": "", "child": "<sys_id>"}`. After populating, the service was reclassified to `cmdb_ci_service_discovered` and has a *Depends on* relationship to the entry point.
    - Parameters: `service`, `population_type` (`cmdb_group` needs `group_id`, `service_hierarchy` needs `service_relations`, `tag_list` needs `tags`, `tag_based_service_family` needs `service_candidate`, `dynamic_service`), `levels` (default from `svc.manual.convert.levels.default_value`, else 3)

56. **set_app_service_state** - Lifecycle state (write)
    - Parameters: `service`, `state` (`ACTIVATE` = Operational/In Use/Operational, `DEACTIVATE` = Design/Build/Non-Operational, `RETIRE` = End Of Life/Retired/Retired)

Source for all endpoints above: ServiceNow API Reference (Brazil). The request formats were taken from the reference. Verified live: CMDB Instance API (read, add relation), CMDB Meta API, IRE (simulate and commit), IRE payload tables (empty but readable), `discovery_device_history`, CI Lifecycle read/check/operator registration and the error path of its write endpoints. SG Services API (register, find, populate, state). Not verified live: successful CI Lifecycle writes (not configured on the test instance). Also verified live: `delete_cmdb_ci_relation` refuses the dependent *Runs on* relationship of an application and deletes a non-dependent *Depends on* relationship.

### Event Management, Import Sets and Agent Client Collector

Module `itom_ingest_tools.py`. Source: ITOM documentation (Australia/Brazil) and API Reference (Brazil); not yet verified against a live instance.

57. **send_events** - Send events to Event Management (`POST /api/global/em/jsonv2`, role `evt_mgmt_integration`) (write)
    - Parameters: `events` (`source`, `node`, `severity` 0-5 required; `type`, `resource`, `metric_name`, `event_class`, `description`, `message_key`, `time_of_event` in GMT, `resolution_state`, `additional_info` as object, sent as stringified JSON)
    - This endpoint does not run business rules on `em_event`.

58. **import_records** - Load rows into an import set staging table and transform them (Import Set API) (write)
    - Parameters: `staging_table`, `records`, `multi_import_set_id`, `run_after`
    - One row: synchronous, returns the result per transform map. Several rows: `insertMultiple`, asynchronous by default. All values are sent as strings.

59. **list_acc_agents** - Agents with status (Up, Warning, Down, Restarting), data collection (incl. "Off (auto, high CPU)") and duplicates; `query` and `limit` go into the headers `X-Enc-Query`/`X-Limit` (max. 20000)
60. **get_acc_agent** - One agent
61. **restart_acc_agent** - Restart (only Linux with systemd and Windows) (write)
62. **set_acc_data_collection** - Data collection on/off (write)
63. **run_acc_discovery** - Discovery check for the agent's CIs
    - Actions 61-63 need an agent in state Up/Alive. Roles: `agent_client_collector_admin`, read also `agent_client_collector_user`.

`aggregate_records` (Platform REST API tools) is also part of the `itom` package.

## Example Usage with Claude

- "Search the CMDB for configuration items with 'sql' in the name"
- "Show me the details of the configuration item with sys_id ..."
- "Find the CI with serial number ..."
- "Which CMDB tables/classes exist?"
- "Show me the CPU/OS details for the CI 'enas' as a Linux Server" (uses `get_cmdb_ci` with `table='cmdb_ci_linux_server'`)
- "Set the comments field on CI &lt;sys_id&gt; to 'Scheduled for decommission'"
- "Which fields are available on the cmdb_ci table?"
- "Find the CI whose correlation_id is ..."
- "List all servers (cmdb_ci_server) that are non-operational"
- "What Discovery schedules are currently active?"
- "Show me the most recent Discovery runs and their state"
- "Show me the Discovery log entries that mention 'error'"
- "List all MID Servers and their status"
- "Is the MID Server EMID0 currently up and validated?"
- "Create an Identification Rule for cmdb_ci_linux_server based on serial_number"
- "Simulate identifying a cmdb_ci_linux_server with name=web01 and serial_number=ABC123 — what would happen?"
- "Create a Reconciliation Rule so ServiceNow wins over OpenView for cpu_count on cmdb_ci_linux_server"
- "Which sources have write history for cmdb_ci_server.ram but no priority rule configured?"
- "Show me the last 20 writes to cmdb_ci_linux_server.ram from cmdb_datasource_last_update"
- "Lower the priority number for the Discovery row on that Reconciliation Rule so it wins"
- "Is Multisource CMDB enabled on this instance?"
- "Create a Dynamic Reconciliation Rule so cmdb_ci_computer.ram always uses the largest reported value"
- "Which attributes can CMDB 360 track for cmdb_ci_computer?"
- "What did each source report for the ram attribute on this CI?"
- "Where does SCCM disagree with Discovery for this CI?"
- "Let Altiris update cmdb_ci_win_server if ServiceNow hasn't written in 14 days"
- "Is there already a Data Refresh Rule for cmdb_ci_linux_server / ServiceNow?"
- "Block Altiris from creating new CIs on cmdb_ci_linux_server"
- "Which sources are blocked from inserting into cmdb_ci_win_server?"
- "Which classes are currently marked as Principal Class?"
- "Make cmdb_ci_server a Principal Class"
- "What's the Basic Info configured for cmdb_ci_linux_server?"
- "Recompute cmdb_ci_linux_server after that Reconciliation Rule change"
- "Is there already a recompute running for cmdb_ci_appl_ora_conc?"
- "How far along is that recompute task?"

## Field Notes

Field names for `cmdb_ci`, `discovery_schedule`, `discovery_status`, `discovery_log`, and `ecc_agent` have all been verified live against a real ServiceNow instance (Table API + `sys_dictionary`), including `discovery_schedule` after Discovery was activated — no field-name mismatches found. The CMDB table hierarchy walk (`list_cmdb_ci_tables`) and per-table `get_cmdb_ci`/`post_cmdb_ci` (including the `additional_fields` surfacing) were also verified live, including a full write/read-back/revert cycle for `post_cmdb_ci`. `create_cmdb_identification_rule` and `simulate_cmdb_identification` were verified live end-to-end (create → GET back → simulate against the new rule → delete). Known real-world quirks:
- `discovery_status.state` uses `"Starting"` / `"Completed"` (not `"Active"` / `"Complete"`) — check `list_itom_table_fields`/actual data if a filter value seems to match nothing.
- `discovery_log` has no severity/level field; "error" filtering is free-text search on `short_message` via `list_discovery_logs`' `query` parameter.
- CMDB fields other than `name`/`serial_number` are not guaranteed unique — e.g. `ip_address` can be shared by more than one CI. `get_cmdb_ci` with `field` set always returns only the first match.
- `list_cmdb_ci_tables`' first call is slow (~10-15s) because cmdb_ci's direct children alone can number in the hundreds — the BFS chunks each level's `sysparm_query` into batches of 40 sys_ids to stay under ServiceNow's URL length limit (a single unchunked query triggered a `414 Request-URI Too Large`). Cached afterward.
- The "Independent" flag lives on `cmdb_identifier` (the rule itself), not per-entry on `cmdb_identifier_entry` — despite ServiceNow's own training material describing it in per-entry terms (see the `cmdb-identification-rule` skill and the Obsidian concept note for the discrepancy).
- `sys_object_source_info` in the `identifyreconcile/query` payload uses snake_case keys (`source_name`, `source_native_key`), confirmed by a live probe — before that the source attempt shows as `SKIPPED`, afterward as `NO_MATCH`/matched.

`cmdb_reconciliation_definition` and `cmdb_datasource_last_update` field names were verified live against a real ServiceNow instance (`sys_dictionary`), not assumed. A live spike against `/api/now/identifyreconcile/query` (both an ambiguous-duplicate case and a clean, unambiguous INSERT case, each with an explicit `source_name`) confirmed its simulate mode **only ever reports identification attempts, never reconciliation decisions** — there is deliberately no `simulate_cmdb_reconciliation` tool; verification goes through `list_cmdb_datasource_last_update` instead, per the confirmed platform behavior.

**Root cause found (live): `discovery_source` is validated against `cmdb_ci`'s discovery_source choice list, silently — not an error, not a documented constraint.** Initial testing showed `cmdb_reconciliation_definition.discovery_source` (a plain String field in `sys_dictionary`, no `reference`/`choice` internal type) coming back empty on write for values like `"ServiceNow Discovery"`, `"SCCM"`, and `"Service Mapping"` — real-sounding but, it turned out, *wrong* names. The user creating one such row directly in the ServiceNow UI (CI Class Manager) with `discovery_source: "ServiceNow"` — which persisted — was the key clue. Systematically testing further values against the same table confirmed: it silently persists only values from `cmdb_ci`'s **discovery_source choice list** (`sys_choice`, `name=cmdb_ci`, `element=discovery_source`) — a choice list attached to a *different* table's field, not `cmdb_reconciliation_definition`'s own field. Confirmed working: `ServiceNow`, `OpenView`, `Altiris`, `ServiceWatch`, `ACC-Visibility`, `AgentClientCollector` (all in that list); confirmed silently blanked: `SCCM`, `BMC Atrium`, `Service Mapping`, and any made-up value (none of those are in the list). No ACL/business rule/data policy explains *why* the platform enforces this — the only two business rules on the table sanitize `attributes`/`null_update`, never `discovery_source` — but the *what* is now fully mapped out. `create_cmdb_reconciliation_rule` validates every entry's `discovery_source` against this choice list up front (`_get_discovery_source_choices`, cached per process) and rejects unknown values immediately with the full valid list in the error message, instead of writing first and discovering the problem afterward. The read-back-and-rollback check from the original investigation is kept as a defense-in-depth safety net in case the choice list is ever incomplete relative to what the engine actually accepts, but is no longer the primary defense.

The following remain **unconfirmed assumptions** (distinct from the confirmed issue above — these genuinely couldn't be observed without leaving conflicting rules in place, which was avoided):
- Priority tie-break direction (lower value wins) — assumed by analogy with `cmdb_identifier_entry.order`, not empirically tested.
- `sys_overrides` semantics on `cmdb_reconciliation_definition` — not exposed as a settable parameter in `create_cmdb_reconciliation_rule`/`update_cmdb_reconciliation_rule` for this reason; only surfaced read-only via `list_cmdb_reconciliation_rules`.
- Whether a whole-class rule (empty `attributes`) and an attribute-specific rule for the same class coexist and resolve exactly as ServiceNow's own community documentation describes — plausible and schema-consistent, but not runtime-verified here.

`cmdb_datasource_staleness` field names were confirmed live against a real ServiceNow instance, via a test create → read-back → delete cycle (no name given in the course material for this table, same gap as Identification Rules). Two behaviors were confirmed empirically rather than assumed: (1) `discovery_source` on this table has the **exact same silent-blank-on-write behavior** as `cmdb_reconciliation_definition.discovery_source` — a value not in `cmdb_ci`'s discovery_source choice list (e.g. `"TotallyMadeUpSourceXYZ"`) is silently blanked (write still returns 201) rather than rejected; `create_cmdb_data_refresh_rule` reuses the same `_get_discovery_source_choices` proactive check plus the same read-back-and-rollback safety net. (2) The `name` field is **not settable** — a custom value sent on write is always overwritten by a platform-computed string (`"<class label> staleness rule by <discovery_source>"`), confirmed both with a valid and with a blanked `discovery_source`; the create/update tools therefore don't expose `name` as a parameter at all, rather than accepting a value that would silently be ignored. The `duration` field (`glide_duration` type) was confirmed to write/read as an epoch-relative datetime string — `duration_days=14` is written as `"1970-01-15 00:00:00"` and displays in the UI as "14 Days" — `create_cmdb_data_refresh_rule`/`update_cmdb_data_refresh_rule` convert a plain `duration_days` integer to and from this format so callers never need to know about it. `list_cmdb_data_refresh_rules` deliberately omits `sysparm_display_value` (unlike every other list tool in this module) specifically so `duration` comes back in this raw, parseable form instead of a locale-rendered string.

`cmdb_ire_data_source_rule` field names were confirmed live against a real ServiceNow instance, via a test create → read-back → delete cycle (no table name given in the course material, same gap as the other three rule tables). Two behaviors were confirmed empirically: (1) the **same** silent `discovery_source` choice-list blanking as the other three rule tables (fourth confirmation of this pattern) — `create_cmdb_ire_data_source_rule` reuses `_get_discovery_source_choices` and the read-back-and-rollback safety net. (2) A **new, different failure mode**: an active business rule ("Verify Uniqueness with source and class", `before insert/update`) rejects a second row for the same `applies_to`+`discovery_source` with a hard `HTTP 403` and a JSON error body (`error.detail`), rather than silently — this is a loud error, not a silent one, so `create_cmdb_ire_data_source_rule` proactively checks for an existing active row first (avoiding the 403 in the normal case) and, as a fallback, parses the JSON error body into a clean message if the business rule fires anyway. Also confirmed live: the uniqueness check only blocks **active** duplicates — deactivating an existing row and then creating a new one for the same pair succeeds without conflict, so the established "create new, deactivate old" pattern from the sibling rule tools works unchanged here. Unlike `cmdb_datasource_staleness`, this table has **no `name` field at all** (not merely an ignored one) and no `sys_overrides` — the leanest of the four rule tables.

**`cmdb_class_info` is structurally different from the other five governance tables** — not a data-source conflict mechanism, but per-class settings, confirmed live via a full write/revert cycle (toggle `principal_class` on a real, obscure class, read back, revert — no silent-blank or truncation quirk found here, unlike the discovery_source-based tables). The course's "Basic Info" tab is a UI composite, not a single table: only `class`/`principal_class`/`managed_by_group`/`default_model`/`description` live on `cmdb_class_info` — Display Name, Extensible flag, Table Name, and Icon live on `sys_db_object`/`sys_documentation` instead, and are out of scope (editing a table's schema is a materially different, riskier operation than editing its class-level config, so this was a deliberate scope boundary, not an oversight). Coverage is partial: 458 of 700+ CMDB classes have a row (live count) — both `create_cmdb_class_info` and `update_cmdb_class_info` are needed, unlike a table with universal per-class coverage. The Technical-Service-Offering precedence rule from the course ("Managed By Group... configured through a technical service offering... take[s] precedence") was traced to two real business rules on `cmdb_class_info`: **"CSDM - Disable Managed By Group"** (confirmed live: `HTTP 403` when writing `managed_by_group` on `service_offering` or `cmdb_ci_query_based_service`, same error-body shape as the IRE Data Source Rule's uniqueness rejection, so `create_cmdb_class_info`/`update_cmdb_class_info` reuse the same `_extract_servicenow_error_detail` helper and proactively check the class name first) and **"CSDM - Synchronize Managed By Group"** (fires an event into `sn_csdm_tso_queue` on change — confirmed to exist, but its internals are platform-internal CSDM synchronization, not queried directly). "Technical Service Offering" was confirmed to be the `service_offering` table (from the business rule's own condition, `class == 'service_offering'`) — live query found **0 rows** (no Technical Service Offerings configured on the verification instance) and, importantly, **no class-level linkage field on `service_offering` at all**: the real CI-to-Offering association runs through Dynamic CI Groups, a separate mechanism tied to the still-open "Technology Management Offering / Dynamic-CI-Group-Builder" backlog item — so the skill can only check *whether* a Managed-By-Group-setting Offering exists at all, not *which* CIs of a given class it would actually override.

`cmdb_dynamic_reconciliation_definition` field names, and the exact 5 internal `rule_type` values (`first_reported`/`most_reported`/`last_reported`/`largest_value`/`smallest_value`), were confirmed live via `sys_dictionary`/`sys_choice` — not assumed from the course material, which names the 5 rule types but no table/field names (same pattern as Identification and Static Reconciliation Rules). Both `glide.identification_engine.multisource_enabled` and `..._multisource_cmdb_ci_enabled` were confirmed `true` on the verification instance, so Dynamic Rules were fully creatable/updatable live end-to-end — unlike the `discovery_source` situation on Static Rules, `rule_type` persisted correctly on the very first attempt (it's validated by Pydantic's closed `Literal` type before any request is even made, so there's no equivalent free-text/choice-list mismatch to discover). The numeric-only constraint for `largest_value`/`smallest_value` was verified both ways live: rejected for a non-numeric attribute (`cpu_name`, a String field) before any write, and accepted for a numeric one (`ram`, an Integer field).

**Code review findings, fixed:** a review pass after building the Dynamic Reconciliation Rule tools found two latent bugs in the Reconciliation Rule tooling, both fixed: (1) `_get_discovery_source_choices` cached an empty `sys_choice` response (e.g. from a transient error) as if it were the real choice list, since the cache check was `is not None` — a single bad response would have permanently blocked every future `discovery_source` validation for the life of the process; the check is now truthy-based, so an empty result is retried rather than trusted. (2) `list_cmdb_reconciliation_rules`/`list_cmdb_dynamic_reconciliation_rules`, when filtering by `attribute`, fetch up to 1000 rows unpaginated before filtering client-side (see below) — if a class genuinely has ≥1000 matching rows, matches past that cap were silently dropped with no signal; both tools now add an explicit warning to `message` when the cap is hit, naming which filters would narrow it. Both fixes have regression tests.

**`cmdb_multisource_data`'s column-to-attribute mapping, previously deferred, was found and confirmed live.** An earlier pass concluded this table's generic `col0`..`col54` schema couldn't be safely decoded: `cmdb_multisource_column_type_mapping` turned out to be a **generic type-to-type table** (e.g. "a CI field of type Choice is stored in a column of type String"), not a column-index-to-attribute mapping — confirmed by checking its two reference fields (`ci_column_type`/`multisource_column_type`), which both point at `sys_glide_object` (field *type* definitions), not real attributes. The actual mapping was found by reading ServiceNow's own out-of-box script include, `MultiSourceQueryProcessor` (`sys_script_include`, script body fetched live via the Table API), which references a table not previously known to this project: **`cmdb_multisource_column_metadata`** (`table` + `field` + `ms_table_field`, e.g. `cmdb_ci_computer`/`ram`/`"Col 36"`) — confirmed live with 134 rows across ~33 classes, no `field`-name collisions within any single class (a safe 1:1 reverse mapping). Critically, this table is **static, plugin-shipped configuration**, present and fully queryable regardless of whether any real Multisource data has ever been captured — unlike `cmdb_multisource_data` itself. The merge-across-hierarchy algorithm was copied directly from that script's `_getMultisourceColumnMappingByClass` function (not reimplemented from guesswork): walk from the target class up to `cmdb_ci`, and for each attribute name, the first (most specific, child-most) class that defines it wins — `_get_multisource_column_mapping_for_class` in `itom_tools.py` mirrors this exactly, reusing the same `parent_table` hierarchy walk as `list_cmdb_ci_tables`. A bug from the prior round was also fixed in passing: `list_cmdb_multisource_data` wasn't returning `discovery_source` at all, despite the field existing and being essential for any cross-source comparison.

**Residual limitation, more specific than "no data to check against":** unlike every other new CMDB table this project has written to (`cmdb_reconciliation_definition`, `cmdb_datasource_staleness`, `cmdb_ire_data_source_rule`, etc.), a direct Table API `POST` to `cmdb_multisource_data` is **ACL-blocked even for an admin user** (`403`, "ACL Exception Insert Failed due to security constraints") — confirmed live. This table can only be populated through the internal Discovery/Service Mapping/Import Multisource-capture pipeline, not manufactured as test data via REST. The decode and cross-source-conflict logic is therefore verified two ways instead of three: (1) live, end-to-end against the real `cmdb_multisource_column_metadata` table (`get_cmdb_multisource_column_mapping`, including a real class-hierarchy override case), and (2) thoroughly via mocked unit tests for the merge algorithm and conflict detection — but not via a live write-then-verify cycle against real `cmdb_multisource_data` rows, since none can be created outside the platform's own pipeline. `list_cmdb_multisource_data`/`list_cmdb_multisource_value_conflicts` will report "nothing to compare" (correctly) until real multi-source activity populates this table.

**The CI Class Manager "Recompute" button, previously assumed to be a scripted REST endpoint, is a plain table insert — found and confirmed live.** Searching `sys_ui_action`/`sys_ws_operation`/`sys_script_include` for "recompute" turned up nothing on-point (only Service Mapping's unrelated "Recompute Service Instance"); the real table, `cmdb_multisource_recomp_task` (extends `task`, has a `RECOMPnnnnnnn` number), was found by listing every table with "multisource" in its name via `sys_db_object`. Its own fields map directly onto the course text: `include_derived_classes` is the exact mechanism behind "focus on specific classes rather than higher up in the class hierarchy" (default `false` = exact class only), and `source_to_ignore` is the mechanism behind "a discovery source is found to be invalid". Two behaviors were confirmed live via a real test task (created against `cmdb_ci_appl_ora_conc`, a class confirmed empty on this instance, then deleted): (1) **no server-side validation at all** on `class_to_recompute` — an invented table name (`totally_not_a_real_table_xyz`) was accepted with `HTTP 201`, and `sys_script` confirmed 0 business rules on either `cmdb_multisource_recomp_task` or its child table, unlike every rule table earlier in this module — so `create_cmdb_multisource_recompute_task` validates `table` itself, proactively, with nothing to fall back on if it didn't. (2) **processing did not complete within the live test window** (~90 seconds): `complete_percentage` stayed empty and no `cmdb_multisource_recomp_task_ci` child rows appeared. The only externally visible processing job (`CMDB MultiSource Recompute Task Processor`, a `sysauto_script` whose own script comment reads *"Backup job to cover the case when job-chaining fails"*) runs only every 2 hours; the primary trigger executes inside `SNC.MultiSourceScriptableApi`, a Java API with no script-include source to read. This is stated as an honest limitation, not silently worked around: `get_cmdb_multisource_recompute_task` and the `cmdb-class-recompute` skill both say plainly that an empty/low `complete_percentage` shortly after triggering is expected, not a failure. The course's 100,000-CI limit could not be verified live either way (no class of that size exists on this instance, and manufacturing one to find out would be reckless) — `create_cmdb_multisource_recompute_task` estimates the candidate count via the Stats API and returns an advisory warning above that threshold, but does not block, since the platform's actual enforcement behavior (reject/cap/batch) is unconfirmed.

To customize the tools (e.g. add more fields to the summaries), modify `itom_tools.py` in `src/servicenow_mcp/tools`. Eight Claude Code skills orchestrate these tools: `cmdb-identification-rule` (`.claude/skills/cmdb-identification-rule/SKILL.md`) orchestrates `create_cmdb_identification_rule` and `simulate_cmdb_identification` with a conflict check; `cmdb-reconciliation-rule` (`.claude/skills/cmdb-reconciliation-rule/SKILL.md`) orchestrates the Static Reconciliation Rule tools with a priority-gap/flapping-risk check (and now also checks for a shadowing Dynamic Rule, any relevant Data Refresh Rule, and any relevant IRE Data Source Rule); `cmdb-dynamic-reconciliation-rule` (`.claude/skills/cmdb-dynamic-reconciliation-rule/SKILL.md`) orchestrates the Dynamic Reconciliation Rule tools with a Multisource-CMDB-enabled check, a conflict check, and a Static-rule precedence check; `cmdb-data-refresh-rule` (`.claude/skills/cmdb-data-refresh-rule/SKILL.md`) orchestrates the Data Refresh Rule tools with a check that the underlying Reconciliation Rule ladder actually exists, a conflict check, and a silent-source check via `list_cmdb_datasource_last_update`; `cmdb-ire-data-source-rule` (`.claude/skills/cmdb-ire-data-source-rule/SKILL.md`) orchestrates the IRE Data Source Rule tools with an existing-rule/Reconciliation-Rule-standing check and an explicitly indirect verification via `list_cmdb_datasource_last_update` (that table cannot show a blocked insert directly); `cmdb-multisource-audit` (`.claude/skills/cmdb-multisource-audit/SKILL.md`) is read-only — it orchestrates the CMDB 360 tools to find cross-source value conflicts and coverage gaps for a CI, routing into the Reconciliation Rule skills when a conflict has no active rule resolving it; `cmdb-class-manager-basics` (`.claude/skills/cmdb-class-manager-basics/SKILL.md`) orchestrates the Class Manager Basics tools with a Principal Class governance audit and an honest, necessarily-partial Managed By Group / Technical Service Offering precedence check (full per-CI applicability needs Dynamic CI Group evaluation, a separate not-yet-built backlog item); `cmdb-class-recompute` (`.claude/skills/cmdb-class-recompute/SKILL.md`) orchestrates the Multisource Recompute tools to reapply a changed rule to CIs that already exist, with a duplicate-task check, a scoped-not-hierarchical trigger honoring the course's 100,000-CI advisory limit, and an honest progress check (asynchronous, primary trigger not API-observable) followed by a `cmdb-multisource-audit` cross-check.
