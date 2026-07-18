"""HTTP clients for the three Prisma Access API surfaces.

Only the SCM Config client is fully implemented in this first slice. The
Insights and Logging Service clients are stubbed with the endpoints they will
use, so the interfaces are stable while the rest is built out.

Endpoint paths and query parameters can differ by tenant/region and API
version. Anything marked TODO should be confirmed against your tenant before
relying on it in production.
"""

from __future__ import annotations

from typing import Any, Optional

from .auth import TokenProvider
from .models import SecurityRule

try:
    import requests
except ImportError:  # keep --mock usable without the dependency installed
    requests = None  # type: ignore

# Default SCM base host. TODO: confirm for your tenant/region.
DEFAULT_SCM_BASE = "https://api.sase.paloaltonetworks.com"


class SCMConfigClient:
    """Strata Cloud Manager Config API: security rules, GP config, IP pools."""

    def __init__(
        self,
        token_provider: TokenProvider,
        base_url: str = DEFAULT_SCM_BASE,
        timeout: int = 30,
    ):
        if requests is None:
            raise RuntimeError(
                "The 'requests' package is required for live mode. "
                "Install requirements.txt or run with --mock."
            )
        self._tokens = token_provider
        self._base = base_url.rstrip("/")
        self._timeout = timeout

    def _get(self, path: str, params: dict[str, Any]) -> dict[str, Any]:
        resp = requests.get(
            f"{self._base}{path}",
            headers=self._tokens.auth_header(),
            params=params,
            timeout=self._timeout,
        )
        resp.raise_for_status()
        return resp.json()

    def _fetch_rules(self, folder: str, position: str) -> list[SecurityRule]:
        """Fetch one rulebase (pre or post) for a folder, following paging."""
        rules: list[SecurityRule] = []
        offset = 0
        limit = 200
        while True:
            # TODO: confirm path — SCM security rules live under the SSE config API.
            payload = self._get(
                "/sse/config/v1/security-rules",
                {
                    "folder": folder,
                    "position": position,
                    "offset": offset,
                    "limit": limit,
                },
            )
            for item in payload.get("data", []):
                rules.append(_rule_from_api(item))
            total = int(payload.get("total", len(rules)))
            offset += limit
            if offset >= total or not payload.get("data"):
                break
        return rules

    def get_security_rules(self, folder: str = "Mobile Users") -> list[SecurityRule]:
        """Return the full rulebase in evaluation order: pre-rules then post."""
        pre = self._fetch_rules(folder, "pre")
        post = self._fetch_rules(folder, "post")
        return pre + post


def _as_list(value: Any, default: list[str]) -> list[str]:
    if value is None:
        return list(default)
    if isinstance(value, str):
        return [value]
    if isinstance(value, list):
        return value or list(default)
    return list(default)


def _rule_from_api(item: dict[str, Any]) -> SecurityRule:
    """Map an SCM security-rule object to our SecurityRule model."""
    return SecurityRule(
        name=item.get("name", "<unnamed>"),
        action=item.get("action", "allow"),
        sources=_as_list(item.get("source"), ["any"]),
        destinations=_as_list(item.get("destination"), ["any"]),
        applications=_as_list(item.get("application"), ["any"]),
        services=_as_list(item.get("service"), ["any"]),
        users=_as_list(item.get("source_user"), ["any"]),
        disabled=bool(item.get("disabled", False)),
        log_end=bool(item.get("log_end", True)),
    )


class InsightsClient:
    """Prisma Access Insights: GP sessions, gateway status, tunnel health.

    Stubbed in this slice. TODO: implement against the Insights API base URL
    once the session-inspector tool is built.
    """

    def __init__(self, token_provider: TokenProvider, base_url: Optional[str] = None):
        self._tokens = token_provider
        self._base = base_url

    def get_gp_session(self, username: str):  # pragma: no cover - stub
        raise NotImplementedError("Insights client not implemented yet")


class LoggingServiceClient:
    """Strata Logging Service query API: traffic, GP auth, and HIP logs.

    Stubbed in this slice. Note: this API is asynchronous — submit a query
    job, poll for completion, then fetch results. TODO: implement when the
    deny-correlator tool is built.
    """

    def __init__(self, token_provider: TokenProvider, base_url: Optional[str] = None):
        self._tokens = token_provider
        self._base = base_url

    def get_traffic_verdict(self, **kwargs):  # pragma: no cover - stub
        raise NotImplementedError("Logging Service client not implemented yet")
