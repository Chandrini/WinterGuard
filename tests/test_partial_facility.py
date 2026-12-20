"""Tests for Phase 2B partial facility model, provenance verification, DST, weather, and separation."""
from dataclasses import FrozenInstanceError
from datetime import datetime, timedelta, timezone
import sys
from types import MappingProxyType
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from physics.data import (  # noqa: E402
    DataClass,
    MeasurementStatus,
    SourceCitation,
    TrackedQuantity,
    UnavailableResult,
    not_available,
)
from physics.data.weather import (  # noqa: E402
    HYPOTHETICAL_SENSITIVITY_TAG,
    WeatherObservation,
    WeatherSeries,
)
from physics.network import facility as synthetic_facility  # noqa: E402
from physics.network.partial import (  # noqa: E402
    CapabilityStatus,
    DEFAULT_WEATHER_MATCH_TOLERANCE_SECONDS,
    EvidenceKind,
    HANSVILLE_DATASET_SCOPE,
    HANSVILLE_FACILITY_ID,
    PartialFacility,
    SyntheticRegressionFacility,
    TimestampTimezoneBasis,
    VerificationClaim,
    VerifiedEvidenceRecord,
    _freeze_value,
    assess_capabilities,
    build_hansville_partial_facility,
    build_synthetic_regression_facility,
    localize_naive_timestamp,
    parse_citations,
)

PST_CALLER_ONLY = timezone(timedelta(hours=-8))


def _evidence(
    claim: VerificationClaim,
    basis,
    *,
    report: str = "Hansville Calibration & Field SOP Addendum (SOP-2025-01)",
    page: str = "Section 3, p. 12",
    facility_id: str = HANSVILLE_FACILITY_ID,
    dataset_scope: str = HANSVILLE_DATASET_SCOPE,
    evidence_kind: EvidenceKind = EvidenceKind.SOURCE_DOCUMENTED,
) -> VerifiedEvidenceRecord:
    return VerifiedEvidenceRecord(
        facility_id=facility_id,
        dataset_scope=dataset_scope,
        claim=claim,
        evidence_kind=evidence_kind,
        citation=SourceCitation(report, page),
        verified_basis=basis,
    )


def _la_tz_evidence(*, dst_resolution=None) -> VerifiedEvidenceRecord:
    return _evidence(
        VerificationClaim.TIMESTAMP_TIMEZONE,
        TimestampTimezoneBasis(
            iana_timezone="America/Los_Angeles",
            dst_resolution=dst_resolution or {},
        ),
        report="Field Monitoring Timezone Addendum (SOP-TZ-01)",
        page="p. 2",
    )


def _gas_and_scfm_evidence() -> tuple[VerifiedEvidenceRecord, ...]:
    return (
        _evidence(
            VerificationClaim.SCFM_STANDARD_CONDITIONS,
            {"p_std_pa": 101325.0, "t_std_k": 288.7056},
            report="Flow Meter Calibration Certificate (GEM-5000)",
            page="p. 4",
        ),
        _evidence(
            VerificationClaim.BALANCE_GAS_SPECIATION,
            {"species": ("N2", "Ar", "H2O_trace")},
            report="Lab Gas Speciation Report (LAB-2024-12)",
            page="Table 2, p. 5",
        ),
        _evidence(
            VerificationClaim.DRY_WET_MOISTURE_BASIS,
            {"gas_basis": "dry", "moisture_basis": "dry-basis infrared analyzer"},
            report="Flow Meter Calibration Certificate (GEM-5000)",
            page="p. 5",
        ),
        _evidence(
            VerificationClaim.MOLECULAR_WEIGHT_BASIS,
            {"method": "ideal-gas molar-weighted sum from verified speciation"},
            report="Lab Gas Speciation Report (LAB-2024-12)",
            page="p. 6",
        ),
    )


def _make_weather_obs(
    dt: datetime,
    utc_str: str,
    *,
    station_id: str = "KSEA-DEMO-TEST",
    source: str = "NOAA/NWS test fixture",
    data_class: DataClass = DataClass.REAL,
    air_temp_c: TrackedQuantity | None = None,
    barometric_pa: TrackedQuantity | None = None,
) -> WeatherObservation:
    at = (
        air_temp_c
        if air_temp_c is not None
        else TrackedQuantity(value=5.0, unit="degC", data_class=data_class)
    )
    bp = (
        barometric_pa
        if barometric_pa is not None
        else TrackedQuantity(value=101325.0, unit="Pa", data_class=data_class)
    )
    return WeatherObservation(
        station_id=station_id,
        source=source,
        utc=utc_str,
        observed_at=dt,
        data_class=data_class,
        air_temp_c=at,
        barometric_pa=bp,
        wind_m_s=TrackedQuantity(value=3.0, unit="m/s", data_class=data_class),
        rh_fraction=TrackedQuantity(value=0.85, unit="1", data_class=data_class),
        snow_depth_m=TrackedQuantity(value=0.0, unit="m", data_class=data_class),
    )


def _single_weather_series() -> WeatherSeries:
    dt = datetime(2024, 12, 26, 23, 48, tzinfo=timezone.utc)
    return WeatherSeries(
        station_id="KSEA-DEMO-TEST",
        source="NOAA/NWS test fixture",
        data_class=DataClass.REAL,
        observations=(_make_weather_obs(dt, "2024-12-26T23:48:00Z"),),
    )


def _full_coverage_weather_series(
    hansville: PartialFacility,
    tz_basis: TimestampTimezoneBasis,
    *,
    missing_air_temp_on_last: bool = False,
    missing_barometric_on_last: bool = False,
) -> WeatherSeries:
    utc_times = sorted(
        {
            localize_naive_timestamp(r.observed_at, tz_basis, raw_key=r.measurement_datetime)
            for r in (*hansville.dataset.wells, *hansville.dataset.blowers)
            if r.observed_at is not None
        }
    )
    obs_list = []
    for idx, dt in enumerate(utc_times):
        is_last = idx == len(utc_times) - 1
        at = not_available("degC", data_class=DataClass.REAL) if (missing_air_temp_on_last and is_last) else None
        bp = not_available("Pa", data_class=DataClass.REAL) if (missing_barometric_on_last and is_last) else None
        obs_list.append(
            _make_weather_obs(
                dt,
                dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
                air_temp_c=at,
                barometric_pa=bp,
            )
        )
    return WeatherSeries(
        station_id="KSEA-DEMO-TEST",
        source="NOAA/NWS test fixture",
        data_class=DataClass.REAL,
        observations=tuple(obs_list),
    )


class PartialFacilityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.hansville = build_hansville_partial_facility()
        cls.synthetic = build_synthetic_regression_facility()

    def test_partial_facility_inventory_and_topology_unavailable(self):
        self.assertFalse(self.hansville.is_synthetic)
        self.assertEqual(self.hansville.facility_id, HANSVILLE_FACILITY_ID)
        self.assertEqual(self.hansville.dataset_scope, HANSVILLE_DATASET_SCOPE)
        self.assertEqual(self.hansville.facility_provenance, DataClass.REAL)
        self.assertFalse(self.hansville.connectivity_known)
        self.assertEqual(self.hansville.edges, ())
        self.assertEqual(len(self.hansville.assets_by_id), 33)
        self.assertEqual(len(self.hansville.monitoring_points), 21)
        self.assertEqual(set(self.hansville.decommissioned_asset_ids), {"S-1", "N1-N5-SERIES"})
        topo = self.hansville.require_surveyed_topology()
        self.assertIsInstance(topo, UnavailableResult)
        self.assertIn("edges", topo.missing_fields)

    def test_provenance_distinguishes_real_attributes_from_derived_si_conversions(self):
        trench = self.hansville.assets_by_id["TRENCH-NET"]
        self.assertEqual(trench.asset_provenance, DataClass.REAL)
        length = trench.known_attributes["length_m"]
        self.assertEqual(length.data_class, DataClass.DERIVED)
        self.assertAlmostEqual(length.value, 975.36)

    def test_orifice_availability_and_missing_flow_separate_from_quality_flags(self):
        r1 = self.hansville.monitoring_points["R-1"]
        r2 = self.hansville.monitoring_points["R-2"]
        r9 = self.hansville.monitoring_points["R-9"]
        self.assertIs(r1.orifice_plate_installed, True)
        self.assertIs(r2.orifice_plate_installed, False)
        self.assertIs(r9.orifice_plate_installed, False)
        self.assertEqual(r2.missing_flow_status_by_quarter["Q1_2024"], "NO_ORIFICE_PLATE_OR_STATIC")
        for q, status in r9.missing_flow_status_by_quarter.items():
            self.assertEqual(status, "NOT_AVAILABLE_NO_CAUSAL_FLAG", msg=q)
        self.assertIn("ELEVATED_TEMP_GT100F", r9.quality_flags_seen)

    def test_multi_citation_parsing_preserves_original_on_count_mismatch(self):
        exact = parse_citations(SourceCitation("Q4_Annual_2024;Q3_2024;Q2_2024", "31;11;10"))
        self.assertTrue(exact.paired_exact)
        self.assertFalse(exact.count_mismatch)
        self.assertEqual(len(exact.entries), 3)

        single_multi = parse_citations(SourceCitation("Q4_Annual_2024", "8;27;31"))
        self.assertFalse(single_multi.paired_exact)
        self.assertTrue(single_multi.count_mismatch)
        self.assertEqual(single_multi.entries, (SourceCitation("Q4_Annual_2024", "8;27;31"),))

        ambiguous = parse_citations(SourceCitation("Q2_2024;Q4_Annual_2024", "2-3;9;15;28"))
        self.assertFalse(ambiguous.paired_exact)
        self.assertTrue(ambiguous.count_mismatch)
        self.assertEqual(ambiguous.entries, (SourceCitation("Q2_2024;Q4_Annual_2024", "2-3;9;15;28"),))

    def test_deep_immutability_and_recursive_synthetic_freezing(self):
        with self.assertRaises(FrozenInstanceError):
            self.hansville.connectivity_known = True
        with self.assertRaises(TypeError):
            self.hansville.assets_by_id["FAKE-EDGE"] = None
        with self.assertRaises(TypeError):
            self.synthetic.raw_facility["pipes"][0]["wall_k_w_mk"] = 0.54
        with self.assertRaises(TypeError):
            self.synthetic.validation_report["missing_properties"]["branch-a"] = []

        frozen = _freeze_value({"nested": [{"tags": {"a", "b"}, "buf": bytearray(b"xy")}]})
        self.assertIsInstance(frozen["nested"][0]["tags"], frozenset)
        self.assertIsInstance(frozen["nested"][0]["buf"], bytes)
        with self.assertRaises(TypeError):
            SyntheticRegressionFacility(
                facility_id="bad-report",
                is_synthetic=True,
                data_class=DataClass.SIMULATED,
                connectivity_known=True,
                raw_facility=_freeze_value({"pipes": []}),
                validation_report=MappingProxyType({"missing_properties": {"branch-a": ["cover_m"]}}),
            )

    def test_real_vs_synthetic_isolation(self):
        self.assertTrue(self.synthetic.is_synthetic)
        with self.assertRaises((TypeError, KeyError, ValueError)):
            synthetic_facility.validate(self.hansville)
        with self.assertRaises(ValueError):
            assess_capabilities(self.synthetic)


class TimestampProvenanceAndDSTTests(unittest.TestCase):
    def test_hansville_timestamps_remain_naive_by_default(self):
        hansville = build_hansville_partial_facility()
        for w in hansville.dataset.wells:
            self.assertIsNone(w.observed_at.tzinfo)
        for b in hansville.dataset.blowers:
            self.assertIsNone(b.observed_at.tzinfo)

    def test_invalid_and_non_canonical_timezone_identifiers_rejected(self):
        for bad_tz in ("PST", "EST", "PST8PDT", "Etc/GMT+8", "Invalid/Zone", "", " UTC "):
            with self.assertRaises(ValueError, msg=bad_tz):
                TimestampTimezoneBasis(iana_timezone=bad_tz)
        self.assertEqual(TimestampTimezoneBasis(iana_timezone="UTC").iana_timezone, "UTC")
        self.assertEqual(TimestampTimezoneBasis(iana_timezone="America/Los_Angeles").iana_timezone, "America/Los_Angeles")

    def test_exact_timestamp_key_precedence_over_truncated_keys(self):
        dt_sec = datetime(2024, 11, 3, 1, 30, 15)
        basis = TimestampTimezoneBasis(
            iana_timezone="America/Los_Angeles",
            dst_resolution={
                "2024-11-03 01:30": 0,
                "2024-11-03 01:30:15": 1,
            },
        )
        # Exact second-level key takes precedence over minute-level key
        resolved = localize_naive_timestamp(dt_sec, basis, raw_key="2024-11-03 01:30:15")
        self.assertEqual(resolved, datetime(2024, 11, 3, 9, 30, 15, tzinfo=timezone.utc))

        # Minute-level resolution cannot accidentally resolve a sub-minute timestamp
        basis_min_only = TimestampTimezoneBasis(
            iana_timezone="America/Los_Angeles",
            dst_resolution={"2024-11-03 01:30": 0},
        )
        with self.assertRaises(ValueError):
            localize_naive_timestamp(dt_sec, basis_min_only, raw_key="2024-11-03 01:30:15")

        # Mismatched raw_key is rejected
        with self.assertRaises(ValueError):
            localize_naive_timestamp(dt_sec, basis, raw_key="2024-11-03 01:30:00")

    def test_asset_specific_dst_resolution_and_isolation(self):
        ambiguous_dt = datetime(2024, 11, 3, 1, 30)
        basis = TimestampTimezoneBasis(
            iana_timezone="America/Los_Angeles",
            dst_resolution={
                ("R-1", "2024-11-03 01:30"): 0,
                ("R-2", "2024-11-03 01:30"): 1,
            },
        )
        self.assertEqual(
            localize_naive_timestamp(ambiguous_dt, basis, asset_id="R-1", raw_key="2024-11-03 01:30"),
            datetime(2024, 11, 3, 8, 30, tzinfo=timezone.utc),
        )
        self.assertEqual(
            localize_naive_timestamp(ambiguous_dt, basis, asset_id="R-2", raw_key="2024-11-03 01:30"),
            datetime(2024, 11, 3, 9, 30, tzinfo=timezone.utc),
        )
        # Asset R-3 without its own or global resolution must remain rejected
        with self.assertRaises(ValueError):
            localize_naive_timestamp(ambiguous_dt, basis, asset_id="R-3", raw_key="2024-11-03 01:30")
        # Different ambiguous timestamp (01:45) cannot use 01:30 resolution
        with self.assertRaises(ValueError):
            localize_naive_timestamp(datetime(2024, 11, 3, 1, 45), basis, asset_id="R-1", raw_key="2024-11-03 01:45")

    def test_nonexistent_and_unresolved_ambiguous_timestamps_rejected(self):
        basis = TimestampTimezoneBasis(iana_timezone="America/Los_Angeles")
        self.assertEqual(
            localize_naive_timestamp(datetime(2024, 6, 26, 8, 34), basis),
            datetime(2024, 6, 26, 15, 34, tzinfo=timezone.utc),
        )
        with self.assertRaises(ValueError):
            localize_naive_timestamp(datetime(2024, 3, 10, 2, 30), basis)
        with self.assertRaises(ValueError):
            localize_naive_timestamp(datetime(2024, 11, 3, 1, 30), basis)


class EvidenceAndCapabilityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.hansville = build_hansville_partial_facility()
        cls.matrix = assess_capabilities(cls.hansville)

    def test_default_hansville_capabilities_stay_blocked_without_evidence(self):
        avail = {e.capability_id for e in self.matrix.by_status(CapabilityStatus.AVAILABLE)}
        self.assertEqual(
            avail,
            {
                "documented_si_normalization_and_provenance",
                "source_quality_and_thermal_record_screening",
                "observed_blower_port_temp_rise",
                "single_point_saturation_vapour_pressure",
                "condensate_tank_inventory_tracking",
            },
        )
        for cap_id in (
            "ambient_weather_boundary_correlation",
            "calibrated_absolute_pressure",
            "calibrated_scfm_mass_flow",
            "blower_sensible_enthalpy_rate",
            "exact_condensate_tank_accumulation_rate",
            "spatial_pipe_network_hydraulics",
            "ice_formation_and_blockage_forecast",
        ):
            self.assertIsInstance(self.matrix.require(cap_id), UnavailableResult)

    def test_arbitrary_source_references_and_committed_2024_reports_cannot_unlock_evidence(self):
        for bad_report, bad_page in (
            ("x", "p. 1"),
            ("caller", "p. 1"),
            ("Q4_Annual_2024", "27"),
            ("Q2_2024;Q4_Annual_2024", "9;28"),
            ("assumptions.md", "Section 3"),
            ("Field SOP", ""),
            ("Field SOP", "tbd"),
        ):
            with self.assertRaises(ValueError, msg=(bad_report, bad_page)):
                _evidence(
                    VerificationClaim.TIMESTAMP_TIMEZONE,
                    TimestampTimezoneBasis(iana_timezone="America/Los_Angeles"),
                    report=bad_report,
                    page=bad_page,
                )

    def test_caller_dicts_booleans_and_assumptions_cannot_bypass_validation(self):
        tz_ev = _la_tz_evidence()
        full_weather = _full_coverage_weather_series(self.hansville, tz_ev.verified_basis)

        # Caller dicts/booleans must never unlock capabilities
        dict_attempt = assess_capabilities(
            self.hansville,
            weather=full_weather,
            monitoring_timezone=PST_CALLER_ONLY,
            timezone_basis={"iana_timezone": "America/Los_Angeles", "source_verified": True, "source_reference": "arbitrary"},
            instrument_basis={"inh2o_reference_verified": True, "scfm_standard_verified": True, "blower_steady_flow_verified": True},
            gas_composition_basis={
                "balance_gas_speciation_verified": True,
                "dry_wet_basis_verified": True,
                "moisture_basis_verified": True,
                "molecular_weight_basis_verified": True,
                "heat_capacity_basis_verified": True,
            },
            synchronization_basis={"round_synchronization_verified": True},
            condensate_transfer_records=(
                {"pump_out_date": "2024-10-10", "post_pump_out_volume_gal": 0.0, "subsequent_observation_date": "2024-12-26", "subsequent_volume_gal": 900.0},
            ),
            verified_evidence=({"claim": "timestamp_timezone"},),
        )
        for cap_id in (
            "ambient_weather_boundary_correlation",
            "calibrated_absolute_pressure",
            "calibrated_scfm_mass_flow",
            "blower_sensible_enthalpy_rate",
            "exact_condensate_tank_accumulation_rate",
        ):
            self.assertIsInstance(dict_attempt.require(cap_id), UnavailableResult)

        # ASSUMPTION_ONLY and mismatched facility/scope evidence must never unlock
        assumption_only = _evidence(
            VerificationClaim.INH2O_REFERENCE_CALIBRATION,
            {"water_density_ref_c": 4.0},
            evidence_kind=EvidenceKind.ASSUMPTION_ONLY,
        )
        wrong_facility = _evidence(
            VerificationClaim.SCFM_STANDARD_CONDITIONS,
            {"p_std_pa": 101325.0, "t_std_k": 288.7},
            facility_id="other-landfill",
        )
        blocked = assess_capabilities(
            self.hansville,
            verified_evidence=(assumption_only, wrong_facility),
        )
        self.assertIsInstance(blocked.require("instrument_calibrated_pressure_and_wellhead_diagnostic"), UnavailableResult)
        self.assertIsInstance(blocked.require("calibrated_scfm_mass_flow"), UnavailableResult)
        self.assertIn(
            "assumption_cannot_verify_claim",
            blocked.get("instrument_calibrated_pressure_and_wellhead_diagnostic").conditional_requirements,
        )

    def test_structured_evidence_verifies_only_its_own_claim(self):
        # SCFM standard conditions alone must NOT unlock inH2O calibration or mass flow without gas basis
        scfm_ev = _gas_and_scfm_evidence()[0]
        res = assess_capabilities(self.hansville, verified_evidence=(scfm_ev,))
        self.assertIsInstance(res.require("instrument_calibrated_pressure_and_wellhead_diagnostic"), UnavailableResult)
        self.assertIsInstance(res.require("calibrated_scfm_mass_flow"), UnavailableResult)
        self.assertIsInstance(res.require("metered_vs_blower_scfm_comparison"), UnavailableResult)

    def test_weather_field_validation_air_temp_and_barometric_independently(self):
        tz_ev = _la_tz_evidence()
        inh2o_ev = _evidence(
            VerificationClaim.INH2O_REFERENCE_CALIBRATION,
            {"water_density_ref_c": 4.0},
            report="Instrument Calibration SOP (SOP-P-02)",
            page="p. 3",
        )

        # Missing air_temp_c blocks ambient_weather_boundary_correlation, while barometric_pa still unlocks calibrated_absolute_pressure
        no_air_weather = _full_coverage_weather_series(
            self.hansville, tz_ev.verified_basis, missing_air_temp_on_last=True
        )
        res_no_air = assess_capabilities(
            self.hansville,
            weather=no_air_weather,
            verified_evidence=(tz_ev, inh2o_ev),
        )
        self.assertIsInstance(res_no_air.require("ambient_weather_boundary_correlation"), UnavailableResult)
        self.assertIn(
            "complete_real_air_temp_c_coverage",
            res_no_air.get("ambient_weather_boundary_correlation").conditional_requirements,
        )
        self.assertEqual(res_no_air.get("calibrated_absolute_pressure").status, CapabilityStatus.AVAILABLE)

        # Missing barometric_pa blocks calibrated_absolute_pressure, while air_temp_c still unlocks ambient_weather_boundary_correlation
        no_baro_weather = _full_coverage_weather_series(
            self.hansville, tz_ev.verified_basis, missing_barometric_on_last=True
        )
        res_no_baro = assess_capabilities(
            self.hansville,
            weather=no_baro_weather,
            verified_evidence=(tz_ev, inh2o_ev),
        )
        self.assertEqual(res_no_baro.get("ambient_weather_boundary_correlation").status, CapabilityStatus.AVAILABLE)
        self.assertIsInstance(res_no_baro.require("calibrated_absolute_pressure"), UnavailableResult)
        self.assertIn(
            "complete_real_barometric_pa_coverage",
            res_no_baro.get("calibrated_absolute_pressure").conditional_requirements,
        )

        # Single weather observation cannot unlock either
        res_single = assess_capabilities(
            self.hansville,
            weather=_single_weather_series(),
            verified_evidence=(tz_ev, inh2o_ev),
        )
        self.assertIsInstance(res_single.require("ambient_weather_boundary_correlation"), UnavailableResult)
        self.assertIsInstance(res_single.require("calibrated_absolute_pressure"), UnavailableResult)

    def test_independent_scfm_mass_flow_and_blower_enthalpy_without_weather_or_inh2o(self):
        blower_steady = _evidence(
            VerificationClaim.BLOWER_STEADY_FLOW,
            {"criterion": "verified steady port operation during sampling"},
            report="Blower O&M Protocol (BL-SOP-04)",
            page="p. 7",
        )
        cp_ev = _evidence(
            VerificationClaim.HEAT_CAPACITY_BASIS,
            {"method": "ideal-gas cp(T) polynomial over verified gas composition"},
            report="Thermodynamic Reference Basis (TH-2024-02)",
            page="p. 9",
        )
        res = assess_capabilities(
            self.hansville,
            weather=None,
            verified_evidence=(*_gas_and_scfm_evidence(), blower_steady, cp_ev),
        )
        self.assertEqual(res.get("calibrated_scfm_mass_flow").status, CapabilityStatus.AVAILABLE)
        self.assertEqual(res.get("blower_sensible_enthalpy_rate").status, CapabilityStatus.AVAILABLE)
        self.assertIsInstance(res.require("calibrated_absolute_pressure"), UnavailableResult)
        self.assertIsInstance(res.require("ambient_weather_boundary_correlation"), UnavailableResult)

    def test_condensate_rate_requires_structured_transfer_evidence(self):
        with self.assertRaises(ValueError):
            _evidence(
                VerificationClaim.CONDENSATE_TRANSFER_RECORD,
                {
                    "pump_out_date": "2024-10-10",
                    "subsequent_observation_date": "2024-12-26",
                    "subsequent_volume_gal": 900.0,
                },
                report="Vac-Truck Manifest (VT-2024-10)",
                page="Line 1",
            )
        valid_ev = _evidence(
            VerificationClaim.CONDENSATE_TRANSFER_RECORD,
            {
                "pump_out_date": "2024-10-10",
                "post_pump_out_volume_gal": 0.0,
                "subsequent_observation_date": "2024-12-26",
                "subsequent_volume_gal": 900.0,
            },
            report="Vac-Truck Manifest (VT-2024-10)",
            page="Line 1",
        )
        res = assess_capabilities(self.hansville, verified_evidence=(valid_ev,))
        self.assertEqual(res.get("exact_condensate_tank_accumulation_rate").status, CapabilityStatus.AVAILABLE)


class WeatherContractTests(unittest.TestCase):
    def test_fractional_second_utc_timestamps_and_range_validation(self):
        dt = datetime(2024, 12, 26, 15, 0, 0, 250000, tzinfo=timezone.utc)
        obs = WeatherObservation(
            station_id="KSEA-DEMO",
            source="NOAA/NWS",
            utc="2024-12-26T15:00:00.250Z",
            observed_at=dt,
            data_class=DataClass.REAL,
            air_temp_c=TrackedQuantity(value=4.0, unit="degC", data_class=DataClass.REAL),
            barometric_pa=TrackedQuantity(value=101300.0, unit="Pa", data_class=DataClass.REAL),
            wind_m_s=TrackedQuantity(
                value=None,
                interval=(1.0, 4.5),
                unit="m/s",
                status=MeasurementStatus.RANGE,
                data_class=DataClass.REAL,
            ),
            rh_fraction=not_available("1", data_class=DataClass.REAL),
            snow_depth_m=TrackedQuantity(value=0.0, unit="m", data_class=DataClass.REAL),
        )
        self.assertEqual(obs.wind_m_s.interval, (1.0, 4.5))
        with self.assertRaises(ValueError):
            WeatherObservation(
                station_id="KSEA-DEMO",
                source="NOAA/NWS",
                utc="2024-12-26T15:00:00+00:00",
                observed_at=dt.replace(microsecond=0),
                data_class=DataClass.REAL,
                air_temp_c=TrackedQuantity(value=4.0, unit="degC", data_class=DataClass.REAL),
                barometric_pa=TrackedQuantity(value=101300.0, unit="Pa", data_class=DataClass.REAL),
                wind_m_s=TrackedQuantity(value=1.0, unit="m/s", data_class=DataClass.REAL),
                rh_fraction=TrackedQuantity(value=0.5, unit="1", data_class=DataClass.REAL),
                snow_depth_m=TrackedQuantity(value=0.0, unit="m", data_class=DataClass.REAL),
            )
        with self.assertRaises(ValueError):
            WeatherObservation(
                station_id="KSEA-DEMO",
                source="NOAA/NWS",
                utc="2024-12-26T15:00:00Z",
                observed_at=dt.replace(microsecond=0),
                data_class=DataClass.REAL,
                air_temp_c=TrackedQuantity(value=4.0, unit="degC", data_class=DataClass.REAL),
                barometric_pa=TrackedQuantity(value=101300.0, unit="Pa", data_class=DataClass.REAL),
                wind_m_s=TrackedQuantity(value=1.0, unit="m/s", data_class=DataClass.REAL),
                rh_fraction=TrackedQuantity(
                    value=None,
                    interval=(0.5, 1.1),
                    unit="1",
                    status=MeasurementStatus.RANGE,
                    data_class=DataClass.REAL,
                ),
                snow_depth_m=TrackedQuantity(value=0.0, unit="m", data_class=DataClass.REAL),
            )

    def test_series_consistency_for_source_station_and_data_class(self):
        t0 = datetime(2024, 12, 26, 15, 0, tzinfo=timezone.utc)
        t1 = datetime(2024, 12, 26, 16, 0, tzinfo=timezone.utc)
        obs0 = _make_weather_obs(t0, "2024-12-26T15:00:00Z", source="NOAA/NWS")
        obs1_bad_src = _make_weather_obs(t1, "2024-12-26T16:00:00Z", source="OTHER-SOURCE")
        obs1_bad_station = _make_weather_obs(t1, "2024-12-26T16:00:00Z", station_id="OTHER-STN", source="NOAA/NWS")
        with self.assertRaises(ValueError):
            WeatherSeries(
                station_id="KSEA-DEMO-TEST",
                source="NOAA/NWS",
                data_class=DataClass.REAL,
                observations=(obs0, obs1_bad_src),
            )
        with self.assertRaises(ValueError):
            WeatherSeries(
                station_id="KSEA-DEMO-TEST",
                source="NOAA/NWS",
                data_class=DataClass.REAL,
                observations=(obs0, obs1_bad_station),
            )

    def test_generated_weather_requires_hypothetical_sensitivity_label(self):
        t0 = "2024-12-26T15:00:00Z"
        dt = datetime(2024, 12, 26, 15, 0, tzinfo=timezone.utc)
        kwargs = dict(
            station_id="SYN-COLD",
            source="test-generator",
            utc=t0,
            observed_at=dt,
            data_class=DataClass.GENERATED,
            air_temp_c=TrackedQuantity(value=-10.0, unit="degC", data_class=DataClass.GENERATED),
            barometric_pa=not_available("Pa", data_class=DataClass.GENERATED),
            wind_m_s=TrackedQuantity(value=5.0, unit="m/s", data_class=DataClass.GENERATED),
            rh_fraction=not_available("1", data_class=DataClass.GENERATED),
            snow_depth_m=TrackedQuantity(value=0.0, unit="m", data_class=DataClass.GENERATED),
            method_id="step-cold-test",
        )
        with self.assertRaises(ValueError):
            WeatherObservation(**kwargs, limitations="missing required tag")
        obs = WeatherObservation(**kwargs, limitations=f"{HYPOTHETICAL_SENSITIVITY_TAG}: cold step")
        series = WeatherSeries(
            station_id="SYN-COLD",
            source="test-generator",
            data_class=DataClass.GENERATED,
            observations=(obs,),
            limitations=obs.limitations,
        )
        self.assertEqual(series.data_class, DataClass.GENERATED)
