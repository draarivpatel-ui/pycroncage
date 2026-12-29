"""pycroncage: zero dependency cron security, frequency analysis, and deterministic scheduling."""
from __future__ import annotations

from datetime import datetime
from typing import Tuple

__version__ = "1.2.1"
PYCRONCAGE_VERSION = __version__

from .auditor import audit_cron, is_safe_cron, suggest_jittered_cron, validate_cron
from .errors import CODE, ERROR_CODES, PYCRONCAGE_ERROR_CODES, CronCageError
from .model import CronAuditResult, CronExpression, CronFinding, CronPolicy, FrequencyEstimate
from .parser import normalize_cron, parse_cron
from .policy import CI_POLICY, DEFAULT_POLICY, HIGH_FREQ_POLICY, SAAS_POLICY, STRICT_POLICY, get_policy, normalize_policy
from .schedule import day_matches, detect_dst_hazards, estimate_frequency, next_runs


class CronCage:
    """Reusable policy bound facade for cron validation and audit operations."""

    __slots__ = ("policy",)

    def __init__(self, policy=None) -> None:
        self.policy = normalize_policy(policy)

    def parse(self, expression) -> CronExpression:
        return parse_cron(expression, policy=self.policy)

    def normalize(self, expression) -> str:
        return normalize_cron(expression, policy=self.policy)

    def audit(self, expression, **options) -> CronAuditResult:
        return audit_cron(expression, policy=self.policy, **options)

    def validate(self, expression, **options) -> str:
        return validate_cron(expression, policy=self.policy, **options)

    def is_safe(self, expression, **options) -> bool:
        return is_safe_cron(expression, policy=self.policy, **options)

    def frequency(self, expression) -> FrequencyEstimate:
        return estimate_frequency(expression, policy=self.policy)

    def next(self, expression, count=1, start=None, **options) -> Tuple[datetime, ...]:
        return next_runs(expression, count=count, start=start, policy=self.policy, **options)

    def jitter(self, expression, seed) -> str:
        return suggest_jittered_cron(expression, seed, policy=self.policy)


def create_cron_cage(policy=None) -> CronCage:
    return CronCage(policy)


__all__ = (
    "__version__",
    "PYCRONCAGE_VERSION",
    "PYCRONCAGE_ERROR_CODES",
    "ERROR_CODES",
    "CODE",
    "CronCageError",
    "CronPolicy",
    "CronFinding",
    "FrequencyEstimate",
    "CronExpression",
    "CronAuditResult",
    "STRICT_POLICY",
    "SAAS_POLICY",
    "CI_POLICY",
    "HIGH_FREQ_POLICY",
    "DEFAULT_POLICY",
    "get_policy",
    "normalize_policy",
    "parse_cron",
    "normalize_cron",
    "audit_cron",
    "validate_cron",
    "is_safe_cron",
    "estimate_frequency",
    "next_runs",
    "detect_dst_hazards",
    "day_matches",
    "suggest_jittered_cron",
    "CronCage",
    "create_cron_cage",
)
