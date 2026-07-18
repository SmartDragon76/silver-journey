"""Data providers: one interface, a live implementation and a mock.

Tools depend on the DataProvider protocol, not on the HTTP clients directly,
so every tool can be exercised against MockProvider before live credentials
exist and flipped to LiveProvider with no code change.
"""

from __future__ import annotations

import os
from typing import Optional, Protocol

from .auth import Credentials, TokenProvider
from .clients import SCMConfigClient
from .models import SecurityRule


class DataProvider(Protocol):
    def get_security_rules(self, folder: str = "Mobile Users") -> list[SecurityRule]:
        ...


class LiveProvider:
    """Backs the tools with real Prisma Access API calls."""

    def __init__(self, creds: Credentials, scm_base: Optional[str] = None):
        tokens = TokenProvider(creds)
        self._scm = (
            SCMConfigClient(tokens, base_url=scm_base)
            if scm_base
            else SCMConfigClient(tokens)
        )

    def get_security_rules(self, folder: str = "Mobile Users") -> list[SecurityRule]:
        return self._scm.get_security_rules(folder)

    @classmethod
    def from_env(cls) -> "LiveProvider":
        """Build credentials from environment variables.

        Required: PRISMA_CLIENT_ID, PRISMA_CLIENT_SECRET, PRISMA_TSG_ID
        Optional: PRISMA_SCM_BASE (override the SCM base URL)
        """
        missing = [
            name
            for name in ("PRISMA_CLIENT_ID", "PRISMA_CLIENT_SECRET", "PRISMA_TSG_ID")
            if not os.environ.get(name)
        ]
        if missing:
            raise RuntimeError(
                "Missing required environment variables: " + ", ".join(missing)
            )
        creds = Credentials(
            client_id=os.environ["PRISMA_CLIENT_ID"],
            client_secret=os.environ["PRISMA_CLIENT_SECRET"],
            tsg_id=os.environ["PRISMA_TSG_ID"],
        )
        return cls(creds, scm_base=os.environ.get("PRISMA_SCM_BASE"))


class MockProvider:
    """Canned data so the tools run end-to-end without credentials."""

    def get_security_rules(self, folder: str = "Mobile Users") -> list[SecurityRule]:
        return [
            SecurityRule(
                name="allow-dns",
                action="allow",
                destinations=["any"],
                applications=["dns"],
                services=["udp/53", "tcp/53"],
            ),
            SecurityRule(
                name="block-social-media",
                action="deny",
                applications=["facebook", "twitter", "tiktok"],
            ),
            SecurityRule(
                name="block-guest-subnet-to-internal",
                action="deny",
                sources=["10.200.0.0/16"],
                destinations=["10.0.0.0/8"],
            ),
            SecurityRule(
                name="allow-corp-web",
                action="allow",
                sources=["10.100.0.0/16"],
                applications=["web-browsing", "ssl"],
                services=["tcp/80", "tcp/443"],
            ),
            SecurityRule(
                name="default-deny",
                action="deny",
            ),
        ]
