"""
Tests for servicenow_mcp.utils.http.request (401 -> OAuth token renewal -> one retry)
and the related AuthManager token handling.
"""

import logging
from unittest.mock import MagicMock, patch

import pytest

from servicenow_mcp.auth.auth_manager import AuthManager
from servicenow_mcp.utils.config import (
    ApiKeyConfig,
    AuthConfig,
    AuthType,
    BasicAuthConfig,
    OAuthConfig,
)
from servicenow_mcp.utils.http import request

INSTANCE = "https://dev00000.service-now.com"
URL = f"{INSTANCE}/api/now/table/incident"


def _response(status, json_data=None):
    resp = MagicMock()
    resp.status_code = status
    resp.json.return_value = json_data or {}
    return resp


def _token_response(token, expires_in=1800):
    return _response(
        200,
        {"access_token": token, "refresh_token": "r-secret", "token_type": "Bearer", "expires_in": expires_in},
    )


@pytest.fixture
def oauth_manager():
    config = AuthConfig(
        type=AuthType.OAUTH,
        oauth=OAuthConfig(client_id="cid", client_secret="csecret", username="u", password="p"),
    )
    return AuthManager(config, INSTANCE)


@pytest.fixture
def basic_manager():
    return AuthManager(
        AuthConfig(type=AuthType.BASIC, basic=BasicAuthConfig(username="u", password="p")), INSTANCE
    )


@patch("servicenow_mcp.auth.auth_manager.requests.post")
@patch("requests.get")
def test_oauth_401_renews_token_and_retries_once(mock_get, mock_token_post, oauth_manager):
    mock_token_post.side_effect = [_token_response("old-token"), _token_response("new-token")]
    mock_get.side_effect = [_response(401), _response(200, {"result": []})]

    resp = request(oauth_manager, "GET", URL, params={"a": 1}, timeout=30)

    assert resp.status_code == 200
    assert mock_get.call_count == 2
    assert mock_token_post.call_count == 2  # initial token + renewal
    first, second = mock_get.call_args_list
    assert first.kwargs["headers"]["Authorization"] == "Bearer old-token"
    assert second.kwargs["headers"]["Authorization"] == "Bearer new-token"
    # all other arguments are passed through unchanged on both attempts
    for call in (first, second):
        assert call.args == (URL,)
        assert call.kwargs["params"] == {"a": 1}
        assert call.kwargs["timeout"] == 30
    assert oauth_manager.token == "new-token"


@patch("requests.post")
def test_oauth_second_401_is_returned_without_further_retry(mock_post, oauth_manager):
    # Token endpoint and API call both use requests.post here:
    # token requests carry data=, API requests carry json=.
    token_calls = iter([_token_response("t1"), _token_response("t2"), _token_response("t3")])
    api_calls = iter([_response(401), _response(401), _response(200)])

    def side_effect(url, **kwargs):
        return next(token_calls) if "data" in kwargs else next(api_calls)

    mock_post.side_effect = side_effect

    resp = request(oauth_manager, "POST", URL, json={"x": 1}, timeout=30)

    assert resp.status_code == 401
    api_call_count = sum(1 for c in mock_post.call_args_list if "json" in c.kwargs)
    token_call_count = sum(1 for c in mock_post.call_args_list if "data" in c.kwargs)
    assert api_call_count == 2  # original + exactly one retry
    assert token_call_count == 2  # initial + one renewal


@patch("requests.get")
def test_basic_auth_401_is_not_retried(mock_get, basic_manager):
    mock_get.return_value = _response(401)
    basic_manager.invalidate_token = MagicMock()

    resp = request(basic_manager, "GET", URL, timeout=30)

    assert resp.status_code == 401
    assert mock_get.call_count == 1
    basic_manager.invalidate_token.assert_not_called()


@patch("requests.get")
def test_api_key_401_is_not_retried(mock_get):
    manager = AuthManager(AuthConfig(type=AuthType.API_KEY, api_key=ApiKeyConfig(api_key="k")), INSTANCE)
    mock_get.return_value = _response(401)

    request(manager, "GET", URL)

    assert mock_get.call_count == 1


@patch("requests.patch")
def test_caller_headers_win_except_authorization(mock_patch, basic_manager):
    mock_patch.return_value = _response(200)

    request(
        basic_manager,
        "PATCH",
        URL,
        headers={"Content-Type": "text/plain", "Authorization": "Bearer stale", "X-Extra": "1"},
    )

    headers = mock_patch.call_args.kwargs["headers"]
    assert headers["Content-Type"] == "text/plain"
    assert headers["X-Extra"] == "1"
    assert headers["Authorization"].startswith("Basic ")


@patch("requests.delete")
def test_exceptions_propagate_unchanged(mock_delete, basic_manager):
    import requests as real_requests

    mock_delete.side_effect = real_requests.exceptions.ConnectionError("boom")
    with pytest.raises(real_requests.exceptions.ConnectionError):
        request(basic_manager, "DELETE", URL, timeout=5)


@patch("servicenow_mcp.auth.auth_manager.time.monotonic")
@patch("servicenow_mcp.auth.auth_manager.requests.post")
def test_token_is_renewed_proactively_before_expiry(mock_token_post, mock_time, oauth_manager):
    mock_token_post.side_effect = [_token_response("t1", 1800), _token_response("t2", 1800)]

    mock_time.return_value = 1000.0
    assert oauth_manager.get_headers()["Authorization"] == "Bearer t1"

    mock_time.return_value = 1000.0 + 1800 - 61  # still outside the 60 s margin
    assert oauth_manager.get_headers()["Authorization"] == "Bearer t1"

    mock_time.return_value = 1000.0 + 1800 - 59  # inside the margin -> renew
    assert oauth_manager.get_headers()["Authorization"] == "Bearer t2"
    assert mock_token_post.call_count == 2


@patch("servicenow_mcp.auth.auth_manager.requests.post")
def test_token_response_is_not_logged_with_secrets(mock_token_post, oauth_manager, caplog):
    mock_token_post.return_value = _token_response("super-secret-token")

    with caplog.at_level(logging.DEBUG, logger="servicenow_mcp.auth.auth_manager"):
        oauth_manager.get_headers()

    assert "super-secret-token" not in caplog.text
    assert "r-secret" not in caplog.text
    assert "status: 200" in caplog.text
