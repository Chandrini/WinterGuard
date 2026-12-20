"""Runtime observation contract v1 (independent of developer tooling).

Mirrors the Phase 1 starter validator in tools/check.py rule-for-rule; an
equivalence test keeps the two in step without importing tools at runtime.
"""
from datetime import datetime
import math
import re

OBSERVATION_METRICS = frozenset({
    "wall_c", "pressure_gauge_pa", "dry_flow_actual_m3h", "methane_dry_fraction", "pool_depth_m",
})
OBSERVATION_KEYS = OBSERVATION_METRICS | {
    "version", "synthetic", "run_id", "variant", "asset_id", "step", "observed_at", "missing",
}
_IDENTIFIER = re.compile(r"[A-Za-z0-9_-]{1,64}")


def validate_observation(d) -> None:
    """Raise ValueError unless d is a valid synthetic observation v1 payload."""
    if not isinstance(d, dict) or set(d) != OBSERVATION_KEYS:
        raise ValueError("unexpected fields")
    if type(d["version"]) is not int or d["version"] != 1 or d["synthetic"] is not True:
        raise ValueError("demo fixture v1 only")
    if type(d["step"]) is not int or d["step"] < 0:
        raise ValueError("bad step")
    for key in ("asset_id", "run_id"):
        if not isinstance(d[key], str) or not _IDENTIFIER.fullmatch(d[key]):
            raise ValueError("bad identifier")
    if d["variant"] not in ("baseline", "candidate"):
        raise ValueError("bad variant")
    if not isinstance(d["observed_at"], str) or not d["observed_at"].endswith("Z"):
        raise ValueError("UTC required")
    datetime.strptime(d["observed_at"], "%Y-%m-%dT%H:%M:%SZ")
    missing = d["missing"]
    if not isinstance(missing, list) or any(not isinstance(x, str) for x in missing):
        raise ValueError("bad missing list")
    if sorted(missing) != sorted(k for k in OBSERVATION_METRICS if d[k] is None):
        raise ValueError("missing list mismatch")
    for key in OBSERVATION_METRICS:
        value = d[key]
        if value is None:
            continue
        if type(value) not in (float, int) or not math.isfinite(value):
            raise ValueError("invalid number")
        if key == "methane_dry_fraction" and not 0 <= value <= 1:
            raise ValueError("fraction required")
        if key == "pool_depth_m" and value < 0:
            raise ValueError("negative pool")
        if key == "wall_c" and value < -273.15:
            raise ValueError("below absolute zero")
