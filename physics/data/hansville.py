"""Defensive CSV ingestion and SI normalization for Hansville Landfill datasets."""
import csv
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

from .provenance import (
    DataClass,
    MeasurementStatus,
    SourceCitation,
    TrackedQuantity,
    parse_numeric_or_range,
    parse_semicolon_tokens,
)
from .units import (
    delta_f_to_k,
    f_to_c,
    f_to_k,
    ft_to_m,
    gal_to_m3,
    in_to_m,
    inh2o_to_pa,
    pct_vol_to_fraction,
    scfm_passthrough,
)

DATA_DIR = Path(__file__).resolve().parents[2] / "data reference"

WELL_COLUMNS = (
    "quarter", "asset_id", "map_id", "asset_type", "location_name",
    "measurement_datetime", "ch4_pct_vol", "co2_pct_vol", "o2_pct_vol",
    "balance_pct_vol", "system_pressure_inH2O", "static_pressure_inH2O",
    "wellhead_temp_F", "flow_rate_scfm", "data_type", "quality_flag",
    "source_report", "source_pdf_page",
)
BLOWER_COLUMNS = (
    "quarter", "port", "measurement_datetime", "active_blowers_count",
    "ch4_pct_vol", "co2_pct_vol", "o2_pct_vol", "balance_pct_vol",
    "system_pressure_inH2O", "static_pressure_inH2O", "gas_temp_F",
    "flow_rate_scfm", "derived_temp_rise_F", "data_type", "quality_flag",
    "source_report", "source_pdf_page",
)
CONDENSATE_COLUMNS = (
    "quarter", "observation_date", "asset_id", "asset_name", "capacity_gal",
    "observed_volume_gal", "observed_fill_fraction", "operational_status",
    "maintenance_event", "data_type", "notes", "source_report",
    "source_pdf_page",
)
INVENTORY_COLUMNS = (
    "asset_id", "alt_id_on_map", "asset_category", "location_zone", "status",
    "nominal_diameter_in", "length_ft", "capacity_gal",
    "orifice_plate_installed", "material", "elevation_ft_NAVD88", "data_type",
    "notes", "source_report", "source_pdf_page",
)
HISTORY_COLUMNS = (
    "date", "quarter", "event_type", "subsystem", "summary_observation",
    "key_metrics", "data_type", "source_report", "source_pdf_page",
)


def _read_csv_rows(path: Path, expected_columns: tuple[str, ...]) -> list[dict[str, str]]:
    """Read a CSV file, verify exact columns, and skip blank lines."""
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None or tuple(reader.fieldnames) != expected_columns:
            raise ValueError(f"unexpected CSV columns in {path.name}: {reader.fieldnames}")
        rows = []
        for row in reader:
            if any(v is not None and v.strip() for v in row.values()):
                rows.append({k: (v.strip() if v is not None else "") for k, v in row.items()})
        return rows


def _optional_str(text: str) -> str | None:
    """Return None for empty or NOT_AVAILABLE text fields."""
    if not text or text.upper() == "NOT_AVAILABLE":
        return None
    return text


def _parse_datetime(text: str) -> tuple[str | None, datetime | None]:
    """Parse 'YYYY-MM-DD HH:MM' naive local report timestamp without inventing a zone."""
    cleaned = _optional_str(text)
    if cleaned is None:
        return None, None
    return cleaned, datetime.strptime(cleaned, "%Y-%m-%d %H:%M")


def _parse_date(text: str) -> tuple[str | None, date | None]:
    """Parse 'YYYY-MM-DD' report date or return None if NOT_AVAILABLE."""
    cleaned = _optional_str(text)
    if cleaned is None:
        return None, None
    return cleaned, date.fromisoformat(cleaned)


def _parse_bool_flag(text: str) -> bool | None:
    """Parse YES/NO/NOT_AVAILABLE fields."""
    upper = text.strip().upper()
    if upper == "YES":
        return True
    if upper == "NO":
        return False
    if upper in ("", "NOT_AVAILABLE"):
        return None
    raise ValueError(f"unexpected boolean token: {text!r}")


def _make_quantity(
    raw: str,
    raw_unit: str,
    *,
    data_class: DataClass = DataClass.REAL,
    formula_id: str | None = None,
    quality_flags: tuple[str, ...] = (),
    citation: SourceCitation | None = None,
) -> TrackedQuantity:
    """Construct a TrackedQuantity from a raw CSV cell."""
    value, interval, status = parse_numeric_or_range(raw)
    return TrackedQuantity(
        value=value,
        interval=interval,
        unit=raw_unit,
        status=status,
        data_class=data_class,
        raw_value=raw,
        raw_unit=raw_unit,
        formula_id=formula_id,
        quality_flags=quality_flags,
        citation=citation,
    )


def _check_composition_sum(ch4: TrackedQuantity, co2: TrackedQuantity, o2: TrackedQuantity, bal: TrackedQuantity) -> None:
    """Verify dry/volume gas percentages sum to ~100% when all four are available."""
    parts = (ch4, co2, o2, bal)
    if all(p.status == MeasurementStatus.AVAILABLE for p in parts):
        total = sum(p.value for p in parts)
        if abs(total - 1.0) > 0.005:
            raise ValueError(f"gas composition fractions sum to {total:.4f}, expected ~1.0")


@dataclass(frozen=True)
class WellRecord:
    """Single timestamped Hansville extraction-well or trench-collector reading."""

    quarter: str
    asset_id: str
    map_id: str
    asset_type: str
    location_name: str
    measurement_datetime: str | None
    observed_at: datetime | None
    ch4_fraction: TrackedQuantity
    co2_fraction: TrackedQuantity
    o2_fraction: TrackedQuantity
    balance_gas_fraction: TrackedQuantity
    system_pressure_pa: TrackedQuantity
    static_pressure_pa: TrackedQuantity
    wellhead_temp_c: TrackedQuantity
    wellhead_temp_k: TrackedQuantity
    flow_rate_scfm: TrackedQuantity
    data_types: tuple[str, ...]
    quality_flags: tuple[str, ...]
    citation: SourceCitation


@dataclass(frozen=True)
class BlowerRecord:
    """Single timestamped Hansville blower inlet or outlet port reading."""

    quarter: str
    port: str
    measurement_datetime: str | None
    observed_at: datetime | None
    active_blowers_count: int | None
    ch4_fraction: TrackedQuantity
    co2_fraction: TrackedQuantity
    o2_fraction: TrackedQuantity
    balance_gas_fraction: TrackedQuantity
    system_pressure_pa: TrackedQuantity
    static_pressure_pa: TrackedQuantity
    gas_temp_c: TrackedQuantity
    gas_temp_k: TrackedQuantity
    flow_rate_scfm: TrackedQuantity
    observed_temp_rise_k: TrackedQuantity
    data_types: tuple[str, ...]
    quality_flags: tuple[str, ...]
    citation: SourceCitation


@dataclass(frozen=True)
class CondensateRecord:
    """Hansville condensate tank or sump observation record."""

    quarter: str
    observation_date: str | None
    observed_date: date | None
    asset_id: str
    asset_name: str
    capacity_m3: TrackedQuantity
    observed_volume_m3: TrackedQuantity
    observed_fill_fraction: TrackedQuantity
    operational_status: str
    maintenance_event: str | None
    data_types: tuple[str, ...]
    notes: str
    citation: SourceCitation


@dataclass(frozen=True)
class InventoryRecord:
    """Hansville infrastructure asset record from network-inventory.csv."""

    asset_id: str
    alt_id_on_map: str | None
    asset_category: str
    location_zone: str
    status: str
    nominal_diameter_m: TrackedQuantity
    length_m: TrackedQuantity
    capacity_m3: TrackedQuantity
    orifice_plate_installed: bool | None
    material: str | None
    elevation_m_navd88: TrackedQuantity
    data_types: tuple[str, ...]
    notes: str
    citation: SourceCitation


@dataclass(frozen=True)
class MonitoringHistoryRecord:
    """Hansville historical event/inspection entry from monitoring-history.csv."""

    date: str | None
    observed_date: date | None
    quarter: str
    event_type: str
    subsystem: str
    summary_observation: str
    key_metrics: str | None
    data_types: tuple[str, ...]
    citation: SourceCitation


@dataclass(frozen=True)
class HansvilleDataset:
    """Complete Phase 2A normalized Hansville reference dataset."""

    wells: tuple[WellRecord, ...]
    blowers: tuple[BlowerRecord, ...]
    condensate: tuple[CondensateRecord, ...]
    inventory: tuple[InventoryRecord, ...]
    history: tuple[MonitoringHistoryRecord, ...]


def _parse_gas_fields(row: dict[str, str], flags: tuple[str, ...], citation: SourceCitation) -> tuple[TrackedQuantity, ...]:
    """Parse and convert the 4 composition columns without assuming N2 or dry basis."""
    ch4 = pct_vol_to_fraction(_make_quantity(row["ch4_pct_vol"], "% vol", quality_flags=flags, citation=citation))
    co2 = pct_vol_to_fraction(_make_quantity(row["co2_pct_vol"], "% vol", quality_flags=flags, citation=citation))
    o2 = pct_vol_to_fraction(_make_quantity(row["o2_pct_vol"], "% vol", quality_flags=flags, citation=citation))
    bal = pct_vol_to_fraction(_make_quantity(row["balance_pct_vol"], "% vol", quality_flags=flags, citation=citation))
    _check_composition_sum(ch4, co2, o2, bal)
    return ch4, co2, o2, bal


def load_wells(path: Path) -> tuple[WellRecord, ...]:
    """Load and normalize wells.csv while preserving individual timestamps and flags."""
    records = []
    for row in _read_csv_rows(path, WELL_COLUMNS):
        dt_str, dt_val = _parse_datetime(row["measurement_datetime"])
        flags = parse_semicolon_tokens(row["quality_flag"])
        citation = SourceCitation(row["source_report"], row["source_pdf_page"], dt_str)
        ch4, co2, o2, bal = _parse_gas_fields(row, flags, citation)
        temp_raw = _make_quantity(row["wellhead_temp_F"], "degF", quality_flags=flags, citation=citation)
        records.append(
            WellRecord(
                quarter=row["quarter"],
                asset_id=row["asset_id"],
                map_id=row["map_id"],
                asset_type=row["asset_type"],
                location_name=row["location_name"],
                measurement_datetime=dt_str,
                observed_at=dt_val,
                ch4_fraction=ch4,
                co2_fraction=co2,
                o2_fraction=o2,
                balance_gas_fraction=bal,
                system_pressure_pa=inh2o_to_pa(_make_quantity(row["system_pressure_inH2O"], "inH2O", quality_flags=flags, citation=citation)),
                static_pressure_pa=inh2o_to_pa(_make_quantity(row["static_pressure_inH2O"], "inH2O", quality_flags=flags, citation=citation)),
                wellhead_temp_c=f_to_c(temp_raw),
                wellhead_temp_k=f_to_k(temp_raw),
                flow_rate_scfm=scfm_passthrough(_make_quantity(row["flow_rate_scfm"], "SCFM", quality_flags=flags, citation=citation)),
                data_types=parse_semicolon_tokens(row["data_type"]),
                quality_flags=flags,
                citation=citation,
            )
        )
    return tuple(records)


def load_blowers(path: Path) -> tuple[BlowerRecord, ...]:
    """Load and normalize blower.csv; keep derived_temp_rise_F classified as DERIVED."""
    records = []
    for row in _read_csv_rows(path, BLOWER_COLUMNS):
        dt_str, dt_val = _parse_datetime(row["measurement_datetime"])
        flags = parse_semicolon_tokens(row["quality_flag"])
        data_types = parse_semicolon_tokens(row["data_type"])
        citation = SourceCitation(row["source_report"], row["source_pdf_page"], dt_str)
        ch4, co2, o2, bal = _parse_gas_fields(row, flags, citation)
        temp_raw = _make_quantity(row["gas_temp_F"], "degF", quality_flags=flags, citation=citation)
        rise_raw = _make_quantity(
            row["derived_temp_rise_F"],
            "delta_degF",
            data_class=DataClass.DERIVED,
            formula_id="blower_outlet_temp_F - blower_inlet_temp_F",
            quality_flags=flags,
            citation=citation,
        )
        count_raw = _optional_str(row["active_blowers_count"])
        records.append(
            BlowerRecord(
                quarter=row["quarter"],
                port=row["port"],
                measurement_datetime=dt_str,
                observed_at=dt_val,
                active_blowers_count=int(count_raw) if count_raw is not None else None,
                ch4_fraction=ch4,
                co2_fraction=co2,
                o2_fraction=o2,
                balance_gas_fraction=bal,
                system_pressure_pa=inh2o_to_pa(_make_quantity(row["system_pressure_inH2O"], "inH2O", quality_flags=flags, citation=citation)),
                static_pressure_pa=inh2o_to_pa(_make_quantity(row["static_pressure_inH2O"], "inH2O", quality_flags=flags, citation=citation)),
                gas_temp_c=f_to_c(temp_raw),
                gas_temp_k=f_to_k(temp_raw),
                flow_rate_scfm=scfm_passthrough(_make_quantity(row["flow_rate_scfm"], "SCFM", quality_flags=flags, citation=citation)),
                observed_temp_rise_k=delta_f_to_k(rise_raw),
                data_types=data_types,
                quality_flags=flags,
                citation=citation,
            )
        )
    return tuple(records)


def load_condensate(path: Path) -> tuple[CondensateRecord, ...]:
    """Load condensate.csv; preserve DERIVED classification on DERIVED_FILL_FRACTION."""
    records = []
    for row in _read_csv_rows(path, CONDENSATE_COLUMNS):
        date_str, date_val = _parse_date(row["observation_date"])
        data_types = parse_semicolon_tokens(row["data_type"])
        citation = SourceCitation(row["source_report"], row["source_pdf_page"], date_str)
        fill_class = DataClass.DERIVED if "DERIVED_FILL_FRACTION" in data_types else DataClass.REAL
        fill_formula = "observed_volume_gal / capacity_gal" if fill_class == DataClass.DERIVED else None
        records.append(
            CondensateRecord(
                quarter=row["quarter"],
                observation_date=date_str,
                observed_date=date_val,
                asset_id=row["asset_id"],
                asset_name=row["asset_name"],
                capacity_m3=gal_to_m3(_make_quantity(row["capacity_gal"], "gal", citation=citation)),
                observed_volume_m3=gal_to_m3(_make_quantity(row["observed_volume_gal"], "gal", citation=citation)),
                observed_fill_fraction=_make_quantity(
                    row["observed_fill_fraction"],
                    "1",
                    data_class=fill_class,
                    formula_id=fill_formula,
                    citation=citation,
                ),
                operational_status=row["operational_status"],
                maintenance_event=_optional_str(row["maintenance_event"]),
                data_types=data_types,
                notes=row["notes"],
                citation=citation,
            )
        )
    return tuple(records)


def load_inventory(path: Path) -> tuple[InventoryRecord, ...]:
    """Load network-inventory.csv without inventing missing geometry or materials."""
    records = []
    for row in _read_csv_rows(path, INVENTORY_COLUMNS):
        citation = SourceCitation(row["source_report"], row["source_pdf_page"])
        records.append(
            InventoryRecord(
                asset_id=row["asset_id"],
                alt_id_on_map=_optional_str(row["alt_id_on_map"]),
                asset_category=row["asset_category"],
                location_zone=row["location_zone"],
                status=row["status"],
                nominal_diameter_m=in_to_m(_make_quantity(row["nominal_diameter_in"], "in", citation=citation)),
                length_m=ft_to_m(_make_quantity(row["length_ft"], "ft", citation=citation)),
                capacity_m3=gal_to_m3(_make_quantity(row["capacity_gal"], "gal", citation=citation)),
                orifice_plate_installed=_parse_bool_flag(row["orifice_plate_installed"]),
                material=_optional_str(row["material"]),
                elevation_m_navd88=ft_to_m(_make_quantity(row["elevation_ft_NAVD88"], "ft NAVD88", citation=citation)),
                data_types=parse_semicolon_tokens(row["data_type"]),
                notes=row["notes"],
                citation=citation,
            )
        )
    return tuple(records)


def load_history(path: Path) -> tuple[MonitoringHistoryRecord, ...]:
    """Load monitoring-history.csv while skipping blank lines and preserving citations."""
    records = []
    for row in _read_csv_rows(path, HISTORY_COLUMNS):
        date_str, date_val = _parse_date(row["date"])
        citation = SourceCitation(row["source_report"], row["source_pdf_page"], date_str)
        records.append(
            MonitoringHistoryRecord(
                date=date_str,
                observed_date=date_val,
                quarter=row["quarter"],
                event_type=row["event_type"],
                subsystem=row["subsystem"],
                summary_observation=row["summary_observation"],
                key_metrics=_optional_str(row["key_metrics"]),
                data_types=parse_semicolon_tokens(row["data_type"]),
                citation=citation,
            )
        )
    return tuple(records)


def load_hansville(data_dir: Path = DATA_DIR) -> HansvilleDataset:
    """Load all five Hansville reference CSV files from disk."""
    root = Path(data_dir)
    return HansvilleDataset(
        wells=load_wells(root / "wells.csv"),
        blowers=load_blowers(root / "blower.csv"),
        condensate=load_condensate(root / "condensate.csv"),
        inventory=load_inventory(root / "network-inventory.csv"),
        history=load_history(root / "monitoring-history.csv"),
    )
