"""First-match evaluation of a flow against an ordered security rulebase.

This mirrors the intent of `test security-policy-match`: walk the rules top to
bottom and return the first enabled rule whose criteria all match. It is a
best-effort local model — App-ID dependency chains, EDLs, and dynamic address
groups are not fully resolved here — so always confirm the result against the
observed traffic-log verdict.
"""

from __future__ import annotations

import ipaddress
from typing import Optional

from .models import MatchRequest, SecurityRule


def _addr_matches(candidate: str, rule_values: list[str]) -> bool:
    for value in rule_values:
        if value in ("any", candidate):
            return True
        # CIDR / subnet membership when the candidate is an IP
        try:
            net = ipaddress.ip_network(value, strict=False)
            if ipaddress.ip_address(candidate) in net:
                return True
        except ValueError:
            continue
    return False


def _value_matches(candidate: Optional[str], rule_values: list[str]) -> bool:
    if "any" in rule_values:
        return True
    if candidate is None:
        # unknown attribute can't exclude a specific rule value
        return False
    return candidate in rule_values


def _service_matches(request: MatchRequest, rule_values: list[str]) -> bool:
    if "any" in rule_values or "application-default" in rule_values:
        # application-default is app-dependent; treat as match for this model
        return True
    if request.port is None:
        return False
    return request.service in rule_values


def rule_matches(request: MatchRequest, rule: SecurityRule) -> bool:
    if rule.disabled:
        return False
    return (
        _addr_matches(request.source_ip, rule.sources)
        and _value_matches(request.destination, rule.destinations)
        and _value_matches(request.application, rule.applications)
        and _value_matches(request.user, rule.users)
        and _service_matches(request, rule.services)
    )


def first_match(
    request: MatchRequest, rules: list[SecurityRule]
) -> Optional[SecurityRule]:
    """Return the first rule that matches, or None if nothing matches."""

    for rule in rules:
        if rule_matches(request, rule):
            return rule
    return None
