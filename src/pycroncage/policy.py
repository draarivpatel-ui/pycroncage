"""Policy presets and policy lookup helpers."""
from __future__ import annotations

from typing import Union

from .errors import CODE, CronCageError
from .model import CronPolicy

STRICT_POLICY = CronPolicy(
    allow_seconds=False,
    allow_quartz=False,
    allow_reboot=False,
    allow_wraparound_ranges=False,
    min_interval_seconds=900,
    max_runs_per_hour=4,
    max_runs_per_day=96,
)

SAAS_POLICY = CronPolicy(
    allow_seconds=False,
    allow_quartz=False,
    allow_reboot=False,
    allow_wraparound_ranges=False,
    min_interval_seconds=300,
    max_runs_per_hour=12,
    max_runs_per_day=288,
)

CI_POLICY = CronPolicy(
    allow_seconds=False,
    allow_quartz=False,
    allow_reboot=False,
    allow_wraparound_ranges=False,
    min_interval_seconds=3600,
    max_runs_per_hour=1,
    max_runs_per_day=24,
)

HIGH_FREQ_POLICY = CronPolicy(
    allow_seconds=True,
    allow_quartz=True,
    allow_reboot=False,
    allow_wraparound_ranges=False,
    min_interval_seconds=1,
    max_runs_per_hour=0,
    max_runs_per_day=0,
)

DEFAULT_POLICY = STRICT_POLICY

_PRESETS = {
    "strict": STRICT_POLICY,
    "saas": SAAS_POLICY,
    "ci": CI_POLICY,
    "high_freq": HIGH_FREQ_POLICY,
}


def get_policy(name: Union[str, CronPolicy]) -> CronPolicy:
    """Return an immutable preset by name or validate an existing policy object."""

    if isinstance(name, CronPolicy):
        return name
    if type(name) is not str:
        raise CronCageError(CODE["INVALID_POLICY"], "policy must be a CronPolicy or preset name", field="policy")
    key = name.strip().lower().replace("-", "_")
    try:
        return _PRESETS[key]
    except KeyError:
        raise CronCageError(CODE["INVALID_POLICY"], "unknown policy preset", field="policy")


def normalize_policy(policy: Union[None, str, CronPolicy]) -> CronPolicy:
    if policy is None:
        return DEFAULT_POLICY
    return get_policy(policy)
