"""OAuth2 service-account token helper for Prisma Access / Strata Cloud Manager.

Prisma Access uses OAuth2 client_credentials. You create a service account in
Strata Cloud Manager, which yields a client_id, client_secret, and a Tenant
Service Group (TSG) id used as the scope.

Tokens are short-lived, so this helper caches the token and refreshes it a
little before expiry. Endpoint hosts differ per API surface and can change
between API versions/tenants — verify against your tenant's docs before going
live (see the TODOs in clients.py).
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Optional

try:
    import requests
except ImportError:  # keep --mock usable without the dependency installed
    requests = None  # type: ignore

# Default token endpoint for Palo Alto Networks cloud services.
# TODO: confirm for your tenant/region.
DEFAULT_TOKEN_URL = "https://auth.apps.paloaltonetworks.com/oauth2/access_token"


@dataclass
class Credentials:
    client_id: str
    client_secret: str
    tsg_id: str
    token_url: str = DEFAULT_TOKEN_URL


class TokenProvider:
    """Fetches and caches an OAuth2 bearer token."""

    # refresh this many seconds before the token actually expires
    _SKEW = 60

    def __init__(self, creds: Credentials):
        if requests is None:
            raise RuntimeError(
                "The 'requests' package is required for live auth. "
                "Install requirements.txt or run with --mock."
            )
        self._creds = creds
        self._token: Optional[str] = None
        self._expires_at: float = 0.0

    def token(self) -> str:
        if self._token and time.time() < self._expires_at - self._SKEW:
            return self._token
        return self._refresh()

    def _refresh(self) -> str:
        resp = requests.post(
            self._creds.token_url,
            auth=(self._creds.client_id, self._creds.client_secret),
            data={
                "grant_type": "client_credentials",
                "scope": f"tsg_id:{self._creds.tsg_id}",
            },
            timeout=30,
        )
        resp.raise_for_status()
        payload = resp.json()
        self._token = payload["access_token"]
        self._expires_at = time.time() + float(payload.get("expires_in", 900))
        return self._token

    def auth_header(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.token()}"}
