"""Phase 2B Hansville partial facility model, capability matrix, and synthetic isolation."""
from dataclasses import dataclass, field, is_dataclass
from datetime import date, datetime, timezone
from enum import Enum
import hashlib
import hmac
import re
import secrets
from types import MappingProxyType
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError, available_timezones

from physics.data import (
    DataClass,
    HansvilleDataset,
    MeasurementStatus,
    SourceCitation,
    UnavailableResult,
    load_hansville,
)
from physics.data.provenance import parse_semicolon_tokens
from physics.data.weather import WeatherObservation, WeatherSeries
from physics.network import facility as synthetic_facility
from physics.network.geometry import number

DEFAULT_WEATHER_MATCH_TOLERANCE_SECONDS = 3600
MAX_WEATHER_MATCH_TOLERANCE_SECONDS = 86400
MAX_ROUND_SKEW_SECONDS = 86400
HANSVILLE_FACILITY_ID = "hansville-landfill"
HANSVILLE_DATASET_SCOPE = "hansville-2024-monitoring"

# Ephemeral runtime seal binding CapabilityMatrix instances to assess_capabilities().
_MATRIX_SEAL_KEY = secrets.token_bytes(32)
_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_VALID_SPECIES_TOKENS = frozenset({
    "CH4",
    "CO2",
    "O2",
    "N2",
    "Ar",
    "H2O",
    "H2O_trace",
    "H2",
    "CO",
    "H2S",
})

CANONICAL_IANA_PREFIXES = (
    "Africa/",
    "America/",
    "Antarctica/",
    "Arctic/",
    "Asia/",
    "Atlantic/",
    "Australia/",
    "Europe/",
    "Indian/",
    "Pacific/",
)

# Existing committed 2024 Hansville files do not establish timezone, calibration, or pump-out dates.
HANSVILLE_UNESTABLISHED_2024_SOURCES = frozenset({
    "Q1_2024",
    "Q2_2024",
    "Q3_2024",
    "Q4_2024",
    "Q4_Annual_2024",
    "data-sources.md",
    "assumptions.md",
})
_NORMALIZED_HANSVILLE_BLOCKED_SOURCES = (
    "q1 2024",
    "q2 2024",
    "q3 2024",
    "q4 2024",
    "q4 annual 2024",
    "data sources",
    "assumptions",
    "wells csv",
    "blower csv",
    "condensate csv",
    "network inventory csv",
    "monitoring history csv",
)

UNVERIFIED_PLACEHOLDER_STRINGS = frozenset({
    "",
    "x",
    "na",
    "n/a",
    "tbd",
    "todo",
    "unknown",
    "none",
    "null",
    "caller",
    "assumed",
    "assumption",
    "guess",
    "mock",
    "placeholder",
    "fake",
    "bogus",
    "dummy",
    "arbitrary",
    "foo",
    "bar",
})

AGGREGATE_OR_CATEGORY_IDS = frozenset({
    "TRENCH-NET",
    "PIPE-2IN",
    "PIPE-4IN",
    "PIPE-6IN",
    "LFG-VALVES",
    "N1-N5-SERIES",
    "GP-1_TO_GP-7",
})

DOCUMENTED_FLOW_ABSENCE_FLAGS = frozenset({
    "NO_ORIFICE_PLATE_OR_STATIC",
})


class CapabilityStatus(str, Enum):
    """Availability classification for Phase 2B–2G engineering capabilities."""

    AVAILABLE = "AVAILABLE"
    CONDITIONALLY_COMPUTABLE = "CONDITIONALLY_COMPUTABLE"
    UNAVAILABLE = "UNAVAILABLE"


class EvidenceKind(str, Enum):
    """Strict separation between source-documented evidence and caller assumptions."""

    SOURCE_DOCUMENTED = "SOURCE_DOCUMENTED"
    ASSUMPTION_ONLY = "ASSUMPTION_ONLY"


class VerificationClaim(str, Enum):
    """Explicitly scoped engineering claims eligible for source-backed verification."""

    TIMESTAMP_TIMEZONE = "timestamp_timezone"
    INH2O_REFERENCE_CALIBRATION = "inh2o_reference_calibration"
    SCFM_STANDARD_CONDITIONS = "scfm_standard_conditions"
    BALANCE_GAS_SPECIATION = "balance_gas_speciation"
    DRY_WET_MOISTURE_BASIS = "dry_wet_moisture_basis"
    MOLECULAR_WEIGHT_BASIS = "molecular_weight_basis"
    HEAT_CAPACITY_BASIS = "heat_capacity_basis"
    ROUND_SYNCHRONIZATION = "round_synchronization"
    BLOWER_STEADY_FLOW = "blower_steady_flow"
    CONDENSATE_TRANSFER_RECORD = "condensate_transfer_record"


@dataclass(frozen=True)
class ParsedCitations:
    """Preserves raw verbatim citation plus exact pairs; never fabricates unpaired links."""

    raw: SourceCitation
    entries: tuple[SourceCitation, ...]
    paired_exact: bool
    count_mismatch: bool
    mismatch_note: str | None = None


def parse_citations(citation: SourceCitation) -> ParsedCitations:
    """Pair semicolon-delimited report/page tokens only when counts match exactly."""
    reports = parse_semicolon_tokens(citation.source_report)
    pages = parse_semicolon_tokens(citation.source_pdf_page)
    if not reports or not pages:
        return ParsedCitations(
            raw=citation,
            entries=(citation,),
            paired_exact=False,
            count_mismatch=bool(reports or pages) and len(reports) != len(pages),
            mismatch_note="missing report or page tokens; preserved original citation only",
        )
    if len(reports) == len(pages):
        entries = tuple(
            SourceCitation(rep, pg, citation.recorded_at)
            for rep, pg in zip(reports, pages)
        )
        return ParsedCitations(
            raw=citation,
            entries=entries,
            paired_exact=True,
            count_mismatch=False,
            mismatch_note=None,
        )
    return ParsedCitations(
        raw=citation,
        entries=(citation,),
        paired_exact=False,
        count_mismatch=True,
        mismatch_note=(
            f"report count ({len(reports)}) != page count ({len(pages)}); "
            "preserved original citation without unverified pairs"
        ),
    )


def _freeze_value(obj):
    """Recursively freeze supported mutable containers into fresh immutable copies."""
    if isinstance(obj, MappingProxyType):
        return MappingProxyType({_freeze_value(k): _freeze_value(v) for k, v in obj.items()})
    if isinstance(obj, dict):
        return MappingProxyType({_freeze_value(k): _freeze_value(v) for k, v in obj.items()})
    if isinstance(obj, (list, tuple)):
        return tuple(_freeze_value(v) for v in obj)
    if isinstance(obj, (set, frozenset)):
        return frozenset(_freeze_value(v) for v in obj)
    if isinstance(obj, (bytearray, memoryview)):
        return bytes(obj)
    return obj


def _assert_deeply_immutable(obj, path: str = "root") -> None:
    """Verify no mutable containers (dict, list, set, bytearray, memoryview) exist inside obj."""
    if isinstance(obj, (dict, list, set, bytearray, memoryview)):
        raise TypeError(f"mutable {type(obj).__name__} not allowed at {path}")
    if isinstance(obj, MappingProxyType):
        for k, v in obj.items():
            _assert_deeply_immutable(k, f"{path}.key[{k!r}]")
            _assert_deeply_immutable(v, f"{path}[{k!r}]")
    elif isinstance(obj, (tuple, frozenset)):
        for idx, item in enumerate(obj):
            _assert_deeply_immutable(item, f"{path}[{idx}]")
    elif is_dataclass(obj):
        for field_name in obj.__dataclass_fields__:
            _assert_deeply_immutable(getattr(obj, field_name), f"{path}.{field_name}")


def _validate_canonical_iana_timezone(iana_timezone: str) -> ZoneInfo:
    """Accept canonical location-based IANA IDs or explicit 'UTC'; reject abbreviations/POSIX."""
    if not isinstance(iana_timezone, str) or not iana_timezone.strip():
        raise ValueError("iana_timezone must be a non-empty string")
    if iana_timezone != iana_timezone.strip():
        raise ValueError("iana_timezone cannot have leading or trailing whitespace")
    is_canonical = iana_timezone == "UTC" or iana_timezone.startswith(CANONICAL_IANA_PREFIXES)
    if not is_canonical or iana_timezone not in available_timezones():
        raise ValueError(f"non-canonical or invalid IANA timezone: {iana_timezone!r}")
    try:
        return ZoneInfo(iana_timezone)
    except (ZoneInfoNotFoundError, KeyError, ValueError) as exc:
        raise ValueError(f"invalid IANA timezone: {iana_timezone!r}") from exc


def _validate_naive_timestamp_key(text: str) -> datetime:
    """Validate that a dst_resolution timestamp key parses cleanly as a naive local datetime with time."""
    if not isinstance(text, str) or not text.strip():
        raise ValueError("dst_resolution timestamp key must be a non-empty string")
    if text != text.strip():
        raise ValueError(f"dst_resolution timestamp key cannot have outer whitespace: {text!r}")
    if text.endswith("Z") or "+" in text:
        raise ValueError(f"dst_resolution timestamp key must be naive local time: {text!r}")
    if (" " not in text and "T" not in text) or ":" not in text:
        raise ValueError(f"dst_resolution timestamp key must include date and HH:MM time: {text!r}")
    dt = datetime.fromisoformat(text)
    if dt.tzinfo is not None:
        raise ValueError(f"dst_resolution timestamp key cannot include tzinfo: {text!r}")
    return dt


def _canonical_dst_precision_key(text: str) -> tuple[datetime, bool]:
    """Identify parsed instant and whether seconds were explicitly included in text."""
    dt = _validate_naive_timestamp_key(text)
    time_part = text.split("T")[-1].split(" ")[-1]
    has_seconds = time_part.count(":") >= 2 or "." in time_part
    return dt, has_seconds


@dataclass(frozen=True)
class TimestampTimezoneBasis:
    """Canonical IANA timezone specification with exact timestamp/asset DST fold resolution."""

    iana_timezone: str
    dst_resolution: MappingProxyType = field(default_factory=lambda: MappingProxyType({}))

    def __post_init__(self):
        _validate_canonical_iana_timezone(self.iana_timezone)
        if not isinstance(self.dst_resolution, (dict, MappingProxyType)):
            raise ValueError("dst_resolution must be a mapping")
        if isinstance(self.dst_resolution, MappingProxyType):
            _assert_deeply_immutable(self.dst_resolution, "TimestampTimezoneBasis.dst_resolution")
        frozen_res = _freeze_value(self.dst_resolution)
        object.__setattr__(self, "dst_resolution", frozen_res)
        seen_precision: dict[tuple[str | None, datetime, bool], int] = {}
        for key, fold in frozen_res.items():
            if isinstance(key, tuple):
                if len(key) != 2 or not all(isinstance(part, str) and part.strip() for part in key):
                    raise ValueError("asset-scoped dst_resolution key must be (asset_id, timestamp_str)")
                scope = key[0]
                dt, has_sec = _canonical_dst_precision_key(key[1])
            elif isinstance(key, str):
                scope = None
                dt, has_sec = _canonical_dst_precision_key(key)
            else:
                raise ValueError("dst_resolution keys must be timestamp str or (asset_id, timestamp_str)")
            if type(fold) is not int or fold not in (0, 1):
                raise ValueError("dst_resolution fold must be exact int 0 or 1")
            norm_key = (scope, dt, has_sec)
            if norm_key in seen_precision and seen_precision[norm_key] != fold:
                raise ValueError(f"conflicting dst_resolution fold values for {norm_key}")
            seen_precision[norm_key] = fold


def localize_naive_timestamp(
    naive_dt: datetime,
    basis: TimestampTimezoneBasis,
    *,
    asset_id: str | None = None,
    raw_key: str | None = None,
) -> datetime:
    """Convert naive timestamp to UTC using DST-aware IANA rules; reject unresolved edge cases."""
    if naive_dt.tzinfo is not None:
        raise ValueError("localize_naive_timestamp expects a naive datetime")
    if not isinstance(basis, TimestampTimezoneBasis):
        raise ValueError("TimestampTimezoneBasis required")
    if raw_key is not None:
        parsed_raw = _validate_naive_timestamp_key(raw_key)
        if parsed_raw != naive_dt:
            raise ValueError(f"raw_key {raw_key!r} does not match naive_dt {naive_dt.isoformat(sep=' ')}")
    zi = _validate_canonical_iana_timezone(basis.iana_timezone)
    dt0 = naive_dt.replace(tzinfo=zi, fold=0)
    dt1 = naive_dt.replace(tzinfo=zi, fold=1)
    utc0 = dt0.astimezone(timezone.utc)
    utc1 = dt1.astimezone(timezone.utc)
    rt0 = utc0.astimezone(zi).replace(tzinfo=None)
    rt1 = utc1.astimezone(zi).replace(tzinfo=None)
    if rt0 != naive_dt or rt1 != naive_dt:
        raise ValueError(
            f"nonexistent local timestamp {naive_dt.isoformat(sep=' ')} in {basis.iana_timezone}"
        )
    if utc0 != utc1:
        candidates = []
        if raw_key is not None:
            candidates.append(raw_key)
        for cand in (
            naive_dt.isoformat(sep=" "),
            naive_dt.strftime("%Y-%m-%d %H:%M:%S"),
        ):
            if cand not in candidates:
                candidates.append(cand)
        if naive_dt.second == 0 and naive_dt.microsecond == 0:
            minute_key = naive_dt.strftime("%Y-%m-%d %H:%M")
            if minute_key not in candidates:
                candidates.append(minute_key)

        resolved_fold = None
        if asset_id is not None:
            for cand in candidates:
                if (asset_id, cand) in basis.dst_resolution:
                    resolved_fold = basis.dst_resolution[(asset_id, cand)]
                    break
        if resolved_fold is None:
            for cand in candidates:
                if cand in basis.dst_resolution:
                    resolved_fold = basis.dst_resolution[cand]
                    break
        if resolved_fold not in (0, 1):
            raise ValueError(
                f"ambiguous local timestamp {naive_dt.isoformat(sep=' ')} "
                f"(asset={asset_id!r}) in {basis.iana_timezone} without exact fold resolution"
            )
        return utc0 if resolved_fold == 0 else utc1
    return utc0


def _validate_non_placeholder_locator(text: str | None, field_name: str) -> str:
    """Require non-empty non-placeholder citation text (rejecting placeholder tokens)."""
    if not isinstance(text, str) or not text.strip():
        raise ValueError(f"{field_name} is required on source-documented evidence")
    cleaned = text.strip()
    lowered = cleaned.lower()
    if lowered in UNVERIFIED_PLACEHOLDER_STRINGS:
        raise ValueError(f"{field_name} cannot be a placeholder value: {text!r}")
    words = [w for w in re.split(r"[\s,;:/()_.\-]+", lowered) if w]
    if any(w in UNVERIFIED_PLACEHOLDER_STRINGS for w in words):
        raise ValueError(f"{field_name} contains unverified placeholder token: {text!r}")
    return cleaned


def _normalize_source_label(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


def _water_density_kell_kg_m3(temp_c: float) -> float:
    """Kell (1975) standard atmospheric pure-water density approximation over [0, 40] degC."""
    a = (
        999.83952
        + 16.945176 * temp_c
        - 7.9870401e-3 * temp_c ** 2
        - 46.170461e-6 * temp_c ** 3
        + 105.56302e-9 * temp_c ** 4
        - 280.54253e-12 * temp_c ** 5
    )
    return a / (1.0 + 16.879850e-3 * temp_c)


def _validate_text_basis(text, field_name: str, *, min_len: int = 3, required_keywords: tuple[str, ...] = ()) -> str:
    if not isinstance(text, str) or not text.strip():
        raise ValueError(f"{field_name} must be a non-empty string")
    cleaned = text.strip()
    lowered = cleaned.lower()
    words = [w for w in re.split(r"[\s,;:/()_.\-]+", lowered) if w]
    if lowered in UNVERIFIED_PLACEHOLDER_STRINGS or any(w in UNVERIFIED_PLACEHOLDER_STRINGS for w in words):
        raise ValueError(f"{field_name} cannot use placeholder wording: {text!r}")
    if len(cleaned) < min_len:
        raise ValueError(f"{field_name} description is too short to verify basis: {text!r}")
    if required_keywords and not any(kw in lowered for kw in required_keywords):
        raise ValueError(f"{field_name} must reference a documented physical method ({required_keywords})")
    return cleaned


def _validate_claim_basis(claim: VerificationClaim, basis) -> MappingProxyType | TimestampTimezoneBasis:
    """Validate and freeze the claim-specific structured basis payload."""
    if claim == VerificationClaim.TIMESTAMP_TIMEZONE:
        if not isinstance(basis, TimestampTimezoneBasis):
            raise ValueError("TIMESTAMP_TIMEZONE evidence requires a TimestampTimezoneBasis instance")
        return basis
    frozen = _freeze_value(basis)
    if not isinstance(frozen, MappingProxyType):
        raise ValueError(f"{claim.value} verified_basis must be a mapping")
    _assert_deeply_immutable(frozen, f"VerifiedEvidenceRecord[{claim.value}].verified_basis")
    if claim == VerificationClaim.INH2O_REFERENCE_CALIBRATION:
        if "water_density_ref_c" not in frozen and "pa_per_inh2o" not in frozen:
            raise ValueError("INH2O_REFERENCE_CALIBRATION requires water_density_ref_c or pa_per_inh2o")
        ref_c = None
        if "water_density_ref_c" in frozen:
            ref_c = number(frozen["water_density_ref_c"])
            if not 0.0 <= ref_c <= 40.0:
                raise ValueError("water_density_ref_c must lie within [0.0, 40.0] degC")
        if "pa_per_inh2o" in frozen:
            pa_factor = number(frozen["pa_per_inh2o"])
            if not 245.0 <= pa_factor <= 252.0:
                raise ValueError("pa_per_inh2o must lie within physical water-column range [245.0, 252.0]")
            if ref_c is not None:
                expected_pa = _water_density_kell_kg_m3(ref_c) * 9.80665 * 0.0254
                if abs(pa_factor - expected_pa) > 0.5:
                    raise ValueError(
                        f"pa_per_inh2o ({pa_factor:.4f}) inconsistent with water_density_ref_c={ref_c} C ({expected_pa:.4f})"
                    )
    elif claim == VerificationClaim.SCFM_STANDARD_CONDITIONS:
        if "p_std_pa" not in frozen or "t_std_k" not in frozen:
            raise ValueError("SCFM_STANDARD_CONDITIONS requires explicit p_std_pa and t_std_k")
        p_std = number(frozen["p_std_pa"])
        t_std = number(frozen["t_std_k"])
        if not 80000.0 <= p_std <= 120000.0:
            raise ValueError("SCFM p_std_pa must lie within physical standard range [80000, 120000] Pa")
        if not 250.0 <= t_std <= 320.0:
            raise ValueError("SCFM t_std_k must lie within physical standard range [250, 320] K")
    elif claim == VerificationClaim.BALANCE_GAS_SPECIATION:
        species = frozen.get("species")
        if isinstance(species, tuple):
            if not species or any(not isinstance(s, str) or s not in _VALID_SPECIES_TOKENS for s in species):
                raise ValueError(f"BALANCE_GAS_SPECIATION species tuple must use known species {_VALID_SPECIES_TOKENS}")
        elif isinstance(species, MappingProxyType):
            if not species:
                raise ValueError("BALANCE_GAS_SPECIATION species mapping cannot be empty")
            total_f = 0.0
            for s, val in species.items():
                if not isinstance(s, str) or s not in _VALID_SPECIES_TOKENS:
                    raise ValueError(f"unknown species token {s!r} in BALANCE_GAS_SPECIATION")
                fval = number(val)
                if fval < 0.0:
                    raise ValueError("species fraction cannot be negative")
                total_f += fval
            if abs(total_f - 1.0) > 1e-3:
                raise ValueError("BALANCE_GAS_SPECIATION fractions must sum to 1.0 (+/-1e-3)")
        else:
            raise ValueError("BALANCE_GAS_SPECIATION requires tuple or fraction mapping of valid gas species")
    elif claim == VerificationClaim.DRY_WET_MOISTURE_BASIS:
        if frozen.get("gas_basis") not in ("dry", "wet"):
            raise ValueError("DRY_WET_MOISTURE_BASIS requires gas_basis in ('dry', 'wet')")
        _validate_text_basis(frozen.get("moisture_basis"), "moisture_basis", min_len=3)
    elif claim == VerificationClaim.MOLECULAR_WEIGHT_BASIS:
        _validate_text_basis(
            frozen.get("method"),
            "MOLECULAR_WEIGHT_BASIS.method",
            min_len=5,
            required_keywords=("ideal", "molar", "mw", "molecular", "real", "compressib", "density"),
        )
    elif claim == VerificationClaim.HEAT_CAPACITY_BASIS:
        _validate_text_basis(
            frozen.get("method"),
            "HEAT_CAPACITY_BASIS.method",
            min_len=5,
            required_keywords=("cp", "ideal", "poly", "molar", "heat", "calorim"),
        )
    elif claim == VerificationClaim.ROUND_SYNCHRONIZATION:
        if "max_skew_seconds" not in frozen:
            raise ValueError("ROUND_SYNCHRONIZATION requires max_skew_seconds")
        skew = number(frozen["max_skew_seconds"])
        if not 0.0 <= skew <= MAX_ROUND_SKEW_SECONDS:
            raise ValueError(f"ROUND_SYNCHRONIZATION max_skew_seconds must lie within [0, {MAX_ROUND_SKEW_SECONDS}]")
    elif claim == VerificationClaim.BLOWER_STEADY_FLOW:
        _validate_text_basis(
            frozen.get("criterion"),
            "BLOWER_STEADY_FLOW.criterion",
            min_len=5,
            required_keywords=("steady", "port", "flow", "stable", "variation", "continuous", "sampl"),
        )
        if "max_variation_fraction" in frozen:
            mv = number(frozen["max_variation_fraction"])
            if not 0.0 < mv <= 0.25:
                raise ValueError("BLOWER_STEADY_FLOW max_variation_fraction must be within (0, 0.25]")
    elif claim == VerificationClaim.CONDENSATE_TRANSFER_RECORD:
        if not _has_complete_condensate_transfer_record(frozen):
            raise ValueError(
                "CONDENSATE_TRANSFER_RECORD requires valid ISO dates (subsequent > pump_out), "
                "non-negative gallon volumes, and valid asset_id ('COND-TANK-1')"
            )
    return frozen


@dataclass(frozen=True)
class VerifiedEvidenceRecord:
    """Structured provenance record linking a specific facility claim to source documentation."""

    facility_id: str
    dataset_scope: str
    claim: VerificationClaim
    evidence_kind: EvidenceKind
    citation: SourceCitation
    verified_basis: TimestampTimezoneBasis | MappingProxyType

    def __post_init__(self):
        if not isinstance(self.facility_id, str) or not self.facility_id.strip():
            raise ValueError("facility_id is required")
        if not isinstance(self.dataset_scope, str) or not self.dataset_scope.strip():
            raise ValueError("dataset_scope is required")
        if not isinstance(self.claim, VerificationClaim):
            raise ValueError("claim must be a VerificationClaim")
        if not isinstance(self.evidence_kind, EvidenceKind):
            raise ValueError("evidence_kind must be an EvidenceKind")
        if not isinstance(self.citation, SourceCitation):
            raise ValueError("citation must be a SourceCitation")
        if self.evidence_kind == EvidenceKind.SOURCE_DOCUMENTED:
            report = _validate_non_placeholder_locator(self.citation.source_report, "source_report")
            _validate_non_placeholder_locator(self.citation.source_pdf_page, "source_pdf_page")
            if self.facility_id == HANSVILLE_FACILITY_ID:
                report_tokens = parse_semicolon_tokens(report)
                for tok in report_tokens:
                    norm_tok = _normalize_source_label(tok)
                    if tok in HANSVILLE_UNESTABLISHED_2024_SOURCES or any(
                        blocked in norm_tok for blocked in _NORMALIZED_HANSVILLE_BLOCKED_SOURCES
                    ):
                        raise ValueError(
                            f"committed Hansville 2024 source {report!r} does not establish {self.claim.value}"
                        )
        frozen_basis = _validate_claim_basis(self.claim, self.verified_basis)
        object.__setattr__(self, "verified_basis", frozen_basis)


@dataclass(frozen=True)
class AssetRecord:
    """Deeply immutable partial asset record preserving REAL vs DERIVED field provenance."""

    asset_id: str
    alt_id_on_map: str | None
    asset_category: str
    location_zone: str
    status: str
    is_aggregate_or_category: bool
    asset_provenance: DataClass
    known_attributes: MappingProxyType
    missing_attributes: tuple[str, ...]
    citations: ParsedCitations
    notes: str

    def __post_init__(self):
        if self.asset_provenance != DataClass.REAL:
            raise ValueError("Hansville AssetRecord provenance must be REAL")
        if not isinstance(self.known_attributes, MappingProxyType):
            raise ValueError("known_attributes must be immutable MappingProxyType")
        _assert_deeply_immutable(self.known_attributes, "AssetRecord.known_attributes")
        object.__setattr__(self, "known_attributes", _freeze_value(self.known_attributes))


@dataclass(frozen=True)
class MonitoringPointSummary:
    """Deeply immutable monitoring summary keeping missing-flow status separate from quality flags."""

    asset_id: str
    asset_category: str
    orifice_plate_installed: bool | None
    flow_available_by_quarter: MappingProxyType
    missing_flow_status_by_quarter: MappingProxyType
    timestamps: tuple[str, ...]
    quality_flags_seen: tuple[str, ...]
    citations: tuple[ParsedCitations, ...]

    def __post_init__(self):
        if not isinstance(self.flow_available_by_quarter, MappingProxyType):
            raise ValueError("flow_available_by_quarter must be immutable MappingProxyType")
        if not isinstance(self.missing_flow_status_by_quarter, MappingProxyType):
            raise ValueError("missing_flow_status_by_quarter must be immutable MappingProxyType")
        _assert_deeply_immutable(self, "MonitoringPointSummary")
        object.__setattr__(self, "flow_available_by_quarter", _freeze_value(self.flow_available_by_quarter))
        object.__setattr__(self, "missing_flow_status_by_quarter", _freeze_value(self.missing_flow_status_by_quarter))


@dataclass(frozen=True)
class PartialFacility:
    """Deeply immutable partial representation of Hansville Landfill (no invented edges)."""

    facility_id: str
    dataset_scope: str
    is_synthetic: bool
    facility_provenance: DataClass
    connectivity_known: bool
    edges: tuple
    assets_by_id: MappingProxyType
    active_asset_ids: tuple[str, ...]
    decommissioned_asset_ids: tuple[str, ...]
    monitoring_points: MappingProxyType
    blower_ports: tuple[str, ...]
    condensate_asset_ids: tuple[str, ...]
    dataset: HansvilleDataset

    def __post_init__(self):
        if self.is_synthetic is not False or self.facility_provenance != DataClass.REAL:
            raise ValueError("PartialFacility represents real partial facility data only")
        if self.connectivity_known is not False or self.edges != ():
            raise ValueError("Hansville PartialFacility cannot assert surveyed edge connectivity")
        if not isinstance(self.assets_by_id, MappingProxyType):
            raise ValueError("assets_by_id must be immutable MappingProxyType")
        if not isinstance(self.monitoring_points, MappingProxyType):
            raise ValueError("monitoring_points must be immutable MappingProxyType")
        _assert_deeply_immutable(self.assets_by_id, "PartialFacility.assets_by_id")
        _assert_deeply_immutable(self.monitoring_points, "PartialFacility.monitoring_points")
        object.__setattr__(self, "assets_by_id", _freeze_value(self.assets_by_id))
        object.__setattr__(self, "monitoring_points", _freeze_value(self.monitoring_points))

    def require_surveyed_topology(self) -> UnavailableResult:
        """Explicitly block spatial network solvers when connectivity and profiles are absent."""
        return UnavailableResult(
            subject=f"{self.facility_id}:topology",
            reason="Pipe connectivity, segment lengths, elevations, and slopes are absent from reference datasets.",
            missing_fields=("edges", "length_m", "elevation_m_navd88", "material"),
            required_documents=(
                "As-built LFG collection system drawings / CAD / GIS topology",
                "As-built pipe profile survey (NAVD88)",
            ),
        )


@dataclass(frozen=True)
class SyntheticRegressionFacility:
    """Isolated wrapper around Phase 1 facility.synthetic.json for regression testing only."""

    facility_id: str
    is_synthetic: bool
    data_class: DataClass
    connectivity_known: bool
    raw_facility: MappingProxyType
    validation_report: MappingProxyType

    def __post_init__(self):
        if self.is_synthetic is not True or self.data_class != DataClass.SIMULATED:
            raise ValueError("SyntheticRegressionFacility is strictly for synthetic regression")
        if not isinstance(self.raw_facility, MappingProxyType):
            raise ValueError("raw_facility must be immutable MappingProxyType")
        if not isinstance(self.validation_report, MappingProxyType):
            raise ValueError("validation_report must be immutable MappingProxyType")
        _assert_deeply_immutable(self.raw_facility, "SyntheticRegressionFacility.raw_facility")
        _assert_deeply_immutable(self.validation_report, "SyntheticRegressionFacility.validation_report")
        object.__setattr__(self, "raw_facility", _freeze_value(self.raw_facility))
        object.__setattr__(self, "validation_report", _freeze_value(self.validation_report))


def build_synthetic_regression_facility(path=synthetic_facility.SAMPLE) -> SyntheticRegressionFacility:
    """Load and recursively freeze the Phase 1 synthetic facility for regression tests."""
    loaded = synthetic_facility.load(path)
    report = synthetic_facility.validate(loaded)
    return SyntheticRegressionFacility(
        facility_id="synthetic-regression-v1",
        is_synthetic=True,
        data_class=DataClass.SIMULATED,
        connectivity_known=True,
        raw_facility=_freeze_value(loaded),
        validation_report=_freeze_value(report),
    )


def _known_and_missing_from_inventory(inv) -> tuple[MappingProxyType, tuple[str, ...]]:
    """Separate REAL/DERIVED known inventory fields from explicitly missing fields."""
    known = {}
    missing = ["connectivity"]
    for attr_name, val in (
        ("nominal_diameter_m", inv.nominal_diameter_m),
        ("length_m", inv.length_m),
        ("capacity_m3", inv.capacity_m3),
        ("elevation_m_navd88", inv.elevation_m_navd88),
    ):
        if val.status == MeasurementStatus.NOT_AVAILABLE:
            missing.append(attr_name)
        else:
            known[attr_name] = val
    if inv.orifice_plate_installed is None:
        missing.append("orifice_plate_installed")
    else:
        known["orifice_plate_installed"] = inv.orifice_plate_installed
    if inv.material is None:
        missing.append("material")
    else:
        known["material"] = inv.material
    return MappingProxyType(known), tuple(missing)


def _classify_missing_flow_status(row) -> str:
    """Record explicit flow-absence status without treating unrelated flags as causal."""
    if row.flow_rate_scfm.status == MeasurementStatus.AVAILABLE:
        return "AVAILABLE"
    explicit = [f for f in row.quality_flags if f in DOCUMENTED_FLOW_ABSENCE_FLAGS]
    if explicit:
        return ";".join(explicit)
    return "NOT_AVAILABLE_NO_CAUSAL_FLAG"


def build_hansville_partial_facility(dataset: HansvilleDataset | None = None) -> PartialFacility:
    """Build a deeply immutable PartialFacility strictly from HansvilleDataset."""
    ds = load_hansville() if dataset is None else dataset
    if not isinstance(ds, HansvilleDataset):
        raise ValueError("build_hansville_partial_facility requires a HansvilleDataset")
    assets = {}
    active_ids, decommissioned_ids = [], []
    for inv in ds.inventory:
        if inv.asset_id in assets:
            raise ValueError(f"duplicate inventory asset_id: {inv.asset_id}")
        known, missing = _known_and_missing_from_inventory(inv)
        assets[inv.asset_id] = AssetRecord(
            asset_id=inv.asset_id,
            alt_id_on_map=inv.alt_id_on_map,
            asset_category=inv.asset_category,
            location_zone=inv.location_zone,
            status=inv.status,
            is_aggregate_or_category=inv.asset_id in AGGREGATE_OR_CATEGORY_IDS,
            asset_provenance=DataClass.REAL,
            known_attributes=known,
            missing_attributes=missing,
            citations=parse_citations(inv.citation),
            notes=inv.notes,
        )
        if inv.status == "ACTIVE":
            active_ids.append(inv.asset_id)
        elif inv.status == "DECOMMISSIONED":
            decommissioned_ids.append(inv.asset_id)
        else:
            raise ValueError(f"unknown asset status {inv.status!r} for {inv.asset_id}")

    by_point = {}
    for w in ds.wells:
        if w.asset_id not in assets:
            raise ValueError(f"well observation references unknown inventory asset: {w.asset_id}")
        by_point.setdefault(w.asset_id, []).append(w)

    monitoring = {}
    for asset_id, rows in by_point.items():
        inv_asset = assets[asset_id]
        orifice = inv_asset.known_attributes.get("orifice_plate_installed")
        flow_map = {}
        missing_flow_status = {}
        for r in rows:
            if r.quarter in flow_map:
                raise ValueError(f"duplicate quarter {r.quarter!r} for well asset {asset_id!r}")
            flow_map[r.quarter] = r.flow_rate_scfm.status == MeasurementStatus.AVAILABLE
            missing_flow_status[r.quarter] = _classify_missing_flow_status(r)
        timestamps = tuple(r.measurement_datetime for r in rows if r.measurement_datetime is not None)
        flags = tuple(dict.fromkeys(flag for r in rows for flag in r.quality_flags))
        citations = tuple(parse_citations(r.citation) for r in rows)
        monitoring[asset_id] = MonitoringPointSummary(
            asset_id=asset_id,
            asset_category=inv_asset.asset_category,
            orifice_plate_installed=orifice,
            flow_available_by_quarter=MappingProxyType(flow_map),
            missing_flow_status_by_quarter=MappingProxyType(missing_flow_status),
            timestamps=timestamps,
            quality_flags_seen=flags,
            citations=citations,
        )

    condensate_ids = []
    for c in ds.condensate:
        if c.asset_id not in assets:
            raise ValueError(f"condensate observation references unknown inventory asset: {c.asset_id}")
        if c.asset_id not in condensate_ids:
            condensate_ids.append(c.asset_id)

    blower_ports = tuple(dict.fromkeys(b.port for b in ds.blowers))
    return PartialFacility(
        facility_id=HANSVILLE_FACILITY_ID,
        dataset_scope=HANSVILLE_DATASET_SCOPE,
        is_synthetic=False,
        facility_provenance=DataClass.REAL,
        connectivity_known=False,
        edges=(),
        assets_by_id=MappingProxyType(assets),
        active_asset_ids=tuple(active_ids),
        decommissioned_asset_ids=tuple(decommissioned_ids),
        monitoring_points=MappingProxyType(monitoring),
        blower_ports=blower_ports,
        condensate_asset_ids=tuple(condensate_ids),
        dataset=ds,
    )


@dataclass(frozen=True)
class CapabilityEntry:
    """Single evaluated engineering capability with explicit preconditions and gaps."""

    capability_id: str
    phase_target: str
    status: CapabilityStatus
    output_data_class: DataClass | None
    available_inputs: tuple[str, ...]
    missing_inputs: tuple[str, ...]
    conditional_requirements: tuple[str, ...]
    required_documents: tuple[str, ...]
    limitations: str


def _facility_fingerprint(facility: PartialFacility) -> str:
    """Compute stable SHA-256 fingerprint over facility scope, assets, wells, blowers, condensate."""
    h = hashlib.sha256()
    h.update(f"{facility.facility_id}|{facility.dataset_scope}|".encode("utf-8"))
    for aid in sorted(facility.assets_by_id):
        h.update(f"A:{aid}|".encode("utf-8"))
    for w in facility.dataset.wells:
        h.update(f"W:{w.asset_id}:{w.quarter}:{w.measurement_datetime}:{w.flow_rate_scfm.status.value}|".encode("utf-8"))
    for b in facility.dataset.blowers:
        h.update(f"B:{b.port}:{b.quarter}:{b.measurement_datetime}:{b.flow_rate_scfm.status.value}|".encode("utf-8"))
    for c in facility.dataset.condensate:
        h.update(f"C:{c.asset_id}:{c.quarter}:{c.observation_date}|".encode("utf-8"))
    return h.hexdigest()


def _compute_matrix_seal(
    *,
    facility_id: str,
    dataset_scope: str,
    facility_fingerprint: str,
    entries_by_id: MappingProxyType,
    evidence_by_claim: MappingProxyType,
) -> str:
    """Compute runtime HMAC-SHA256 seal binding CapabilityMatrix to assess_capabilities()."""
    parts = [facility_id, dataset_scope, facility_fingerprint]
    for cap_id in sorted(entries_by_id):
        entry = entries_by_id[cap_id]
        parts.append(f"{cap_id}={entry.status.value}:{entry.conditional_requirements}")
    for claim in sorted(evidence_by_claim, key=lambda c: c.value):
        rec = evidence_by_claim[claim]
        parts.append(
            f"{claim.value}:{rec.evidence_kind.value}:{rec.citation.source_report}:{rec.citation.source_pdf_page}:{repr(rec.verified_basis)}"
        )
    msg = "\n".join(parts).encode("utf-8")
    return hmac.new(_MATRIX_SEAL_KEY, msg, hashlib.sha256).hexdigest()


@dataclass(frozen=True)
class CapabilityMatrix:
    """Deeply immutable, HMAC-sealed capability assessment enforcing explicit UNAVAILABLE gating."""

    facility_id: str
    entries_by_id: MappingProxyType
    dataset_scope: str = HANSVILLE_DATASET_SCOPE
    facility_fingerprint: str = ""
    evidence_by_claim: MappingProxyType = field(default_factory=lambda: MappingProxyType({}))
    _seal: str = ""

    def __post_init__(self):
        if not isinstance(self.facility_id, str) or not self.facility_id.strip():
            raise ValueError("CapabilityMatrix requires non-empty facility_id")
        if not isinstance(self.dataset_scope, str) or not self.dataset_scope.strip():
            raise ValueError("CapabilityMatrix requires non-empty dataset_scope")
        if not isinstance(self.entries_by_id, MappingProxyType):
            raise ValueError("entries_by_id must be immutable MappingProxyType")
        if not isinstance(self.evidence_by_claim, MappingProxyType):
            raise ValueError("evidence_by_claim must be immutable MappingProxyType")
        _assert_deeply_immutable(self.entries_by_id, "CapabilityMatrix.entries_by_id")
        _assert_deeply_immutable(self.evidence_by_claim, "CapabilityMatrix.evidence_by_claim")
        frozen_entries = _freeze_value(self.entries_by_id)
        frozen_evidence = _freeze_value(self.evidence_by_claim)
        for k, entry in frozen_entries.items():
            if not isinstance(entry, CapabilityEntry) or k != entry.capability_id:
                raise ValueError(f"invalid CapabilityEntry mapping for key {k!r}")
        for c, rec in frozen_evidence.items():
            if (
                not isinstance(c, VerificationClaim)
                or not isinstance(rec, VerifiedEvidenceRecord)
                or rec.claim != c
                or rec.evidence_kind != EvidenceKind.SOURCE_DOCUMENTED
            ):
                raise ValueError(f"invalid bound evidence record for claim {c!r}")
        expected_seal = _compute_matrix_seal(
            facility_id=self.facility_id,
            dataset_scope=self.dataset_scope,
            facility_fingerprint=self.facility_fingerprint,
            entries_by_id=frozen_entries,
            evidence_by_claim=frozen_evidence,
        )
        if not isinstance(self._seal, str) or not hmac.compare_digest(self._seal, expected_seal):
            raise ValueError("CapabilityMatrix must be created via assess_capabilities(); direct forging is rejected")
        object.__setattr__(self, "entries_by_id", frozen_entries)
        object.__setattr__(self, "evidence_by_claim", frozen_evidence)

    def get(self, capability_id: str) -> CapabilityEntry:
        """Retrieve a CapabilityEntry by ID."""
        return self.entries_by_id[capability_id]

    def get_verified_evidence(self, claim: VerificationClaim) -> VerifiedEvidenceRecord | None:
        """Return the exact SOURCE_DOCUMENTED evidence record bound at assessment time."""
        return self.evidence_by_claim.get(claim)

    def require(self, capability_id: str) -> CapabilityEntry | UnavailableResult:
        """Return entry only when AVAILABLE; otherwise return explicit UnavailableResult."""
        entry = self.entries_by_id[capability_id]
        if entry.status == CapabilityStatus.AVAILABLE:
            return entry
        return UnavailableResult(
            subject=f"{self.facility_id}:{capability_id}",
            reason=entry.limitations,
            missing_fields=entry.missing_inputs + entry.conditional_requirements,
            required_documents=entry.required_documents,
        )

    def by_status(self, status: CapabilityStatus) -> tuple[CapabilityEntry, ...]:
        """Filter capabilities by CapabilityStatus."""
        return tuple(e for e in self.entries_by_id.values() if e.status == status)


def verify_matrix_evidence_binding(
    matrix: CapabilityMatrix,
    facility: PartialFacility,
    capability_id: str,
    required_claims: tuple[VerificationClaim, ...],
    supplied_evidence=None,
) -> tuple[dict[VerificationClaim, VerifiedEvidenceRecord] | None, UnavailableResult | None]:
    """Bind gated downstream calculations strictly to the CapabilityMatrix's verified evidence."""
    if not isinstance(facility, PartialFacility):
        raise ValueError("PartialFacility required")
    if not isinstance(matrix, CapabilityMatrix):
        raise ValueError("CapabilityMatrix required")
    if matrix.facility_id != facility.facility_id or matrix.dataset_scope != facility.dataset_scope:
        return None, UnavailableResult(
            subject=f"{facility.facility_id}:{capability_id}",
            reason="CapabilityMatrix facility_id or dataset_scope does not match PartialFacility.",
        )
    if matrix.facility_fingerprint != _facility_fingerprint(facility):
        return None, UnavailableResult(
            subject=f"{facility.facility_id}:{capability_id}",
            reason="CapabilityMatrix fingerprint does not match the current PartialFacility dataset.",
        )
    gate = matrix.require(capability_id)
    if isinstance(gate, UnavailableResult):
        return None, gate

    bound: dict[VerificationClaim, VerifiedEvidenceRecord] = {}
    for c in required_claims:
        rec = matrix.get_verified_evidence(c)
        if rec is None or rec.evidence_kind != EvidenceKind.SOURCE_DOCUMENTED:
            return None, UnavailableResult(
                subject=f"{facility.facility_id}:{capability_id}",
                reason=f"Verified SOURCE_DOCUMENTED evidence for {c.value} missing from CapabilityMatrix binding.",
                missing_fields=(c.value,),
            )
        bound[c] = rec

    if supplied_evidence is not None:
        if not isinstance(supplied_evidence, (tuple, list)):
            return None, UnavailableResult(
                subject=f"{facility.facility_id}:{capability_id}",
                reason="supplied verified_evidence must be a tuple or list matching CapabilityMatrix.",
            )
        supplied_by_claim: dict[VerificationClaim, VerifiedEvidenceRecord] = {}
        for item in supplied_evidence:
            if not isinstance(item, VerifiedEvidenceRecord):
                return None, UnavailableResult(
                    subject=f"{facility.facility_id}:{capability_id}",
                    reason="non-VerifiedEvidenceRecord object supplied to gated calculation.",
                )
            if item.facility_id == facility.facility_id and item.dataset_scope == facility.dataset_scope:
                if item.evidence_kind != EvidenceKind.SOURCE_DOCUMENTED:
                    return None, UnavailableResult(
                        subject=f"{facility.facility_id}:{capability_id}",
                        reason=f"ASSUMPTION_ONLY evidence supplied for {item.claim.value}; calculations require SOURCE_DOCUMENTED evidence.",
                    )
                if item.claim in supplied_by_claim and supplied_by_claim[item.claim] != item:
                    return None, UnavailableResult(
                        subject=f"{facility.facility_id}:{capability_id}",
                        reason=f"conflicting evidence records supplied for {item.claim.value}.",
                    )
                supplied_by_claim[item.claim] = item
        for c, expected_rec in bound.items():
            if supplied_by_claim.get(c) != expected_rec:
                return None, UnavailableResult(
                    subject=f"{facility.facility_id}:{capability_id}",
                    reason=f"supplied evidence for {c.value} does not match CapabilityMatrix bound evidence.",
                    missing_fields=(c.value,),
                )
    return bound, None


def _parse_iso_date(text) -> date | None:
    if not isinstance(text, str) or not _ISO_DATE_RE.match(text.strip()):
        return None
    try:
        return date.fromisoformat(text.strip())
    except ValueError:
        return None


def _has_complete_condensate_transfer_record(rec) -> bool:
    """Require valid dates, chronological ordering, non-negative finite gallons, and COND-TANK-1 scope."""
    if not isinstance(rec, MappingProxyType):
        return False
    asset_id = rec.get("asset_id")
    if asset_id is not None and asset_id != "COND-TANK-1":
        return False
    pump_dt = _parse_iso_date(rec.get("pump_out_date"))
    sub_dt = _parse_iso_date(rec.get("subsequent_observation_date"))
    if pump_dt is None or sub_dt is None or sub_dt <= pump_dt:
        return False
    try:
        sub_vol = number(rec.get("subsequent_volume_gal"))
    except ValueError:
        return False
    if sub_vol < 0.0:
        return False
    has_post = rec.get("post_pump_out_volume_gal") is not None
    has_rem = rec.get("removed_quantity_gal") is not None
    if not (has_post or has_rem):
        return False
    if has_post:
        try:
            if number(rec["post_pump_out_volume_gal"]) < 0.0:
                return False
        except ValueError:
            return False
    if has_rem:
        try:
            rem_vol = number(rec["removed_quantity_gal"])
            if rem_vol < 0.0:
                return False
            if not has_post:
                pre_raw = rec.get("pre_pump_out_volume_gal")
                if pre_raw is None:
                    return False
                pre_vol = number(pre_raw)
                if pre_vol < rem_vol:
                    return False
        except ValueError:
            return False
    return True


def _collect_verified_claims(
    facility: PartialFacility,
    verified_evidence: tuple[VerifiedEvidenceRecord, ...] | list[VerifiedEvidenceRecord],
    *,
    has_unverified_caller_inputs: bool,
) -> tuple[dict[VerificationClaim, VerifiedEvidenceRecord], dict[VerificationClaim, tuple[str, ...]]]:
    """Filter strictly valid SOURCE_DOCUMENTED evidence matching facility and scope."""
    if not isinstance(verified_evidence, (tuple, list)):
        raise ValueError("verified_evidence must be an immutable tuple or list of VerifiedEvidenceRecord")
    verified: dict[VerificationClaim, VerifiedEvidenceRecord] = {}
    diagnostics: dict[VerificationClaim, list[str]] = {}

    def _note(claim: VerificationClaim | None, reason: str) -> None:
        targets = (claim,) if claim is not None else tuple(VerificationClaim)
        for t in targets:
            bucket = diagnostics.setdefault(t, [])
            if reason not in bucket:
                bucket.append(reason)

    if has_unverified_caller_inputs:
        _note(None, "unverified_caller_dict_or_boolean_rejected")

    assumption_seen: set[VerificationClaim] = set()
    for rec in verified_evidence:
        if not isinstance(rec, VerifiedEvidenceRecord):
            _note(None, "non_evidence_record_rejected")
            continue
        if rec.facility_id != facility.facility_id or rec.dataset_scope != facility.dataset_scope:
            _note(rec.claim, "evidence_facility_or_scope_mismatch")
            continue
        if rec.evidence_kind != EvidenceKind.SOURCE_DOCUMENTED:
            assumption_seen.add(rec.claim)
            _note(rec.claim, "assumption_cannot_verify_claim")
            continue
        if rec.claim in verified:
            raise ValueError(f"duplicate verified evidence for claim {rec.claim.value}")
        verified[rec.claim] = rec

    for conflicted_claim in assumption_seen & set(verified):
        verified.pop(conflicted_claim)
        _note(conflicted_claim, "conflicting_assumption_and_source_evidence_rejected")

    return verified, {k: tuple(v) for k, v in diagnostics.items()}


def _verify_weather_coverage(
    facility: PartialFacility,
    weather: WeatherSeries | None,
    tz_evidence: VerifiedEvidenceRecord | None,
    tolerance_seconds: int | float,
) -> tuple[bool, bool, tuple[str, ...], tuple[str, ...]]:
    """Verify source-documented timezone, temporal coverage, air temp, and barometric data."""
    tol = number(tolerance_seconds)
    if not 0.0 <= tol <= MAX_WEATHER_MATCH_TOLERANCE_SECONDS:
        raise ValueError(f"weather_tolerance_seconds must lie within [0, {MAX_WEATHER_MATCH_TOLERANCE_SECONDS}]")
    if tz_evidence is None:
        missing = ("source_documented_timestamp_timezone_evidence",)
        if weather is None:
            missing = (*missing, "real_weather_series")
        return False, False, missing, missing
    if not isinstance(weather, WeatherSeries) or weather.data_class != DataClass.REAL:
        missing = ("real_weather_series",)
        return False, False, missing, missing

    tz_basis = tz_evidence.verified_basis
    target_times = []
    for row in facility.dataset.wells:
        if row.observed_at is None:
            missing = ("missing_monitoring_timestamp",)
            return False, False, missing, missing
        try:
            target_times.append(
                localize_naive_timestamp(
                    row.observed_at,
                    tz_basis,
                    asset_id=row.asset_id,
                    raw_key=row.measurement_datetime,
                )
            )
        except ValueError:
            missing = ("unresolved_monitoring_timestamp_dst",)
            return False, False, missing, missing
    for row in facility.dataset.blowers:
        if row.observed_at is None:
            missing = ("missing_monitoring_timestamp",)
            return False, False, missing, missing
        try:
            target_times.append(
                localize_naive_timestamp(
                    row.observed_at,
                    tz_basis,
                    asset_id=row.port,
                    raw_key=row.measurement_datetime,
                )
            )
        except ValueError:
            missing = ("unresolved_monitoring_timestamp_dst",)
            return False, False, missing, missing
    if not target_times:
        missing = ("monitoring_timestamps",)
        return False, False, missing, missing

    matched_obs: list[WeatherObservation] = []
    for t_utc in target_times:
        nearest = min(
            weather.observations,
            key=lambda obs: abs((obs.observed_at - t_utc).total_seconds()),
        )
        delta = abs((nearest.observed_at - t_utc).total_seconds())
        if delta > tol:
            missing = (f"weather_temporal_coverage_within_{int(tol) if tol.is_integer() else tol}s",)
            return False, False, missing, missing
        matched_obs.append(nearest)

    all_air_temp = all(
        obs.air_temp_c.status == MeasurementStatus.AVAILABLE for obs in matched_obs
    )
    all_barometric = all(
        obs.barometric_pa.status == MeasurementStatus.AVAILABLE for obs in matched_obs
    )
    ambient_missing = () if all_air_temp else ("complete_real_air_temp_c_coverage",)
    baro_missing = () if all_barometric else ("complete_real_barometric_pa_coverage",)
    return all_air_temp, all_barometric, ambient_missing, baro_missing


def _verify_round_synchronization(
    facility: PartialFacility,
    tz_evidence: VerifiedEvidenceRecord | None,
    sync_evidence: VerifiedEvidenceRecord | None,
) -> tuple[bool, tuple[str, ...]]:
    """Verify ROUND_SYNCHRONIZATION max_skew_seconds against actual Hansville observation timestamps."""
    missing: list[str] = []
    if tz_evidence is None:
        missing.append("timestamp_timezone")
    if sync_evidence is None:
        missing.append("round_synchronization")
    if missing:
        return False, tuple(missing)

    max_skew = number(sync_evidence.verified_basis["max_skew_seconds"])
    tz_basis = tz_evidence.verified_basis

    blower_inlet_by_date: dict[tuple[str, str], datetime] = {}
    for b in facility.dataset.blowers:
        if b.port != "Blower Inlet" or b.flow_rate_scfm.status != MeasurementStatus.AVAILABLE:
            continue
        if b.observed_at is None:
            return False, ("missing_blower_inlet_timestamp",)
        try:
            key = (b.observed_at.date().isoformat(), b.quarter)
            if key in blower_inlet_by_date:
                return False, ("duplicate_blower_inlet_timestamp",)
            blower_inlet_by_date[key] = localize_naive_timestamp(
                b.observed_at, tz_basis, asset_id=b.port, raw_key=b.measurement_datetime
            )
        except ValueError:
            return False, ("unresolved_blower_inlet_timestamp_dst",)

    paired_dates_checked = 0
    for w in facility.dataset.wells:
        if w.flow_rate_scfm.status != MeasurementStatus.AVAILABLE:
            continue
        if w.observed_at is None:
            return False, ("missing_well_flow_timestamp",)
        w_key = (w.observed_at.date().isoformat(), w.quarter)
        if w_key not in blower_inlet_by_date:
            continue
        try:
            w_utc = localize_naive_timestamp(
                w.observed_at, tz_basis, asset_id=w.asset_id, raw_key=w.measurement_datetime
            )
        except ValueError:
            return False, ("unresolved_well_timestamp_dst",)
        b_utc = blower_inlet_by_date[w_key]
        skew_s = abs((w_utc - b_utc).total_seconds())
        paired_dates_checked += 1
        if skew_s > max_skew:
            return False, (
                f"actual_round_skew_{w.quarter}_{int(round(skew_s))}s_exceeds_max_skew_{int(round(max_skew))}s",
            )

    if paired_dates_checked == 0:
        return False, ("no_synchronized_well_and_blower_pairs",)
    return True, ()


def assess_capabilities(
    facility: PartialFacility,
    *,
    weather: WeatherSeries | None = None,
    verified_evidence: tuple[VerifiedEvidenceRecord, ...] = (),
    weather_tolerance_seconds: int = DEFAULT_WEATHER_MATCH_TOLERANCE_SECONDS,
    monitoring_timezone=None,
    timezone_basis=None,
    gas_composition_basis=None,
    instrument_basis=None,
    synchronization_basis=None,
    condensate_transfer_records=None,
) -> CapabilityMatrix:
    """Evaluate capabilities using strictly structured source-documented evidence."""
    if not isinstance(facility, PartialFacility):
        raise ValueError("assess_capabilities requires a Hansville PartialFacility")

    has_unverified_caller = any(
        x is not None
        for x in (
            monitoring_timezone,
            timezone_basis,
            gas_composition_basis,
            instrument_basis,
            synchronization_basis,
            condensate_transfer_records,
        )
    )
    verified, claim_diags = _collect_verified_claims(
        facility, verified_evidence, has_unverified_caller_inputs=has_unverified_caller
    )

    def _has(claim: VerificationClaim) -> bool:
        return claim in verified

    def _missing_for(*claims: VerificationClaim) -> tuple[str, ...]:
        reqs = []
        for c in claims:
            if c not in verified:
                reqs.append(c.value)
                for diag in claim_diags.get(c, ()):
                    if diag not in reqs:
                        reqs.append(diag)
        return tuple(reqs)

    has_inh2o_basis = _has(VerificationClaim.INH2O_REFERENCE_CALIBRATION)
    has_scfm_basis = _has(VerificationClaim.SCFM_STANDARD_CONDITIONS)
    has_gas_basis = (
        _has(VerificationClaim.BALANCE_GAS_SPECIATION)
        and _has(VerificationClaim.DRY_WET_MOISTURE_BASIS)
        and _has(VerificationClaim.MOLECULAR_WEIGHT_BASIS)
    )
    round_sync_ok, round_sync_diags = _verify_round_synchronization(
        facility,
        verified.get(VerificationClaim.TIMESTAMP_TIMEZONE),
        verified.get(VerificationClaim.ROUND_SYNCHRONIZATION),
    )
    has_steady_blower_flow = _has(VerificationClaim.BLOWER_STEADY_FLOW)
    has_cp_basis = _has(VerificationClaim.HEAT_CAPACITY_BASIS)
    has_condensate_rate_basis = _has(VerificationClaim.CONDENSATE_TRANSFER_RECORD)

    has_ambient_weather, has_barometric_coverage, ambient_missing, baro_missing = _verify_weather_coverage(
        facility,
        weather,
        verified.get(VerificationClaim.TIMESTAMP_TIMEZONE),
        weather_tolerance_seconds,
    )

    def _cond(ok: bool) -> CapabilityStatus:
        return CapabilityStatus.AVAILABLE if ok else CapabilityStatus.CONDITIONALLY_COMPUTABLE

    metered_count = sum(1 for w in facility.dataset.wells if w.flow_rate_scfm.status == MeasurementStatus.AVAILABLE)
    unmetered_assets = tuple(
        sorted(
            {
                pid
                for pid, mp in facility.monitoring_points.items()
                if not any(mp.flow_available_by_quarter.values())
            }
        )
    )
    documented_tanks = tuple(
        f"{c.asset_id} {c.observation_date}"
        for c in facility.dataset.condensate
        if c.asset_id == "COND-TANK-1" and c.observed_volume_m3.status == MeasurementStatus.AVAILABLE
    )

    gas_claims = (
        VerificationClaim.BALANCE_GAS_SPECIATION,
        VerificationClaim.DRY_WET_MOISTURE_BASIS,
        VerificationClaim.MOLECULAR_WEIGHT_BASIS,
    )
    mass_flow_ok = has_scfm_basis and has_gas_basis
    mass_flow_missing = _missing_for(VerificationClaim.SCFM_STANDARD_CONDITIONS, *gas_claims)

    abs_pressure_ok = has_inh2o_basis and has_barometric_coverage
    abs_pressure_missing = _missing_for(VerificationClaim.INH2O_REFERENCE_CALIBRATION) + baro_missing
    abs_pressure_missing = tuple(dict.fromkeys(abs_pressure_missing))

    ambient_reqs = tuple(dict.fromkeys(ambient_missing))

    scfm_round_ok = has_scfm_basis and round_sync_ok
    scfm_round_missing = tuple(
        dict.fromkeys(
            _missing_for(VerificationClaim.SCFM_STANDARD_CONDITIONS)
            + (_missing_for(VerificationClaim.TIMESTAMP_TIMEZONE, VerificationClaim.ROUND_SYNCHRONIZATION) if not round_sync_ok else ())
            + round_sync_diags
        )
    )

    enthalpy_ok = mass_flow_ok and has_steady_blower_flow and has_cp_basis
    enthalpy_missing = (
        mass_flow_missing
        + _missing_for(VerificationClaim.BLOWER_STEADY_FLOW, VerificationClaim.HEAT_CAPACITY_BASIS)
    )

    entries = [
        CapabilityEntry(
            capability_id="documented_si_normalization_and_provenance",
            phase_target="2A/2B",
            status=CapabilityStatus.AVAILABLE,
            output_data_class=DataClass.DERIVED,
            available_inputs=("wells.csv", "blower.csv", "condensate.csv", "network-inventory.csv", "monitoring-history.csv"),
            missing_inputs=(),
            conditional_requirements=(),
            required_documents=(),
            limitations=(
                "Exact SI definitions apply to temperature, length, diameter, and volume. "
                "Conventional inH2O-to-Pa conversion (4 C factor) is DERIVED and is not "
                "instrument-calibrated until its reference basis is verified; raw inH2O is preserved."
            ),
        ),
        CapabilityEntry(
            capability_id="source_quality_and_thermal_record_screening",
            phase_target="2D/2F",
            status=CapabilityStatus.AVAILABLE,
            output_data_class=DataClass.DERIVED,
            available_inputs=("wellhead_temp_c", "gas_temp_c", "quality_flags"),
            missing_inputs=(),
            conditional_requirements=(),
            required_documents=(),
            limitations=(
                "Screens measured temperatures (including numeric margin relative to 0 C, excluding flagged anomalies) "
                "and source-backed quality flags only. Does not assert actual condensation, ice formation, or blockage."
            ),
        ),
        CapabilityEntry(
            capability_id="observed_blower_port_temp_rise",
            phase_target="2D",
            status=CapabilityStatus.AVAILABLE,
            output_data_class=DataClass.DERIVED,
            available_inputs=("blower.csv derived_temp_rise_F",),
            missing_inputs=("blower_outlet_flow_rate_scfm", "blower_motor_curves"),
            conditional_requirements=(),
            required_documents=(),
            limitations="Observed port-to-port temperature rise only; not compression work or motor heat.",
        ),
        CapabilityEntry(
            capability_id="single_point_saturation_vapour_pressure",
            phase_target="2E",
            status=CapabilityStatus.AVAILABLE,
            output_data_class=DataClass.DERIVED,
            available_inputs=("wellhead_temp_c", "gas_temp_c"),
            missing_inputs=("relative_humidity", "simultaneous_well_blower_timing"),
            conditional_requirements=(),
            required_documents=(),
            limitations="Pure thermodynamic P_sat(T) curve at individual REAL temperatures; actual moisture and condensation rates remain UNAVAILABLE.",
        ),
        CapabilityEntry(
            capability_id="condensate_tank_inventory_tracking",
            phase_target="2E",
            status=CapabilityStatus.AVAILABLE,
            output_data_class=DataClass.DERIVED,
            available_inputs=("COND-TANK-1 capacity_gal and observed_volume_gal", "S-2 fill fraction"),
            missing_inputs=("Q1/Q2 condensate volumes", "S-2 capacity_gal"),
            conditional_requirements=(),
            required_documents=(),
            limitations="Tracks documented volumes and fill fractions only; S-2 gallon volume and exact accumulation rates are UNAVAILABLE.",
        ),
        CapabilityEntry(
            capability_id="instrument_calibrated_pressure_and_wellhead_diagnostic",
            phase_target="2C",
            status=_cond(has_inh2o_basis),
            output_data_class=DataClass.DERIVED if has_inh2o_basis else None,
            available_inputs=("system_pressure_inH2O", "static_pressure_inH2O"),
            missing_inputs=() if has_inh2o_basis else ("static_pressure at unmetered points",),
            conditional_requirements=_missing_for(VerificationClaim.INH2O_REFERENCE_CALIBRATION),
            required_documents=("Monitoring instrument calibration / SOP sheet",),
            limitations=(
                "Requires source-documented inH2O reference density for instrument-calibrated gauge Pa values; "
                "yields observed pressure diagnostic only, not a validated throttling drop."
            ),
        ),
        CapabilityEntry(
            capability_id="metered_vs_blower_scfm_comparison",
            phase_target="2C",
            status=_cond(scfm_round_ok),
            output_data_class=DataClass.DERIVED if scfm_round_ok else None,
            available_inputs=(f"{metered_count} metered flow_rate_scfm points", "Blower Inlet flow_rate_scfm"),
            missing_inputs=() if scfm_round_ok else ((f"flow_rate_scfm absent at {', '.join(unmetered_assets)}",) if unmetered_assets else ("round_synchronization",)),
            conditional_requirements=() if scfm_round_ok else scfm_round_missing,
            required_documents=("Instrument SCFM standard-basis SOP", "Synchronized field measurement protocol"),
            limitations=(
                "Requires source-documented timezone provenance, uniform SCFM standard basis, and actual observation "
                "timestamp alignment within max_skew_seconds; residual cannot be allocated to unmetered points."
            ),
        ),
        CapabilityEntry(
            capability_id="gas_mixture_thermophysical_properties",
            phase_target="2C",
            status=_cond(has_gas_basis),
            output_data_class=DataClass.DERIVED if has_gas_basis else None,
            available_inputs=("ch4_pct_vol", "co2_pct_vol", "o2_pct_vol", "balance_pct_vol"),
            missing_inputs=() if has_gas_basis else ("balance_pct_vol speciation", "dry_vs_wet_basis", "molecular_weight_basis"),
            conditional_requirements=_missing_for(*gas_claims),
            required_documents=("Lab gas speciation report / composition basis document",),
            limitations=(
                "Requires source-documented balance-gas speciation, dry/wet and moisture basis, and molecular-weight basis; "
                "uses ideal-gas approximation from % volume and never assumes balance gas is pure N2."
            ),
        ),
        CapabilityEntry(
            capability_id="calibrated_scfm_mass_flow",
            phase_target="2C",
            status=_cond(mass_flow_ok),
            output_data_class=DataClass.DERIVED if mass_flow_ok else None,
            available_inputs=("flow_rate_scfm", "ch4_pct_vol", "co2_pct_vol", "o2_pct_vol", "balance_pct_vol"),
            missing_inputs=() if mass_flow_ok else ("SCFM standard (P_std, T_std) basis", "gas composition, dry/wet, moisture, and MW basis"),
            conditional_requirements=mass_flow_missing,
            required_documents=("Instrument SCFM standard-basis SOP", "Lab gas speciation & MW basis document"),
            limitations=(
                "Converts standard volumetric flow (SCFM, distinct from actual volumetric flow ACFM) to mass flow "
                "using ideal-gas density at source-documented (P_std, T_std) and gas composition/MW basis; "
                "does not require local barometric pressure or inH2O calibration unless re-deriving SCFM from raw ACFM/dP."
            ),
        ),
        CapabilityEntry(
            capability_id="calibrated_absolute_pressure",
            phase_target="2C",
            status=_cond(abs_pressure_ok),
            output_data_class=DataClass.DERIVED if abs_pressure_ok else None,
            available_inputs=("system_pressure_inH2O", "static_pressure_inH2O"),
            missing_inputs=() if abs_pressure_ok else ("source-documented inH2O calibration", "temporally matched REAL barometric_pa coverage"),
            conditional_requirements=abs_pressure_missing,
            required_documents=(
                "Monitoring instrument calibration / SOP sheet",
                "Timestamp provenance document and NOAA/NWS barometric records",
            ),
            limitations=(
                f"Requires source-documented inH2O calibration, source-documented timezone provenance, "
                f"and REAL barometric_pa available at every monitoring timestamp within +/-{weather_tolerance_seconds} s."
            ),
        ),
        CapabilityEntry(
            capability_id="blower_sensible_enthalpy_rate",
            phase_target="2D",
            status=_cond(enthalpy_ok),
            output_data_class=DataClass.DERIVED if enthalpy_ok else None,
            available_inputs=("Blower Inlet flow_rate_scfm", "derived_temp_rise_F"),
            missing_inputs=() if enthalpy_ok else ("calibrated_scfm_mass_flow", "steady/simultaneous port flow verification", "gas cp basis"),
            conditional_requirements=enthalpy_missing,
            required_documents=("Instrument SCFM SOP", "Gas composition & cp basis", "Blower O&M / synchronized port logs"),
            limitations=(
                "Computes sensible enthalpy change m_dot * cp * dT using ideal-gas cp(T) and SCFM-derived mass flow "
                "(distinct from actual volumetric flow and motor/compression shaft work); "
                "does not require barometric coverage or inH2O calibration unless real-gas pressure corrections are applied."
            ),
        ),
        CapabilityEntry(
            capability_id="ambient_weather_boundary_correlation",
            phase_target="2D",
            status=_cond(has_ambient_weather),
            output_data_class=DataClass.DERIVED if has_ambient_weather else None,
            available_inputs=("monitoring timestamps",),
            missing_inputs=() if has_ambient_weather else ("source-documented timezone evidence", "external real NOAA/NWS air_temp_c coverage"),
            conditional_requirements=ambient_reqs,
            required_documents=(
                "Source report / SOP confirming monitoring timestamp timezone",
                "Historical NOAA/NWS station dataset with available air_temp_c covering monitoring timestamps",
            ),
            limitations=(
                f"Requires source-documented IANA timezone evidence matching facility/dataset and REAL weather "
                f"observations with available air_temp_c at every monitoring timestamp within +/-{weather_tolerance_seconds} s."
            ),
        ),
        CapabilityEntry(
            capability_id="exact_condensate_tank_accumulation_rate",
            phase_target="2E",
            status=_cond(has_condensate_rate_basis),
            output_data_class=DataClass.DERIVED if has_condensate_rate_basis else None,
            available_inputs=documented_tanks or ("COND-TANK-1 records",),
            missing_inputs=() if has_condensate_rate_basis else ("exact pump-out date", "post-pump-out baseline volume or removed quantity"),
            conditional_requirements=_missing_for(VerificationClaim.CONDENSATE_TRANSFER_RECORD),
            required_documents=("County vac-truck haul manifests with exact date, post-pump heel/removed gallons, and follow-up reading",),
            limitations="Exact accumulation rate requires source-documented post-pump-out volume or removed quantity, pump-out date, and subsequent dated observation.",
        ),
        CapabilityEntry(
            capability_id="spatial_pipe_network_hydraulics",
            phase_target="2C",
            status=CapabilityStatus.UNAVAILABLE,
            output_data_class=None,
            available_inputs=("PIPE-2IN/4IN/6IN nominal diameters", "TRENCH-NET 3200 ft aggregate"),
            missing_inputs=("pipe connectivity", "individual segment lengths", "elevations", "slopes", "roughness", "unmetered flows"),
            conditional_requirements=(),
            required_documents=("As-built LFG collection system CAD/GIS drawings", "As-built NAVD88 profile survey", "Field flow measurements"),
            limitations="Hansville pipe connectivity, segment lengths, and elevations are unavailable.",
        ),
        CapabilityEntry(
            capability_id="spatial_pipe_wall_and_soil_thermal_profile",
            phase_target="2D",
            status=CapabilityStatus.UNAVAILABLE,
            output_data_class=None,
            available_inputs=("wellhead_temp_c", "gas_temp_c"),
            missing_inputs=("pipe material", "wall thickness", "burial cover depth", "soil thermal properties", "ambient weather"),
            conditional_requirements=(),
            required_documents=("Pipe construction specifications", "Geotechnical soil report", "NOAA/NWS weather records"),
            limitations="Spatial pipe-wall and buried soil temperature profiles cannot be calculated without material, burial, and weather data.",
        ),
        CapabilityEntry(
            capability_id="actual_condensation_rate_and_cooling_yield",
            phase_target="2E",
            status=CapabilityStatus.UNAVAILABLE,
            output_data_class=None,
            available_inputs=("individual point temperatures",),
            missing_inputs=("gas relative humidity", "simultaneous wellhead-to-blower observations", "spatial cooling path"),
            conditional_requirements=(),
            required_documents=("Field psychrometric / RH measurements", "Synchronized monitoring logs", "As-built pipe survey"),
            limitations="Actual condensation rates cannot be calculated from unmeasured humidity or non-simultaneous observations.",
        ),
        CapabilityEntry(
            capability_id="pipe_low_point_depth_and_sump_s2_volume",
            phase_target="2E",
            status=CapabilityStatus.UNAVAILABLE,
            output_data_class=None,
            available_inputs=("S-2 fill fraction range 0.50-0.67",),
            missing_inputs=("pipe invert elevations", "low-point coordinates", "S-2 capacity_gal"),
            conditional_requirements=(),
            required_documents=("As-built NAVD88 pipe invert survey", "Sump S-2 as-built drawings"),
            limitations="Pipe-invert liquid depth and Sump S-2 gallon volume are unavailable.",
        ),
        CapabilityEntry(
            capability_id="ice_formation_and_blockage_forecast",
            phase_target="2F",
            status=CapabilityStatus.UNAVAILABLE,
            output_data_class=None,
            available_inputs=(),
            missing_inputs=("pipe wall temperatures", "low-point liquid mass", "pipe geometry and thermal parameters"),
            conditional_requirements=(),
            required_documents=("As-built pipe survey", "Construction specs", "Geotechnical & weather records"),
            limitations="Ice formation and hydraulic blockage cannot be inferred from temperature alone or without pool/pipe geometry.",
        ),
        CapabilityEntry(
            capability_id="network_wide_winter_scenario_prediction",
            phase_target="2G",
            status=CapabilityStatus.UNAVAILABLE,
            output_data_class=None,
            available_inputs=("REAL quarterly operating anchors",),
            missing_inputs=("surveyed network topology", "blower performance curves", "complete boundary conditions"),
            conditional_requirements=(),
            required_documents=("As-built LFG drawings", "Blower OEM curves", "Surveyed profiles"),
            limitations="Full network prediction is unavailable; Phase 2G Hansville scenarios are limited to component-level hypothetical sensitivity analyses.",
        ),
    ]
    entries_by_id = MappingProxyType({e.capability_id: e for e in entries})
    fp = _facility_fingerprint(facility)
    bound_ev = MappingProxyType(dict(verified))
    seal = _compute_matrix_seal(
        facility_id=facility.facility_id,
        dataset_scope=facility.dataset_scope,
        facility_fingerprint=fp,
        entries_by_id=entries_by_id,
        evidence_by_claim=bound_ev,
    )
    return CapabilityMatrix(
        facility_id=facility.facility_id,
        entries_by_id=entries_by_id,
        dataset_scope=facility.dataset_scope,
        facility_fingerprint=fp,
        evidence_by_claim=bound_ev,
        _seal=seal,
    )
