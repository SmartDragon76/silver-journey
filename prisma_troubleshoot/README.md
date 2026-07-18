# Prisma Access Troubleshooting Tools

Command-line diagnostics for Prisma Access GlobalProtect and security-policy
("ACL") issues. Built on three API surfaces:

| Surface | Used for |
| --- | --- |
| **Strata Cloud Manager (SCM) Config API** | security rules, GP config, IP pools |
| **Prisma Access Insights API** | live GP sessions, gateway/tunnel health |
| **Strata Logging Service query API** | traffic / GP auth / HIP logs — "why denied" |

## Status

This is the first slice. Implemented:

- **Auth** — OAuth2 service-account token helper (`auth.py`)
- **SCM Config client** — fetches the security rulebase (`clients.py`)
- **Policy-match simulator** — walk the rulebase, report the first matching
  rule (mirrors `test security-policy-match`)

Stubbed (interfaces defined, implementation to follow): Insights client,
Logging Service client, and the remaining tools.

## Setup

```bash
pip install -r requirements.txt
```

For live mode, export your service-account credentials:

```bash
export PRISMA_CLIENT_ID=...          # from the SCM service account
export PRISMA_CLIENT_SECRET=...
export PRISMA_TSG_ID=...             # Tenant Service Group id (OAuth scope)
export PRISMA_SCM_BASE=...           # optional: override SCM base URL for your region
```

## Usage

### Policy-match simulator

Interactive (prompts for anything you omit):

```bash
python -m prisma_troubleshoot.cli policy-match --mock
```

Scripted:

```bash
python -m prisma_troubleshoot.cli policy-match --mock \
    --source-ip 10.100.5.20 --destination 203.0.113.10 \
    --application ssl --port 443 --user alice
```

Drop `--mock` to run against your tenant. `--folder` selects the SCM folder
holding the rulebase (default `Mobile Users`).

Exit codes: `0` allowed, `1` blocked / no match, `2` usage error.

## Notes / caveats

- Endpoint paths and base URLs marked `TODO` in the code vary by tenant,
  region, and API version — confirm them against your tenant before relying
  on live mode.
- The policy-match model is best-effort: App-ID dependency chains, EDLs, and
  dynamic address groups are not fully resolved. Always confirm a result
  against the observed traffic-log verdict (deny-correlator, coming next).
