"""Prisma Access troubleshooting tools.

End-to-end "why is this user blocked" diagnostic that chains three Prisma
Access API surfaces:

  1. Prisma Access Insights  -> live GlobalProtect mobile-user session
  2. Strata Cloud Manager    -> User-ID mapping + security rulebase
  3. Strata Logging Service  -> the actual traffic-log verdict

See README.md for usage.
"""

__version__ = "0.1.0"
