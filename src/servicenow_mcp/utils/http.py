"""
Central HTTP helper for ServiceNow API calls.

All tools send their requests through request(). It adds the current
authentication headers and, for OAuth, transparently fetches a new token and
retries exactly once when ServiceNow answers 401 (e.g. expired access token).
"""

import logging
from collections.abc import Mapping
from typing import Any, Optional

import requests

from servicenow_mcp.utils.config import AuthType

logger = logging.getLogger(__name__)


def _is_oauth(auth_manager: Any) -> bool:
    """True if the auth manager is configured for OAuth (only then a retry makes sense)."""
    config = getattr(auth_manager, "config", None)
    return getattr(config, "type", None) == AuthType.OAUTH and hasattr(
        auth_manager, "invalidate_token"
    )


def _build_headers(auth_manager: Any, caller_headers: Optional[Any]) -> Any:
    """
    Combine fresh auth headers with the headers the caller passed.

    Caller headers win (e.g. a special Content-Type), except Authorization,
    which always comes from the auth manager so a renewed token is used.
    If no usable auth manager / dict headers are available (mocks, legacy
    swapped parameters), the caller's headers are passed through unchanged.
    """
    if not hasattr(auth_manager, "get_headers"):
        return caller_headers
    fresh = auth_manager.get_headers()
    if caller_headers is None:
        return fresh
    if not isinstance(fresh, Mapping) or not isinstance(caller_headers, Mapping):
        return caller_headers
    merged = dict(fresh)
    for key, value in caller_headers.items():
        if key.lower() != "authorization":
            merged[key] = value
    return merged


def request(auth_manager: Any, method: str, url: str, **kwargs: Any) -> requests.Response:
    """
    Send an HTTP request to ServiceNow with automatic OAuth token renewal.

    Args:
        auth_manager: The AuthManager providing headers (and token renewal).
        method: HTTP method, e.g. "GET", "POST", "PATCH", "PUT", "DELETE".
        url: Full request URL.
        **kwargs: Passed unchanged to requests (params, json, timeout, ...).

    Returns:
        The requests.Response. Exceptions from requests propagate unchanged.
        If the retry also returns 401, that response is returned as-is.
    """
    # requests.get/post/... instead of requests.request(): existing tests
    # patch e.g. "requests.get", and this keeps those patches effective.
    send = getattr(requests, method.lower())
    caller_headers = kwargs.pop("headers", None)

    response = send(url, headers=_build_headers(auth_manager, caller_headers), **kwargs)

    if response.status_code == 401 and _is_oauth(auth_manager):
        logger.info("Received 401 from ServiceNow, renewing OAuth token and retrying once")
        response.close()
        auth_manager.invalidate_token()
        response = send(url, headers=_build_headers(auth_manager, caller_headers), **kwargs)

    return response
