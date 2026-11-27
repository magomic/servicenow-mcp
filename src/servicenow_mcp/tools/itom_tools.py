"""
ITOM tools for the ServiceNow MCP server.

This module provides tools for ServiceNow IT Operations Management (ITOM):
CMDB configuration items (cmdb_ci and its extending tables), Discovery
schedules, Discovery status, Discovery logs, and MID Servers. All tools are
read-only except ``post_cmdb_ci`` (updates a single CI by sys_id),
``create_cmdb_identification_rule`` / ``create_cmdb_reconciliation_rule``
/ ``create_cmdb_dynamic_reconciliation_rule`` / ``create_cmdb_data_refresh_rule``
/ ``create_cmdb_ire_data_source_rule`` / ``create_cmdb_class_info`` (create an
Identification Rule / Reconciliation Rule / Dynamic Reconciliation Rule /
Data Refresh Rule / IRE Data Source Rule / CMDB Class Manager Basic Info
row), and ``update_cmdb_reconciliation_rule`` /
``update_cmdb_dynamic_reconciliation_rule`` / ``update_cmdb_data_refresh_rule``
/ ``update_cmdb_ire_data_source_rule`` / ``update_cmdb_class_info`` (update a
single Reconciliation Rule / Dynamic Reconciliation Rule / Data Refresh Rule
/ IRE Data Source Rule / CMDB Class Manager Basic Info row by sys_id).
``simulate_cmdb_identification`` is the first tool in this module
that does not use the Table API — it wraps the Identification and
Reconciliation Engine's non-mutating simulate endpoint
(``/api/now/identifyreconcile/query``). Note that this endpoint's simulate
mode only ever reports identification attempts, never reconciliation
decisions (confirmed empirically), so reconciliation rules are verified
instead via ``list_cmdb_datasource_last_update``, a read-only log the
platform populates on real (non-simulated) writes. Dynamic Reconciliation
Rules (a data-driven alternative to source-priority Reconciliation Rules,
active only when Multisource CMDB is enabled) are verified similarly via
``list_cmdb_multisource_data``. That table's backing store
(``cmdb_multisource_data``) has a generic ``col0``..``col54`` column
layout, but ``get_cmdb_multisource_column_mapping`` decodes it into real
attribute names via ``cmdb_multisource_column_metadata`` (an out-of-box,
plugin-shipped mapping table, confirmed live and merged across the class
hierarchy the same way the platform's own ``MultiSourceQueryProcessor``
script does) — ``list_cmdb_multisource_data`` uses this automatically, and
``list_cmdb_multisource_value_conflicts`` builds on it to find attributes
where sources disagree for a given CI. Data Refresh Rules
(``cmdb_datasource_staleness``) add a tolerance window on top of a
Reconciliation Rule priority ladder — how long a higher-priority source's
silence is tolerated before lower-priority sources are let through — and are
verified the same way as Reconciliation Rules, via
``list_cmdb_datasource_last_update``. IRE Data Source Rules
(``cmdb_ire_data_source_rule``) block a source from *inserting* new CIs into
a class, a different concern from Reconciliation Rules (which only govern
*updates* to CIs that already exist) — this is the leanest of the four rule
tables, with no ``name``/``sys_overrides`` field at all. CMDB Class Manager
Basics (``cmdb_class_info``) are a different kind of setting entirely — not
data-source conflict resolution, but per-class governance config (Principal
Class, Managed By Group, default model, description); setting
``managed_by_group`` is hard-blocked by the platform on ``service_offering``
and ``cmdb_ci_query_based_service`` (confirmed live), which
``create_cmdb_class_info``/``update_cmdb_class_info`` check for proactively.
CMDB Multisource Recompute (``cmdb_multisource_recomp_task``, an action
trigger rather than a rule/config table — the same queue the CI Class
Manager's "Recompute" button writes to) applies the *current* rule set to
CIs that already exist, since a rule change alone only affects future
Discovery runs; ``create_cmdb_multisource_recompute_task`` is the trigger
(with a proactive table check the platform itself skips, and an advisory
— not enforced — warning above the course's documented 100,000-CI limit),
``list_cmdb_multisource_recompute_tasks``/``get_cmdb_multisource_recompute_task``
track it, since processing is asynchronous and its primary trigger runs
inside a Java API that isn't independently observable.
"""

import logging
from datetime import datetime, timedelta
from typing import Any, Dict, List, Literal, Optional

import requests
from servicenow_mcp.utils.http import request as http_request
from pydantic import BaseModel, Field

from servicenow_mcp.auth.auth_manager import AuthManager
from servicenow_mcp.utils.config import ServerConfig

logger = logging.getLogger(__name__)

# sys_dictionary internal_type display values that are safe for
# largest_value/smallest_value Dynamic Reconciliation Rules — confirmed live
# against real numeric CMDB fields (cmdb_ci_computer.ram -> Integer,
# .cpu_speed/.disk_space -> Decimal).
_NUMERIC_FIELD_TYPES = {"Integer", "Decimal", "Long", "Floating Point Number"}

_ITOM_FIXED_TABLES = {
    "cmdb_ci",
    "discovery_schedule",
    "discovery_status",
    "discovery_log",
    "ecc_agent",
}

# Field definitions rarely change during a running server process, so cache
# them per table instead of re-querying sys_dictionary on every lookup.
_TABLE_FIELDS_CACHE: Dict[str, List[Dict[str, Optional[str]]]] = {}

# cmdb_ci + its extending tables, discovered once via the sys_db_object
# hierarchy (the REST equivalent of the server-side TableUtils API) and
# cached for the lifetime of the process.
_CMDB_TABLES_CACHE: Optional[List[Dict[str, Optional[str]]]] = None

# Valid discovery_source values for cmdb_reconciliation_definition, cached
# for the lifetime of the process. Confirmed live: this field is typed plain
# String in sys_dictionary (no `reference`/`choice` internal_type), yet the
# platform silently clears it on write unless the value matches a choice
# list attached to a *different* field — cmdb_ci.discovery_source's sys_choice
# entries (name=cmdb_ci, element=discovery_source) — rather than raising a
# validation error. Confirmed empirically: "ServiceNow", "OpenView",
# "ServiceWatch", "ACC-Visibility", "AgentClientCollector", "Altiris" (all in
# that choice list) persist; plausible real-world names not in the list
# (e.g. "SCCM", "Service Mapping") get silently blanked.
_DISCOVERY_SOURCE_CHOICES_CACHE: Optional[List[str]] = None


def _display(value: Any) -> Optional[str]:
    """Extract the display value from a ServiceNow reference field."""
    if isinstance(value, dict):
        return value.get("display_value") or None
    return value or None


def _is_sys_id(value: str) -> bool:
    """Heuristic: ServiceNow sys_ids are 32-character lowercase hex strings."""
    return len(value) == 32 and all(c in "0123456789abcdef" for c in value)


def _get_discovery_source_choices(config: ServerConfig, auth_manager: AuthManager) -> List[str]:
    """
    Fetch (and cache) the valid discovery_source values, from cmdb_ci's
    attached choice list (sys_choice: name=cmdb_ci, element=discovery_source).

    See the module-level cache comment for why this specific, seemingly
    unrelated choice list is the actual validation source for
    cmdb_reconciliation_definition.discovery_source, confirmed empirically.
    """
    global _DISCOVERY_SOURCE_CHOICES_CACHE
    # Deliberately a truthy check, not `is not None`: an empty list is not
    # trustworthy cached data (a transient error or ACL issue returning 0
    # rows would otherwise be cached as if it were the real, permanent
    # choice list, permanently blocking every future discovery_source
    # validation for the life of the process) — retry instead of latching
    # onto a suspicious empty result.
    if _DISCOVERY_SOURCE_CHOICES_CACHE:
        return _DISCOVERY_SOURCE_CHOICES_CACHE

    response = http_request(auth_manager, "GET",
        f"{config.api_url}/table/sys_choice",
        params={
            "sysparm_query": "name=cmdb_ci^element=discovery_source^inactive=false^ORDERBYvalue",
            "sysparm_fields": "value",
            "sysparm_limit": 200,
        },
        headers=auth_manager.get_headers(),
        timeout=config.timeout,
    )
    response.raise_for_status()

    choices = [row["value"] for row in response.json().get("result", []) if row.get("value")]
    if choices:
        _DISCOVERY_SOURCE_CHOICES_CACHE = choices
    return choices


def _get_table_fields(
    config: ServerConfig, auth_manager: AuthManager, table: str
) -> List[Dict[str, Optional[str]]]:
    """
    Fetch (and cache) the active field definitions for a table via sys_dictionary.

    Args:
        config: Server configuration.
        auth_manager: Authentication manager.
        table: ServiceNow table name.

    Returns:
        List of ``{"field": element_name, "label": column_label, "type": internal_type}``.
    """
    if table in _TABLE_FIELDS_CACHE:
        return _TABLE_FIELDS_CACHE[table]

    url = f"{config.api_url}/table/sys_dictionary"
    response = http_request(auth_manager, "GET",
        url,
        params={
            "sysparm_query": f"name={table}^active=true^elementISNOTEMPTY^ORDERBYelement",
            "sysparm_fields": "element,column_label,internal_type",
            "sysparm_limit": 300,
            "sysparm_display_value": "true",
        },
        headers=auth_manager.get_headers(),
        timeout=config.timeout,
    )
    response.raise_for_status()

    fields = [
        {
            "field": row.get("element"),
            "label": row.get("column_label"),
            "type": _display(row.get("internal_type")),
        }
        for row in response.json().get("result", [])
    ]
    _TABLE_FIELDS_CACHE[table] = fields
    return fields


def _get_cmdb_ci_tables(
    config: ServerConfig, auth_manager: AuthManager
) -> List[Dict[str, Optional[str]]]:
    """
    Discover cmdb_ci and every table that (transitively) extends it.

    Walks the sys_db_object table hierarchy (the ``super_class`` chain)
    breadth-first, batching each level into a single request via an ``IN``
    query. This is the REST equivalent of the server-side
    ``TableUtils.getAllExtensions()`` API, which isn't reachable from a plain
    Table API client. Cached for the lifetime of the process.

    Returns:
        List of ``{"name": table_name, "label": table_label, "parent_table":
        parent_name_or_None}``, cmdb_ci first. ``parent_table`` lets callers
        walk ancestors/descendants client-side (e.g. to check whether a
        Reconciliation or Identification Rule on a parent/child class already
        covers the class in question) without any extra requests.
    """
    global _CMDB_TABLES_CACHE
    if _CMDB_TABLES_CACHE is not None:
        return _CMDB_TABLES_CACHE

    url = f"{config.api_url}/table/sys_db_object"
    headers = auth_manager.get_headers()

    def _fetch(query: str) -> List[Dict[str, Any]]:
        response = http_request(auth_manager, "GET",
            url,
            params={
                "sysparm_query": query,
                "sysparm_fields": "sys_id,name,label,super_class",
                "sysparm_limit": 1000,
            },
            headers=headers,
            timeout=config.timeout,
        )
        response.raise_for_status()
        return response.json().get("result", [])

    root = _fetch("name=cmdb_ci")
    if not root:
        _CMDB_TABLES_CACHE = [
            {"name": "cmdb_ci", "label": "Configuration Item", "parent_table": None}
        ]
        return _CMDB_TABLES_CACHE

    # Parents are always resolved (and added to this map) before their
    # children are fetched, since the BFS walks one super_class level at a
    # time — so the map is always populated by the time a child needs it.
    name_by_id = {root[0]["sys_id"]: root[0]["name"]}
    tables = [{"name": root[0]["name"], "label": root[0].get("label"), "parent_table": None}]
    seen_ids = {root[0]["sys_id"]}
    frontier = [root[0]["sys_id"]]

    # A level can have hundreds of sibling classes (cmdb_ci's direct children
    # alone), so a single IN-query would blow the URL length limit — chunk it.
    chunk_size = 40

    while frontier:
        children: List[Dict[str, Any]] = []
        for i in range(0, len(frontier), chunk_size):
            chunk = frontier[i : i + chunk_size]
            children.extend(_fetch(f"super_classIN{','.join(chunk)}"))

        frontier = []
        for child in children:
            if child["sys_id"] in seen_ids:
                continue
            seen_ids.add(child["sys_id"])
            name_by_id[child["sys_id"]] = child["name"]
            parent_id = child.get("super_class")
            parent_id = parent_id.get("value") if isinstance(parent_id, dict) else parent_id
            tables.append(
                {
                    "name": child["name"],
                    "label": child.get("label"),
                    "parent_table": name_by_id.get(parent_id),
                }
            )
            frontier.append(child["sys_id"])

    tables.sort(key=lambda t: t["name"])
    _CMDB_TABLES_CACHE = tables
    return tables


def _validate_cmdb_table(
    config: ServerConfig, auth_manager: AuthManager, table: str
) -> Optional[str]:
    """Return an error message if `table` isn't cmdb_ci or an extending table, else None."""
    if table == "cmdb_ci":
        return None

    try:
        valid_tables = {t["name"] for t in _get_cmdb_ci_tables(config, auth_manager)}
    except requests.RequestException as e:
        logger.error(f"Failed to validate CMDB table '{table}': {e}")
        return f"Failed to validate table '{table}': {str(e)}"

    if table not in valid_tables:
        return (
            f"Unknown or non-CMDB table '{table}'. Call list_cmdb_ci_tables() to see "
            "valid values (cmdb_ci and its extending tables)."
        )
    return None


class ListCmdbCiTablesParams(BaseModel):
    """Parameters for listing cmdb_ci and its extending tables (none needed)."""


def list_cmdb_ci_tables(
    config: ServerConfig,
    auth_manager: AuthManager,
    params: ListCmdbCiTablesParams,
) -> Dict[str, Any]:
    """
    List cmdb_ci and every table that extends it.

    Args:
        config: Server configuration.
        auth_manager: Authentication manager.
        params: No parameters needed.

    Returns:
        Dictionary with the list of CMDB tables.
    """
    try:
        tables = _get_cmdb_ci_tables(config, auth_manager)
    except requests.RequestException as e:
        logger.error(f"Failed to list CMDB tables: {e}")
        return {
            "success": False,
            "message": f"Failed to list CMDB tables: {str(e)}",
            "tables": [],
        }

    return {
        "success": True,
        "message": f"Found {len(tables)} CMDB tables (cmdb_ci + extending tables)",
        "tables": tables,
    }


class ListItomTableFieldsParams(BaseModel):
    """Parameters for listing the available fields on an ITOM table."""

    table: str = Field(
        ...,
        description=(
            "Which table to describe: cmdb_ci, discovery_schedule, discovery_status, "
            "discovery_log, ecc_agent, or any CMDB table from list_cmdb_ci_tables()."
        ),
    )


def list_itom_table_fields(
    config: ServerConfig,
    auth_manager: AuthManager,
    params: ListItomTableFieldsParams,
) -> Dict[str, Any]:
    """
    List the active fields defined on an ITOM or CMDB table (via sys_dictionary).

    Results are cached per table for the lifetime of the server process. Use
    this to discover valid values for the ``field`` parameter of the ``get_*``
    lookup tools (e.g. ``get_cmdb_ci``) and the ``fields`` parameter of
    ``post_cmdb_ci``.

    Args:
        config: Server configuration.
        auth_manager: Authentication manager.
        params: Parameters identifying the table.

    Returns:
        Dictionary with the list of fields.
    """
    if params.table not in _ITOM_FIXED_TABLES:
        error = _validate_cmdb_table(config, auth_manager, params.table)
        if error:
            return {"success": False, "message": error, "table": params.table, "fields": []}

    try:
        fields = _get_table_fields(config, auth_manager, params.table)
    except requests.RequestException as e:
        logger.error(f"Failed to fetch fields for table {params.table}: {e}")
        return {
            "success": False,
            "message": f"Failed to fetch fields for {params.table}: {str(e)}",
            "table": params.table,
            "fields": [],
        }

    return {
        "success": True,
        "message": f"Found {len(fields)} fields on {params.table}",
        "table": params.table,
        "fields": fields,
    }


def _resolve_record(
    config: ServerConfig,
    auth_manager: AuthManager,
    table: str,
    identifier: str,
    match_fields: List[str],
) -> Optional[Dict[str, Any]]:
    """
    Fetch a single record from a table by sys_id or by one of several fields.

    Args:
        config: Server configuration.
        auth_manager: Authentication manager.
        table: ServiceNow table name.
        identifier: sys_id, or exact value to match against ``match_fields``.
        match_fields: Fields to try (in order, combined with OR) when
            ``identifier`` is not a sys_id, e.g. ``["name", "serial_number"]``.

    Returns:
        The raw record dict, or None if not found.
    """
    if _is_sys_id(identifier):
        url = f"{config.api_url}/table/{table}/{identifier}"
        response = http_request(auth_manager, "GET",
            url,
            params={"sysparm_display_value": "true", "sysparm_exclude_reference_link": "true"},
            headers=auth_manager.get_headers(),
            timeout=config.timeout,
        )
        if response.status_code == 404:
            return None
        response.raise_for_status()
        return response.json().get("result")

    url = f"{config.api_url}/table/{table}"
    response = http_request(auth_manager, "GET",
        url,
        params={
            "sysparm_query": "^OR".join(f"{field}={identifier}" for field in match_fields),
            "sysparm_limit": 1,
            "sysparm_display_value": "true",
            "sysparm_exclude_reference_link": "true",
        },
        headers=auth_manager.get_headers(),
        timeout=config.timeout,
    )
    response.raise_for_status()
    result = response.json().get("result", [])
    return result[0] if result else None


# ---------------------------------------------------------------------------
# CMDB Configuration Items (cmdb_ci and its extending tables)
# ---------------------------------------------------------------------------


class ListCmdbCisParams(BaseModel):
    """Parameters for listing/searching CMDB configuration items."""

    limit: int = Field(10, description="Maximum number of CIs to return")
    offset: int = Field(0, description="Offset for pagination")
    name: Optional[str] = Field(None, description="Filter by CI name (partial match)")
    sys_class_name: Optional[str] = Field(
        None, description="Filter by CI class, e.g. cmdb_ci_server (exact match)"
    )
    operational_status: Optional[str] = Field(None, description="Filter by operational status")
    ip_address: Optional[str] = Field(None, description="Filter by IP address")
    serial_number: Optional[str] = Field(None, description="Filter by serial number (partial match)")
    query: Optional[str] = Field(
        None, description="Free-text search across name and short description"
    )


class GetCmdbCiParams(BaseModel):
    """Parameters for fetching a single CMDB configuration item."""

    ci_id: str = Field(..., description="CI sys_id, or the value to look up in `field`")
    field: Optional[str] = Field(
        None,
        description=(
            "Which field to match ci_id against exactly, e.g. 'ip_address', "
            "'correlation_id', 'asset_tag', 'fqdn'. Call list_itom_table_fields to see "
            "valid field names for the target table. If omitted, matches against name "
            "or serial_number."
        ),
    )
    table: Optional[str] = Field(
        None,
        description=(
            "Which CMDB table to query, e.g. 'cmdb_ci_server' to get a Server CI's "
            "extended fields. Must be cmdb_ci or one of its extending tables — call "
            "list_cmdb_ci_tables() to see valid values. Defaults to 'cmdb_ci' (base "
            "table) if omitted."
        ),
    )


# Raw ServiceNow field names already surfaced by _cmdb_ci_summary()/get_cmdb_ci()'s
# curated output, used to detect which extra fields a CMDB subtype table adds.
_CMDB_CI_KNOWN_FIELDS = {
    "sys_id",
    "name",
    "sys_class_name",
    "operational_status",
    "install_status",
    "ip_address",
    "location",
    "manufacturer",
    "model_id",
    "serial_number",
    "asset_tag",
    "short_description",
    "support_group",
    "managed_by",
    "sys_created_on",
    "sys_updated_on",
    "mac_address",
    "fqdn",
    "dns_domain",
    "category",
    "subcategory",
    "discovery_source",
    "first_discovered",
    "last_discovered",
    "environment",
    "correlation_id",
    "comments",
    "owned_by",
    "business_unit",
    "department",
    "company",
    "life_cycle_stage",
    "life_cycle_stage_status",
    "vendor",
    "warranty_expiration",
    "install_date",
    "sys_created_by",
    "sys_updated_by",
}


def _cmdb_ci_summary(item: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "sys_id": item.get("sys_id"),
        "name": item.get("name"),
        "sys_class_name": item.get("sys_class_name"),
        "operational_status": item.get("operational_status"),
        "install_status": item.get("install_status"),
        "ip_address": item.get("ip_address"),
        "location": _display(item.get("location")),
        "manufacturer": _display(item.get("manufacturer")),
        "model_id": _display(item.get("model_id")),
        "serial_number": item.get("serial_number"),
        "asset_tag": item.get("asset_tag"),
        "short_description": item.get("short_description"),
        "support_group": _display(item.get("support_group")),
        "managed_by": _display(item.get("managed_by")),
        "created_on": item.get("sys_created_on"),
        "updated_on": item.get("sys_updated_on"),
    }


def list_cmdb_cis(
    config: ServerConfig,
    auth_manager: AuthManager,
    params: ListCmdbCisParams,
) -> Dict[str, Any]:
    """
    List/search configuration items in the CMDB base table (cmdb_ci).

    Args:
        config: Server configuration.
        auth_manager: Authentication manager.
        params: Parameters for listing CIs.

    Returns:
        Dictionary with a list of matching CIs.
    """
    api_url = f"{config.api_url}/table/cmdb_ci"

    query_params = {
        "sysparm_limit": params.limit,
        "sysparm_offset": params.offset,
        "sysparm_display_value": "true",
        "sysparm_exclude_reference_link": "true",
    }

    filters = []
    if params.name:
        filters.append(f"nameLIKE{params.name}")
    if params.sys_class_name:
        filters.append(f"sys_class_name={params.sys_class_name}")
    if params.operational_status:
        filters.append(f"operational_status={params.operational_status}")
    if params.ip_address:
        filters.append(f"ip_address={params.ip_address}")
    if params.serial_number:
        filters.append(f"serial_numberLIKE{params.serial_number}")
    if params.query:
        filters.append(f"nameLIKE{params.query}^ORshort_descriptionLIKE{params.query}")

    if filters:
        query_params["sysparm_query"] = "^".join(filters)

    try:
        response = http_request(auth_manager, "GET",
            api_url,
            params=query_params,
            headers=auth_manager.get_headers(),
            timeout=config.timeout,
        )
        response.raise_for_status()

        cis = [_cmdb_ci_summary(item) for item in response.json().get("result", [])]

        return {
            "success": True,
            "message": f"Found {len(cis)} configuration items",
            "configuration_items": cis,
        }

    except requests.RequestException as e:
        logger.error(f"Failed to list CMDB CIs: {e}")
        return {
            "success": False,
            "message": f"Failed to list CMDB CIs: {str(e)}",
            "configuration_items": [],
        }


def get_cmdb_ci(
    config: ServerConfig,
    auth_manager: AuthManager,
    params: GetCmdbCiParams,
) -> Dict[str, Any]:
    """
    Fetch a single configuration item from cmdb_ci or one of its extending tables.

    Args:
        config: Server configuration.
        auth_manager: Authentication manager.
        params: Parameters identifying the CI.

    Returns:
        Dictionary with the CI details.
    """
    table = params.table or "cmdb_ci"

    table_error = _validate_cmdb_table(config, auth_manager, table)
    if table_error:
        return {"success": False, "message": table_error}

    match_fields = ["name", "serial_number"]

    if params.field and not _is_sys_id(params.ci_id):
        try:
            valid_fields = {f["field"] for f in _get_table_fields(config, auth_manager, table)}
        except requests.RequestException as e:
            logger.error(f"Failed to validate field for CMDB CI lookup: {e}")
            return {
                "success": False,
                "message": f"Failed to validate field '{params.field}': {str(e)}",
            }

        if params.field not in valid_fields:
            return {
                "success": False,
                "message": (
                    f"Unknown field '{params.field}' on {table}. Call "
                    f"list_itom_table_fields(table='{table}') to see valid field names."
                ),
            }
        match_fields = [params.field]

    try:
        item = _resolve_record(config, auth_manager, table, params.ci_id, match_fields)
    except requests.RequestException as e:
        logger.error(f"Failed to fetch CMDB CI: {e}")
        return {"success": False, "message": f"Failed to fetch CMDB CI: {str(e)}"}

    if not item:
        return {
            "success": False,
            "message": f"Configuration item not found: {params.ci_id} (table: {table})",
        }

    ci = _cmdb_ci_summary(item)
    ci.update(
        {
            "mac_address": item.get("mac_address"),
            "fqdn": item.get("fqdn"),
            "dns_domain": item.get("dns_domain"),
            "category": item.get("category"),
            "subcategory": item.get("subcategory"),
            "discovery_source": _display(item.get("discovery_source")),
            "first_discovered": item.get("first_discovered"),
            "last_discovered": item.get("last_discovered"),
            "environment": _display(item.get("environment")),
            "correlation_id": item.get("correlation_id"),
            "comments": item.get("comments"),
            "owned_by": _display(item.get("owned_by")),
            "business_unit": _display(item.get("business_unit")),
            "department": _display(item.get("department")),
            "company": _display(item.get("company")),
            "life_cycle_stage": _display(item.get("life_cycle_stage")),
            "life_cycle_stage_status": _display(item.get("life_cycle_stage_status")),
            "vendor": _display(item.get("vendor")),
            "warranty_expiration": item.get("warranty_expiration"),
            "install_date": item.get("install_date"),
            "created_by": item.get("sys_created_by"),
            "updated_by": item.get("sys_updated_by"),
        }
    )

    if table != "cmdb_ci":
        ci["queried_table"] = table
        additional_fields = {
            key: _display(value)
            for key, value in item.items()
            if key not in _CMDB_CI_KNOWN_FIELDS and not key.startswith("sys_")
        }
        if additional_fields:
            ci["additional_fields"] = additional_fields

    return {
        "success": True,
        "message": f"Configuration item {ci.get('name')} found",
        "configuration_item": ci,
    }


class PostCmdbCiParams(BaseModel):
    """Parameters for updating a single CMDB configuration item by sys_id."""

    sys_id: str = Field(..., description="sys_id of the CI to update (exact match only)")
    fields: Dict[str, Any] = Field(
        ...,
        description=(
            "Field name -> new value pairs to set, e.g. "
            '{"operational_status": "2", "comments": "Decommissioned"}. Call '
            "list_itom_table_fields to see valid field names for the target table."
        ),
    )
    table: Optional[str] = Field(
        None,
        description=(
            "Which CMDB table the record lives on, e.g. 'cmdb_ci_server' to set "
            "server-specific fields. Must be cmdb_ci or one of its extending tables — "
            "call list_cmdb_ci_tables() to see valid values. Defaults to 'cmdb_ci'."
        ),
    )


def post_cmdb_ci(
    config: ServerConfig,
    auth_manager: AuthManager,
    params: PostCmdbCiParams,
) -> Dict[str, Any]:
    """
    Update a single configuration item, identified by its exact sys_id.

    Unlike get_cmdb_ci, this never resolves by name or serial number — only
    an exact sys_id is accepted, so a write can never land on the wrong
    record via a fuzzy/ambiguous match. System fields (sys_id itself and any
    sys_* field) cannot be set through this tool.

    Args:
        config: Server configuration.
        auth_manager: Authentication manager.
        params: Parameters identifying the CI and the fields to update.

    Returns:
        Dictionary with the result of the update.
    """
    if not _is_sys_id(params.sys_id):
        return {
            "success": False,
            "message": (
                f"'{params.sys_id}' is not a valid sys_id (32-character hex). "
                "post_cmdb_ci only updates records by exact sys_id."
            ),
        }

    if not params.fields:
        return {"success": False, "message": "No fields provided to update."}

    protected = {
        key for key in params.fields if key == "sys_id" or key.startswith("sys_")
    }
    if protected:
        return {
            "success": False,
            "message": f"Cannot update protected field(s): {', '.join(sorted(protected))}.",
        }

    table = params.table or "cmdb_ci"

    table_error = _validate_cmdb_table(config, auth_manager, table)
    if table_error:
        return {"success": False, "message": table_error}

    try:
        valid_fields = {f["field"] for f in _get_table_fields(config, auth_manager, table)}
    except requests.RequestException as e:
        logger.error(f"Failed to validate fields for CMDB CI update: {e}")
        return {"success": False, "message": f"Failed to validate fields: {str(e)}"}

    unknown_fields = set(params.fields) - valid_fields
    if unknown_fields:
        return {
            "success": False,
            "message": (
                f"Unknown field(s) on {table}: {', '.join(sorted(unknown_fields))}. Call "
                f"list_itom_table_fields(table='{table}') to see valid field names."
            ),
        }

    api_url = f"{config.api_url}/table/{table}/{params.sys_id}"

    try:
        response = http_request(auth_manager, "PUT",
            api_url,
            json=params.fields,
            headers=auth_manager.get_headers(),
            timeout=config.timeout,
        )
        if response.status_code == 404:
            return {
                "success": False,
                "message": f"Configuration item not found: {params.sys_id} (table: {table})",
            }
        response.raise_for_status()

        result = response.json().get("result", {})

        return {
            "success": True,
            "message": f"Configuration item {result.get('name', params.sys_id)} updated successfully",
            "configuration_item": {
                "sys_id": result.get("sys_id"),
                "name": result.get("name"),
                "updated_fields": sorted(params.fields.keys()),
                "updated_on": result.get("sys_updated_on"),
            },
        }

    except requests.RequestException as e:
        logger.error(f"Failed to update CMDB CI: {e}")
        return {"success": False, "message": f"Failed to update CMDB CI: {str(e)}"}


# ---------------------------------------------------------------------------
# CMDB Identification Rules (cmdb_identifier / cmdb_identifier_entry)
# ---------------------------------------------------------------------------


class IdentifierEntryParams(BaseModel):
    """A single Identifier Entry within an Identification Rule."""

    attributes: List[str] = Field(
        ...,
        min_length=1,
        description=(
            "Criterion attribute field names, e.g. ['serial_number', 'serial_number_type']. "
            "Must be unique and stable over the CI's lifetime (e.g. avoid 'name' alone)."
        ),
    )
    order: int = Field(100, description="Priority: lower values are attempted first")
    allow_null_attribute: bool = Field(
        False,
        description="If true, a match is attempted even when some criterion attributes are empty",
    )
    search_table: Optional[str] = Field(
        None,
        description=(
            "Table these attributes are matched on, if different from the rule's target "
            "table (e.g. a Hardware Rule entry matching serial_number on cmdb_serial_number "
            "instead of the CI's own table). Defaults to the rule's table."
        ),
    )
    condition: Optional[str] = Field(
        None, description="Optional encoded query restricting when this entry applies"
    )
    active: bool = Field(True, description="Whether this entry is active")


class CreateCmdbIdentificationRuleParams(BaseModel):
    """Parameters for creating a CMDB Identification Rule."""

    table: str = Field(
        ...,
        description=(
            "Target CMDB class this rule identifies, e.g. 'cmdb_ci_linux_server'. Must be "
            "cmdb_ci or one of its extending tables — call list_cmdb_ci_tables() to see "
            "valid values."
        ),
    )
    entries: List[IdentifierEntryParams] = Field(
        ..., min_length=1, description="Ordered Identifier Entries (at least one required)"
    )
    independent: bool = Field(
        True,
        description=(
            "Whether CIs of this class are identified independently (true) or depend on a "
            "related/host CI (false), e.g. a Tomcat instance identified via its host server."
        ),
    )
    name: Optional[str] = Field(None, description="Rule name; defaults to '<table> Rule'")
    description: Optional[str] = Field(None, description="Optional description")
    active: bool = Field(True, description="Whether the rule is active")


def create_cmdb_identification_rule(
    config: ServerConfig,
    auth_manager: AuthManager,
    params: CreateCmdbIdentificationRuleParams,
) -> Dict[str, Any]:
    """
    Create a CMDB Identification Rule (cmdb_identifier) with its Identifier
    Entries (cmdb_identifier_entry).

    Each entry's criterion attributes are validated against the real field
    list of the table they're matched on before anything is written. If any
    entry fails to write after the rule itself was created, the partially
    created rule is deleted so no inert/incomplete rule is left behind.

    Args:
        config: Server configuration.
        auth_manager: Authentication manager.
        params: Parameters describing the rule and its entries.

    Returns:
        Dictionary with the created rule and its entries.
    """
    table_error = _validate_cmdb_table(config, auth_manager, params.table)
    if table_error:
        return {"success": False, "message": table_error}

    for entry in params.entries:
        search_table = entry.search_table or params.table
        entry_table_error = _validate_cmdb_table(config, auth_manager, search_table)
        if entry_table_error:
            return {"success": False, "message": entry_table_error}

        try:
            valid_fields = {f["field"] for f in _get_table_fields(config, auth_manager, search_table)}
        except requests.RequestException as e:
            logger.error(f"Failed to validate identifier entry attributes: {e}")
            return {"success": False, "message": f"Failed to validate attributes: {str(e)}"}

        unknown = set(entry.attributes) - valid_fields
        if unknown:
            return {
                "success": False,
                "message": (
                    f"Unknown attribute(s) on {search_table}: {', '.join(sorted(unknown))}. "
                    f"Call list_itom_table_fields(table='{search_table}') to see valid field names."
                ),
            }

    headers = auth_manager.get_headers()
    rule_name = params.name or f"{params.table} Rule"

    try:
        rule_response = http_request(auth_manager, "POST",
            f"{config.api_url}/table/cmdb_identifier",
            json={
                "name": rule_name,
                "applies_to": params.table,
                "independent": str(params.independent).lower(),
                "description": params.description or "",
                "active": str(params.active).lower(),
            },
            headers=headers,
            timeout=config.timeout,
        )
        rule_response.raise_for_status()
    except requests.RequestException as e:
        logger.error(f"Failed to create Identification Rule: {e}")
        return {"success": False, "message": f"Failed to create Identification Rule: {str(e)}"}

    rule = rule_response.json().get("result", {})
    rule_sys_id = rule.get("sys_id")

    created_entries: List[Dict[str, Any]] = []
    for entry in params.entries:
        search_table = entry.search_table or params.table
        try:
            entry_response = http_request(auth_manager, "POST",
                f"{config.api_url}/table/cmdb_identifier_entry",
                json={
                    "identifier": rule_sys_id,
                    "table": search_table,
                    "attributes": ",".join(entry.attributes),
                    "order": entry.order,
                    "allow_null_attribute": str(entry.allow_null_attribute).lower(),
                    "condition": entry.condition or "",
                    "active": str(entry.active).lower(),
                },
                headers=headers,
                timeout=config.timeout,
            )
            entry_response.raise_for_status()
            created_entries.append(entry_response.json().get("result", {}))
        except requests.RequestException as e:
            logger.error(f"Failed to create Identifier Entry, rolling back rule {rule_sys_id}: {e}")
            try:
                http_request(auth_manager, "DELETE",
                    f"{config.api_url}/table/cmdb_identifier/{rule_sys_id}",
                    headers=headers,
                    timeout=config.timeout,
                )
            except requests.RequestException:
                logger.error(f"Failed to roll back partially created rule {rule_sys_id}")
            return {
                "success": False,
                "message": f"Failed to create Identifier Entry, rule rolled back: {str(e)}",
            }

    return {
        "success": True,
        "message": f"Identification Rule '{rule_name}' created with {len(created_entries)} entries",
        "identification_rule": {
            "sys_id": rule_sys_id,
            "name": rule.get("name"),
            "applies_to": rule.get("applies_to"),
            "independent": rule.get("independent"),
            "active": rule.get("active"),
            "entries": [
                {
                    "sys_id": e.get("sys_id"),
                    "table": e.get("table"),
                    "attributes": e.get("attributes"),
                    "order": e.get("order"),
                    "allow_null_attribute": e.get("allow_null_attribute"),
                }
                for e in created_entries
            ],
        },
    }


# ---------------------------------------------------------------------------
# CMDB Identification Simulation (Identification and Reconciliation Engine)
# ---------------------------------------------------------------------------


class SimulateCmdbIdentificationParams(BaseModel):
    """Parameters for simulating CI identification without committing anything."""

    class_name: str = Field(
        ...,
        description=(
            "CMDB class to simulate identification against, e.g. 'cmdb_ci_linux_server'. "
            "Must be cmdb_ci or one of its extending tables."
        ),
    )
    values: Dict[str, Any] = Field(
        ...,
        description=(
            "Candidate attribute values to run through identification, e.g. "
            "{'name': 'web01', 'serial_number': 'ABC123'}."
        ),
    )
    source_name: Optional[str] = Field(
        None, description="Optional source name for traceability (sys_object_source_info); nothing is committed either way"
    )
    source_native_key: Optional[str] = Field(
        None, description="Optional source native key for traceability (sys_object_source_info)"
    )


def simulate_cmdb_identification(
    config: ServerConfig,
    auth_manager: AuthManager,
    params: SimulateCmdbIdentificationParams,
) -> Dict[str, Any]:
    """
    Simulate CMDB identification for a candidate set of attribute values,
    without inserting or updating anything.

    Wraps the Identification and Reconciliation Engine's non-mutating
    simulate endpoint (``POST /api/now/identifyreconcile/query``) — unlike
    every other function in this module, this does not use the Table API.
    Requires the ``itil`` or ``asset`` role on the authenticated user.

    Args:
        config: Server configuration.
        auth_manager: Authentication manager.
        params: The candidate class and attribute values to test.

    Returns:
        Dictionary with the predicted operation and identification attempts.
    """
    table_error = _validate_cmdb_table(config, auth_manager, params.class_name)
    if table_error:
        return {"success": False, "message": table_error}

    item: Dict[str, Any] = {"className": params.class_name, "values": params.values}
    if params.source_name or params.source_native_key:
        item["sys_object_source_info"] = {
            "source_name": params.source_name,
            "source_native_key": params.source_native_key,
        }

    url = f"{config.api_url}/identifyreconcile/query"
    try:
        response = http_request(auth_manager, "POST",
            url,
            json={"items": [item]},
            headers={**auth_manager.get_headers(), "Content-Type": "application/json"},
            timeout=config.timeout,
        )
        if response.status_code == 401:
            return {
                "success": False,
                "message": (
                    "Not authorized to simulate identification (401). Requires the 'itil' "
                    "or 'asset' role on the authenticated user."
                ),
            }
        response.raise_for_status()
    except requests.RequestException as e:
        logger.error(f"Failed to simulate CMDB identification: {e}")
        return {"success": False, "message": f"Failed to simulate CMDB identification: {str(e)}"}

    result = response.json().get("result", {})
    items = result.get("items", [])
    simulated = items[0] if items else {}

    return {
        "success": True,
        "message": f"Simulated identification for {params.class_name}: "
        f"{simulated.get('operation', 'UNKNOWN')}",
        "simulation": {
            "class_name": params.class_name,
            "operation": simulated.get("operation"),
            "identification_attempts": simulated.get("identificationAttempts", []),
            "error_count": simulated.get("errorCount", 0),
            "warning_count": simulated.get("warningCount", 0),
            "has_error": result.get("hasError", False),
            "has_warning": result.get("hasWarning", False),
        },
    }


# ---------------------------------------------------------------------------
# CMDB Reconciliation Rules (cmdb_reconciliation_definition)
# ---------------------------------------------------------------------------
#
# Unlike cmdb_identifier/cmdb_identifier_entry, this is a single flat table:
# every row already carries applies_to (class) + attributes + discovery_source
# + priority. A "rule" here is a conceptual grouping of rows sharing the same
# applies_to + attributes, one row per data source, together forming that
# class+attribute's priority ladder across sources. There is no simulate
# tool for this feature: a live spike against /api/now/identifyreconcile/query
# (the same endpoint simulate_cmdb_identification wraps) confirmed its
# simulate mode only ever reports identification attempts, never
# reconciliation decisions, even for a clean, unambiguous INSERT case with an
# explicit source_name — reconciliation is verified instead via
# list_cmdb_datasource_last_update below, a log the platform populates on
# real (non-simulated) writes.


class ListCmdbReconciliationRulesParams(BaseModel):
    """Parameters for listing/searching CMDB Reconciliation Rules."""

    table: Optional[str] = Field(
        None,
        description=(
            "Filter by applies_to (CMDB class), e.g. 'cmdb_ci_linux_server'. Must be "
            "cmdb_ci or one of its extending tables if provided."
        ),
    )
    attribute: Optional[str] = Field(
        None,
        description=(
            "Filter to rules governing this attribute, e.g. 'ram'. Matches both "
            "attribute-specific rows (this attribute is in their attributes list) and "
            "whole-class rows (empty attributes list, which apply to every attribute of "
            "the class unless a more specific rule overrides them)."
        ),
    )
    discovery_source: Optional[str] = Field(
        None,
        description="Filter by exact discovery_source string (free text, not a choice list)",
    )
    active: Optional[bool] = Field(None, description="Filter by active status")
    limit: int = Field(50, description="Maximum number of rules to return")
    offset: int = Field(0, description="Offset for pagination")


def _reconciliation_rule_summary(item: Dict[str, Any]) -> Dict[str, Any]:
    attributes = [a for a in (item.get("attributes") or "").split(",") if a]
    null_update = [a for a in (item.get("null_update") or "").split(",") if a]
    return {
        "sys_id": item.get("sys_id"),
        "name": item.get("name"),
        "applies_to": item.get("applies_to"),
        "attributes": attributes,
        "scope": "whole_class" if not attributes else "attribute_specific",
        "discovery_source": item.get("discovery_source"),
        "priority": item.get("priority"),
        "active": item.get("active") == "true",
        "condition": item.get("condition"),
        "null_update": null_update,
        "sys_overrides": _display(item.get("sys_overrides")),
        "created_on": item.get("sys_created_on"),
        "updated_on": item.get("sys_updated_on"),
    }


def list_cmdb_reconciliation_rules(
    config: ServerConfig,
    auth_manager: AuthManager,
    params: ListCmdbReconciliationRulesParams,
) -> Dict[str, Any]:
    """
    List/search CMDB Reconciliation Rules (cmdb_reconciliation_definition).

    Use this to check existing coverage (or gaps) for a class+attribute
    before creating or modifying a rule — e.g. to spot two active rows for
    the same discovery_source (a duplicate), two active rows sharing the
    same priority (an ambiguous tie), or a whole-class row that a more
    specific attribute row would override.

    Args:
        config: Server configuration.
        auth_manager: Authentication manager.
        params: Parameters for listing rules.

    Returns:
        Dictionary with a list of matching Reconciliation Rules.
    """
    if params.table:
        table_error = _validate_cmdb_table(config, auth_manager, params.table)
        if table_error:
            return {"success": False, "message": table_error, "reconciliation_rules": []}

    api_url = f"{config.api_url}/table/cmdb_reconciliation_definition"

    filters = []
    if params.table:
        filters.append(f"applies_to={params.table}")
    if params.discovery_source:
        filters.append(f"discovery_source={params.discovery_source}")
    if params.active is not None:
        filters.append(f"active={str(params.active).lower()}")
    filters.append("ORDERBYpriority")

    query_params: Dict[str, Any] = {
        "sysparm_query": "^".join(filters),
        "sysparm_display_value": "true",
        "sysparm_exclude_reference_link": "true",
    }
    # `attribute` is a comma-separated Field List, so it can't be filtered
    # server-side with LIKE without false positives (e.g. 'ram' matching
    # 'dram_size') — fetch the class/source/active-filtered set unpaginated
    # and filter+paginate client-side instead whenever it's requested.
    if params.attribute:
        query_params["sysparm_limit"] = 1000
    else:
        query_params["sysparm_limit"] = params.limit
        query_params["sysparm_offset"] = params.offset

    try:
        response = http_request(auth_manager, "GET",
            api_url,
            params=query_params,
            headers=auth_manager.get_headers(),
            timeout=config.timeout,
        )
        response.raise_for_status()
        rows = response.json().get("result", [])
    except requests.RequestException as e:
        logger.error(f"Failed to list CMDB Reconciliation Rules: {e}")
        return {
            "success": False,
            "message": f"Failed to list CMDB Reconciliation Rules: {str(e)}",
            "reconciliation_rules": [],
        }

    rules = [_reconciliation_rule_summary(row) for row in rows]
    truncated = params.attribute and len(rows) >= 1000

    if params.attribute:
        rules = [r for r in rules if not r["attributes"] or params.attribute in r["attributes"]]
        rules = rules[params.offset : params.offset + params.limit]

    message = f"Found {len(rules)} Reconciliation Rules"
    if truncated:
        message += (
            " (warning: the underlying fetch hit its 1000-row cap before attribute-filtering — "
            "narrow with `table` and/or `discovery_source` to rule out missed matches)"
        )

    return {
        "success": True,
        "message": message,
        "reconciliation_rules": rules,
    }


class ReconciliationEntryParams(BaseModel):
    """A single Reconciliation Rule row: one data source's priority for a class+attribute(s)."""

    discovery_source: str = Field(
        ...,
        description=(
            "Registered discovery source name, e.g. 'ServiceNow', 'OpenView', 'Altiris', "
            "'ServiceWatch', 'AgentClientCollector'. Despite being a plain String field in "
            "sys_dictionary (not a reference/choice type), it is validated against cmdb_ci's "
            "discovery_source choice list (sys_choice) before writing — confirmed empirically "
            "(the schema alone doesn't show this). A value outside that list is rejected up "
            "front with the valid list, rather than silently creating a rule with a blank source."
        ),
    )
    priority: int = Field(
        100,
        description=(
            "Priority within this class+attribute(s) ladder. By analogy with "
            "cmdb_identifier_entry.order, a lower value is assumed to win, but this has "
            "not been empirically confirmed for cmdb_reconciliation_definition."
        ),
    )
    null_update: List[str] = Field(
        default_factory=list,
        description=(
            "Subset of this rule's attributes (or, for a whole-class rule, of the "
            "target table's real fields) that this source may overwrite with a "
            "null/empty value. Defaults to none."
        ),
    )
    condition: Optional[str] = Field(
        None, description="Optional encoded query restricting when this entry applies"
    )
    active: bool = Field(True, description="Whether this entry is active")
    name: Optional[str] = Field(None, description="Row label; defaults to a generated name")


class CreateCmdbReconciliationRuleParams(BaseModel):
    """Parameters for creating one or more CMDB Reconciliation Rule rows."""

    table: str = Field(
        ...,
        description=(
            "Target CMDB class (applies_to), e.g. 'cmdb_ci_linux_server'. Must be "
            "cmdb_ci or one of its extending tables — call list_cmdb_ci_tables() to see "
            "valid values."
        ),
    )
    attributes: List[str] = Field(
        default_factory=list,
        description=(
            "Attribute field names this rule governs, e.g. ['cpu_count', 'ram']. Empty "
            "list means a whole-class default rule, which is overridden by any rule "
            "naming these attributes specifically for the same class."
        ),
    )
    entries: List[ReconciliationEntryParams] = Field(
        ...,
        min_length=1,
        description=(
            "One row per data source. A single entry is valid (e.g. adding one missing "
            "rung to an existing priority ladder), but the ladder is only meaningful "
            "once at least two sources exist across all rules for this class+attribute."
        ),
    )


def create_cmdb_reconciliation_rule(
    config: ServerConfig,
    auth_manager: AuthManager,
    params: CreateCmdbReconciliationRuleParams,
) -> Dict[str, Any]:
    """
    Create one or more CMDB Reconciliation Rule rows (cmdb_reconciliation_definition).

    A "rule" is a conceptual grouping of rows sharing the same table and
    attributes, one row per data source — there is no parent record. Each
    entry's discovery_source is validated against cmdb_ci's discovery_source
    choice list before writing (see ReconciliationEntryParams — confirmed
    empirically that the platform silently blanks this field for values
    outside that list rather than rejecting the write). Each entry's
    null_update fields are validated against the real field list of the
    target table (or the rule's own attributes, if non-empty) before
    anything is written. Entries in the same call may not share a
    discovery_source, and active entries in the same call may not share a
    priority (an ambiguous tie) — both are rejected before any write happens.
    As a defense-in-depth safety net (in case the choice list is ever
    incomplete relative to what the engine actually accepts), each written
    row is also read back immediately and the whole call is rolled back if
    discovery_source didn't persist after all. If any entry fails to write,
    the rows already created earlier in this same call are rolled back
    (deleted) so no partial ladder is left behind. This does not check for
    conflicts against rows that already exist in ServiceNow (e.g. from a
    previous call) — use list_cmdb_reconciliation_rules for that first.

    Args:
        config: Server configuration.
        auth_manager: Authentication manager.
        params: Parameters describing the rule's scope and its per-source entries.

    Returns:
        Dictionary with the created Reconciliation Rule rows.
    """
    table_error = _validate_cmdb_table(config, auth_manager, params.table)
    if table_error:
        return {"success": False, "message": table_error}

    sources = [e.discovery_source for e in params.entries]
    duplicate_sources = {s for s in sources if sources.count(s) > 1}
    if duplicate_sources:
        return {
            "success": False,
            "message": (
                "Duplicate discovery_source across entries in the same call: "
                f"{', '.join(sorted(duplicate_sources))}."
            ),
        }

    active_priorities: Dict[int, List[str]] = {}
    for entry in params.entries:
        if entry.active:
            active_priorities.setdefault(entry.priority, []).append(entry.discovery_source)
    ties = {priority: srcs for priority, srcs in active_priorities.items() if len(srcs) > 1}
    if ties:
        details = "; ".join(f"priority {p}: {', '.join(s)}" for p, s in ties.items())
        return {
            "success": False,
            "message": f"Ambiguous priority tie(s) among active entries in the same call: {details}.",
        }

    try:
        valid_sources = set(_get_discovery_source_choices(config, auth_manager))
    except requests.RequestException as e:
        logger.error(f"Failed to validate discovery_source values: {e}")
        return {"success": False, "message": f"Failed to validate discovery_source values: {str(e)}"}

    unknown_sources = {s for s in sources if s not in valid_sources}
    if unknown_sources:
        return {
            "success": False,
            "message": (
                f"Unknown discovery_source value(s): {', '.join(sorted(unknown_sources))}. "
                "This field is silently blanked by the platform if it isn't one of the "
                "registered discovery source names (cmdb_ci's discovery_source choice "
                f"list), even though nothing rejects it at write time. Valid values: "
                f"{', '.join(sorted(valid_sources))}."
            ),
        }

    valid_fields: Optional[set] = None
    if params.attributes:
        try:
            valid_fields = {f["field"] for f in _get_table_fields(config, auth_manager, params.table)}
        except requests.RequestException as e:
            logger.error(f"Failed to validate reconciliation rule attributes: {e}")
            return {"success": False, "message": f"Failed to validate attributes: {str(e)}"}

        unknown = set(params.attributes) - valid_fields
        if unknown:
            return {
                "success": False,
                "message": (
                    f"Unknown attribute(s) on {params.table}: {', '.join(sorted(unknown))}. "
                    f"Call list_itom_table_fields(table='{params.table}') to see valid field names."
                ),
            }

    for entry in params.entries:
        if not entry.null_update:
            continue
        allowed = set(params.attributes) if params.attributes else valid_fields
        if allowed is None:
            try:
                allowed = {f["field"] for f in _get_table_fields(config, auth_manager, params.table)}
                valid_fields = allowed
            except requests.RequestException as e:
                logger.error(f"Failed to validate null_update fields: {e}")
                return {"success": False, "message": f"Failed to validate null_update fields: {str(e)}"}
        unknown = set(entry.null_update) - allowed
        if unknown:
            scope = "this rule's attributes" if params.attributes else f"{params.table}'s fields"
            return {
                "success": False,
                "message": (
                    f"null_update field(s) not in {scope} for entry (discovery_source="
                    f"'{entry.discovery_source}'): {', '.join(sorted(unknown))}."
                ),
            }

    headers = auth_manager.get_headers()
    attributes_str = ",".join(params.attributes)

    created_rows: List[Dict[str, Any]] = []
    for entry in params.entries:
        name = entry.name or (
            f"{params.table}: {attributes_str or 'all attributes'} - {entry.discovery_source}"
        )
        try:
            row_response = http_request(auth_manager, "POST",
                f"{config.api_url}/table/cmdb_reconciliation_definition",
                json={
                    "applies_to": params.table,
                    "attributes": attributes_str,
                    "discovery_source": entry.discovery_source,
                    "priority": entry.priority,
                    "null_update": ",".join(entry.null_update),
                    "condition": entry.condition or "",
                    "active": str(entry.active).lower(),
                    "name": name,
                },
                headers=headers,
                timeout=config.timeout,
            )
            row_response.raise_for_status()
            created_row = row_response.json().get("result", {})
            created_rows.append(created_row)

            # Empirically confirmed on a live instance: this table can silently
            # drop discovery_source on write (POST and PUT both accepted with a
            # 2xx status, but the field comes back empty on immediate read-back,
            # for any value tried, with no ACL/business rule/data policy found to
            # explain it) — never report success without checking, since a rule
            # with the wrong (empty) source is worse than no rule at all.
            if created_row.get("discovery_source") != entry.discovery_source:
                logger.error(
                    "Reconciliation Rule row was created but discovery_source did not "
                    f"persist (sent '{entry.discovery_source}', stored "
                    f"'{created_row.get('discovery_source')}'); rolling back "
                    f"{len(created_rows)} row(s)."
                )
                for row in created_rows:
                    try:
                        http_request(auth_manager, "DELETE",
                            f"{config.api_url}/table/cmdb_reconciliation_definition/{row.get('sys_id')}",
                            headers=headers,
                            timeout=config.timeout,
                        )
                    except requests.RequestException:
                        logger.error(
                            f"Failed to roll back Reconciliation Rule row {row.get('sys_id')}"
                        )
                return {
                    "success": False,
                    "message": (
                        f"Row created but discovery_source did not persist (sent "
                        f"'{entry.discovery_source}', stored back as "
                        f"'{created_row.get('discovery_source')}') — {len(created_rows)} "
                        "row(s) in this call rolled back. This table has been observed to "
                        "silently drop this field on write on some instances; verify "
                        "manually in the ServiceNow UI (CI Class Manager) whether direct "
                        "API writes to cmdb_reconciliation_definition are permitted here."
                    ),
                }
        except requests.RequestException as e:
            logger.error(
                "Failed to create Reconciliation Rule row for discovery_source="
                f"'{entry.discovery_source}', rolling back {len(created_rows)} row(s): {e}"
            )
            for row in created_rows:
                try:
                    http_request(auth_manager, "DELETE",
                        f"{config.api_url}/table/cmdb_reconciliation_definition/{row.get('sys_id')}",
                        headers=headers,
                        timeout=config.timeout,
                    )
                except requests.RequestException:
                    logger.error(f"Failed to roll back Reconciliation Rule row {row.get('sys_id')}")
            return {
                "success": False,
                "message": (
                    f"Failed to create Reconciliation Rule row, {len(created_rows)} previously "
                    f"created row(s) in this call rolled back: {str(e)}"
                ),
            }

    return {
        "success": True,
        "message": (
            f"Created {len(created_rows)} Reconciliation Rule row(s) for {params.table} "
            f"({attributes_str or 'whole class'})"
        ),
        "reconciliation_rules": [_reconciliation_rule_summary(row) for row in created_rows],
    }


class UpdateCmdbReconciliationRuleParams(BaseModel):
    """Parameters for updating a single CMDB Reconciliation Rule row by sys_id."""

    sys_id: str = Field(..., description="sys_id of the cmdb_reconciliation_definition row to update")
    priority: Optional[int] = Field(None, description="New priority value")
    active: Optional[bool] = Field(None, description="New active state")
    condition: Optional[str] = Field(None, description="New encoded query condition")
    null_update: Optional[List[str]] = Field(
        None,
        description=(
            "New list of fields this source may overwrite with null/empty, validated "
            "against the row's existing attributes (or the target table's fields, for "
            "a whole-class rule)."
        ),
    )
    name: Optional[str] = Field(None, description="New row label")


def update_cmdb_reconciliation_rule(
    config: ServerConfig,
    auth_manager: AuthManager,
    params: UpdateCmdbReconciliationRuleParams,
) -> Dict[str, Any]:
    """
    Update a single CMDB Reconciliation Rule row, identified by its exact sys_id.

    Only priority, active, condition, null_update, and name can be changed.
    The row's class (applies_to), attributes, and discovery_source cannot be
    updated through this tool — they define the row's identity, and changing
    them would invalidate any conflict-check or verification already done
    against it. To point a ladder at a different or corrected data source,
    create a new row (create_cmdb_reconciliation_rule) and deactivate the old
    one instead, which keeps each row's own audit history intact.

    Args:
        config: Server configuration.
        auth_manager: Authentication manager.
        params: Parameters identifying the row and the fields to update.

    Returns:
        Dictionary with the result of the update.
    """
    if not _is_sys_id(params.sys_id):
        return {
            "success": False,
            "message": (
                f"'{params.sys_id}' is not a valid sys_id (32-character hex). "
                "update_cmdb_reconciliation_rule only updates rows by exact sys_id."
            ),
        }

    fields: Dict[str, Any] = {}
    if params.priority is not None:
        fields["priority"] = params.priority
    if params.active is not None:
        fields["active"] = str(params.active).lower()
    if params.condition is not None:
        fields["condition"] = params.condition
    if params.name is not None:
        fields["name"] = params.name

    if params.null_update is not None:
        try:
            get_response = http_request(auth_manager, "GET",
                f"{config.api_url}/table/cmdb_reconciliation_definition/{params.sys_id}",
                params={
                    "sysparm_display_value": "true",
                    "sysparm_exclude_reference_link": "true",
                },
                headers=auth_manager.get_headers(),
                timeout=config.timeout,
            )
            if get_response.status_code == 404:
                return {
                    "success": False,
                    "message": f"Reconciliation Rule row not found: {params.sys_id}",
                }
            get_response.raise_for_status()
        except requests.RequestException as e:
            logger.error(f"Failed to fetch Reconciliation Rule row for update: {e}")
            return {
                "success": False,
                "message": f"Failed to fetch Reconciliation Rule row: {str(e)}",
            }

        existing = get_response.json().get("result", {})
        existing_attributes = [a for a in (existing.get("attributes") or "").split(",") if a]

        if existing_attributes:
            allowed = set(existing_attributes)
        else:
            try:
                allowed = {
                    f["field"]
                    for f in _get_table_fields(config, auth_manager, existing.get("applies_to"))
                }
            except requests.RequestException as e:
                logger.error(f"Failed to validate null_update fields: {e}")
                return {"success": False, "message": f"Failed to validate null_update fields: {str(e)}"}

        unknown = set(params.null_update) - allowed
        if unknown:
            scope = "this rule's attributes" if existing_attributes else "the target table's fields"
            return {
                "success": False,
                "message": f"null_update field(s) not in {scope}: {', '.join(sorted(unknown))}.",
            }
        fields["null_update"] = ",".join(params.null_update)

    if not fields:
        return {"success": False, "message": "No fields provided to update."}

    try:
        response = http_request(auth_manager, "PUT",
            f"{config.api_url}/table/cmdb_reconciliation_definition/{params.sys_id}",
            json=fields,
            headers=auth_manager.get_headers(),
            timeout=config.timeout,
        )
        if response.status_code == 404:
            return {
                "success": False,
                "message": f"Reconciliation Rule row not found: {params.sys_id}",
            }
        response.raise_for_status()
    except requests.RequestException as e:
        logger.error(f"Failed to update Reconciliation Rule row: {e}")
        return {"success": False, "message": f"Failed to update Reconciliation Rule row: {str(e)}"}

    result = response.json().get("result", {})
    return {
        "success": True,
        "message": f"Reconciliation Rule row {result.get('name', params.sys_id)} updated successfully",
        "reconciliation_rule": {
            "sys_id": result.get("sys_id"),
            "name": result.get("name"),
            "updated_fields": sorted(fields.keys()),
            "updated_on": result.get("sys_updated_on"),
        },
    }


# ---------------------------------------------------------------------------
# CMDB Data Source History (cmdb_datasource_last_update)
# ---------------------------------------------------------------------------


class ListCmdbDatasourceLastUpdateParams(BaseModel):
    """Parameters for listing CMDB Data Source History records (cmdb_datasource_last_update)."""

    table: Optional[str] = Field(
        None,
        description=(
            "Filter by class (the 'class' field), e.g. 'cmdb_ci_linux_server'. Must be "
            "cmdb_ci or one of its extending tables if provided."
        ),
    )
    attribute: Optional[str] = Field(None, description="Filter by attribute/field name, e.g. 'ram'")
    discovery_source: Optional[str] = Field(
        None, description="Filter by exact discovery_source string"
    )
    record: Optional[str] = Field(
        None, description="Filter by CI sys_id these writes were recorded against"
    )
    limit: int = Field(20, description="Maximum number of history records to return")
    offset: int = Field(0, description="Offset for pagination")


def _datasource_last_update_summary(item: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "sys_id": item.get("sys_id"),
        "table": item.get("class"),
        "attribute": item.get("attribute"),
        "discovery_source": item.get("discovery_source"),
        "record": item.get("record"),
        "updated_on": item.get("updated_on"),
        "created_on": item.get("sys_created_on"),
    }


def list_cmdb_datasource_last_update(
    config: ServerConfig,
    auth_manager: AuthManager,
    params: ListCmdbDatasourceLastUpdateParams,
) -> Dict[str, Any]:
    """
    List CMDB Data Source History records (cmdb_datasource_last_update).

    This is a read-only log the platform populates whenever the
    Identification and Reconciliation Engine actually writes an attribute
    value on a real (non-simulated) commit — it records which data source's
    write won, for which class+attribute+CI, and when. There is no
    create/update tool for this table; it exists purely to verify
    Reconciliation Rules after the fact: confirm the expected source is
    winning, or find which sources have write history for a class+attribute
    with no configured priority rule at all — a flapping-risk gap. This
    returns only a `limit`-bounded page of the most recent writes, not a full
    historical distinct-source aggregate — use a generous limit for gap
    analysis, and don't treat a small page as proof a source never wrote.

    Args:
        config: Server configuration.
        auth_manager: Authentication manager.
        params: Parameters for listing history records.

    Returns:
        Dictionary with a list of Data Source History records.
    """
    if params.table:
        table_error = _validate_cmdb_table(config, auth_manager, params.table)
        if table_error:
            return {"success": False, "message": table_error, "datasource_updates": []}

    api_url = f"{config.api_url}/table/cmdb_datasource_last_update"

    filters = []
    if params.table:
        filters.append(f"class={params.table}")
    if params.attribute:
        filters.append(f"attribute={params.attribute}")
    if params.discovery_source:
        filters.append(f"discovery_source={params.discovery_source}")
    if params.record:
        filters.append(f"record={params.record}")
    filters.append("ORDERBYDESCupdated_on")

    query_params = {
        "sysparm_query": "^".join(filters),
        "sysparm_limit": params.limit,
        "sysparm_offset": params.offset,
        "sysparm_display_value": "true",
        "sysparm_exclude_reference_link": "true",
    }

    try:
        response = http_request(auth_manager, "GET",
            api_url,
            params=query_params,
            headers=auth_manager.get_headers(),
            timeout=config.timeout,
        )
        response.raise_for_status()
        rows = response.json().get("result", [])
    except requests.RequestException as e:
        logger.error(f"Failed to list CMDB Data Source History records: {e}")
        return {
            "success": False,
            "message": f"Failed to list CMDB Data Source History records: {str(e)}",
            "datasource_updates": [],
        }

    updates = [_datasource_last_update_summary(row) for row in rows]

    return {
        "success": True,
        "message": f"Found {len(updates)} Data Source History record(s)",
        "datasource_updates": updates,
    }


# ---------------------------------------------------------------------------
# CMDB Data Refresh Rules (cmdb_datasource_staleness)
# ---------------------------------------------------------------------------


def _duration_days_to_glide_value(days: int) -> str:
    """
    Convert a day count to this table's internal glide_duration write format.

    Confirmed live: a Duration field's internal value is a datetime string
    relative to the Unix epoch (1970-01-01) — 14 days is written as
    "1970-01-15 00:00:00", which the platform then displays as "14 Days".
    """
    return (datetime(1970, 1, 1) + timedelta(days=days)).strftime("%Y-%m-%d %H:%M:%S")


def _glide_value_to_duration_days(value: Optional[str]) -> Optional[int]:
    """
    Convert this table's internal glide_duration value back to a whole day count.

    Any hours/minutes/seconds component (possible if a row was created
    outside this tool, e.g. via the CI Class Manager UI) is truncated, not
    rounded — this tool only writes whole-day durations, but reads must
    still tolerate rows it didn't create.
    """
    if not value:
        return None
    try:
        parsed = datetime.strptime(value, "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return None
    return (parsed - datetime(1970, 1, 1)).days


def _data_refresh_rule_summary(item: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "sys_id": item.get("sys_id"),
        "name": item.get("name"),
        "table": item.get("applies_to"),
        "discovery_source": item.get("discovery_source"),
        "duration_days": _glide_value_to_duration_days(item.get("duration")),
        "active": item.get("active") == "true",
        "created_on": item.get("sys_created_on"),
        "updated_on": item.get("sys_updated_on"),
    }


class ListCmdbDataRefreshRulesParams(BaseModel):
    """Parameters for listing CMDB Data Refresh Rules (cmdb_datasource_staleness)."""

    table: Optional[str] = Field(
        None, description="Filter by class (applies_to), e.g. 'cmdb_ci_win_server'"
    )
    discovery_source: Optional[str] = Field(
        None, description="Filter by exact discovery_source string, e.g. 'ServiceNow'"
    )
    active: Optional[bool] = Field(None, description="Filter by active state")
    limit: int = Field(50, description="Maximum number of rules to return")
    offset: int = Field(0, description="Offset for pagination")


def list_cmdb_data_refresh_rules(
    config: ServerConfig,
    auth_manager: AuthManager,
    params: ListCmdbDataRefreshRulesParams,
) -> Dict[str, Any]:
    """
    List CMDB Data Refresh Rules (cmdb_datasource_staleness).

    A Data Refresh Rule defines, for one class + one (normally
    higher-priority) discovery_source, how many days that source's silence
    is tolerated before Reconciliation Rules' lower-priority sources are
    allowed to update the class again. It does not replace a Reconciliation
    Rule priority ladder, only adds a tolerance window on top of one — use
    list_cmdb_reconciliation_rules to check whether that ladder actually
    exists for discovery_source on this class. Both `table` and
    `discovery_source` are filtered server-side (this table has no Field
    List column like Reconciliation Rules' `attributes`, so there is no
    equivalent client-side-filter row-cap truncation risk here). This call
    deliberately does not request display values (unlike other list tools in
    this module) so that `duration` comes back in its raw, exactly-parseable
    epoch-relative form instead of a locale-rendered string like "14 Days" —
    every other field returned here is identical in raw and display form.

    Args:
        config: Server configuration.
        auth_manager: Authentication manager.
        params: Parameters for listing Data Refresh Rules.

    Returns:
        Dictionary with a list of Data Refresh Rules.
    """
    if params.table:
        table_error = _validate_cmdb_table(config, auth_manager, params.table)
        if table_error:
            return {"success": False, "message": table_error, "data_refresh_rules": []}

    filters = []
    if params.table:
        filters.append(f"applies_to={params.table}")
    if params.discovery_source:
        filters.append(f"discovery_source={params.discovery_source}")
    if params.active is not None:
        filters.append(f"active={str(params.active).lower()}")

    query_params = {
        "sysparm_query": "^".join(filters),
        "sysparm_limit": params.limit,
        "sysparm_offset": params.offset,
        "sysparm_exclude_reference_link": "true",
    }

    try:
        response = http_request(auth_manager, "GET",
            f"{config.api_url}/table/cmdb_datasource_staleness",
            params=query_params,
            headers=auth_manager.get_headers(),
            timeout=config.timeout,
        )
        response.raise_for_status()
        rows = response.json().get("result", [])
    except requests.RequestException as e:
        logger.error(f"Failed to list Data Refresh Rules: {e}")
        return {
            "success": False,
            "message": f"Failed to list Data Refresh Rules: {str(e)}",
            "data_refresh_rules": [],
        }

    rules = [_data_refresh_rule_summary(row) for row in rows]
    return {
        "success": True,
        "message": f"Found {len(rules)} Data Refresh Rule(s)",
        "data_refresh_rules": rules,
    }


class CreateCmdbDataRefreshRuleParams(BaseModel):
    """Parameters for creating a CMDB Data Refresh Rule row (cmdb_datasource_staleness)."""

    table: str = Field(..., description="Target class, e.g. 'cmdb_ci_win_server'")
    discovery_source: str = Field(
        ...,
        description=(
            "The (normally higher-priority) data source whose silence is being "
            "tolerated, e.g. 'ServiceNow'. Validated against cmdb_ci's "
            "discovery_source choice list before writing — this table silently "
            "blanks the field for unknown values, exactly like "
            "cmdb_reconciliation_definition."
        ),
    )
    duration_days: int = Field(
        ..., gt=0, description="Tolerance window in days, e.g. 14 (the course example)"
    )
    active: bool = Field(True, description="Whether the rule is active")


def create_cmdb_data_refresh_rule(
    config: ServerConfig,
    auth_manager: AuthManager,
    params: CreateCmdbDataRefreshRuleParams,
) -> Dict[str, Any]:
    """
    Create a CMDB Data Refresh Rule row (cmdb_datasource_staleness).

    Each row is a complete rule — one class, one discovery_source, one
    tolerance window in days — there is no entries/ladder concept like
    Reconciliation Rules. discovery_source is validated against cmdb_ci's
    discovery_source choice list before writing (reusing
    _get_discovery_source_choices), and the written row is read back
    immediately as a defense-in-depth check, since this table has been
    confirmed to silently blank discovery_source on write for values outside
    that list (identical behavior to cmdb_reconciliation_definition). This
    tool does not accept a `name` parameter — the platform recomputes that
    field on every write from applies_to + discovery_source regardless of
    what is sent, so exposing it would be misleading (confirmed live). This
    does not check for conflicts against rows that already exist (e.g. from
    a previous call) or verify a Reconciliation Rule ladder exists for
    discovery_source on this class — use list_cmdb_data_refresh_rules and
    list_cmdb_reconciliation_rules for that first.

    Args:
        config: Server configuration.
        auth_manager: Authentication manager.
        params: Parameters describing the rule.

    Returns:
        Dictionary with the created Data Refresh Rule row.
    """
    table_error = _validate_cmdb_table(config, auth_manager, params.table)
    if table_error:
        return {"success": False, "message": table_error}

    try:
        valid_sources = set(_get_discovery_source_choices(config, auth_manager))
    except requests.RequestException as e:
        logger.error(f"Failed to validate discovery_source: {e}")
        return {"success": False, "message": f"Failed to validate discovery_source: {str(e)}"}

    if params.discovery_source not in valid_sources:
        return {
            "success": False,
            "message": (
                f"Unknown discovery_source value: '{params.discovery_source}'. This field "
                "is silently blanked by the platform if it isn't one of the registered "
                "discovery source names (cmdb_ci's discovery_source choice list), even "
                f"though nothing rejects it at write time. Valid values: "
                f"{', '.join(sorted(valid_sources))}."
            ),
        }

    headers = auth_manager.get_headers()
    try:
        response = http_request(auth_manager, "POST",
            f"{config.api_url}/table/cmdb_datasource_staleness",
            json={
                "applies_to": params.table,
                "discovery_source": params.discovery_source,
                "duration": _duration_days_to_glide_value(params.duration_days),
                "active": str(params.active).lower(),
            },
            headers=headers,
            timeout=config.timeout,
        )
        response.raise_for_status()
    except requests.RequestException as e:
        logger.error(f"Failed to create Data Refresh Rule row: {e}")
        return {"success": False, "message": f"Failed to create Data Refresh Rule row: {str(e)}"}

    created = response.json().get("result", {})

    if created.get("discovery_source") != params.discovery_source:
        logger.error(
            "Data Refresh Rule row was created but discovery_source did not persist "
            f"(sent '{params.discovery_source}', stored "
            f"'{created.get('discovery_source')}'); rolling back."
        )
        try:
            http_request(auth_manager, "DELETE",
                f"{config.api_url}/table/cmdb_datasource_staleness/{created.get('sys_id')}",
                headers=headers,
                timeout=config.timeout,
            )
        except requests.RequestException:
            logger.error(f"Failed to roll back Data Refresh Rule row {created.get('sys_id')}")
        return {
            "success": False,
            "message": (
                f"Row created but discovery_source did not persist (sent "
                f"'{params.discovery_source}', stored back as "
                f"'{created.get('discovery_source')}') — row rolled back."
            ),
        }

    return {
        "success": True,
        "message": (
            f"Created Data Refresh Rule for {params.table} / {params.discovery_source} "
            f"({params.duration_days} day(s))"
        ),
        "data_refresh_rule": _data_refresh_rule_summary(created),
    }


class UpdateCmdbDataRefreshRuleParams(BaseModel):
    """Parameters for updating a single CMDB Data Refresh Rule row by sys_id."""

    sys_id: str = Field(..., description="sys_id of the cmdb_datasource_staleness row to update")
    duration_days: Optional[int] = Field(None, gt=0, description="New tolerance window in days")
    active: Optional[bool] = Field(None, description="New active state")


def update_cmdb_data_refresh_rule(
    config: ServerConfig,
    auth_manager: AuthManager,
    params: UpdateCmdbDataRefreshRuleParams,
) -> Dict[str, Any]:
    """
    Update a single CMDB Data Refresh Rule row, identified by its exact sys_id.

    Only duration_days and active can be changed. The row's class
    (applies_to) and discovery_source cannot be updated through this tool —
    they define the row's identity, same reasoning as
    update_cmdb_reconciliation_rule. To point a rule at a different class or
    source, create a new row (create_cmdb_data_refresh_rule) and deactivate
    the old one instead, which keeps each row's own audit history intact.

    Args:
        config: Server configuration.
        auth_manager: Authentication manager.
        params: Parameters identifying the row and the fields to update.

    Returns:
        Dictionary with the result of the update.
    """
    if not _is_sys_id(params.sys_id):
        return {
            "success": False,
            "message": (
                f"'{params.sys_id}' is not a valid sys_id (32-character hex). "
                "update_cmdb_data_refresh_rule only updates rows by exact sys_id."
            ),
        }

    fields: Dict[str, Any] = {}
    if params.duration_days is not None:
        fields["duration"] = _duration_days_to_glide_value(params.duration_days)
    if params.active is not None:
        fields["active"] = str(params.active).lower()

    if not fields:
        return {"success": False, "message": "No fields provided to update."}

    try:
        response = http_request(auth_manager, "PUT",
            f"{config.api_url}/table/cmdb_datasource_staleness/{params.sys_id}",
            json=fields,
            headers=auth_manager.get_headers(),
            timeout=config.timeout,
        )
        if response.status_code == 404:
            return {"success": False, "message": f"Data Refresh Rule row not found: {params.sys_id}"}
        response.raise_for_status()
    except requests.RequestException as e:
        logger.error(f"Failed to update Data Refresh Rule row: {e}")
        return {"success": False, "message": f"Failed to update Data Refresh Rule row: {str(e)}"}

    result = response.json().get("result", {})
    return {
        "success": True,
        "message": f"Data Refresh Rule row {result.get('name', params.sys_id)} updated successfully",
        "data_refresh_rule": _data_refresh_rule_summary(result),
    }


# ---------------------------------------------------------------------------
# CMDB IRE Data Source Rules (cmdb_ire_data_source_rule)
# ---------------------------------------------------------------------------


def _extract_servicenow_error_detail(response: "requests.Response") -> Optional[str]:
    """Pull a human-readable detail out of a ServiceNow JSON error body, if present."""
    try:
        body = response.json()
    except ValueError:
        return None
    error = body.get("error") if isinstance(body, dict) else None
    if not isinstance(error, dict):
        return None
    return error.get("detail") or error.get("message")


def _ire_data_source_rule_summary(item: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "sys_id": item.get("sys_id"),
        "table": item.get("applies_to"),
        "discovery_source": item.get("discovery_source"),
        "insert_not_allowed": item.get("insert_not_allowed") == "true",
        "active": item.get("active") == "true",
        "created_on": item.get("sys_created_on"),
        "updated_on": item.get("sys_updated_on"),
    }


class ListCmdbIreDataSourceRulesParams(BaseModel):
    """Parameters for listing CMDB IRE Data Source Rules (cmdb_ire_data_source_rule)."""

    table: Optional[str] = Field(
        None, description="Filter by class (applies_to), e.g. 'cmdb_ci_win_server'"
    )
    discovery_source: Optional[str] = Field(
        None, description="Filter by exact discovery_source string, e.g. 'Altiris'"
    )
    insert_not_allowed: Optional[bool] = Field(
        None, description="Filter by whether inserts are blocked"
    )
    active: Optional[bool] = Field(None, description="Filter by active state")
    limit: int = Field(50, description="Maximum number of rules to return")
    offset: int = Field(0, description="Offset for pagination")


def list_cmdb_ire_data_source_rules(
    config: ServerConfig,
    auth_manager: AuthManager,
    params: ListCmdbIreDataSourceRulesParams,
) -> Dict[str, Any]:
    """
    List CMDB IRE Data Source Rules (cmdb_ire_data_source_rule).

    An IRE Data Source Rule blocks a data source from *inserting* new CIs
    into a class — a different mechanism from Reconciliation Rules, which
    only govern *updates* to CIs that already exist. The two are independent
    and can be combined (e.g. a source allowed to update existing CIs but
    blocked from creating new ones, or vice versa). All filters are applied
    server-side (this table has no Field List column like Reconciliation
    Rules' `attributes`, so there is no client-side-filter truncation risk
    here).

    Args:
        config: Server configuration.
        auth_manager: Authentication manager.
        params: Parameters for listing IRE Data Source Rules.

    Returns:
        Dictionary with a list of IRE Data Source Rules.
    """
    if params.table:
        table_error = _validate_cmdb_table(config, auth_manager, params.table)
        if table_error:
            return {"success": False, "message": table_error, "ire_data_source_rules": []}

    filters = []
    if params.table:
        filters.append(f"applies_to={params.table}")
    if params.discovery_source:
        filters.append(f"discovery_source={params.discovery_source}")
    if params.insert_not_allowed is not None:
        filters.append(f"insert_not_allowed={str(params.insert_not_allowed).lower()}")
    if params.active is not None:
        filters.append(f"active={str(params.active).lower()}")

    query_params = {
        "sysparm_query": "^".join(filters),
        "sysparm_limit": params.limit,
        "sysparm_offset": params.offset,
        "sysparm_display_value": "true",
        "sysparm_exclude_reference_link": "true",
    }

    try:
        response = http_request(auth_manager, "GET",
            f"{config.api_url}/table/cmdb_ire_data_source_rule",
            params=query_params,
            headers=auth_manager.get_headers(),
            timeout=config.timeout,
        )
        response.raise_for_status()
        rows = response.json().get("result", [])
    except requests.RequestException as e:
        logger.error(f"Failed to list IRE Data Source Rules: {e}")
        return {
            "success": False,
            "message": f"Failed to list IRE Data Source Rules: {str(e)}",
            "ire_data_source_rules": [],
        }

    rules = [_ire_data_source_rule_summary(row) for row in rows]
    return {
        "success": True,
        "message": f"Found {len(rules)} IRE Data Source Rule(s)",
        "ire_data_source_rules": rules,
    }


class CreateCmdbIreDataSourceRuleParams(BaseModel):
    """Parameters for creating a CMDB IRE Data Source Rule row (cmdb_ire_data_source_rule)."""

    table: str = Field(..., description="Target class, e.g. 'cmdb_ci_win_server'")
    discovery_source: str = Field(
        ...,
        description=(
            "The data source whose inserts are being blocked, e.g. 'Altiris'. "
            "Validated against cmdb_ci's discovery_source choice list before "
            "writing — this table silently blanks the field for unknown values, "
            "exactly like the other CMDB rule tables in this module."
        ),
    )
    insert_not_allowed: bool = Field(
        True, description="Whether to block inserts from this source into this class"
    )
    active: bool = Field(True, description="Whether the rule is active")


def create_cmdb_ire_data_source_rule(
    config: ServerConfig,
    auth_manager: AuthManager,
    params: CreateCmdbIreDataSourceRuleParams,
) -> Dict[str, Any]:
    """
    Create a CMDB IRE Data Source Rule row (cmdb_ire_data_source_rule).

    Blocks (or explicitly allows) a data source from inserting new CIs into
    a class — independent of, and complementary to, Reconciliation Rules,
    which only govern updates to CIs that already exist. This table has no
    entries/ladder concept, and no `name`/`sys_overrides` field at all (the
    leanest of the four CMDB rule tables in this module: just
    `applies_to`/`discovery_source`/`insert_not_allowed`/`active`).

    discovery_source is validated against cmdb_ci's discovery_source choice
    list before writing (reusing _get_discovery_source_choices), and the
    written row is read back immediately as a defense-in-depth check, since
    this table has been confirmed to silently blank discovery_source on
    write for values outside that list (identical behavior to the other
    three rule tables). Before writing, this also checks for an existing
    *active* row for the same table+discovery_source and rejects with that
    row's sys_id rather than attempting the write — the platform enforces
    uniqueness on this pair with a hard-blocking business rule (HTTP 403)
    that only fires for active duplicates (confirmed live: an inactive
    duplicate does not block a new row), so this both avoids an unnecessary
    failed request and points the caller at update_cmdb_ire_data_source_rule
    instead. If the business rule fires anyway (e.g. a race), its JSON error
    body is parsed into a clean message rather than surfaced as a raw HTTP
    error.

    Args:
        config: Server configuration.
        auth_manager: Authentication manager.
        params: Parameters describing the rule.

    Returns:
        Dictionary with the created IRE Data Source Rule row.
    """
    table_error = _validate_cmdb_table(config, auth_manager, params.table)
    if table_error:
        return {"success": False, "message": table_error}

    try:
        valid_sources = set(_get_discovery_source_choices(config, auth_manager))
    except requests.RequestException as e:
        logger.error(f"Failed to validate discovery_source: {e}")
        return {"success": False, "message": f"Failed to validate discovery_source: {str(e)}"}

    if params.discovery_source not in valid_sources:
        return {
            "success": False,
            "message": (
                f"Unknown discovery_source value: '{params.discovery_source}'. This field "
                "is silently blanked by the platform if it isn't one of the registered "
                "discovery source names (cmdb_ci's discovery_source choice list), even "
                f"though nothing rejects it at write time. Valid values: "
                f"{', '.join(sorted(valid_sources))}."
            ),
        }

    headers = auth_manager.get_headers()
    try:
        existing_response = http_request(auth_manager, "GET",
            f"{config.api_url}/table/cmdb_ire_data_source_rule",
            params={
                "sysparm_query": (
                    f"applies_to={params.table}^discovery_source={params.discovery_source}"
                    "^active=true"
                ),
                "sysparm_fields": "sys_id",
                "sysparm_limit": 1,
            },
            headers=headers,
            timeout=config.timeout,
        )
        existing_response.raise_for_status()
        existing_rows = existing_response.json().get("result", [])
    except requests.RequestException as e:
        logger.error(f"Failed to check for an existing IRE Data Source Rule: {e}")
        return {"success": False, "message": f"Failed to check for an existing rule: {str(e)}"}

    if existing_rows:
        return {
            "success": False,
            "message": (
                f"An active IRE Data Source Rule already exists for {params.table} / "
                f"{params.discovery_source} (sys_id {existing_rows[0]['sys_id']}). The "
                "platform enforces uniqueness on this pair — call "
                "update_cmdb_ire_data_source_rule on that row instead of creating a new one."
            ),
        }

    try:
        response = http_request(auth_manager, "POST",
            f"{config.api_url}/table/cmdb_ire_data_source_rule",
            json={
                "applies_to": params.table,
                "discovery_source": params.discovery_source,
                "insert_not_allowed": str(params.insert_not_allowed).lower(),
                "active": str(params.active).lower(),
            },
            headers=headers,
            timeout=config.timeout,
        )
        response.raise_for_status()
    except requests.HTTPError as e:
        detail = _extract_servicenow_error_detail(e.response) if e.response is not None else None
        message = detail or str(e)
        logger.error(f"Failed to create IRE Data Source Rule row: {message}")
        return {"success": False, "message": f"Failed to create IRE Data Source Rule row: {message}"}
    except requests.RequestException as e:
        logger.error(f"Failed to create IRE Data Source Rule row: {e}")
        return {"success": False, "message": f"Failed to create IRE Data Source Rule row: {str(e)}"}

    created = response.json().get("result", {})

    if created.get("discovery_source") != params.discovery_source:
        logger.error(
            "IRE Data Source Rule row was created but discovery_source did not persist "
            f"(sent '{params.discovery_source}', stored "
            f"'{created.get('discovery_source')}'); rolling back."
        )
        try:
            http_request(auth_manager, "DELETE",
                f"{config.api_url}/table/cmdb_ire_data_source_rule/{created.get('sys_id')}",
                headers=headers,
                timeout=config.timeout,
            )
        except requests.RequestException:
            logger.error(f"Failed to roll back IRE Data Source Rule row {created.get('sys_id')}")
        return {
            "success": False,
            "message": (
                f"Row created but discovery_source did not persist (sent "
                f"'{params.discovery_source}', stored back as "
                f"'{created.get('discovery_source')}') — row rolled back."
            ),
        }

    return {
        "success": True,
        "message": (
            f"Created IRE Data Source Rule for {params.table} / {params.discovery_source} "
            f"(insert_not_allowed={params.insert_not_allowed})"
        ),
        "ire_data_source_rule": _ire_data_source_rule_summary(created),
    }


class UpdateCmdbIreDataSourceRuleParams(BaseModel):
    """Parameters for updating a single CMDB IRE Data Source Rule row by sys_id."""

    sys_id: str = Field(..., description="sys_id of the cmdb_ire_data_source_rule row to update")
    insert_not_allowed: Optional[bool] = Field(None, description="New insert-blocked state")
    active: Optional[bool] = Field(None, description="New active state")


def update_cmdb_ire_data_source_rule(
    config: ServerConfig,
    auth_manager: AuthManager,
    params: UpdateCmdbIreDataSourceRuleParams,
) -> Dict[str, Any]:
    """
    Update a single CMDB IRE Data Source Rule row, identified by its exact sys_id.

    Only insert_not_allowed and active can be changed. The row's class
    (applies_to) and discovery_source cannot be updated through this tool —
    they define the row's identity, same reasoning as the other rule tools.
    To point a rule at a different class or source, create a new row
    (create_cmdb_ire_data_source_rule) and deactivate the old one instead —
    the platform's uniqueness check on this table only blocks active
    duplicates, so deactivating the old row first is enough to free up the
    class+source pair for a new one.

    Args:
        config: Server configuration.
        auth_manager: Authentication manager.
        params: Parameters identifying the row and the fields to update.

    Returns:
        Dictionary with the result of the update.
    """
    if not _is_sys_id(params.sys_id):
        return {
            "success": False,
            "message": (
                f"'{params.sys_id}' is not a valid sys_id (32-character hex). "
                "update_cmdb_ire_data_source_rule only updates rows by exact sys_id."
            ),
        }

    fields: Dict[str, Any] = {}
    if params.insert_not_allowed is not None:
        fields["insert_not_allowed"] = str(params.insert_not_allowed).lower()
    if params.active is not None:
        fields["active"] = str(params.active).lower()

    if not fields:
        return {"success": False, "message": "No fields provided to update."}

    headers = auth_manager.get_headers()
    try:
        response = http_request(auth_manager, "PUT",
            f"{config.api_url}/table/cmdb_ire_data_source_rule/{params.sys_id}",
            json=fields,
            headers=headers,
            timeout=config.timeout,
        )
        if response.status_code == 404:
            return {
                "success": False,
                "message": f"IRE Data Source Rule row not found: {params.sys_id}",
            }
        response.raise_for_status()
    except requests.HTTPError as e:
        detail = _extract_servicenow_error_detail(e.response) if e.response is not None else None
        message = detail or str(e)
        logger.error(f"Failed to update IRE Data Source Rule row: {message}")
        return {"success": False, "message": f"Failed to update IRE Data Source Rule row: {message}"}
    except requests.RequestException as e:
        logger.error(f"Failed to update IRE Data Source Rule row: {e}")
        return {"success": False, "message": f"Failed to update IRE Data Source Rule row: {str(e)}"}

    result = response.json().get("result", {})
    return {
        "success": True,
        "message": f"IRE Data Source Rule row {params.sys_id} updated successfully",
        "ire_data_source_rule": _ire_data_source_rule_summary(result),
    }


# ---------------------------------------------------------------------------
# CMDB Class Manager Basics (cmdb_class_info)
# ---------------------------------------------------------------------------


# Confirmed live: the platform's "CSDM - Disable Managed By Group" business
# rule hard-blocks (HTTP 403) setting managed_by_group on these two classes.
_CMDB_CLASS_INFO_MANAGED_BY_GROUP_BLOCKED_CLASSES = {"service_offering", "cmdb_ci_query_based_service"}


def _cmdb_class_info_summary(item: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "sys_id": item.get("sys_id"),
        "table": item.get("class"),
        "principal_class": item.get("principal_class") == "true",
        "managed_by_group": _display(item.get("managed_by_group")),
        "default_model": _display(item.get("default_model")),
        "description": item.get("description"),
    }


class GetCmdbClassInfoParams(BaseModel):
    """Parameters for getting the CMDB Class Manager Basic Info row for a class."""

    table: str = Field(..., description="Target class, e.g. 'cmdb_ci_linux_server'")


def get_cmdb_class_info(
    config: ServerConfig,
    auth_manager: AuthManager,
    params: GetCmdbClassInfoParams,
) -> Dict[str, Any]:
    """
    Get the CMDB Class Manager "Basic Info" row for a class (cmdb_class_info).

    Covers only the fields actually stored on this table — principal_class,
    managed_by_group, default_model, description. The CI Class Manager's
    Basic Info tab shown in the UI also includes Display Name, Extensible
    flag, Table Name, and Icon, but those live on the table definition
    itself (sys_db_object/sys_documentation), not on cmdb_class_info —
    deliberately out of scope here (editing a table's schema is a
    different, riskier kind of change than editing its class-level config).

    Not every CMDB class has a row here (458 of 700+ on the verification
    instance) — a missing row means platform defaults apply, not an error.

    Args:
        config: Server configuration.
        auth_manager: Authentication manager.
        params: Parameters identifying the class.

    Returns:
        Dictionary with the class's Basic Info row, or a clear "none" message.
    """
    table_error = _validate_cmdb_table(config, auth_manager, params.table)
    if table_error:
        return {"success": False, "message": table_error, "class_info": None}

    try:
        response = http_request(auth_manager, "GET",
            f"{config.api_url}/table/cmdb_class_info",
            params={
                "sysparm_query": f"class={params.table}",
                "sysparm_limit": 1,
                "sysparm_display_value": "true",
                "sysparm_exclude_reference_link": "true",
            },
            headers=auth_manager.get_headers(),
            timeout=config.timeout,
        )
        response.raise_for_status()
        rows = response.json().get("result", [])
    except requests.RequestException as e:
        logger.error(f"Failed to get CMDB Class Manager info: {e}")
        return {
            "success": False,
            "message": f"Failed to get CMDB Class Manager info: {str(e)}",
            "class_info": None,
        }

    if not rows:
        return {
            "success": True,
            "message": (
                f"No explicit Basic Info row for {params.table} — platform defaults apply "
                "(principal_class=false, no managed_by_group/default_model override)."
            ),
            "class_info": None,
        }

    return {
        "success": True,
        "message": f"Found Basic Info row for {params.table}",
        "class_info": _cmdb_class_info_summary(rows[0]),
    }


class ListCmdbPrincipalClassesParams(BaseModel):
    """Parameters for listing CMDB classes flagged as Principal Class."""

    table: Optional[str] = Field(None, description="Filter by exact class name")
    limit: int = Field(50, description="Maximum number of rows to return")
    offset: int = Field(0, description="Offset for pagination")


def list_cmdb_principal_classes(
    config: ServerConfig,
    auth_manager: AuthManager,
    params: ListCmdbPrincipalClassesParams,
) -> Dict[str, Any]:
    """
    List CMDB classes flagged as Principal Class (cmdb_class_info).

    Principal Class controls which classes appear in the "Configuration
    Item" reference field picker on Incident/Problem/Change records — this
    is the governance audit the course material explicitly warns about:
    "Building a comprehensive CMDB immediately is a common mistake,"
    recommending Principal Class be used deliberately to scope what's
    visible, not marked broadly. Use this to see the current landscape
    before flagging another class.

    Args:
        config: Server configuration.
        auth_manager: Authentication manager.
        params: Parameters for listing Principal Class rows.

    Returns:
        Dictionary with the list of Principal Class rows.
    """
    if params.table:
        table_error = _validate_cmdb_table(config, auth_manager, params.table)
        if table_error:
            return {"success": False, "message": table_error, "principal_classes": []}

    filters = ["principal_class=true"]
    if params.table:
        filters.append(f"class={params.table}")

    try:
        response = http_request(auth_manager, "GET",
            f"{config.api_url}/table/cmdb_class_info",
            params={
                "sysparm_query": "^".join(filters),
                "sysparm_limit": params.limit,
                "sysparm_offset": params.offset,
                "sysparm_display_value": "true",
                "sysparm_exclude_reference_link": "true",
            },
            headers=auth_manager.get_headers(),
            timeout=config.timeout,
        )
        response.raise_for_status()
        rows = response.json().get("result", [])
    except requests.RequestException as e:
        logger.error(f"Failed to list Principal Classes: {e}")
        return {
            "success": False,
            "message": f"Failed to list Principal Classes: {str(e)}",
            "principal_classes": [],
        }

    classes = [_cmdb_class_info_summary(row) for row in rows]
    return {
        "success": True,
        "message": f"Found {len(classes)} Principal Class(es)",
        "principal_classes": classes,
    }


class CreateCmdbClassInfoParams(BaseModel):
    """Parameters for creating a CMDB Class Manager Basic Info row (cmdb_class_info)."""

    table: str = Field(..., description="Target class, e.g. 'cmdb_ci_linux_server'")
    principal_class: Optional[bool] = Field(
        None, description="Whether this class is a Principal Class"
    )
    managed_by_group: Optional[str] = Field(
        None,
        description=(
            "sys_user_group sys_id to own all CIs of this class. Rejected outright for "
            "'service_offering'/'cmdb_ci_query_based_service' — the platform hard-blocks "
            "this field on those two classes (confirmed live)."
        ),
    )
    default_model: Optional[str] = Field(
        None, description="cmdb_model sys_id for the default product model"
    )
    description: Optional[str] = Field(None, description="Class description")


def create_cmdb_class_info(
    config: ServerConfig,
    auth_manager: AuthManager,
    params: CreateCmdbClassInfoParams,
) -> Dict[str, Any]:
    """
    Create a CMDB Class Manager Basic Info row (cmdb_class_info).

    Not every CMDB class has a row on this table yet (458 of 700+ on the
    verification instance) — this creates one. Before writing, checks for
    an existing row for the same class and rejects with that row's sys_id
    rather than attempting the write (this table has no documented
    uniqueness-enforcing business rule of its own, but a second row per
    class would be meaningless and confusing — update_cmdb_class_info is
    the right tool once a row exists).

    Setting managed_by_group on `service_offering` or
    `cmdb_ci_query_based_service` is rejected up front: the platform's own
    "CSDM - Disable Managed By Group" business rule hard-blocks this with
    an HTTP 403 (confirmed live) — these two classes' CIs get their managed
    group from elsewhere in the CSDM model. If the business rule fires
    anyway (e.g. a rule change on the instance), its JSON error body is
    parsed into a clean message rather than surfaced as a raw HTTP error.

    Args:
        config: Server configuration.
        auth_manager: Authentication manager.
        params: Parameters describing the class's Basic Info.

    Returns:
        Dictionary with the created row.
    """
    table_error = _validate_cmdb_table(config, auth_manager, params.table)
    if table_error:
        return {"success": False, "message": table_error}

    if params.managed_by_group and params.table in _CMDB_CLASS_INFO_MANAGED_BY_GROUP_BLOCKED_CLASSES:
        return {
            "success": False,
            "message": (
                f"managed_by_group cannot be set on '{params.table}' — the platform's "
                "'CSDM - Disable Managed By Group' business rule hard-blocks this field "
                "on service_offering and cmdb_ci_query_based_service."
            ),
        }

    headers = auth_manager.get_headers()
    try:
        existing_response = http_request(auth_manager, "GET",
            f"{config.api_url}/table/cmdb_class_info",
            params={
                "sysparm_query": f"class={params.table}",
                "sysparm_fields": "sys_id",
                "sysparm_limit": 1,
            },
            headers=headers,
            timeout=config.timeout,
        )
        existing_response.raise_for_status()
        existing_rows = existing_response.json().get("result", [])
    except requests.RequestException as e:
        logger.error(f"Failed to check for an existing CMDB Class Info row: {e}")
        return {"success": False, "message": f"Failed to check for an existing row: {str(e)}"}

    if existing_rows:
        return {
            "success": False,
            "message": (
                f"A Basic Info row already exists for {params.table} (sys_id "
                f"{existing_rows[0]['sys_id']}). Call update_cmdb_class_info on that row "
                "instead of creating a new one."
            ),
        }

    fields: Dict[str, Any] = {"class": params.table}
    if params.principal_class is not None:
        fields["principal_class"] = str(params.principal_class).lower()
    if params.managed_by_group is not None:
        fields["managed_by_group"] = params.managed_by_group
    if params.default_model is not None:
        fields["default_model"] = params.default_model
    if params.description is not None:
        fields["description"] = params.description

    try:
        response = http_request(auth_manager, "POST",
            f"{config.api_url}/table/cmdb_class_info",
            json=fields,
            headers=headers,
            timeout=config.timeout,
        )
        response.raise_for_status()
    except requests.HTTPError as e:
        detail = _extract_servicenow_error_detail(e.response) if e.response is not None else None
        message = detail or str(e)
        logger.error(f"Failed to create CMDB Class Info row: {message}")
        return {"success": False, "message": f"Failed to create CMDB Class Info row: {message}"}
    except requests.RequestException as e:
        logger.error(f"Failed to create CMDB Class Info row: {e}")
        return {"success": False, "message": f"Failed to create CMDB Class Info row: {str(e)}"}

    created = response.json().get("result", {})
    return {
        "success": True,
        "message": f"Created Basic Info row for {params.table}",
        "class_info": _cmdb_class_info_summary(created),
    }


class UpdateCmdbClassInfoParams(BaseModel):
    """Parameters for updating a single CMDB Class Manager Basic Info row by sys_id."""

    sys_id: str = Field(..., description="sys_id of the cmdb_class_info row to update")
    principal_class: Optional[bool] = Field(None, description="New Principal Class state")
    managed_by_group: Optional[str] = Field(None, description="New sys_user_group sys_id")
    default_model: Optional[str] = Field(None, description="New cmdb_model sys_id")
    description: Optional[str] = Field(None, description="New description")


def update_cmdb_class_info(
    config: ServerConfig,
    auth_manager: AuthManager,
    params: UpdateCmdbClassInfoParams,
) -> Dict[str, Any]:
    """
    Update a single CMDB Class Manager Basic Info row, identified by its exact sys_id.

    The row's class cannot be updated through this tool — it defines the
    row's identity; create a new row (create_cmdb_class_info) for a
    different class instead. Setting managed_by_group to a non-empty value
    is rejected up front if the row's class is `service_offering` or
    `cmdb_ci_query_based_service` (same platform-enforced block as
    create_cmdb_class_info) — this requires reading the row first to know
    its class, so that lookup only happens when managed_by_group is
    actually being set (clearing it is not blocked by the platform).

    Args:
        config: Server configuration.
        auth_manager: Authentication manager.
        params: Parameters identifying the row and the fields to update.

    Returns:
        Dictionary with the result of the update.
    """
    if not _is_sys_id(params.sys_id):
        return {
            "success": False,
            "message": (
                f"'{params.sys_id}' is not a valid sys_id (32-character hex). "
                "update_cmdb_class_info only updates rows by exact sys_id."
            ),
        }

    headers = auth_manager.get_headers()

    if params.managed_by_group:
        try:
            existing_response = http_request(auth_manager, "GET",
                f"{config.api_url}/table/cmdb_class_info/{params.sys_id}",
                params={"sysparm_fields": "class"},
                headers=headers,
                timeout=config.timeout,
            )
            if existing_response.status_code == 404:
                return {
                    "success": False,
                    "message": f"CMDB Class Info row not found: {params.sys_id}",
                }
            existing_response.raise_for_status()
        except requests.RequestException as e:
            logger.error(f"Failed to fetch CMDB Class Info row for update: {e}")
            return {"success": False, "message": f"Failed to fetch CMDB Class Info row: {str(e)}"}

        existing_class = existing_response.json().get("result", {}).get("class")
        if existing_class in _CMDB_CLASS_INFO_MANAGED_BY_GROUP_BLOCKED_CLASSES:
            return {
                "success": False,
                "message": (
                    f"managed_by_group cannot be set on '{existing_class}' — the platform's "
                    "'CSDM - Disable Managed By Group' business rule hard-blocks this field "
                    "on service_offering and cmdb_ci_query_based_service."
                ),
            }

    fields: Dict[str, Any] = {}
    if params.principal_class is not None:
        fields["principal_class"] = str(params.principal_class).lower()
    if params.managed_by_group is not None:
        fields["managed_by_group"] = params.managed_by_group
    if params.default_model is not None:
        fields["default_model"] = params.default_model
    if params.description is not None:
        fields["description"] = params.description

    if not fields:
        return {"success": False, "message": "No fields provided to update."}

    try:
        response = http_request(auth_manager, "PUT",
            f"{config.api_url}/table/cmdb_class_info/{params.sys_id}",
            json=fields,
            headers=headers,
            timeout=config.timeout,
        )
        if response.status_code == 404:
            return {"success": False, "message": f"CMDB Class Info row not found: {params.sys_id}"}
        response.raise_for_status()
    except requests.HTTPError as e:
        detail = _extract_servicenow_error_detail(e.response) if e.response is not None else None
        message = detail or str(e)
        logger.error(f"Failed to update CMDB Class Info row: {message}")
        return {"success": False, "message": f"Failed to update CMDB Class Info row: {message}"}
    except requests.RequestException as e:
        logger.error(f"Failed to update CMDB Class Info row: {e}")
        return {"success": False, "message": f"Failed to update CMDB Class Info row: {str(e)}"}

    result = response.json().get("result", {})
    return {
        "success": True,
        "message": f"CMDB Class Info row {params.sys_id} updated successfully",
        "class_info": _cmdb_class_info_summary(result),
    }


# ---------------------------------------------------------------------------
# CMDB Multisource Recompute
# ---------------------------------------------------------------------------

# task.state choice values are shared across every table extending `task`;
# cmdb_multisource_recomp_task has no table-specific override (confirmed
# live: sys_choice has no rows scoped to this table), so these are the base
# task states.
_RECOMPUTE_TASK_STATE_LABELS = {
    "-5": "Pending",
    "1": "Open",
    "2": "Work in Progress",
    "3": "Closed Complete",
    "4": "Closed Incomplete",
    "7": "Closed Skipped",
}

_RECOMPUTE_TASK_CI_STATUS_SAMPLE_LIMIT = 1000

_RECOMPUTE_CI_COUNT_WARNING_THRESHOLD = 100000


def _multisource_recompute_task_summary(item: Dict[str, Any]) -> Dict[str, Any]:
    state = item.get("state")
    return {
        "sys_id": item.get("sys_id"),
        "number": item.get("number"),
        "table": item.get("class_to_recompute"),
        "include_derived_classes": item.get("include_derived_classes") == "true",
        "hard_delete": item.get("hard_delete") == "true",
        "source_to_ignore": item.get("source_to_ignore") or None,
        "complete_percentage": item.get("complete_percentage") or None,
        "state": _RECOMPUTE_TASK_STATE_LABELS.get(state, state),
        "created_on": item.get("sys_created_on"),
        "updated_on": item.get("sys_updated_on"),
    }


class ListCmdbMultisourceRecomputeTasksParams(BaseModel):
    """Parameters for listing CMDB Multisource Recompute Tasks (cmdb_multisource_recomp_task)."""

    table: Optional[str] = Field(
        None, description="Filter by target class (class_to_recompute), e.g. 'cmdb_ci_linux_server'"
    )
    limit: int = Field(50, description="Maximum number of tasks to return")
    offset: int = Field(0, description="Offset for pagination")


def list_cmdb_multisource_recompute_tasks(
    config: ServerConfig,
    auth_manager: AuthManager,
    params: ListCmdbMultisourceRecomputeTasksParams,
) -> Dict[str, Any]:
    """
    List CMDB Multisource Recompute Tasks (cmdb_multisource_recomp_task) —
    the same task queue the CI Class Manager's "Recompute" button writes to.
    This table extends `task` (has a RECOMPnnnnnnn `number` and standard
    task states).

    Use this to check whether a recompute is already running for a class
    before starting another one — confirmed live that the platform does not
    enforce this itself (no business rule blocks a duplicate task for the
    same class, unlike the uniqueness rule on cmdb_ire_data_source_rule).

    Args:
        config: Server configuration.
        auth_manager: Authentication manager.
        params: Parameters for listing recompute tasks.

    Returns:
        Dictionary with a list of recompute tasks.
    """
    if params.table:
        table_error = _validate_cmdb_table(config, auth_manager, params.table)
        if table_error:
            return {"success": False, "message": table_error, "recompute_tasks": []}

    filters = []
    if params.table:
        filters.append(f"class_to_recompute={params.table}")

    query_params = {
        "sysparm_query": "^".join(filters),
        "sysparm_limit": params.limit,
        "sysparm_offset": params.offset,
        "sysparm_display_value": "true",
        "sysparm_exclude_reference_link": "true",
    }

    try:
        response = http_request(auth_manager, "GET",
            f"{config.api_url}/table/cmdb_multisource_recomp_task",
            params=query_params,
            headers=auth_manager.get_headers(),
            timeout=config.timeout,
        )
        response.raise_for_status()
        rows = response.json().get("result", [])
    except requests.RequestException as e:
        logger.error(f"Failed to list CMDB Multisource Recompute Tasks: {e}")
        return {
            "success": False,
            "message": f"Failed to list CMDB Multisource Recompute Tasks: {str(e)}",
            "recompute_tasks": [],
        }

    tasks = [_multisource_recompute_task_summary(row) for row in rows]
    return {
        "success": True,
        "message": f"Found {len(tasks)} CMDB Multisource Recompute Task(s)",
        "recompute_tasks": tasks,
    }


class GetCmdbMultisourceRecomputeTaskParams(BaseModel):
    """Parameters for looking up a single CMDB Multisource Recompute Task by sys_id."""

    sys_id: str = Field(..., description="sys_id of the cmdb_multisource_recomp_task row")


def get_cmdb_multisource_recompute_task(
    config: ServerConfig,
    auth_manager: AuthManager,
    params: GetCmdbMultisourceRecomputeTaskParams,
) -> Dict[str, Any]:
    """
    Get a single CMDB Multisource Recompute Task by sys_id, including a
    per-CI status breakdown (ready/processed/skipped) from its child
    cmdb_multisource_recomp_task_ci rows.

    Processing is asynchronous and runs inside a Java API
    (SNC.MultiSourceScriptableApi), not independently observable — an empty
    complete_percentage and no child rows shortly after creation is normal,
    not a failure. Confirmed live: the only externally visible processing
    job for this queue ("CMDB MultiSource Recompute Task Processor") is a
    documented "backup job to cover the case when job-chaining fails" that
    only runs every 2 hours; the primary trigger is not observable via the
    Table API.

    Args:
        config: Server configuration.
        auth_manager: Authentication manager.
        params: Parameters identifying the recompute task.

    Returns:
        Dictionary with the task and its child CI status breakdown.
    """
    if not _is_sys_id(params.sys_id):
        return {
            "success": False,
            "message": f"'{params.sys_id}' is not a valid sys_id (32-character hex).",
        }

    headers = auth_manager.get_headers()
    try:
        response = http_request(auth_manager, "GET",
            f"{config.api_url}/table/cmdb_multisource_recomp_task/{params.sys_id}",
            params={"sysparm_display_value": "true", "sysparm_exclude_reference_link": "true"},
            headers=headers,
            timeout=config.timeout,
        )
        if response.status_code == 404:
            return {"success": False, "message": f"Recompute task not found: {params.sys_id}"}
        response.raise_for_status()
        task_row = response.json().get("result", {})
    except requests.RequestException as e:
        logger.error(f"Failed to fetch CMDB Multisource Recompute Task: {e}")
        return {"success": False, "message": f"Failed to fetch recompute task: {str(e)}"}

    try:
        ci_response = http_request(auth_manager, "GET",
            f"{config.api_url}/table/cmdb_multisource_recomp_task_ci",
            params={
                "sysparm_query": f"recompute_task_id={params.sys_id}",
                "sysparm_fields": "status",
                "sysparm_limit": _RECOMPUTE_TASK_CI_STATUS_SAMPLE_LIMIT,
            },
            headers=headers,
            timeout=config.timeout,
        )
        ci_response.raise_for_status()
        ci_rows = ci_response.json().get("result", [])
    except requests.RequestException as e:
        logger.error(f"Failed to fetch child CI rows for recompute task {params.sys_id}: {e}")
        ci_rows = []

    status_counts = {"ready": 0, "processed": 0, "skipped": 0}
    for row in ci_rows:
        status = row.get("status")
        if status in status_counts:
            status_counts[status] += 1

    result = _multisource_recompute_task_summary(task_row)
    result["ci_status_counts"] = status_counts
    result["ci_status_counts_capped"] = len(ci_rows) >= _RECOMPUTE_TASK_CI_STATUS_SAMPLE_LIMIT

    return {
        "success": True,
        "message": f"Recompute task {result.get('number') or params.sys_id} retrieved",
        "recompute_task": result,
    }


def _estimate_recompute_candidate_count(
    config: ServerConfig, auth_manager: AuthManager, table: str, include_derived_classes: bool
) -> Optional[int]:
    """
    Best-effort advisory estimate of how many CIs a recompute would touch,
    via the Stats API — not the platform's own recompute-scoping logic
    (that runs inside SNC.MultiSourceScriptableApi and isn't independently
    verifiable). Used only to warn before the course-documented 100,000-CI
    limit, never to block: this platform's actual behavior at that limit
    (hard reject vs. silent cap vs. batching) was not confirmed live — no
    class of that size exists on this instance, and generating one just to
    test the limit would be reckless. Returns None (never raises) on
    failure, since a failed estimate shouldn't block the real trigger.
    """
    query = "" if include_derived_classes else f"sys_class_name={table}"
    try:
        response = http_request(auth_manager, "GET",
            f"{config.api_url}/stats/{table}",
            params={"sysparm_query": query, "sysparm_count": "true"},
            headers=auth_manager.get_headers(),
            timeout=config.timeout,
        )
        response.raise_for_status()
        count = response.json().get("result", {}).get("stats", {}).get("count")
        return int(count) if count is not None else None
    except (requests.RequestException, TypeError, ValueError) as e:
        logger.warning(f"Could not estimate recompute candidate count for '{table}': {e}")
        return None


class CreateCmdbMultisourceRecomputeTaskParams(BaseModel):
    """Parameters for triggering a CMDB Multisource Recompute Task (cmdb_multisource_recomp_task)."""

    table: str = Field(..., description="Target class to recompute, e.g. 'cmdb_ci_win_server'")
    include_derived_classes: bool = Field(
        False,
        description=(
            "Whether to also recompute classes derived from `table`. The course "
            "recommends leaving this off and targeting the specific class that "
            "changed, rather than scoping higher in the class hierarchy."
        ),
    )
    hard_delete: bool = Field(False, description="Advanced option, passed through as-is")
    source_to_ignore: Optional[str] = Field(
        None,
        description=(
            "Discovery source to exclude from the recompute, e.g. when that "
            "source is found to be invalid. Validated against cmdb_ci's "
            "discovery_source choice list before writing, same as the other "
            "source-name fields in this module."
        ),
    )


def create_cmdb_multisource_recompute_task(
    config: ServerConfig,
    auth_manager: AuthManager,
    params: CreateCmdbMultisourceRecomputeTaskParams,
) -> Dict[str, Any]:
    """
    Trigger a CMDB Multisource Recompute Task (cmdb_multisource_recomp_task)
    — the same table the CI Class Manager's "Recompute" button writes to.
    Recomputes CI attribute values for `table` against the *current*
    Reconciliation / Dynamic Reconciliation / Data Refresh / IRE Data Source
    Rules, so a rule change actually takes effect on CIs that already exist
    (a rule change alone only affects future Discovery runs, not the
    existing CMDB record).

    table is validated with _validate_cmdb_table before writing — confirmed
    live that the platform itself does not validate class_to_recompute (an
    invented table name is accepted with HTTP 201, no business rule catches
    it, unlike every rule table earlier in this module). source_to_ignore,
    if given, is validated against the discovery_source choice list
    (reusing _get_discovery_source_choices). Before writing, a rough
    advisory CI count is estimated via the Stats API; a warning is added to
    the response (the task is still created) if it exceeds the course's
    documented 100,000-CI limit — see _estimate_recompute_candidate_count
    for why this can only warn, not enforce.

    Processing is asynchronous; poll get_cmdb_multisource_recompute_task for
    progress, and cross-check actual effect via list_cmdb_multisource_data /
    list_cmdb_multisource_value_conflicts.

    Args:
        config: Server configuration.
        auth_manager: Authentication manager.
        params: Parameters for the recompute task.

    Returns:
        Dictionary with the created task and an advisory scope estimate.
    """
    table_error = _validate_cmdb_table(config, auth_manager, params.table)
    if table_error:
        return {"success": False, "message": table_error}

    if params.source_to_ignore:
        try:
            valid_sources = _get_discovery_source_choices(config, auth_manager)
        except requests.RequestException as e:
            logger.error(f"Failed to validate source_to_ignore: {e}")
            return {"success": False, "message": f"Failed to validate source_to_ignore: {str(e)}"}
        if valid_sources and params.source_to_ignore not in valid_sources:
            return {
                "success": False,
                "message": (
                    f"'{params.source_to_ignore}' is not a known discovery_source value. "
                    f"Valid values: {', '.join(valid_sources)}"
                ),
            }

    estimated_count = _estimate_recompute_candidate_count(
        config, auth_manager, params.table, params.include_derived_classes
    )
    warning = None
    if estimated_count is not None and estimated_count > _RECOMPUTE_CI_COUNT_WARNING_THRESHOLD:
        warning = (
            f"Advisory: an estimated {estimated_count} CIs would be in scope, above the "
            "course-documented 100,000-CI recompute limit. The task is created anyway — "
            "this platform's actual behavior at that limit (reject/cap/batch) was not "
            "verified live. Consider narrowing the scope (include_derived_classes=false, "
            "a more specific class) instead."
        )

    payload: Dict[str, Any] = {
        "class_to_recompute": params.table,
        "include_derived_classes": str(params.include_derived_classes).lower(),
        "hard_delete": str(params.hard_delete).lower(),
    }
    if params.source_to_ignore:
        payload["source_to_ignore"] = params.source_to_ignore

    try:
        response = http_request(auth_manager, "POST",
            f"{config.api_url}/table/cmdb_multisource_recomp_task",
            json=payload,
            headers=auth_manager.get_headers(),
            timeout=config.timeout,
        )
        response.raise_for_status()
    except requests.HTTPError as e:
        detail = _extract_servicenow_error_detail(e.response) if e.response is not None else None
        message = detail or str(e)
        logger.error(f"Failed to create CMDB Multisource Recompute Task: {message}")
        return {"success": False, "message": f"Failed to create recompute task: {message}"}
    except requests.RequestException as e:
        logger.error(f"Failed to create CMDB Multisource Recompute Task: {e}")
        return {"success": False, "message": f"Failed to create recompute task: {str(e)}"}

    result = response.json().get("result", {})
    task = _multisource_recompute_task_summary(result)
    message = f"Recompute task {task.get('number')} created for '{params.table}'"
    if warning:
        message += f". {warning}"

    return {
        "success": True,
        "message": message,
        "recompute_task": task,
        "estimated_ci_count": estimated_count,
        "warning": warning,
    }


# ---------------------------------------------------------------------------
# CMDB Multisource CMDB (CMDB 360) Status
# ---------------------------------------------------------------------------


class GetMultisourceCmdbStatusParams(BaseModel):
    """Parameters for checking Multisource CMDB (CMDB 360) enablement (none needed)."""


def get_multisource_cmdb_status(
    config: ServerConfig,
    auth_manager: AuthManager,
    params: GetMultisourceCmdbStatusParams,
) -> Dict[str, Any]:
    """
    Check whether Multisource CMDB (CMDB 360) is enabled.

    This is a prerequisite for CMDB Dynamic Reconciliation Rules to have any
    effect — without it, Dynamic Rules can still be created but are inert,
    since there is no Multisource CMDB data for them to pick a value from.
    Reads exactly two named system properties (not a generic sys_properties
    lookup, to avoid opening up arbitrary property access).

    Args:
        config: Server configuration.
        auth_manager: Authentication manager.
        params: No parameters needed.

    Returns:
        Dictionary with both property values as booleans.
    """
    property_names = [
        "glide.identification_engine.multisource_enabled",
        "glide.identification_engine.multisource_cmdb_ci_enabled",
    ]
    try:
        response = http_request(auth_manager, "GET",
            f"{config.api_url}/table/sys_properties",
            params={
                "sysparm_query": f"nameIN{','.join(property_names)}",
                "sysparm_fields": "name,value",
                "sysparm_limit": len(property_names),
            },
            headers=auth_manager.get_headers(),
            timeout=config.timeout,
        )
        response.raise_for_status()
    except requests.RequestException as e:
        logger.error(f"Failed to check Multisource CMDB status: {e}")
        return {"success": False, "message": f"Failed to check Multisource CMDB status: {str(e)}"}

    values = {row["name"]: row.get("value") == "true" for row in response.json().get("result", [])}
    multisource_enabled = values.get(property_names[0], False)
    multisource_cmdb_ci_enabled = values.get(property_names[1], False)

    return {
        "success": True,
        "message": (
            f"Multisource CMDB is {'enabled' if multisource_enabled else 'disabled'}; "
            f"CMDB CI class data capture is "
            f"{'enabled' if multisource_cmdb_ci_enabled else 'disabled'}"
        ),
        "multisource_enabled": multisource_enabled,
        "multisource_cmdb_ci_enabled": multisource_cmdb_ci_enabled,
    }


# ---------------------------------------------------------------------------
# CMDB Dynamic Reconciliation Rules (cmdb_dynamic_reconciliation_definition)
# ---------------------------------------------------------------------------
#
# Unlike cmdb_reconciliation_definition, this table has no discovery_source
# or priority — each row already fully determines how a class+attribute's
# value is picked (first/most/last reported, or largest/smallest numeric
# value) from Multisource CMDB data, rather than from a fixed source
# ranking. Per the course material, a Dynamic Rule always takes precedence
# over a Static Reconciliation Rule for the same class+attribute when both
# exist — this module doesn't enforce that (there's nothing to enforce, the
# platform just behaves that way), but the orchestrating skill checks for
# and surfaces that interaction.


class ListCmdbDynamicReconciliationRulesParams(BaseModel):
    """Parameters for listing/searching CMDB Dynamic Reconciliation Rules."""

    table: Optional[str] = Field(
        None,
        description=(
            "Filter by applies_to (CMDB class), e.g. 'cmdb_ci_computer'. Must be cmdb_ci "
            "or one of its extending tables if provided."
        ),
    )
    attribute: Optional[str] = Field(
        None,
        description="Filter to rules governing this attribute, e.g. 'ram'.",
    )
    active: Optional[bool] = Field(None, description="Filter by active status")
    limit: int = Field(50, description="Maximum number of rules to return")
    offset: int = Field(0, description="Offset for pagination")


def _dynamic_reconciliation_rule_summary(item: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "sys_id": item.get("sys_id"),
        "name": item.get("name"),
        "applies_to": item.get("applies_to"),
        "attributes": [a for a in (item.get("attributes") or "").split(",") if a],
        "rule_type": item.get("rule_type"),
        "active": item.get("active") == "true",
        "condition": item.get("condition"),
        "sys_overrides": _display(item.get("sys_overrides")),
        "created_on": item.get("sys_created_on"),
        "updated_on": item.get("sys_updated_on"),
    }


def list_cmdb_dynamic_reconciliation_rules(
    config: ServerConfig,
    auth_manager: AuthManager,
    params: ListCmdbDynamicReconciliationRulesParams,
) -> Dict[str, Any]:
    """
    List/search CMDB Dynamic Reconciliation Rules (cmdb_dynamic_reconciliation_definition).

    Use this to check existing coverage before creating or modifying a rule
    — e.g. to spot two active rules for the same class+attribute (a real
    conflict, since there's no priority field to resolve it), or an existing
    rule on a parent/child class.

    Args:
        config: Server configuration.
        auth_manager: Authentication manager.
        params: Parameters for listing rules.

    Returns:
        Dictionary with a list of matching Dynamic Reconciliation Rules.
    """
    if params.table:
        table_error = _validate_cmdb_table(config, auth_manager, params.table)
        if table_error:
            return {"success": False, "message": table_error, "dynamic_reconciliation_rules": []}

    api_url = f"{config.api_url}/table/cmdb_dynamic_reconciliation_definition"

    filters = []
    if params.table:
        filters.append(f"applies_to={params.table}")
    if params.active is not None:
        filters.append(f"active={str(params.active).lower()}")

    query_params: Dict[str, Any] = {
        "sysparm_query": "^".join(filters),
        "sysparm_display_value": "true",
        "sysparm_exclude_reference_link": "true",
    }
    # `attribute` is a comma-separated Field List, filtered client-side for
    # the same reason as list_cmdb_reconciliation_rules (avoid LIKE false
    # positives, e.g. 'ram' matching 'dram_size').
    if params.attribute:
        query_params["sysparm_limit"] = 1000
    else:
        query_params["sysparm_limit"] = params.limit
        query_params["sysparm_offset"] = params.offset

    try:
        response = http_request(auth_manager, "GET",
            api_url,
            params=query_params,
            headers=auth_manager.get_headers(),
            timeout=config.timeout,
        )
        response.raise_for_status()
        rows = response.json().get("result", [])
    except requests.RequestException as e:
        logger.error(f"Failed to list CMDB Dynamic Reconciliation Rules: {e}")
        return {
            "success": False,
            "message": f"Failed to list CMDB Dynamic Reconciliation Rules: {str(e)}",
            "dynamic_reconciliation_rules": [],
        }

    rules = [_dynamic_reconciliation_rule_summary(row) for row in rows]
    truncated = params.attribute and len(rows) >= 1000

    if params.attribute:
        rules = [r for r in rules if params.attribute in r["attributes"]]
        rules = rules[params.offset : params.offset + params.limit]

    message = f"Found {len(rules)} Dynamic Reconciliation Rules"
    if truncated:
        message += (
            " (warning: the underlying fetch hit its 1000-row cap before attribute-filtering — "
            "narrow with `table` to rule out missed matches)"
        )

    return {
        "success": True,
        "message": message,
        "dynamic_reconciliation_rules": rules,
    }


class CreateCmdbDynamicReconciliationRuleParams(BaseModel):
    """Parameters for creating a single CMDB Dynamic Reconciliation Rule."""

    table: str = Field(
        ...,
        description=(
            "Target CMDB class (applies_to), e.g. 'cmdb_ci_computer'. Must be cmdb_ci or "
            "one of its extending tables — call list_cmdb_ci_tables() to see valid values."
        ),
    )
    attributes: List[str] = Field(
        ...,
        min_length=1,
        description=(
            "Attribute field names this rule governs, e.g. ['ram']. Required — unlike "
            "static Reconciliation Rules, Dynamic Rules have no documented whole-class case."
        ),
    )
    rule_type: Literal[
        "first_reported", "most_reported", "last_reported", "largest_value", "smallest_value"
    ] = Field(
        ...,
        description=(
            "How to pick the value from Multisource CMDB data. 'largest_value' and "
            "'smallest_value' only apply to numeric attributes (Integer/Decimal/Long/"
            "Floating Point Number) — validated against the target table's real field "
            "types before writing."
        ),
    )
    condition: Optional[str] = Field(
        None, description="Optional encoded query restricting when this rule applies"
    )
    active: bool = Field(True, description="Whether this rule is active")
    name: Optional[str] = Field(None, description="Rule label; defaults to a generated name")


def create_cmdb_dynamic_reconciliation_rule(
    config: ServerConfig,
    auth_manager: AuthManager,
    params: CreateCmdbDynamicReconciliationRuleParams,
) -> Dict[str, Any]:
    """
    Create a CMDB Dynamic Reconciliation Rule (cmdb_dynamic_reconciliation_definition).

    Unlike create_cmdb_reconciliation_rule, this writes a single row — Dynamic
    Rules have no discovery_source/priority ladder, since the value is picked
    from Multisource CMDB data rather than a fixed source ranking. Every
    attribute is validated against the target table's real fields first, and
    if rule_type is largest_value/smallest_value, every attribute must also
    be numerically typed. Does not check whether a rule already exists for
    this class+attribute in ServiceNow, or whether a Static Reconciliation
    Rule exists that this rule would supersede — that cross-check is the
    orchestrating skill's job (via list_cmdb_dynamic_reconciliation_rules and
    list_cmdb_reconciliation_rules).

    Args:
        config: Server configuration.
        auth_manager: Authentication manager.
        params: Parameters describing the rule.

    Returns:
        Dictionary with the created Dynamic Reconciliation Rule.
    """
    table_error = _validate_cmdb_table(config, auth_manager, params.table)
    if table_error:
        return {"success": False, "message": table_error}

    try:
        fields_by_name = {
            f["field"]: f for f in _get_table_fields(config, auth_manager, params.table)
        }
    except requests.RequestException as e:
        logger.error(f"Failed to validate dynamic reconciliation rule attributes: {e}")
        return {"success": False, "message": f"Failed to validate attributes: {str(e)}"}

    unknown = set(params.attributes) - set(fields_by_name)
    if unknown:
        return {
            "success": False,
            "message": (
                f"Unknown attribute(s) on {params.table}: {', '.join(sorted(unknown))}. "
                f"Call list_itom_table_fields(table='{params.table}') to see valid field names."
            ),
        }

    if params.rule_type in ("largest_value", "smallest_value"):
        non_numeric = sorted(
            a for a in params.attributes if fields_by_name[a].get("type") not in _NUMERIC_FIELD_TYPES
        )
        if non_numeric:
            return {
                "success": False,
                "message": (
                    f"rule_type '{params.rule_type}' only applies to numeric attributes "
                    f"(Integer/Decimal/Long/Floating Point Number); not numeric on "
                    f"{params.table}: {', '.join(non_numeric)}."
                ),
            }

    attributes_str = ",".join(params.attributes)
    name = params.name or f"{params.table}: {attributes_str} ({params.rule_type})"
    headers = auth_manager.get_headers()

    try:
        response = http_request(auth_manager, "POST",
            f"{config.api_url}/table/cmdb_dynamic_reconciliation_definition",
            json={
                "applies_to": params.table,
                "attributes": attributes_str,
                "rule_type": params.rule_type,
                "condition": params.condition or "",
                "active": str(params.active).lower(),
                "name": name,
            },
            headers=headers,
            timeout=config.timeout,
        )
        response.raise_for_status()
    except requests.RequestException as e:
        logger.error(f"Failed to create Dynamic Reconciliation Rule: {e}")
        return {"success": False, "message": f"Failed to create Dynamic Reconciliation Rule: {str(e)}"}

    result = response.json().get("result", {})
    result_sys_id = result.get("sys_id")

    # Defense-in-depth: cmdb_reconciliation_definition (the sibling static-rule
    # table) was found to silently drop a field on write despite passing
    # validation, for reasons no ACL/business rule explained — verify this
    # table doesn't do the same for the fields that define the rule's behavior.
    if result.get("rule_type") != params.rule_type or result.get("attributes") != attributes_str:
        logger.error(
            f"Dynamic Reconciliation Rule {result_sys_id} did not persist as sent "
            "(rule_type/attributes mismatch) — rolling back."
        )
        try:
            http_request(auth_manager, "DELETE",
                f"{config.api_url}/table/cmdb_dynamic_reconciliation_definition/{result_sys_id}",
                headers=headers,
                timeout=config.timeout,
            )
        except requests.RequestException:
            logger.error(f"Failed to roll back Dynamic Reconciliation Rule {result_sys_id}")
        return {
            "success": False,
            "message": (
                "Dynamic Reconciliation Rule was created but rule_type/attributes did not "
                "persist as sent — rolled back rather than report a broken rule as success."
            ),
        }

    return {
        "success": True,
        "message": f"Dynamic Reconciliation Rule '{name}' created for {params.table}",
        "dynamic_reconciliation_rule": _dynamic_reconciliation_rule_summary(result),
    }


class UpdateCmdbDynamicReconciliationRuleParams(BaseModel):
    """Parameters for updating a single CMDB Dynamic Reconciliation Rule by sys_id."""

    sys_id: str = Field(
        ..., description="sys_id of the cmdb_dynamic_reconciliation_definition row to update"
    )
    rule_type: Optional[
        Literal["first_reported", "most_reported", "last_reported", "largest_value", "smallest_value"]
    ] = Field(None, description="New rule type")
    condition: Optional[str] = Field(None, description="New encoded query condition")
    active: Optional[bool] = Field(None, description="New active state")
    name: Optional[str] = Field(None, description="New rule label")


def update_cmdb_dynamic_reconciliation_rule(
    config: ServerConfig,
    auth_manager: AuthManager,
    params: UpdateCmdbDynamicReconciliationRuleParams,
) -> Dict[str, Any]:
    """
    Update a single CMDB Dynamic Reconciliation Rule, identified by its exact sys_id.

    Only rule_type, condition, active, and name can be changed. The rule's
    class (applies_to) and attributes cannot be updated through this tool —
    they define the rule's identity. To retarget a rule at different
    attributes, create a new one and deactivate the old one instead.

    Args:
        config: Server configuration.
        auth_manager: Authentication manager.
        params: Parameters identifying the rule and the fields to update.

    Returns:
        Dictionary with the result of the update.
    """
    if not _is_sys_id(params.sys_id):
        return {
            "success": False,
            "message": (
                f"'{params.sys_id}' is not a valid sys_id (32-character hex). "
                "update_cmdb_dynamic_reconciliation_rule only updates rows by exact sys_id."
            ),
        }

    headers = auth_manager.get_headers()
    fields: Dict[str, Any] = {}
    if params.condition is not None:
        fields["condition"] = params.condition
    if params.active is not None:
        fields["active"] = str(params.active).lower()
    if params.name is not None:
        fields["name"] = params.name

    if params.rule_type is not None:
        if params.rule_type in ("largest_value", "smallest_value"):
            try:
                get_response = http_request(auth_manager, "GET",
                    f"{config.api_url}/table/cmdb_dynamic_reconciliation_definition/{params.sys_id}",
                    headers=headers,
                    timeout=config.timeout,
                )
                if get_response.status_code == 404:
                    return {
                        "success": False,
                        "message": f"Dynamic Reconciliation Rule not found: {params.sys_id}",
                    }
                get_response.raise_for_status()
            except requests.RequestException as e:
                logger.error(f"Failed to fetch Dynamic Reconciliation Rule for update: {e}")
                return {
                    "success": False,
                    "message": f"Failed to fetch Dynamic Reconciliation Rule: {str(e)}",
                }

            existing = get_response.json().get("result", {})
            existing_table = existing.get("applies_to")
            existing_attributes = [a for a in (existing.get("attributes") or "").split(",") if a]

            try:
                table_fields = {
                    f["field"]: f for f in _get_table_fields(config, auth_manager, existing_table)
                }
            except requests.RequestException as e:
                logger.error(f"Failed to validate numeric attributes: {e}")
                return {"success": False, "message": f"Failed to validate attributes: {str(e)}"}

            non_numeric = sorted(
                a
                for a in existing_attributes
                if table_fields.get(a, {}).get("type") not in _NUMERIC_FIELD_TYPES
            )
            if non_numeric:
                return {
                    "success": False,
                    "message": (
                        f"rule_type '{params.rule_type}' only applies to numeric attributes; "
                        f"not numeric on {existing_table}: {', '.join(non_numeric)}."
                    ),
                }
        fields["rule_type"] = params.rule_type

    if not fields:
        return {"success": False, "message": "No fields provided to update."}

    try:
        response = http_request(auth_manager, "PUT",
            f"{config.api_url}/table/cmdb_dynamic_reconciliation_definition/{params.sys_id}",
            json=fields,
            headers=headers,
            timeout=config.timeout,
        )
        if response.status_code == 404:
            return {
                "success": False,
                "message": f"Dynamic Reconciliation Rule not found: {params.sys_id}",
            }
        response.raise_for_status()
    except requests.RequestException as e:
        logger.error(f"Failed to update Dynamic Reconciliation Rule: {e}")
        return {
            "success": False,
            "message": f"Failed to update Dynamic Reconciliation Rule: {str(e)}",
        }

    result = response.json().get("result", {})
    return {
        "success": True,
        "message": f"Dynamic Reconciliation Rule {result.get('name', params.sys_id)} updated successfully",
        "dynamic_reconciliation_rule": {
            "sys_id": result.get("sys_id"),
            "name": result.get("name"),
            "updated_fields": sorted(fields.keys()),
            "updated_on": result.get("sys_updated_on"),
        },
    }


# ---------------------------------------------------------------------------
# CMDB Multisource Data (cmdb_multisource_data), decoded via
# cmdb_multisource_column_metadata
# ---------------------------------------------------------------------------


_MULTISOURCE_COLUMN_METADATA_CACHE: Optional[List[Dict[str, str]]] = None


def _get_multisource_column_metadata(
    config: ServerConfig, auth_manager: AuthManager
) -> List[Dict[str, str]]:
    """
    Fetch (and cache) cmdb_multisource_column_metadata: the ``table`` +
    ``field`` (real attribute name) -> ``ms_table_field`` (e.g. "Col 36")
    rows that cmdb_multisource_data's generic col0..col54 schema is decoded
    through. Confirmed live: this is a static, plugin-shipped configuration
    table (134 rows on the verification instance) — it exists and is fully
    populated independent of whether any real Multisource data has ever been
    captured, unlike cmdb_multisource_data itself.
    """
    global _MULTISOURCE_COLUMN_METADATA_CACHE
    # Truthy check, not `is not None`: see _get_discovery_source_choices for
    # why an empty result must not be cached as if it were the real table.
    if _MULTISOURCE_COLUMN_METADATA_CACHE:
        return _MULTISOURCE_COLUMN_METADATA_CACHE

    response = http_request(auth_manager, "GET",
        f"{config.api_url}/table/cmdb_multisource_column_metadata",
        params={"sysparm_fields": "table,field,ms_table_field", "sysparm_limit": 1000},
        headers=auth_manager.get_headers(),
        timeout=config.timeout,
    )
    response.raise_for_status()
    rows = response.json().get("result", [])
    if rows:
        _MULTISOURCE_COLUMN_METADATA_CACHE = rows
    return rows


def _get_class_ancestors(config: ServerConfig, auth_manager: AuthManager, table: str) -> List[str]:
    """Return `table` and its ancestors, child-first, ending at cmdb_ci."""
    parent_by_name = {
        t["name"]: t.get("parent_table") for t in _get_cmdb_ci_tables(config, auth_manager)
    }
    chain = []
    current: Optional[str] = table
    seen = set()
    while current and current not in seen:
        chain.append(current)
        seen.add(current)
        current = parent_by_name.get(current)
    return chain


def _get_multisource_column_mapping_for_class(
    config: ServerConfig, auth_manager: AuthManager, table: str
) -> Dict[str, str]:
    """
    Compute the attribute -> colN mapping for `table`, merged across its
    class hierarchy exactly like ServiceNow's own out-of-box
    MultiSourceQueryProcessor._getMultisourceColumnMappingByClass (read
    directly from its script source, not guessed): walk from the class
    itself up to cmdb_ci, and for each attribute name, the first (most
    specific / child-most) class that defines it wins over any ancestor's
    mapping for that same attribute name.
    """
    rows = _get_multisource_column_metadata(config, auth_manager)
    by_class: Dict[str, Dict[str, str]] = {}
    for row in rows:
        by_class.setdefault(row["table"], {})[row["field"]] = row["ms_table_field"]

    merged: Dict[str, str] = {}
    for class_name in _get_class_ancestors(config, auth_manager, table):
        for field, ms_col in by_class.get(class_name, {}).items():
            if field not in merged:
                merged[field] = ms_col.lower().replace(" ", "")
    return merged


class GetCmdbMultisourceColumnMappingParams(BaseModel):
    """Parameters for getting the attribute -> column mapping for a CMDB class."""

    table: str = Field(..., description="Target class, e.g. 'cmdb_ci_computer'")


def get_cmdb_multisource_column_mapping(
    config: ServerConfig,
    auth_manager: AuthManager,
    params: GetCmdbMultisourceColumnMappingParams,
) -> Dict[str, Any]:
    """
    Get the attribute -> cmdb_multisource_data column mapping for a class.

    cmdb_multisource_data stores every source's reported value through a
    generic col0..col54 schema. Which real attribute each column represents
    is defined per-class in cmdb_multisource_column_metadata (an
    out-of-box, plugin-shipped table, confirmed live to exist and be fully
    populated independent of whether any real Multisource data has been
    captured yet) and merged across the class hierarchy exactly like the
    platform's own logic: a more specific (child) class's mapping for a
    given attribute wins over a more general (ancestor) class's mapping for
    the same attribute name.

    Call this before list_cmdb_multisource_data to know which attributes
    CMDB 360 can even report for a class — an attribute with no entry here
    (for this class or any ancestor) will never show up decoded, regardless
    of whether Multisource data exists for it.

    Args:
        config: Server configuration.
        auth_manager: Authentication manager.
        params: Parameters identifying the class.

    Returns:
        Dictionary with the attribute -> column mapping.
    """
    table_error = _validate_cmdb_table(config, auth_manager, params.table)
    if table_error:
        return {"success": False, "message": table_error, "column_mapping": {}}

    try:
        mapping = _get_multisource_column_mapping_for_class(config, auth_manager, params.table)
    except requests.RequestException as e:
        logger.error(f"Failed to fetch Multisource column mapping: {e}")
        return {
            "success": False,
            "message": f"Failed to fetch Multisource column mapping: {str(e)}",
            "column_mapping": {},
        }

    return {
        "success": True,
        "message": (
            f"Found {len(mapping)} mapped attribute(s) for {params.table} (including "
            "those inherited from ancestor classes)"
            if mapping
            else f"No CMDB 360 column mapping known for {params.table} or its ancestors"
        ),
        "column_mapping": mapping,
    }


def _multisource_data_record(row: Dict[str, Any], attribute_by_col: Dict[str, str]) -> Dict[str, Any]:
    populated = {k: v for k, v in row.items() if k.startswith("col") and v not in (None, "")}
    values: Dict[str, Any] = {}
    unmapped_columns: Dict[str, Any] = {}
    for col_key, value in populated.items():
        attribute = attribute_by_col.get(col_key)
        if attribute:
            values[attribute] = value
        else:
            unmapped_columns[col_key] = value

    return {
        "sys_id": row.get("sys_id"),
        "ci": _display(row.get("ci")),
        "class": row.get("class"),
        "discovery_source": row.get("discovery_source"),
        "cmdb_reference": _display(row.get("cmdb_reference")),
        "values": values,
        "unmapped_columns": unmapped_columns,
    }


class ListCmdbMultisourceDataParams(BaseModel):
    """Parameters for listing CMDB 360 (Multisource) data."""

    ci: Optional[str] = Field(None, description="Filter by CI sys_id")
    table: Optional[str] = Field(
        None, description="Filter by class, e.g. 'cmdb_ci_computer'. Must be cmdb_ci or an extending table."
    )
    limit: int = Field(20, description="Maximum number of records to return")
    offset: int = Field(0, description="Offset for pagination")


def list_cmdb_multisource_data(
    config: ServerConfig,
    auth_manager: AuthManager,
    params: ListCmdbMultisourceDataParams,
) -> Dict[str, Any]:
    """
    List CMDB 360 (Multisource) data (cmdb_multisource_data), decoded into
    real attribute names where a mapping is known.

    Each row is one source's reported values for one CI. Populated columns
    are decoded via get_cmdb_multisource_column_mapping's hierarchy-aware
    merge logic into `values: {attribute: value}`; any populated column with
    no known mapping (for this row's class or its ancestors) is still
    returned, under `unmapped_columns: {colN: value}`, rather than silently
    dropped. `discovery_source` is included per row — this is what lets a
    caller compare what different sources reported for the same CI (see
    list_cmdb_multisource_value_conflicts for a ready-made diff across
    sources).

    Args:
        config: Server configuration.
        auth_manager: Authentication manager.
        params: Parameters for listing Multisource data.

    Returns:
        Dictionary with matching, decoded rows.
    """
    if params.table:
        table_error = _validate_cmdb_table(config, auth_manager, params.table)
        if table_error:
            return {"success": False, "message": table_error, "multisource_data": []}

    filters = []
    if params.ci:
        filters.append(f"ci={params.ci}")
    if params.table:
        filters.append(f"class={params.table}")

    query_params: Dict[str, Any] = {
        "sysparm_limit": params.limit,
        "sysparm_offset": params.offset,
        "sysparm_display_value": "true",
        "sysparm_exclude_reference_link": "true",
    }
    if filters:
        query_params["sysparm_query"] = "^".join(filters)

    try:
        response = http_request(auth_manager, "GET",
            f"{config.api_url}/table/cmdb_multisource_data",
            params=query_params,
            headers=auth_manager.get_headers(),
            timeout=config.timeout,
        )
        response.raise_for_status()
        rows = response.json().get("result", [])
    except requests.RequestException as e:
        logger.error(f"Failed to list CMDB Multisource data: {e}")
        return {
            "success": False,
            "message": f"Failed to list CMDB Multisource data: {str(e)}",
            "multisource_data": [],
        }

    mapping_by_class: Dict[str, Dict[str, str]] = {}
    for row in rows:
        row_class = row.get("class")
        if row_class and row_class not in mapping_by_class:
            try:
                col_mapping = _get_multisource_column_mapping_for_class(
                    config, auth_manager, row_class
                )
            except requests.RequestException as e:
                logger.error(f"Failed to fetch Multisource column mapping for {row_class}: {e}")
                col_mapping = {}
            mapping_by_class[row_class] = {col: attr for attr, col in col_mapping.items()}

    records = [
        _multisource_data_record(row, mapping_by_class.get(row.get("class"), {})) for row in rows
    ]

    return {
        "success": True,
        "message": f"Found {len(records)} Multisource data record(s)",
        "multisource_data": records,
    }


class ListCmdbMultisourceValueConflictsParams(BaseModel):
    """Parameters for finding cross-source value conflicts for one CI."""

    ci: str = Field(..., description="CI sys_id to check")
    attribute: Optional[str] = Field(
        None, description="Restrict to a single attribute name, e.g. 'ram'"
    )


def list_cmdb_multisource_value_conflicts(
    config: ServerConfig,
    auth_manager: AuthManager,
    params: ListCmdbMultisourceValueConflictsParams,
) -> Dict[str, Any]:
    """
    Find attributes where different data sources report different values
    for one CI, via cmdb_multisource_data — the "where does source A
    diverge from source B" audit use case.

    Each row in cmdb_multisource_data is one source's reported values for a
    CI; this fetches every row for the given CI, decodes each via the same
    hierarchy-aware column mapping as list_cmdb_multisource_data, and groups
    the decoded values by attribute across sources. Only attributes where 2
    or more sources report a *different* value are returned — agreement
    across sources is not a conflict and is omitted. With 0 or 1 source
    reporting any data for this CI, there is nothing to compare yet; this is
    reported plainly rather than implying a (non-existent) conflict-free
    result.

    Args:
        config: Server configuration.
        auth_manager: Authentication manager.
        params: Parameters identifying the CI (and optional attribute filter).

    Returns:
        Dictionary with conflicting attributes and each source's value.
    """
    try:
        response = http_request(auth_manager, "GET",
            f"{config.api_url}/table/cmdb_multisource_data",
            params={
                "sysparm_query": f"ci={params.ci}",
                "sysparm_display_value": "true",
                "sysparm_exclude_reference_link": "true",
            },
            headers=auth_manager.get_headers(),
            timeout=config.timeout,
        )
        response.raise_for_status()
        rows = response.json().get("result", [])
    except requests.RequestException as e:
        logger.error(f"Failed to fetch Multisource data for conflict check: {e}")
        return {
            "success": False,
            "message": f"Failed to fetch Multisource data: {str(e)}",
            "conflicts": {},
        }

    if not rows:
        return {
            "success": True,
            "message": f"No Multisource data found for CI {params.ci} — nothing to compare.",
            "conflicts": {},
        }

    mapping_by_class: Dict[str, Dict[str, str]] = {}
    by_attribute: Dict[str, Dict[str, Any]] = {}
    sources_seen = set()

    for row in rows:
        row_class = row.get("class")
        source = row.get("discovery_source") or "(unknown source)"
        sources_seen.add(source)

        if row_class not in mapping_by_class:
            try:
                mapping_by_class[row_class] = _get_multisource_column_mapping_for_class(
                    config, auth_manager, row_class
                )
            except requests.RequestException as e:
                logger.error(f"Failed to fetch Multisource column mapping for {row_class}: {e}")
                mapping_by_class[row_class] = {}
        attribute_by_col = {col: attr for attr, col in mapping_by_class[row_class].items()}

        for col_key, value in row.items():
            if not col_key.startswith("col") or value in (None, ""):
                continue
            attribute = attribute_by_col.get(col_key)
            if not attribute:
                continue
            if params.attribute and attribute != params.attribute:
                continue
            by_attribute.setdefault(attribute, {})[source] = value

    if len(sources_seen) < 2:
        return {
            "success": True,
            "message": (
                f"Only {len(sources_seen)} distinct source(s) reported Multisource data for "
                f"CI {params.ci} — no cross-source comparison is possible yet."
            ),
            "conflicts": {},
        }

    conflicts = {
        attribute: values_by_source
        for attribute, values_by_source in by_attribute.items()
        if len(set(values_by_source.values())) > 1
    }

    return {
        "success": True,
        "message": (
            f"Found {len(conflicts)} attribute(s) with conflicting values across "
            f"{len(sources_seen)} sources for CI {params.ci}"
            if conflicts
            else f"No value conflicts found across {len(sources_seen)} sources for CI {params.ci}"
        ),
        "conflicts": conflicts,
    }


# ---------------------------------------------------------------------------
# Discovery Schedules (discovery_schedule)
# ---------------------------------------------------------------------------


class ListDiscoveryScheduleParams(BaseModel):
    """Parameters for listing Discovery schedules."""

    limit: int = Field(10, description="Maximum number of schedules to return")
    offset: int = Field(0, description="Offset for pagination")
    active: Optional[bool] = Field(None, description="Filter by active status")
    name: Optional[str] = Field(None, description="Filter by schedule name (partial match)")


class GetDiscoveryScheduleParams(BaseModel):
    """Parameters for fetching a single Discovery schedule."""

    schedule_id: str = Field(..., description="Schedule sys_id or exact name")


def _discovery_schedule_summary(item: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "sys_id": item.get("sys_id"),
        "name": item.get("name"),
        "active": item.get("active") == "true",
        "discover": _display(item.get("discover")),
        "run_type": _display(item.get("run_type")),
        "run_start": item.get("run_start"),
        "mid_server": _display(item.get("mid_server")),
        "location": _display(item.get("location")),
        "created_on": item.get("sys_created_on"),
        "updated_on": item.get("sys_updated_on"),
    }


def list_discovery_schedules(
    config: ServerConfig,
    auth_manager: AuthManager,
    params: ListDiscoveryScheduleParams,
) -> Dict[str, Any]:
    """
    List Discovery schedules (discovery_schedule).

    Args:
        config: Server configuration.
        auth_manager: Authentication manager.
        params: Parameters for listing schedules.

    Returns:
        Dictionary with a list of Discovery schedules.
    """
    api_url = f"{config.api_url}/table/discovery_schedule"

    query_params = {
        "sysparm_limit": params.limit,
        "sysparm_offset": params.offset,
        "sysparm_display_value": "true",
        "sysparm_exclude_reference_link": "true",
    }

    filters = []
    if params.active is not None:
        filters.append(f"active={str(params.active).lower()}")
    if params.name:
        filters.append(f"nameLIKE{params.name}")

    if filters:
        query_params["sysparm_query"] = "^".join(filters)

    try:
        response = http_request(auth_manager, "GET",
            api_url,
            params=query_params,
            headers=auth_manager.get_headers(),
            timeout=config.timeout,
        )
        response.raise_for_status()

        schedules = [
            _discovery_schedule_summary(item) for item in response.json().get("result", [])
        ]

        return {
            "success": True,
            "message": f"Found {len(schedules)} Discovery schedules",
            "discovery_schedules": schedules,
        }

    except requests.RequestException as e:
        logger.error(f"Failed to list Discovery schedules: {e}")
        return {
            "success": False,
            "message": f"Failed to list Discovery schedules: {str(e)}",
            "discovery_schedules": [],
        }


def get_discovery_schedule(
    config: ServerConfig,
    auth_manager: AuthManager,
    params: GetDiscoveryScheduleParams,
) -> Dict[str, Any]:
    """
    Fetch a single Discovery schedule (discovery_schedule).

    Args:
        config: Server configuration.
        auth_manager: Authentication manager.
        params: Parameters identifying the schedule.

    Returns:
        Dictionary with the schedule details.
    """
    try:
        item = _resolve_record(
            config, auth_manager, "discovery_schedule", params.schedule_id, ["name"]
        )
    except requests.RequestException as e:
        logger.error(f"Failed to fetch Discovery schedule: {e}")
        return {"success": False, "message": f"Failed to fetch Discovery schedule: {str(e)}"}

    if not item:
        return {
            "success": False,
            "message": f"Discovery schedule not found: {params.schedule_id}",
        }

    return {
        "success": True,
        "message": f"Discovery schedule {item.get('name')} found",
        "discovery_schedule": _discovery_schedule_summary(item),
    }


# ---------------------------------------------------------------------------
# Discovery Status (discovery_status)
# ---------------------------------------------------------------------------


class ListDiscoveryStatusParams(BaseModel):
    """Parameters for listing Discovery run statuses."""

    limit: int = Field(10, description="Maximum number of status records to return")
    offset: int = Field(0, description="Offset for pagination")
    state: Optional[str] = Field(
        None, description="Filter by state, e.g. Active, Complete, Error, Cancelled"
    )
    source: Optional[str] = Field(None, description="Filter by discovery source")


class GetDiscoveryStatusParams(BaseModel):
    """Parameters for fetching a single Discovery run status."""

    status_id: str = Field(..., description="Discovery status sys_id or number")


def _discovery_status_summary(item: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "sys_id": item.get("sys_id"),
        "number": item.get("number"),
        "state": item.get("state"),
        "source": item.get("source"),
        "discover": item.get("discover"),
        "schedule": _display(item.get("dscheduler")),
        "started": item.get("started"),
        "duration": item.get("duration"),
        "progress": item.get("progress"),
        "completed": item.get("completed"),
        "description": item.get("description"),
        "created_on": item.get("sys_created_on"),
        "updated_on": item.get("sys_updated_on"),
    }


def list_discovery_status(
    config: ServerConfig,
    auth_manager: AuthManager,
    params: ListDiscoveryStatusParams,
) -> Dict[str, Any]:
    """
    List Discovery run statuses (discovery_status).

    Args:
        config: Server configuration.
        auth_manager: Authentication manager.
        params: Parameters for listing status records.

    Returns:
        Dictionary with a list of Discovery status records.
    """
    api_url = f"{config.api_url}/table/discovery_status"

    query_params = {
        "sysparm_limit": params.limit,
        "sysparm_offset": params.offset,
        "sysparm_display_value": "true",
        "sysparm_exclude_reference_link": "true",
    }

    filters = []
    if params.state:
        filters.append(f"state={params.state}")
    if params.source:
        filters.append(f"source={params.source}")
    filters.append("ORDERBYDESCsys_created_on")

    query_params["sysparm_query"] = "^".join(filters)

    try:
        response = http_request(auth_manager, "GET",
            api_url,
            params=query_params,
            headers=auth_manager.get_headers(),
            timeout=config.timeout,
        )
        response.raise_for_status()

        statuses = [_discovery_status_summary(item) for item in response.json().get("result", [])]

        return {
            "success": True,
            "message": f"Found {len(statuses)} Discovery status records",
            "discovery_status_records": statuses,
        }

    except requests.RequestException as e:
        logger.error(f"Failed to list Discovery status records: {e}")
        return {
            "success": False,
            "message": f"Failed to list Discovery status records: {str(e)}",
            "discovery_status_records": [],
        }


def get_discovery_status(
    config: ServerConfig,
    auth_manager: AuthManager,
    params: GetDiscoveryStatusParams,
) -> Dict[str, Any]:
    """
    Fetch a single Discovery run status (discovery_status).

    Args:
        config: Server configuration.
        auth_manager: Authentication manager.
        params: Parameters identifying the status record.

    Returns:
        Dictionary with the status record details.
    """
    try:
        item = _resolve_record(
            config, auth_manager, "discovery_status", params.status_id, ["number"]
        )
    except requests.RequestException as e:
        logger.error(f"Failed to fetch Discovery status: {e}")
        return {"success": False, "message": f"Failed to fetch Discovery status: {str(e)}"}

    if not item:
        return {"success": False, "message": f"Discovery status not found: {params.status_id}"}

    return {
        "success": True,
        "message": f"Discovery status {item.get('number') or item.get('sys_id')} found",
        "discovery_status": _discovery_status_summary(item),
    }


# ---------------------------------------------------------------------------
# Discovery Logs (discovery_log)
# ---------------------------------------------------------------------------


class ListDiscoveryLogsParams(BaseModel):
    """Parameters for listing Discovery log entries."""

    limit: int = Field(10, description="Maximum number of log entries to return")
    offset: int = Field(0, description="Offset for pagination")
    status_id: Optional[str] = Field(
        None, description="Filter by parent Discovery status sys_id (a single Discovery run)"
    )
    ci_id: Optional[str] = Field(None, description="Filter by related CI sys_id")
    query: Optional[str] = Field(None, description="Free-text search in the log message")


def _discovery_log_summary(item: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "sys_id": item.get("sys_id"),
        "created_on": item.get("created_on"),
        "short_message": item.get("short_message"),
        "help": item.get("help"),
        "result_code": item.get("result_code"),
        "status": _display(item.get("status")),
        "cmdb_ci": _display(item.get("cmdb_ci")),
    }


def list_discovery_logs(
    config: ServerConfig,
    auth_manager: AuthManager,
    params: ListDiscoveryLogsParams,
) -> Dict[str, Any]:
    """
    List Discovery log entries (discovery_log).

    Args:
        config: Server configuration.
        auth_manager: Authentication manager.
        params: Parameters for listing log entries.

    Returns:
        Dictionary with a list of Discovery log entries.
    """
    api_url = f"{config.api_url}/table/discovery_log"

    query_params = {
        "sysparm_limit": params.limit,
        "sysparm_offset": params.offset,
        "sysparm_display_value": "true",
        "sysparm_exclude_reference_link": "true",
    }

    filters = []
    if params.status_id:
        filters.append(f"status={params.status_id}")
    if params.ci_id:
        filters.append(f"cmdb_ci={params.ci_id}")
    if params.query:
        filters.append(f"short_messageLIKE{params.query}")

    query_str = "^".join(filters) if filters else ""
    query_str = f"{query_str}^ORDERBYDESCcreated_on" if query_str else "ORDERBYDESCcreated_on"
    query_params["sysparm_query"] = query_str

    try:
        response = http_request(auth_manager, "GET",
            api_url,
            params=query_params,
            headers=auth_manager.get_headers(),
            timeout=config.timeout,
        )
        response.raise_for_status()

        logs = [_discovery_log_summary(item) for item in response.json().get("result", [])]

        return {
            "success": True,
            "message": f"Found {len(logs)} Discovery log entries",
            "discovery_logs": logs,
        }

    except requests.RequestException as e:
        logger.error(f"Failed to list Discovery logs: {e}")
        return {
            "success": False,
            "message": f"Failed to list Discovery logs: {str(e)}",
            "discovery_logs": [],
        }


# ---------------------------------------------------------------------------
# MID Servers (ecc_agent)
# ---------------------------------------------------------------------------


class ListMidServersParams(BaseModel):
    """Parameters for listing MID Servers."""

    limit: int = Field(10, description="Maximum number of MID Servers to return")
    offset: int = Field(0, description="Offset for pagination")
    status: Optional[str] = Field(None, description="Filter by status, e.g. Up, Down")
    validated: Optional[str] = Field(None, description="Filter by validated state")
    name: Optional[str] = Field(None, description="Filter by MID Server name (partial match)")


class GetMidServerParams(BaseModel):
    """Parameters for fetching a single MID Server."""

    mid_server_id: str = Field(..., description="MID Server sys_id or exact name")


def _mid_server_summary(item: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "sys_id": item.get("sys_id"),
        "name": item.get("name"),
        "status": item.get("status"),
        "validated": item.get("validated"),
        "ip_address": item.get("ip_address"),
        "host_name": item.get("host_name"),
        "version": item.get("version"),
        "started": item.get("started"),
        "last_refreshed": item.get("last_refreshed"),
        "unresolved_issues": item.get("unresolved_issues"),
        "created_on": item.get("sys_created_on"),
        "updated_on": item.get("sys_updated_on"),
    }


def list_mid_servers(
    config: ServerConfig,
    auth_manager: AuthManager,
    params: ListMidServersParams,
) -> Dict[str, Any]:
    """
    List MID Servers (ecc_agent).

    Args:
        config: Server configuration.
        auth_manager: Authentication manager.
        params: Parameters for listing MID Servers.

    Returns:
        Dictionary with a list of MID Servers.
    """
    api_url = f"{config.api_url}/table/ecc_agent"

    query_params = {
        "sysparm_limit": params.limit,
        "sysparm_offset": params.offset,
        "sysparm_display_value": "true",
        "sysparm_exclude_reference_link": "true",
    }

    filters = []
    if params.status:
        filters.append(f"status={params.status}")
    if params.validated:
        filters.append(f"validated={params.validated}")
    if params.name:
        filters.append(f"nameLIKE{params.name}")

    if filters:
        query_params["sysparm_query"] = "^".join(filters)

    try:
        response = http_request(auth_manager, "GET",
            api_url,
            params=query_params,
            headers=auth_manager.get_headers(),
            timeout=config.timeout,
        )
        response.raise_for_status()

        mid_servers = [_mid_server_summary(item) for item in response.json().get("result", [])]

        return {
            "success": True,
            "message": f"Found {len(mid_servers)} MID Servers",
            "mid_servers": mid_servers,
        }

    except requests.RequestException as e:
        logger.error(f"Failed to list MID Servers: {e}")
        return {
            "success": False,
            "message": f"Failed to list MID Servers: {str(e)}",
            "mid_servers": [],
        }


def get_mid_server(
    config: ServerConfig,
    auth_manager: AuthManager,
    params: GetMidServerParams,
) -> Dict[str, Any]:
    """
    Fetch a single MID Server (ecc_agent).

    Args:
        config: Server configuration.
        auth_manager: Authentication manager.
        params: Parameters identifying the MID Server.

    Returns:
        Dictionary with the MID Server details.
    """
    try:
        item = _resolve_record(config, auth_manager, "ecc_agent", params.mid_server_id, ["name"])
    except requests.RequestException as e:
        logger.error(f"Failed to fetch MID Server: {e}")
        return {"success": False, "message": f"Failed to fetch MID Server: {str(e)}"}

    if not item:
        return {"success": False, "message": f"MID Server not found: {params.mid_server_id}"}

    mid_server = _mid_server_summary(item)
    mid_server.update(
        {
            "type": item.get("type"),
            "timezone": item.get("timezone"),
            "user_name": item.get("user_name"),
            "home_dir": item.get("home_dir"),
            "host_os_version": item.get("host_os_version"),
            "host_os_distribution": item.get("host_os_distribution"),
            "idle_since": item.get("idle_since"),
            "stopped": item.get("stopped"),
        }
    )

    return {
        "success": True,
        "message": f"MID Server {mid_server.get('name')} found",
        "mid_server": mid_server,
    }
