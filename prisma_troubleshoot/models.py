"""Shared data models for the diagnostic flow."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional


@dataclass
class GPSession:
    """A live GlobalProtect mobile-user session (from Insights)."""

    username: str
    source_ip: str          # IP assigned from the GP address pool
    public_ip: Optional[str] = None
    gateway: Optional[str] = None
    region: Optional[str] = None
    client_version: Optional[str] = None
    connect_time: Optional[str] = None
    tunnel_type: Optional[str] = None


@dataclass
class SecurityRule:
    """A security policy ("ACL") rule, in evaluation order."""

    name: str
    action: str                       # "allow" | "deny" | "drop"
    sources: list[str] = field(default_factory=lambda: ["any"])
    destinations: list[str] = field(default_factory=lambda: ["any"])
    applications: list[str] = field(default_factory=lambda: ["any"])
    services: list[str] = field(default_factory=lambda: ["any"])  # e.g. "tcp/443"
    users: list[str] = field(default_factory=lambda: ["any"])
    disabled: bool = False
    log_end: bool = True


@dataclass
class MatchRequest:
    """The flow we want to test against the rulebase."""

    source_ip: str
    destination: str
    application: str = "any"
    port: Optional[int] = None
    protocol: str = "tcp"
    user: Optional[str] = None

    @property
    def service(self) -> str:
        if self.port is None:
            return "any"
        return f"{self.protocol.lower()}/{self.port}"


@dataclass
class TrafficVerdict:
    """The observed verdict for the flow (from the Logging Service)."""

    action: str                       # "allow" | "deny" | "drop"
    rule_name: Optional[str] = None
    bytes_total: Optional[int] = None
    session_end_reason: Optional[str] = None
    log_time: Optional[str] = None


@dataclass
class Diagnosis:
    """Assembled result of the end-to-end flow."""

    username: str
    request: MatchRequest
    session: Optional[GPSession] = None
    userid_mapping: Optional[str] = None
    matched_rule: Optional[SecurityRule] = None
    observed_verdict: Optional[TrafficVerdict] = None
    notes: list[str] = field(default_factory=list)
