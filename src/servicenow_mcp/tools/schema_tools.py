"""
Schema and security metadata tools for the ServiceNow MCP server.

Read, create and modify (no delete) records of:

- ``sys_dictionary``       Dictionary entries (tables and columns)
- ``sys_schema_attribute`` Dictionary attribute definitions
- ``sys_choice``           Choice list values
- ``sys_documentation``    Field labels, hints and help per language
- ``sys_security_acl``     Access controls (plus roles in ``sys_security_acl_role``)

All tools use the Table API. Things to know (Platform Administration docs):

- Creating a ``sys_dictionary`` record creates a real column. Dictionary
  changes affect all extending tables, are hard to undo, and changes on
  ``sys_*`` tables can damage the whole instance. Column names cannot be
  renamed. Custom columns carry the prefix ``u_`` (Global) or the scope prefix.
- A table's own label is the ``sys_documentation`` record with an empty element.
- Choice values are limited to 40 characters.
- Writing ``sys_security_acl`` needs the elevated role ``security_admin``; an
  integration user without an elevated session gets HTTP 403.
- New ACLs are created inactive unless ``active=true`` is passed.
"""

import logging
import re
from typing import Any, Dict, List, Literal, Optional, Tuple

from pydantic import BaseModel, Field

from servicenow_mcp.auth.auth_manager import AuthManager
from servicenow_mcp.tools.cmdb_api_tools import _call_api
from servicenow_mcp.tools.platform_api_tools import _lookup_sys_id
from servicenow_mcp.utils.config import ServerConfig

logger = logging.getLogger(__name__)

_ADMIN_HINT = "Requires the admin role."
_ACL_HINT = (
    "Writing ACLs requires the elevated role security_admin; a REST user without an elevated "
    "session is rejected."
)
_COLUMN_NAME = re.compile(r"^[a-z][a-z0-9_]*$")


# --------------------------------------------------------------------------- helpers


def _table_path(table: str, sys_id: Optional[str] = None) -> str:
    return f"/api/now/table/{table}" + (f"/{sys_id}" if sys_id else "")


def _clean(record: Dict[str, Any], keep_sys: Tuple[str, ...] = ("sys_id", "sys_updated_on", "sys_scope")) -> Dict[str, Any]:
    """Drop empty values and sys_* columns (except a few) to keep answers small."""
    return {
        k: v for k, v in record.items()
        if v not in ("", None) and (not k.startswith("sys_") or k in keep_sys)
    }


def _list(config, auth_manager, table: str, parts: List[str], fields: Optional[List[str]], limit: int,
          offset: int, action: str, role_hint: str = _ADMIN_HINT, order_by: str = "") -> Tuple[bool, Any]:
    query = [p for p in parts if p]
    if order_by:
        query.append(order_by)
    params: Dict[str, Any] = {
        "sysparm_limit": limit,
        "sysparm_offset": offset,
        "sysparm_display_value": "true",
        "sysparm_exclude_reference_link": "true",
    }
    if query:
        params["sysparm_query"] = "^".join(query)
    if fields:
        params["sysparm_fields"] = ",".join(fields)
    ok, body = _call_api(config, auth_manager, "GET", _table_path(table), action, params=params, role_hint=role_hint)
    if not ok:
        return False, body
    return True, [_clean(r) for r in body.get("result") or []]


def _write(config, auth_manager, table: str, body: Dict[str, Any], action: str, sys_id: Optional[str] = None,
           role_hint: str = _ADMIN_HINT) -> Tuple[bool, Any]:
    ok, response = _call_api(
        config, auth_manager, "PATCH" if sys_id else "POST", _table_path(table, sys_id), action,
        params={"sysparm_display_value": "true", "sysparm_exclude_reference_link": "true"},
        json=body, role_hint=role_hint,
    )
    if not ok:
        return False, response
    return True, _clean(response.get("result") or {})


def _exists(config, auth_manager, table: str, query: str) -> Tuple[Optional[str], Optional[str]]:
    """Return (sys_id of the first match or None, error)."""
    ok, body = _call_api(config, auth_manager, "GET", _table_path(table), f"Checking {table}",
                         params={"sysparm_query": query, "sysparm_fields": "sys_id", "sysparm_limit": 1})
    if not ok:
        return None, body
    rows = body.get("result") or []
    return (rows[0].get("sys_id") if rows else None), None


def _body(params: BaseModel, mapping: Dict[str, str], extra: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Map set parameters to column names; booleans become 'true'/'false'. extra_fields are added last."""
    body: Dict[str, Any] = {}
    for param, column in mapping.items():
        value = getattr(params, param, None)
        if value is not None:
            body[column] = str(value).lower() if isinstance(value, bool) else value
    body.update(extra or {})
    return body


def _fail(message: Any) -> Dict[str, Any]:
    return {"success": False, "message": message}


_EXTRA = Field(None, description="Further column values by column name, passed through unchanged")


# --------------------------------------------------------------------------- sys_dictionary

_DICT_FIELDS = [
    "sys_id", "name", "element", "column_label", "internal_type", "max_length", "active", "mandatory",
    "read_only", "display", "unique", "reference", "reference_qual", "use_reference_qualifier",
    "reference_cascade_rule", "default_value", "choice", "choice_table", "choice_field", "dependent_on_field",
    "attributes", "virtual", "calculation", "function_field", "function_definition", "audit", "comments",
    "sys_scope", "sys_updated_on",
]
_DICT_MAP = {
    "column_label": "column_label", "max_length": "max_length", "active": "active", "mandatory": "mandatory",
    "read_only": "read_only", "display": "display", "reference": "reference",
    "reference_qual": "reference_qual", "default_value": "default_value", "choice": "choice",
    "choice_table": "choice_table", "choice_field": "choice_field", "dependent_on_field": "dependent_on_field",
    "attributes": "attributes", "comments": "comments",
}


class ListDictionaryEntriesParams(BaseModel):
    """Parameters for listing dictionary entries."""

    table: Optional[str] = Field(None, description="Table name (sys_dictionary.name), e.g. 'incident'")
    element: Optional[str] = Field(None, description="Exact column name; '' or omitted with collection_only for the table record")
    element_contains: Optional[str] = Field(None, description="Columns whose name contains this text")
    internal_type: Optional[str] = Field(None, description="Field type, e.g. 'reference', 'string', 'choice'")
    reference: Optional[str] = Field(None, description="Only reference fields pointing to this table")
    collection_only: bool = Field(False, description="Only the table (collection) record, i.e. empty element")
    query: Optional[str] = Field(None, description="Additional encoded query")
    limit: int = Field(50, ge=1, le=500, description="Maximum number of entries")
    offset: int = Field(0, ge=0, description="Offset for pagination")


def list_dictionary_entries(
    config: ServerConfig, auth_manager: AuthManager, params: ListDictionaryEntriesParams
) -> Dict[str, Any]:
    """
    List dictionary entries. Only columns defined on the given table itself are
    returned; inherited columns live on the parent tables.
    """
    parts = [
        f"name={params.table}" if params.table else "",
        f"element={params.element}" if params.element else "",
        f"elementLIKE{params.element_contains}" if params.element_contains else "",
        f"internal_type={params.internal_type}" if params.internal_type else "",
        f"reference={params.reference}" if params.reference else "",
        "elementISEMPTY" if params.collection_only else "",
        params.query or "",
    ]
    ok, rows = _list(config, auth_manager, "sys_dictionary", parts, _DICT_FIELDS, params.limit, params.offset,
                     "Listing dictionary entries", order_by="ORDERBYname^ORDERBYelement")
    if not ok:
        return {**_fail(rows), "entries": []}
    return {"success": True, "message": f"Found {len(rows)} dictionary entries", "entries": rows}


class _DictionaryFields(BaseModel):
    column_label: Optional[str] = Field(None, description="Label of the column")
    max_length: Optional[int] = Field(None, description="Maximum length")
    active: Optional[bool] = Field(None, description="Active (inactive fields disappear from forms; scripts still read/write them)")
    mandatory: Optional[bool] = Field(None, description="Mandatory")
    read_only: Optional[bool] = Field(None, description="Read only")
    display: Optional[bool] = Field(None, description="Display value of the table for references")
    reference: Optional[str] = Field(None, description="Referenced table (for internal_type 'reference')")
    reference_qual: Optional[str] = Field(None, description="Reference qualifier (encoded query or javascript:)")
    default_value: Optional[str] = Field(None, description="Default value")
    choice: Optional[Literal["0", "1", "2", "3"]] = Field(
        None, description="0 none, 1 dropdown with -- None --, 2 suggestion, 3 dropdown without -- None --"
    )
    choice_table: Optional[str] = Field(None, description="Reuse the choices of this table ...")
    choice_field: Optional[str] = Field(None, description="... and this field")
    dependent_on_field: Optional[str] = Field(None, description="Field this field depends on")
    attributes: Optional[str] = Field(None, description="Attributes as 'name=value,name2=value2'")
    comments: Optional[str] = Field(None, description="Comments")
    extra_fields: Optional[Dict[str, Any]] = _EXTRA


class CreateDictionaryEntryParams(_DictionaryFields):
    """Parameters for creating a column (dictionary entry)."""

    table: str = Field(..., description="Table to add the column to")
    element: str = Field(..., description="Column name, lower case, e.g. 'u_cost_center' (cannot be renamed later)")
    internal_type: str = Field(..., description="Field type, e.g. 'string', 'integer', 'boolean', 'reference', 'glide_date_time', 'choice'")
    allow_unprefixed_name: bool = Field(
        False, description="Allow a column name without the custom prefix u_ or x_ (only for scoped/own tables)"
    )


def create_dictionary_entry(
    config: ServerConfig, auth_manager: AuthManager, params: CreateDictionaryEntryParams
) -> Dict[str, Any]:
    """Create a column on a table. This is a schema change that is hard to undo."""
    if not _COLUMN_NAME.match(params.element) or "__" in params.element:
        return _fail("element must be lower case letters, digits and single underscores, starting with a letter.")
    if not params.allow_unprefixed_name and not params.element.startswith(("u_", "x_")):
        return _fail("Custom columns need the prefix u_ (Global) or x_ (scope); pass allow_unprefixed_name=true to override.")
    if params.internal_type == "reference" and not params.reference:
        return _fail("internal_type 'reference' needs reference (the referenced table).")

    table_id, error = _exists(config, auth_manager, "sys_db_object", f"name={params.table}")
    if error:
        return _fail(error)
    if not table_id:
        return _fail(f"Table '{params.table}' does not exist.")
    existing, error = _exists(config, auth_manager, "sys_dictionary", f"name={params.table}^element={params.element}")
    if error:
        return _fail(error)
    if existing:
        return _fail(f"Column {params.table}.{params.element} already exists ({existing}); use update_dictionary_entry.")

    body = _body(params, _DICT_MAP, params.extra_fields)
    body.update({"name": params.table, "element": params.element, "internal_type": params.internal_type})
    body.setdefault("column_label", params.element)
    ok, record = _write(config, auth_manager, "sys_dictionary", body, "Creating dictionary entry")
    if not ok:
        return _fail(record)
    return {"success": True, "message": f"Created column {params.table}.{params.element}", "entry": record}


class UpdateDictionaryEntryParams(_DictionaryFields):
    """Parameters for modifying a dictionary entry. Only the given fields change."""

    sys_id: Optional[str] = Field(None, description="sys_id of the dictionary entry")
    table: Optional[str] = Field(None, description="Table name (with element) instead of sys_id")
    element: Optional[str] = Field(None, description="Column name; '' for the table record itself")
    allow_system_table: bool = Field(
        False, description="Allow changes on sys_* tables (can damage the instance, e.g. update sets)"
    )


def _dictionary_target(config, auth_manager, params) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    if params.sys_id:
        query = f"sys_id={params.sys_id}"
    elif params.table is not None and params.element is not None:
        query = f"name={params.table}^" + (f"element={params.element}" if params.element else "elementISEMPTY")
    else:
        return None, "Give sys_id, or table and element."
    ok, body = _call_api(config, auth_manager, "GET", _table_path("sys_dictionary"), "Reading dictionary entry",
                         params={"sysparm_query": query, "sysparm_fields": "sys_id,name,element", "sysparm_limit": 2},
                         role_hint=_ADMIN_HINT)
    if not ok:
        return None, body
    rows = body.get("result") or []
    if len(rows) != 1:
        return None, "Dictionary entry not found." if not rows else "Several dictionary entries match; pass the sys_id."
    return rows[0], None


def update_dictionary_entry(
    config: ServerConfig, auth_manager: AuthManager, params: UpdateDictionaryEntryParams
) -> Dict[str, Any]:
    """Modify a dictionary entry. The change applies to all extending tables."""
    body = _body(params, _DICT_MAP, params.extra_fields)
    if not body:
        return _fail("No fields to change were given.")
    if "element" in body or "name" in body:
        return _fail("Column and table names cannot be changed.")
    target, error = _dictionary_target(config, auth_manager, params)
    if error:
        return _fail(error)
    if str(target.get("name", "")).startswith("sys_") and not params.allow_system_table:
        return _fail(
            f"{target.get('name')} is a system table; changes can damage the instance. "
            "Pass allow_system_table=true if this is intended."
        )
    ok, record = _write(config, auth_manager, "sys_dictionary", body, "Updating dictionary entry", target["sys_id"])
    if not ok:
        return _fail(record)
    return {
        "success": True,
        "message": f"Updated {target.get('name')}.{target.get('element') or '(table)'}: {', '.join(sorted(body))}",
        "entry": record,
    }


# --------------------------------------------------------------------------- sys_schema_attribute


class ListSchemaAttributesParams(BaseModel):
    """Parameters for listing dictionary attribute definitions."""

    name: Optional[str] = Field(None, description="Exact attribute name, e.g. 'ref_auto_completer'")
    name_contains: Optional[str] = Field(None, description="Attributes whose name or label contains this text")
    query: Optional[str] = Field(None, description="Additional encoded query")
    limit: int = Field(50, ge=1, le=500, description="Maximum number of attributes")
    offset: int = Field(0, ge=0, description="Offset for pagination")


def list_schema_attributes(
    config: ServerConfig, auth_manager: AuthManager, params: ListSchemaAttributesParams
) -> Dict[str, Any]:
    """List dictionary attribute definitions (``sys_schema_attribute``), all non-system columns."""
    parts = [
        f"name={params.name}" if params.name else "",
        f"nameLIKE{params.name_contains}^ORlabelLIKE{params.name_contains}" if params.name_contains else "",
        params.query or "",
    ]
    ok, rows = _list(config, auth_manager, "sys_schema_attribute", parts, None, params.limit, params.offset,
                     "Listing schema attributes", order_by="ORDERBYname")
    if not ok:
        return {**_fail(rows), "attributes": []}
    return {"success": True, "message": f"Found {len(rows)} schema attributes", "attributes": rows}


_ATTR_MAP = {"label": "label", "description": "description", "active": "active"}


class CreateSchemaAttributeParams(BaseModel):
    """Parameters for creating a dictionary attribute definition."""

    name: str = Field(..., description="Attribute name as used in sys_dictionary.attributes, e.g. 'u_my_flag'")
    label: Optional[str] = Field(None, description="Label")
    description: Optional[str] = Field(None, description="Description")
    active: Optional[bool] = Field(None, description="Active")
    extra_fields: Optional[Dict[str, Any]] = _EXTRA


def create_schema_attribute(
    config: ServerConfig, auth_manager: AuthManager, params: CreateSchemaAttributeParams
) -> Dict[str, Any]:
    """Create a dictionary attribute definition (``sys_schema_attribute``)."""
    existing, error = _exists(config, auth_manager, "sys_schema_attribute", f"name={params.name}")
    if error:
        return _fail(error)
    if existing:
        return _fail(f"Schema attribute '{params.name}' already exists ({existing}); use update_schema_attribute.")
    body = _body(params, _ATTR_MAP, params.extra_fields)
    body["name"] = params.name
    body.setdefault("label", params.name)
    ok, record = _write(config, auth_manager, "sys_schema_attribute", body, "Creating schema attribute")
    if not ok:
        return _fail(record)
    return {"success": True, "message": f"Created schema attribute {params.name}", "attribute": record}


class UpdateSchemaAttributeParams(BaseModel):
    """Parameters for modifying a dictionary attribute definition."""

    attribute: str = Field(..., description="sys_id or exact name of the schema attribute")
    label: Optional[str] = Field(None, description="Label")
    description: Optional[str] = Field(None, description="Description")
    active: Optional[bool] = Field(None, description="Active")
    extra_fields: Optional[Dict[str, Any]] = _EXTRA


def update_schema_attribute(
    config: ServerConfig, auth_manager: AuthManager, params: UpdateSchemaAttributeParams
) -> Dict[str, Any]:
    """Modify a dictionary attribute definition; only the given fields change."""
    body = _body(params, _ATTR_MAP, params.extra_fields)
    if not body:
        return _fail("No fields to change were given.")
    sys_id, error = _lookup_sys_id(config, auth_manager, "sys_schema_attribute", "name", params.attribute)
    if error:
        return _fail(error)
    ok, record = _write(config, auth_manager, "sys_schema_attribute", body, "Updating schema attribute", sys_id)
    if not ok:
        return _fail(record)
    return {"success": True, "message": f"Updated schema attribute: {', '.join(sorted(body))}", "attribute": record}


# --------------------------------------------------------------------------- sys_choice

_CHOICE_FIELDS = ["sys_id", "name", "element", "value", "label", "sequence", "language", "inactive",
                  "dependent_value", "hint", "sys_updated_on"]
_CHOICE_MAP = {"label": "label", "sequence": "sequence", "inactive": "inactive",
               "dependent_value": "dependent_value", "hint": "hint"}
_CHOICE_HINT = "Requires admin or personalize_choices."


class ListChoicesParams(BaseModel):
    """Parameters for listing choices."""

    table: Optional[str] = Field(None, description="Table name (sys_choice.name), e.g. 'incident'")
    element: Optional[str] = Field(None, description="Field name, e.g. 'state'")
    language: Optional[str] = Field("en", description="Language code; None for all languages")
    include_inactive: bool = Field(True, description="Also return inactive choices")
    dependent_value: Optional[str] = Field(None, description="Only choices for this dependent value")
    query: Optional[str] = Field(None, description="Additional encoded query")
    limit: int = Field(100, ge=1, le=1000, description="Maximum number of choices")
    offset: int = Field(0, ge=0, description="Offset for pagination")


def list_choices(
    config: ServerConfig, auth_manager: AuthManager, params: ListChoicesParams
) -> Dict[str, Any]:
    """
    List choices of a field. Choices are stored on the table that defines them;
    a child table without its own choices uses those of the parent (e.g. task).
    """
    parts = [
        f"name={params.table}" if params.table else "",
        f"element={params.element}" if params.element else "",
        f"language={params.language}" if params.language else "",
        "" if params.include_inactive else "inactive=false",
        f"dependent_value={params.dependent_value}" if params.dependent_value else "",
        params.query or "",
    ]
    ok, rows = _list(config, auth_manager, "sys_choice", parts, _CHOICE_FIELDS, params.limit, params.offset,
                     "Listing choices", role_hint=_CHOICE_HINT, order_by="ORDERBYname^ORDERBYelement^ORDERBYsequence")
    if not ok:
        return {**_fail(rows), "choices": []}
    return {"success": True, "message": f"Found {len(rows)} choices", "choices": rows}


class CreateChoiceParams(BaseModel):
    """Parameters for creating a choice."""

    table: str = Field(..., description="Table name, e.g. 'incident'")
    element: str = Field(..., description="Field name, e.g. 'category'")
    value: str = Field(..., max_length=40, description="Stored value (max. 40 characters; scripts compare against this)")
    label: str = Field(..., description="Label shown to users")
    sequence: Optional[int] = Field(None, description="Order in the list")
    language: str = Field("en", description="Language code")
    inactive: Optional[bool] = Field(None, description="Create as inactive")
    dependent_value: Optional[str] = Field(None, description="Value of the field this choice depends on")
    hint: Optional[str] = Field(None, description="Hint")
    allow_inherited_field: bool = Field(
        False, description="Create choices on a table that only inherits the field (overrides the parent's list there)"
    )
    extra_fields: Optional[Dict[str, Any]] = _EXTRA


def create_choice(
    config: ServerConfig, auth_manager: AuthManager, params: CreateChoiceParams
) -> Dict[str, Any]:
    """Create a choice value for a field (``sys_choice``)."""
    column, error = _exists(config, auth_manager, "sys_dictionary", f"name={params.table}^element={params.element}")
    if error:
        return _fail(error)
    if not column and not params.allow_inherited_field:
        return _fail(
            f"{params.table}.{params.element} is not defined on this table (a misspelling, or the column is "
            "inherited from a parent table). To give the child table its own choice list, pass "
            "allow_inherited_field=true."
        )
    duplicate_query = f"name={params.table}^element={params.element}^value={params.value}^language={params.language}"
    if params.dependent_value:
        duplicate_query += f"^dependent_value={params.dependent_value}"
    existing, error = _exists(config, auth_manager, "sys_choice", duplicate_query)
    if error:
        return _fail(error)
    if existing:
        return _fail(f"Choice '{params.value}' already exists for {params.table}.{params.element} ({existing}); use update_choice.")
    body = _body(params, _CHOICE_MAP, params.extra_fields)
    body.update({"name": params.table, "element": params.element, "value": params.value, "language": params.language})
    ok, record = _write(config, auth_manager, "sys_choice", body, "Creating choice", role_hint=_CHOICE_HINT)
    if not ok:
        return _fail(record)
    return {"success": True, "message": f"Created choice {params.table}.{params.element} = '{params.value}'", "choice": record}


class UpdateChoiceParams(BaseModel):
    """Parameters for modifying a choice."""

    sys_id: str = Field(..., description="sys_id of the choice (from list_choices)")
    label: Optional[str] = Field(None, description="Label")
    sequence: Optional[int] = Field(None, description="Order in the list")
    inactive: Optional[bool] = Field(None, description="true deactivates the choice (preferred over deleting)")
    dependent_value: Optional[str] = Field(None, description="Dependent value")
    hint: Optional[str] = Field(None, description="Hint")
    value: Optional[str] = Field(
        None, max_length=40, description="New stored value (existing records keep the old value; scripts may depend on it)"
    )
    extra_fields: Optional[Dict[str, Any]] = _EXTRA


def update_choice(
    config: ServerConfig, auth_manager: AuthManager, params: UpdateChoiceParams
) -> Dict[str, Any]:
    """Modify a choice; only the given fields change."""
    body = _body(params, {**_CHOICE_MAP, "value": "value"}, params.extra_fields)
    if not body:
        return _fail("No fields to change were given.")
    ok, record = _write(config, auth_manager, "sys_choice", body, "Updating choice", params.sys_id, role_hint=_CHOICE_HINT)
    if not ok:
        return _fail(record)
    return {"success": True, "message": f"Updated choice: {', '.join(sorted(body))}", "choice": record}


# --------------------------------------------------------------------------- sys_documentation

_LABEL_FIELDS = ["sys_id", "name", "element", "label", "plural", "hint", "help", "url", "url_target", "language",
                 "sys_updated_on"]
_LABEL_MAP = {"label": "label", "plural": "plural", "hint": "hint", "help": "help", "url": "url",
              "url_target": "url_target"}


class ListFieldLabelsParams(BaseModel):
    """Parameters for listing field labels."""

    table: Optional[str] = Field(None, description="Table name (sys_documentation.name)")
    element: Optional[str] = Field(None, description="Column name")
    table_label_only: bool = Field(False, description="Only the label of the table itself (empty element)")
    language: Optional[str] = Field("en", description="Language code; None for all languages")
    label_contains: Optional[str] = Field(None, description="Labels containing this text")
    query: Optional[str] = Field(None, description="Additional encoded query")
    limit: int = Field(100, ge=1, le=1000, description="Maximum number of labels")
    offset: int = Field(0, ge=0, description="Offset for pagination")


def list_field_labels(
    config: ServerConfig, auth_manager: AuthManager, params: ListFieldLabelsParams
) -> Dict[str, Any]:
    """List field labels, plurals, hints and help per language (``sys_documentation``)."""
    parts = [
        f"name={params.table}" if params.table else "",
        f"element={params.element}" if params.element else "",
        "elementISEMPTY" if params.table_label_only else "",
        f"language={params.language}" if params.language else "",
        f"labelLIKE{params.label_contains}" if params.label_contains else "",
        params.query or "",
    ]
    ok, rows = _list(config, auth_manager, "sys_documentation", parts, _LABEL_FIELDS, params.limit, params.offset,
                     "Listing field labels", order_by="ORDERBYname^ORDERBYelement^ORDERBYlanguage")
    if not ok:
        return {**_fail(rows), "labels": []}
    return {"success": True, "message": f"Found {len(rows)} labels", "labels": rows}


class CreateFieldLabelParams(BaseModel):
    """Parameters for creating a field label, e.g. a translation."""

    table: str = Field(..., description="Table name")
    element: str = Field("", description="Column name; '' for the label of the table itself")
    label: str = Field(..., description="Label")
    language: str = Field("en", description="Language code, e.g. 'de'")
    plural: Optional[str] = Field(None, description="Plural label")
    hint: Optional[str] = Field(None, description="Hint (tooltip)")
    help: Optional[str] = Field(None, description="Help text")
    url: Optional[str] = Field(None, description="URL the label links to")
    url_target: Optional[str] = Field(None, description="URL target")
    extra_fields: Optional[Dict[str, Any]] = _EXTRA


def create_field_label(
    config: ServerConfig, auth_manager: AuthManager, params: CreateFieldLabelParams
) -> Dict[str, Any]:
    """Create a label record for a table/column and language (``sys_documentation``)."""
    element_query = f"element={params.element}" if params.element else "elementISEMPTY"
    existing, error = _exists(config, auth_manager, "sys_documentation",
                              f"name={params.table}^{element_query}^language={params.language}")
    if error:
        return _fail(error)
    if existing:
        return _fail(f"A label for {params.table}.{params.element or '(table)'} in '{params.language}' already exists "
                     f"({existing}); use update_field_label.")
    body = _body(params, _LABEL_MAP, params.extra_fields)
    body.update({"name": params.table, "element": params.element, "language": params.language})
    ok, record = _write(config, auth_manager, "sys_documentation", body, "Creating field label")
    if not ok:
        return _fail(record)
    return {"success": True,
            "message": f"Created label for {params.table}.{params.element or '(table)'} [{params.language}]",
            "label": record}


class UpdateFieldLabelParams(BaseModel):
    """Parameters for modifying a field label."""

    sys_id: str = Field(..., description="sys_id of the label record (from list_field_labels)")
    label: Optional[str] = Field(None, description="Label")
    plural: Optional[str] = Field(None, description="Plural label")
    hint: Optional[str] = Field(None, description="Hint (tooltip)")
    help: Optional[str] = Field(None, description="Help text")
    url: Optional[str] = Field(None, description="URL")
    url_target: Optional[str] = Field(None, description="URL target")
    extra_fields: Optional[Dict[str, Any]] = _EXTRA


def update_field_label(
    config: ServerConfig, auth_manager: AuthManager, params: UpdateFieldLabelParams
) -> Dict[str, Any]:
    """Modify a field label; only the given fields change."""
    body = _body(params, _LABEL_MAP, params.extra_fields)
    if not body:
        return _fail("No fields to change were given.")
    ok, record = _write(config, auth_manager, "sys_documentation", body, "Updating field label", params.sys_id)
    if not ok:
        return _fail(record)
    return {"success": True, "message": f"Updated label: {', '.join(sorted(body))}", "label": record}


# --------------------------------------------------------------------------- sys_security_acl

_ACL_LIST_FIELDS = ["sys_id", "name", "operation", "type", "active", "admin_overrides", "advanced",
                    "decision_type", "condition", "description", "sys_scope", "sys_updated_on"]
_ACL_MAP = {"active": "active", "admin_overrides": "admin_overrides", "advanced": "advanced",
            "condition": "condition", "script": "script", "description": "description",
            "decision_type": "decision_type"}


class ListAclsParams(BaseModel):
    """Parameters for listing ACLs."""

    table: Optional[str] = Field(None, description="Table: matches '<table>' and '<table>.<field>' ACLs")
    name: Optional[str] = Field(None, description="Exact ACL name, e.g. 'incident.number' or 'incident.*'")
    operation: Optional[str] = Field(None, description="Operation, e.g. 'read', 'write', 'create', 'delete'")
    type: Optional[str] = Field(None, description="ACL type, e.g. 'record', 'REST_Endpoint', 'ui_page'")
    active: Optional[bool] = Field(None, description="Filter by active flag")
    role: Optional[str] = Field(None, description="Only ACLs requiring this role (name)")
    query: Optional[str] = Field(None, description="Additional encoded query")
    limit: int = Field(50, ge=1, le=500, description="Maximum number of ACLs")
    offset: int = Field(0, ge=0, description="Offset for pagination")


def _acl_roles(config, auth_manager, acl_ids: List[str]) -> Dict[str, List[str]]:
    if not acl_ids:
        return {}
    ok, body = _call_api(
        config, auth_manager, "GET", _table_path("sys_security_acl_role"), "Reading ACL roles",
        params={"sysparm_query": "sys_security_aclIN" + ",".join(acl_ids),
                "sysparm_fields": "sys_security_acl,sys_user_role.name", "sysparm_limit": 5000},
    )
    roles: Dict[str, List[str]] = {}
    if ok:
        for row in body.get("result") or []:
            acl = row.get("sys_security_acl")
            acl_id = acl.get("value") if isinstance(acl, dict) else acl
            roles.setdefault(acl_id, []).append(row.get("sys_user_role.name"))
    return roles


def list_acls(
    config: ServerConfig, auth_manager: AuthManager, params: ListAclsParams
) -> Dict[str, Any]:
    """List ACLs with their required roles (without script; use get_acl for details)."""
    parts = [
        f"name={params.table}^ORnameSTARTSWITH{params.table}." if params.table else "",
        f"name={params.name}" if params.name else "",
        f"operation.name={params.operation}" if params.operation else "",
        f"type.name={params.type}" if params.type else "",
        f"active={str(params.active).lower()}" if params.active is not None else "",
        params.query or "",
    ]
    if params.role:
        ok, body = _call_api(
            config, auth_manager, "GET", _table_path("sys_security_acl_role"), "Reading ACL roles",
            params={"sysparm_query": f"sys_user_role.name={params.role}", "sysparm_fields": "sys_security_acl",
                    "sysparm_limit": 5000},
        )
        if not ok:
            return {**_fail(body), "acls": []}
        ids = []
        for row in body.get("result") or []:
            acl = row.get("sys_security_acl")
            ids.append(acl.get("value") if isinstance(acl, dict) else acl)
        if not ids:
            return {"success": True, "message": f"No ACL requires role {params.role}", "acls": []}
        parts.append("sys_idIN" + ",".join(i for i in ids if i))

    ok, rows = _list(config, auth_manager, "sys_security_acl", parts, _ACL_LIST_FIELDS, params.limit, params.offset,
                     "Listing ACLs", order_by="ORDERBYname^ORDERBYoperation")
    if not ok:
        return {**_fail(rows), "acls": []}
    roles = _acl_roles(config, auth_manager, [r["sys_id"] for r in rows if r.get("sys_id")])
    for row in rows:
        row["roles"] = sorted(r for r in roles.get(row.get("sys_id"), []) if r)
    return {"success": True, "message": f"Found {len(rows)} ACLs", "acls": rows}


class GetAclParams(BaseModel):
    """Parameters for reading one ACL."""

    sys_id: str = Field(..., description="sys_id of the ACL (from list_acls)")


def get_acl(
    config: ServerConfig, auth_manager: AuthManager, params: GetAclParams
) -> Dict[str, Any]:
    """One ACL incl. condition, script and required roles."""
    ok, rows = _list(config, auth_manager, "sys_security_acl", [f"sys_id={params.sys_id}"],
                     _ACL_LIST_FIELDS + ["script"], 1, 0, "Reading ACL")
    if not ok:
        return _fail(rows)
    if not rows:
        return _fail(f"ACL {params.sys_id} not found.")
    acl = rows[0]
    acl["roles"] = sorted(r for r in _acl_roles(config, auth_manager, [params.sys_id]).get(params.sys_id, []) if r)
    return {"success": True, "message": f"ACL {acl.get('name')} ({acl.get('operation')})", "acl": acl}


def _role_ids(config, auth_manager, roles: List[str]) -> Tuple[Dict[str, str], Optional[str]]:
    ids: Dict[str, str] = {}
    for role in roles:
        sys_id, error = _lookup_sys_id(config, auth_manager, "sys_user_role", "name", role)
        if error:
            return {}, error
        ids[role] = sys_id
    return ids, None


def _add_roles(config, auth_manager, acl_id: str, role_ids: Dict[str, str]) -> List[str]:
    problems = []
    for role, role_id in role_ids.items():
        existing, _ = _exists(config, auth_manager, "sys_security_acl_role",
                              f"sys_security_acl={acl_id}^sys_user_role={role_id}")
        if existing:
            continue
        ok, result = _write(config, auth_manager, "sys_security_acl_role",
                            {"sys_security_acl": acl_id, "sys_user_role": role_id},
                            f"Adding role {role} to ACL", role_hint=_ACL_HINT)
        if not ok:
            problems.append(str(result))
    return problems


class _AclFields(BaseModel):
    admin_overrides: Optional[bool] = Field(None, description="Admins pass this ACL automatically")
    advanced: Optional[bool] = Field(None, description="Advanced (needed for script); set automatically when script is given")
    condition: Optional[str] = Field(None, description="Condition as encoded query")
    script: Optional[str] = Field(None, description="Script that sets 'answer' to true/false")
    description: Optional[str] = Field(None, description="Description")
    decision_type: Optional[Literal["allow", "deny"]] = Field(
        None, description="'allow' (Allow If) or 'deny' (Deny Unless); only on releases that support deny ACLs"
    )
    extra_fields: Optional[Dict[str, Any]] = _EXTRA


class CreateAclParams(_AclFields):
    """Parameters for creating an ACL."""

    name: str = Field(..., description="ACL name: '<table>', '<table>.<field>', '<table>.*' or the name of the secured object")
    operation: str = Field(..., description="Operation, e.g. 'read', 'write', 'create', 'delete', 'execute'")
    type: str = Field("record", description="ACL type (sys_security_type.name), e.g. 'record'")
    roles: Optional[List[str]] = Field(None, description="Names of the roles that satisfy the ACL")
    active: bool = Field(False, description="Activate immediately. Default false: created inactive for review")


def create_acl(
    config: ServerConfig, auth_manager: AuthManager, params: CreateAclParams
) -> Dict[str, Any]:
    """Create an ACL (inactive unless active=true) and attach its roles. Needs elevated security_admin."""
    operation_id, error = _lookup_sys_id(config, auth_manager, "sys_security_operation", "name", params.operation)
    if error:
        return _fail(error)
    type_id, error = _lookup_sys_id(config, auth_manager, "sys_security_type", "name", params.type)
    if error:
        return _fail(error)
    role_ids, error = _role_ids(config, auth_manager, params.roles or [])
    if error:
        return _fail(error)

    body = _body(params, _ACL_MAP, params.extra_fields)
    body.update({"name": params.name, "operation": operation_id, "type": type_id,
                 "active": str(params.active).lower()})
    if body.get("script") and "advanced" not in body:
        body["advanced"] = "true"
    ok, record = _write(config, auth_manager, "sys_security_acl", body, "Creating ACL", role_hint=_ACL_HINT)
    if not ok:
        return _fail(record)
    problems = _add_roles(config, auth_manager, record.get("sys_id"), role_ids)
    record["roles"] = sorted(role_ids) if not problems else None
    return {
        "success": not problems,
        "message": f"Created {'active' if params.active else 'inactive'} ACL {params.name} ({params.operation})"
                   + (f"; adding roles failed: {'; '.join(problems)}" if problems else ""),
        "acl": record,
    }


class UpdateAclParams(_AclFields):
    """Parameters for modifying an ACL. Only the given fields change."""

    sys_id: str = Field(..., description="sys_id of the ACL")
    active: Optional[bool] = Field(None, description="Activate or deactivate the ACL")
    add_roles: Optional[List[str]] = Field(None, description="Role names to add to the ACL")


def update_acl(
    config: ServerConfig, auth_manager: AuthManager, params: UpdateAclParams
) -> Dict[str, Any]:
    """Modify an ACL and/or add roles. Removing roles is not offered (it would widen access silently)."""
    body = _body(params, {**_ACL_MAP, "active": "active"}, params.extra_fields)
    if body.get("script") and "advanced" not in body:
        body["advanced"] = "true"
    if not body and not params.add_roles:
        return _fail("No fields to change were given.")
    role_ids, error = _role_ids(config, auth_manager, params.add_roles or [])
    if error:
        return _fail(error)
    record: Dict[str, Any] = {}
    if body:
        ok, record = _write(config, auth_manager, "sys_security_acl", body, "Updating ACL", params.sys_id,
                            role_hint=_ACL_HINT)
        if not ok:
            return _fail(record)
    problems = _add_roles(config, auth_manager, params.sys_id, role_ids)
    changed = sorted(body) + ([f"roles +{', '.join(role_ids)}"] if role_ids else [])
    return {
        "success": not problems,
        "message": f"Updated ACL: {', '.join(changed)}"
                   + (f"; adding roles failed: {'; '.join(problems)}" if problems else ""),
        "acl": record or None,
    }
