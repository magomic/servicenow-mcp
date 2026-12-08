"""Tests for the schema and security metadata tools (dictionary, attributes, choices, labels, ACLs)."""

from unittest.mock import MagicMock, patch

import pytest

from servicenow_mcp.tools import platform_api_tools as plat
from servicenow_mcp.tools import schema_tools as st
from servicenow_mcp.utils.config import AuthConfig, AuthType, BasicAuthConfig, ServerConfig

SID = "a" * 32
SID2 = "b" * 32
SID3 = "c" * 32


@pytest.fixture
def config():
    return ServerConfig(
        instance_url="https://example.service-now.com",
        auth=AuthConfig(type=AuthType.BASIC, basic=BasicAuthConfig(username="u", password="p")),
    )


class FakeApi:
    def __init__(self, *responses):
        self.responses = list(responses)
        self.calls = []

    def __call__(self, config, auth, method, path, action, params=None, json=None, role_hint=None, headers=None):
        self.calls.append({"method": method, "path": path, "params": params, "json": json, "role_hint": role_hint})
        return self.responses.pop(0)


@pytest.fixture
def api_factory():
    patches = []

    def make(*responses):
        api = FakeApi(*responses)
        for module in (st, plat):
            p = patch.object(module, "_call_api", api)
            p.start()
            patches.append(p)
        return api

    yield make
    for p in patches:
        p.stop()


AUTH = MagicMock()
FOUND = (True, {"result": [{"sys_id": SID}]})
NONE = (True, {"result": []})


# --------------------------------------------------------------------------- dictionary


def test_list_dictionary_entries_query_and_cleanup(config, api_factory):
    api = api_factory((True, {"result": [{"sys_id": SID, "name": "incident", "element": "u_x", "reference": "",
                                          "sys_created_by": "admin"}]}))
    result = st.list_dictionary_entries(config, AUTH, st.ListDictionaryEntriesParams(table="incident", internal_type="string"))
    assert api.calls[0]["params"]["sysparm_query"] == "name=incident^internal_type=string^ORDERBYname^ORDERBYelement"
    assert result["entries"] == [{"sys_id": SID, "name": "incident", "element": "u_x"}]


def test_create_dictionary_entry_enforces_custom_prefix(config, api_factory):
    api = api_factory()
    result = st.create_dictionary_entry(
        config, AUTH, st.CreateDictionaryEntryParams(table="incident", element="cost_center", internal_type="string")
    )
    assert result["success"] is False and "prefix" in result["message"] and not api.calls


def test_create_dictionary_entry_reference_needs_target(config, api_factory):
    api_factory()
    result = st.create_dictionary_entry(
        config, AUTH, st.CreateDictionaryEntryParams(table="incident", element="u_owner", internal_type="reference")
    )
    assert result["success"] is False and "reference" in result["message"]


def test_create_dictionary_entry_refuses_existing_column(config, api_factory):
    api_factory(FOUND, FOUND)
    result = st.create_dictionary_entry(
        config, AUTH, st.CreateDictionaryEntryParams(table="incident", element="u_x", internal_type="string")
    )
    assert result["success"] is False and "already exists" in result["message"]


def test_create_dictionary_entry_posts_column(config, api_factory):
    api = api_factory(FOUND, NONE, (True, {"result": {"sys_id": SID2, "name": "incident", "element": "u_x"}}))
    result = st.create_dictionary_entry(
        config, AUTH,
        st.CreateDictionaryEntryParams(table="incident", element="u_x", internal_type="string", max_length=40,
                                       mandatory=True, column_label="X"),
    )
    assert result["success"] is True
    assert api.calls[2]["method"] == "POST"
    assert api.calls[2]["json"] == {"column_label": "X", "max_length": 40, "mandatory": "true", "name": "incident",
                                    "element": "u_x", "internal_type": "string"}


def test_update_dictionary_entry_protects_system_tables(config, api_factory):
    api = api_factory((True, {"result": [{"sys_id": SID, "name": "sys_user", "element": "email"}]}))
    result = st.update_dictionary_entry(
        config, AUTH, st.UpdateDictionaryEntryParams(table="sys_user", element="email", mandatory=True)
    )
    assert result["success"] is False and "system table" in result["message"] and len(api.calls) == 1


def test_update_dictionary_entry_patches(config, api_factory):
    api = api_factory((True, {"result": [{"sys_id": SID, "name": "incident", "element": "u_x"}]}),
                      (True, {"result": {"sys_id": SID}}))
    result = st.update_dictionary_entry(config, AUTH, st.UpdateDictionaryEntryParams(sys_id=SID, read_only=True))
    assert result["success"] is True
    assert api.calls[1]["method"] == "PATCH" and api.calls[1]["json"] == {"read_only": "true"}


# --------------------------------------------------------------------------- schema attributes


def test_create_schema_attribute_refuses_duplicate(config, api_factory):
    api_factory(FOUND)
    result = st.create_schema_attribute(config, AUTH, st.CreateSchemaAttributeParams(name="u_flag"))
    assert result["success"] is False and "already exists" in result["message"]


def test_update_schema_attribute_by_name_with_extra_fields(config, api_factory):
    api = api_factory(FOUND, (True, {"result": {"sys_id": SID}}))
    result = st.update_schema_attribute(
        config, AUTH, st.UpdateSchemaAttributeParams(attribute="u_flag", label="Flag", extra_fields={"type": "boolean"})
    )
    assert result["success"] is True
    assert api.calls[1]["path"].endswith(f"/sys_schema_attribute/{SID}")
    assert api.calls[1]["json"] == {"label": "Flag", "type": "boolean"}


# --------------------------------------------------------------------------- choices


def test_list_choices_defaults_to_english(config, api_factory):
    api = api_factory((True, {"result": []}))
    st.list_choices(config, AUTH, st.ListChoicesParams(table="incident", element="state", include_inactive=False))
    assert api.calls[0]["params"]["sysparm_query"].startswith("name=incident^element=state^language=en^inactive=false")


def test_create_choice_refuses_field_not_defined_on_table(config, api_factory):
    api = api_factory(NONE)
    result = st.create_choice(
        config, AUTH, st.CreateChoiceParams(table="incident", element="statee", value="9", label="Nine")
    )
    assert result["success"] is False and "allow_inherited_field" in result["message"] and len(api.calls) == 1


def test_create_choice_refuses_duplicate_value(config, api_factory):
    api_factory(FOUND, FOUND)
    result = st.create_choice(
        config, AUTH, st.CreateChoiceParams(table="incident", element="category", value="cloud", label="Cloud")
    )
    assert result["success"] is False and "already exists" in result["message"]


def test_create_choice_posts(config, api_factory):
    api = api_factory(FOUND, NONE, (True, {"result": {"sys_id": SID2}}))
    result = st.create_choice(
        config, AUTH,
        st.CreateChoiceParams(table="incident", element="category", value="cloud", label="Cloud", sequence=50),
    )
    assert result["success"] is True
    assert api.calls[2]["json"] == {"label": "Cloud", "sequence": 50, "name": "incident", "element": "category",
                                    "value": "cloud", "language": "en"}


def test_choice_value_is_limited_to_40_characters():
    with pytest.raises(ValueError):
        st.CreateChoiceParams(table="t", element="e", value="x" * 41, label="l")


def test_update_choice_can_deactivate(config, api_factory):
    api = api_factory((True, {"result": {"sys_id": SID}}))
    st.update_choice(config, AUTH, st.UpdateChoiceParams(sys_id=SID, inactive=True))
    assert api.calls[0]["json"] == {"inactive": "true"}


# --------------------------------------------------------------------------- labels


def test_create_table_label_checks_empty_element(config, api_factory):
    api = api_factory(NONE, (True, {"result": {"sys_id": SID}}))
    result = st.create_field_label(
        config, AUTH, st.CreateFieldLabelParams(table="u_asset", label="Anlage", plural="Anlagen", language="de")
    )
    assert result["success"] is True
    assert api.calls[0]["params"]["sysparm_query"] == "name=u_asset^elementISEMPTY^language=de"
    assert api.calls[1]["json"] == {"label": "Anlage", "plural": "Anlagen", "name": "u_asset", "element": "",
                                    "language": "de"}


def test_create_field_label_refuses_duplicate_language(config, api_factory):
    api_factory(FOUND)
    result = st.create_field_label(
        config, AUTH, st.CreateFieldLabelParams(table="incident", element="number", label="Nummer", language="de")
    )
    assert result["success"] is False and "update_field_label" in result["message"]


# --------------------------------------------------------------------------- ACLs


def test_list_acls_matches_table_and_fields_and_adds_roles(config, api_factory):
    api = api_factory(
        (True, {"result": [{"sys_id": SID, "name": "incident.number", "operation": "read"}]}),
        (True, {"result": [{"sys_security_acl": SID, "sys_user_role.name": "itil"}]}),
    )
    result = st.list_acls(config, AUTH, st.ListAclsParams(table="incident", operation="read"))
    query = api.calls[0]["params"]["sysparm_query"]
    assert query.startswith("name=incident^ORnameSTARTSWITHincident.^operation.name=read")
    assert result["acls"][0]["roles"] == ["itil"]


def test_create_acl_is_inactive_by_default_and_links_roles(config, api_factory):
    api = api_factory(
        (True, {"result": [{"sys_id": SID2}]}),   # operation
        (True, {"result": [{"sys_id": SID3}]}),   # type
        (True, {"result": [{"sys_id": "d" * 32}]}),  # role
        (True, {"result": {"sys_id": SID, "name": "u_asset"}}),  # create ACL
        NONE,                                      # role link exists?
        (True, {"result": {"sys_id": "e" * 32}}),  # create role link
    )
    result = st.create_acl(
        config, AUTH,
        st.CreateAclParams(name="u_asset", operation="read", roles=["itil"], script="answer = true;"),
    )
    assert result["success"] is True and "inactive" in result["message"]
    body = api.calls[3]["json"]
    assert body["active"] == "false" and body["advanced"] == "true"
    assert body["operation"] == SID2 and body["type"] == SID3
    assert api.calls[3]["role_hint"] == st._ACL_HINT
    assert api.calls[5]["json"] == {"sys_security_acl": SID, "sys_user_role": "d" * 32}


def test_create_acl_stops_on_unknown_role(config, api_factory):
    api = api_factory((True, {"result": [{"sys_id": SID2}]}), (True, {"result": [{"sys_id": SID3}]}), NONE)
    result = st.create_acl(config, AUTH, st.CreateAclParams(name="u_asset", operation="read", roles=["nope"]))
    assert result["success"] is False and len(api.calls) == 3


def test_update_acl_needs_something_to_change(config, api_factory):
    api = api_factory()
    result = st.update_acl(config, AUTH, st.UpdateAclParams(sys_id=SID))
    assert result["success"] is False and not api.calls


def test_update_acl_adds_role_without_touching_the_acl(config, api_factory):
    api = api_factory((True, {"result": [{"sys_id": SID2}]}), NONE, (True, {"result": {"sys_id": SID3}}))
    result = st.update_acl(config, AUTH, st.UpdateAclParams(sys_id=SID, add_roles=["itil"]))
    assert result["success"] is True
    assert [c["method"] for c in api.calls] == ["GET", "GET", "POST"]


def test_schema_tools_are_registered():
    from servicenow_mcp.utils.tool_utils import get_tool_definitions

    defs = get_tool_definitions(None, None)
    for name in ("list_dictionary_entries", "create_schema_attribute", "update_choice", "create_field_label",
                 "list_acls", "get_acl", "create_acl", "update_acl"):
        assert name in defs
