"""Tests for the background script tool."""

from unittest.mock import MagicMock, patch

import pytest

from servicenow_mcp.tools import script_runner_tools as sr
from servicenow_mcp.utils.config import AuthConfig, AuthType, BasicAuthConfig, ServerConfig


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
        self.calls.append({"method": method, "path": path, "json": json})
        return self.responses.pop(0)


def run(config, api, monkeypatch=None, **kwargs):
    with patch.object(sr, "_call_api", api):
        return sr.run_background_script(config, MagicMock(), sr.RunBackgroundScriptParams(**kwargs))


def test_requires_confirm(config):
    api = FakeApi()
    out = run(config, api, script="log(1)")
    assert out["success"] is False
    assert "confirm" in out["message"]
    assert api.calls == []


def test_empty_script(config):
    api = FakeApi()
    out = run(config, api, script="   ", confirm=True)
    assert out["success"] is False
    assert api.calls == []


def test_missing_path(config, monkeypatch):
    monkeypatch.delenv("SERVICENOW_SCRIPT_RUNNER_PATH", raising=False)
    api = FakeApi()
    out = run(config, api, script="1", confirm=True)
    assert out["success"] is False
    assert "SERVICENOW_SCRIPT_RUNNER_PATH" in out["message"]
    assert api.calls == []


def test_success(config, monkeypatch):
    monkeypatch.setenv("SERVICENOW_SCRIPT_RUNNER_PATH", "/api/ns/mcp_script/run")
    api = FakeApi((True, {"result": {"success": True, "result": "admin", "output": ["a 1"],
                                     "output_truncated": False, "error": None, "duration_ms": 12}}))
    out = run(config, api, script="log('a', 1); return gs.getUserName();", confirm=True)
    assert out["success"] is True
    assert out["result"] == "admin"
    assert out["output"] == ["a 1"]
    assert api.calls[0]["method"] == "POST"
    assert api.calls[0]["path"] == "/api/ns/mcp_script/run"
    assert api.calls[0]["json"] == {"script": "log('a', 1); return gs.getUserName();"}


def test_env_path_and_param_override(config, monkeypatch):
    monkeypatch.setenv("SERVICENOW_SCRIPT_RUNNER_PATH", "/api/x/env/run")
    ok = (True, {"result": {"success": True, "output": [], "duration_ms": 1}})
    api = FakeApi(ok, ok)
    run(config, api, script="1", confirm=True)
    run(config, api, script="1", confirm=True, api_path="/api/y/param/run")
    assert [c["path"] for c in api.calls] == ["/api/x/env/run", "/api/y/param/run"]


def test_invalid_path(config):
    api = FakeApi()
    out = run(config, api, script="1", confirm=True, api_path="https://evil.example/run")
    assert out["success"] is False
    assert api.calls == []


def test_script_error_and_truncation(config, monkeypatch):
    monkeypatch.setenv("SERVICENOW_SCRIPT_RUNNER_PATH", "/api/ns/mcp_script/run")
    api = FakeApi((True, {"result": {"success": False, "result": None, "output": ["x"],
                                     "output_truncated": True, "error": "ReferenceError: foo", "duration_ms": 3}}))
    out = run(config, api, script="foo()", confirm=True)
    assert out["success"] is False
    assert out["error"] == "ReferenceError: foo"
    assert out["output_truncated"] is True
    assert "ReferenceError" in out["message"]


def test_http_error_missing_endpoint(config, monkeypatch):
    monkeypatch.setenv("SERVICENOW_SCRIPT_RUNNER_PATH", "/api/ns/mcp_script/run")
    api = FakeApi((False, "Running background script failed (HTTP 400): Requested URI does not represent any resource"))
    out = run(config, api, script="1", confirm=True)
    assert out["success"] is False
    assert "MCP Script Runner" in out["message"]


def test_unexpected_response(config, monkeypatch):
    monkeypatch.setenv("SERVICENOW_SCRIPT_RUNNER_PATH", "/api/ns/mcp_script/run")
    api = FakeApi((True, {"foo": "bar"}))
    out = run(config, api, script="1", confirm=True)
    assert out["success"] is False
    assert "Unexpected" in out["message"]
