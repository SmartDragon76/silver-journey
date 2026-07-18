"""Interactive CLI for the Prisma Access troubleshooting tools.

First slice ships the policy-match simulator. Run it two ways:

  Interactive (prompts for anything you omit):
      python -m prisma_troubleshoot.cli policy-match --mock

  Scripted (pass everything as flags):
      python -m prisma_troubleshoot.cli policy-match --mock \
          --source-ip 10.100.5.20 --destination 203.0.113.10 \
          --application ssl --port 443 --user alice

Drop --mock to run against your tenant (requires PRISMA_CLIENT_ID,
PRISMA_CLIENT_SECRET, PRISMA_TSG_ID in the environment).
"""

from __future__ import annotations

import argparse
import sys
from typing import Optional

from .models import MatchRequest
from .policy_match import first_match
from .providers import DataProvider, LiveProvider, MockProvider


def _prompt(label: str, default: Optional[str] = None) -> Optional[str]:
    suffix = f" [{default}]" if default else ""
    try:
        value = input(f"{label}{suffix}: ").strip()
    except EOFError:
        return default
    return value or default


def _build_provider(mock: bool) -> DataProvider:
    if mock:
        return MockProvider()
    try:
        return LiveProvider.from_env()
    except RuntimeError as exc:
        print(f"error: {exc}", file=sys.stderr)
        print("Set the variables above, or run with --mock.", file=sys.stderr)
        sys.exit(2)


def cmd_policy_match(args: argparse.Namespace) -> int:
    # Prompt for anything not supplied on the command line.
    source_ip = args.source_ip or _prompt("Source IP (GP-assigned)")
    destination = args.destination or _prompt("Destination (IP or FQDN)")
    application = args.application or _prompt("Application", "any")
    port_raw = args.port or _prompt("Destination port", "")
    protocol = args.protocol or _prompt("Protocol", "tcp")
    user = args.user or _prompt("User", "")

    if not source_ip or not destination:
        print("error: source IP and destination are required.", file=sys.stderr)
        return 2

    request = MatchRequest(
        source_ip=source_ip,
        destination=destination,
        application=application or "any",
        port=int(port_raw) if port_raw else None,
        protocol=protocol or "tcp",
        user=user or None,
    )

    provider = _build_provider(args.mock)
    rules = provider.get_security_rules(folder=args.folder)
    match = first_match(request, rules)

    print()
    print(f"Flow: {request.source_ip} -> {request.destination} "
          f"app={request.application} service={request.service} "
          f"user={request.user or 'any'}")
    print(f"Rulebase: {len(rules)} rules in folder '{args.folder}'")
    print("-" * 60)
    if match is None:
        print("No rule matched (implicit default action would apply).")
        return 1
    verdict = "ALLOWED" if match.action == "allow" else match.action.upper()
    print(f"First match: '{match.name}'  ->  {verdict}")
    if match.action != "allow":
        print(f"  This rule is why the flow is blocked.")
    if not match.log_end:
        print("  Note: logging is disabled on this rule (no traffic-log record).")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="prisma-troubleshoot",
        description="Prisma Access troubleshooting tools (interactive).",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    pm = sub.add_parser(
        "policy-match",
        help="Walk the security rulebase and report the first matching rule.",
    )
    pm.add_argument("--source-ip")
    pm.add_argument("--destination")
    pm.add_argument("--application")
    pm.add_argument("--port")
    pm.add_argument("--protocol")
    pm.add_argument("--user")
    pm.add_argument("--folder", default="Mobile Users",
                    help="SCM folder holding the rulebase (default: 'Mobile Users').")
    pm.add_argument("--mock", action="store_true",
                    help="Use built-in sample data instead of live APIs.")
    pm.set_defaults(func=cmd_policy_match)
    return parser


def main(argv: Optional[list[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
