"""Unit and integration tests for Phase 2A Hansville data ingestion."""
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from physics.data import (  # noqa: E402
    DataClass,
    IDEAL_GAS_MOLAR_APPROX_BASIS,
    INH2O_4C_TO_PA,
    INH2O_CONVERSION_BASIS,
    MeasurementStatus,
    SCFM_BASIS_UNCONFIRMED,
    TrackedQuantity,
    delta_f_to_k,
    f_to_c,
    f_to_k,
    ft_to_m,
    gal_to_m3,
    in_to_m,
    inh2o_to_pa,
    load_hansville,
    load_wells,
    not_available,
    pct_vol_to_fraction,
    scfm_passthrough,
)
from physics.data.provenance import parse_numeric_or_range  # noqa: E402


class ProvenanceAndUnitsTests(unittest.TestCase):
    def test_not_available_cannot_hold_zero(self):
        q = not_available("Pa")
        self.assertEqual(q.status, MeasurementStatus.NOT_AVAILABLE)
        self.assertIsNone(q.value)
        with self.assertRaises(ValueError):
            TrackedQuantity(value=0.0, unit="Pa", status=MeasurementStatus.NOT_AVAILABLE)

    def test_range_and_negative_parsing(self):
        self.assertEqual(parse_numeric_or_range("-7.38"), (-7.38, None, MeasurementStatus.AVAILABLE))
        self.assertEqual(parse_numeric_or_range("0"), (0.0, None, MeasurementStatus.AVAILABLE))
        self.assertEqual(parse_numeric_or_range("0.50-0.67"), (None, (0.50, 0.67), MeasurementStatus.RANGE))
        self.assertEqual(parse_numeric_or_range("NOT_AVAILABLE"), (None, None, MeasurementStatus.NOT_AVAILABLE))
        with self.assertRaises(ValueError):
            TrackedQuantity(value=None, interval=(0.8, 0.5), unit="1", status=MeasurementStatus.RANGE)

    def test_temperature_and_delta_conversions(self):
        t = TrackedQuantity(value=32.0, unit="degF", raw_value="32", raw_unit="degF")
        self.assertAlmostEqual(f_to_c(t).value, 0.0)
        self.assertAlmostEqual(f_to_k(t).value, 273.15)
        self.assertEqual(f_to_c(t).data_class, DataClass.DERIVED)
        dt = TrackedQuantity(value=27.0, unit="delta_degF", data_class=DataClass.DERIVED)
        dt_k = delta_f_to_k(dt)
        self.assertAlmostEqual(dt_k.value, 15.0)
        self.assertEqual(dt_k.data_class, DataClass.DERIVED)
        self.assertIn("Observed port temperature difference", dt_k.conversion_basis)

    def test_inh2o_documents_basis_and_retains_raw(self):
        p = TrackedQuantity(value=-8.81, unit="inH2O", raw_value="-8.81", raw_unit="inH2O")
        pa = inh2o_to_pa(p)
        self.assertAlmostEqual(pa.value, -8.81 * INH2O_4C_TO_PA)
        self.assertEqual(pa.raw_value, "-8.81")
        self.assertEqual(pa.raw_unit, "inH2O")
        self.assertEqual(pa.conversion_basis, INH2O_CONVERSION_BASIS)

    def test_length_volume_composition_and_scfm(self):
        self.assertAlmostEqual(ft_to_m(TrackedQuantity(value=3200.0, unit="ft")).value, 975.36)
        self.assertAlmostEqual(in_to_m(TrackedQuantity(value=4.0, unit="in")).value, 0.1016)
        self.assertAlmostEqual(gal_to_m3(TrackedQuantity(value=2000.0, unit="gal")).value, 7.570823568)
        frac = pct_vol_to_fraction(TrackedQuantity(value=78.9, unit="% vol"))
        self.assertAlmostEqual(frac.value, 0.789)
        self.assertEqual(frac.unit, "vol_fraction")
        self.assertEqual(frac.conversion_basis, IDEAL_GAS_MOLAR_APPROX_BASIS)
        scfm = scfm_passthrough(TrackedQuantity(value=109.9, unit="SCFM"))
        self.assertEqual(scfm.unit, "SCFM")
        self.assertEqual(scfm.conversion_basis, SCFM_BASIS_UNCONFIRMED)
        with self.assertRaises(ValueError):
            pct_vol_to_fraction(TrackedQuantity(value=105.0, unit="% vol"))


class HansvilleIngestionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ds = load_hansville()

    def test_expected_record_counts_and_blank_line_skip(self):
        self.assertEqual(len(self.ds.wells), 84)
        self.assertEqual(len(self.ds.blowers), 8)
        self.assertEqual(len(self.ds.condensate), 10)
        self.assertEqual(len(self.ds.inventory), 33)
        self.assertEqual(len(self.ds.history), 15)

    def test_unmetered_points_stay_not_available(self):
        unmetered = {"R-2", "R-9", "R-13", "TR-2", "TR-3", "TR-5", "TR-6"}
        for row in self.ds.wells:
            if row.asset_id in unmetered:
                self.assertEqual(row.flow_rate_scfm.status, MeasurementStatus.NOT_AVAILABLE)
                self.assertIsNone(row.flow_rate_scfm.value)
                self.assertEqual(row.static_pressure_pa.status, MeasurementStatus.NOT_AVAILABLE)
                self.assertIsNone(row.static_pressure_pa.value)

    def test_zero_is_observed_not_missing(self):
        td1_q1 = next(r for r in self.ds.wells if r.quarter == "Q1_2024" and r.asset_id == "TD-1")
        self.assertEqual(td1_q1.flow_rate_scfm.status, MeasurementStatus.AVAILABLE)
        self.assertEqual(td1_q1.flow_rate_scfm.value, 0.0)
        self.assertIn("ZERO_FLOW_LOW_VACUUM", td1_q1.quality_flags)
        tr7_q3 = next(r for r in self.ds.wells if r.quarter == "Q3_2024" and r.asset_id == "TR-7")
        self.assertEqual(tr7_q3.system_pressure_pa.value, 0.0)
        self.assertAlmostEqual(tr7_q3.wellhead_temp_c.value, (0.0 - 32.0) * 5.0 / 9.0)
        self.assertIn("ANOMALY_ZERO_TEMP_AND_SYS_PRESSURE", tr7_q3.quality_flags)

    def test_balance_gas_fraction_and_no_dry_claim(self):
        r1_q1 = next(r for r in self.ds.wells if r.quarter == "Q1_2024" and r.asset_id == "R-1")
        self.assertTrue(hasattr(r1_q1, "balance_gas_fraction"))
        self.assertFalse(hasattr(r1_q1, "balance_gas_dry_fraction"))
        self.assertAlmostEqual(r1_q1.balance_gas_fraction.value, 0.812)

    def test_individual_timestamps_and_flags_preserved(self):
        q3_dates = {r.observed_at.date().isoformat() for r in self.ds.wells if r.quarter == "Q3_2024"}
        self.assertEqual(q3_dates, {"2024-09-25", "2024-09-30"})
        r9_q2 = next(r for r in self.ds.wells if r.quarter == "Q2_2024" and r.asset_id == "R-9")
        self.assertIn("CONFLICT_TEXT_107.7F_VS_TABLE_107.4F", r9_q2.quality_flags)
        self.assertEqual(r9_q2.citation.source_pdf_page, "9;28")

    def test_blower_derived_temp_rise_classification(self):
        q4_in = next(r for r in self.ds.blowers if r.quarter == "Q4_2024" and r.port == "Blower Inlet")
        q4_out = next(r for r in self.ds.blowers if r.quarter == "Q4_2024" and r.port == "Blower Outlet")
        self.assertEqual(q4_in.observed_temp_rise_k.status, MeasurementStatus.NOT_AVAILABLE)
        self.assertEqual(q4_out.observed_temp_rise_k.status, MeasurementStatus.AVAILABLE)
        self.assertEqual(q4_out.observed_temp_rise_k.data_class, DataClass.DERIVED)
        self.assertAlmostEqual(q4_out.observed_temp_rise_k.value, 32.6 * 5.0 / 9.0)
        self.assertIn("CONFLICT_TEXT_CO2_15.4_VS_TABLE_15.3", q4_in.quality_flags)

    def test_condensate_derived_vs_real_fill_and_range(self):
        s2_q3 = next(r for r in self.ds.condensate if r.quarter == "Q3_2024" and r.asset_id == "S-2")
        self.assertEqual(s2_q3.observed_fill_fraction.status, MeasurementStatus.RANGE)
        self.assertEqual(s2_q3.observed_fill_fraction.interval, (0.50, 0.67))
        self.assertEqual(s2_q3.observed_fill_fraction.data_class, DataClass.REAL)
        tank_q4 = next(
            r for r in self.ds.condensate
            if r.quarter == "Q4_2024" and r.asset_id == "COND-TANK-1" and r.observation_date == "2024-12-26"
        )
        self.assertEqual(tank_q4.observed_fill_fraction.data_class, DataClass.DERIVED)
        self.assertAlmostEqual(tank_q4.observed_fill_fraction.value, 0.45)

    def test_inventory_and_history_metadata(self):
        by_id = {r.asset_id: r for r in self.ds.inventory}
        self.assertEqual(by_id["S-1"].status, "DECOMMISSIONED")
        self.assertEqual(by_id["N1-N5-SERIES"].status, "DECOMMISSIONED")
        self.assertAlmostEqual(by_id["TRENCH-NET"].length_m.value, 975.36)
        self.assertEqual(by_id["PIPE-4IN"].length_m.status, MeasurementStatus.NOT_AVAILABLE)
        self.assertIsNone(by_id["PIPE-4IN"].material)
        part1 = next(r for r in self.ds.history if r.date == "2024-09-25")
        self.assertEqual(part1.citation.source_pdf_page, "2-3;10;29=")

    def test_reject_corrupted_columns_or_bad_composition(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad_csv = Path(tmp) / "wells.csv"
            bad_csv.write_text("quarter,asset_id\nQ1,R-1\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                load_wells(bad_csv)
