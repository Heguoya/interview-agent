"""
Billing framework — entitlements, quota gate, and the metered LLM client.

Real WeChat Pay is deferred to Phase 6. This package ships the framework plus
a manual-activation / test-mode bridge so paid capability can be validated now.
"""

from .entitlement import Plan, PLAN_CATALOG
from .quota import QuotaDecision, check_quota, record_usage

__all__ = [
    "Plan",
    "PLAN_CATALOG",
    "QuotaDecision",
    "check_quota",
    "record_usage",
]
