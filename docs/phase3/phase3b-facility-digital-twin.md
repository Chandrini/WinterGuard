# 3B | what the graph permits

**COMPLETE** for explicit inventory, checking and a gated interface. Real network prediction **UNAVAILABLE**. All inputs are reviewed configuration, not a route-inference routine. See `docs/phase3/asset-topology-specification.md`.

### Hansville evidence

`hansville_graph()` uses the Phase 2 dataset, not the regression geometry. The source inventory has 33 entries, 31 active. There are **13** active vertical extraction wells and **7** rows whose category is horizontal trench collector. `TR-4` is separately typed horizontal extraction trench; do not drop it, merge it, or turn a category into a pipe. This accounts for the 21 monitored point IDs. No inferred links, no assumed elevations, no category diameters assigned to individual runs, no blower coefficients. Decommissioned rows remain in the archive. The documented tank capacity is converted using the Phase 2 US gallon factor. S-2 capacity remains unknown.

`reference_screen()` reads 84 documented point observations, 56 with SCFM recorded and 28 without it. It keeps the report/page, raw temperature and source time, leaves verified UTC null, and marks every record ineligible for live fitting. These observations are REAL archival evidence, not test-generated telemetry. The laboratory has no access to this archive through its v2 routes. See `~/WinterGuard-PHASE3/data reference/network-inventory.csv`, `~/WinterGuard-PHASE3/data reference/wells.csv`, `physics/network/partial.py` and `tests/test_phase3b_topology.py`.

### Capability matrix

The following statuses are delegated to the existing evidence matrix (`completeness()`); absent evidence is never upgraded by registration. The historical machine record in `docs/phase3/evidence/run.json`, execution 28, includes the full inventory, gaps and required documents.

| Existing capability ID | Phase 2 status |
|---|---|
| `actual_condensation_rate_and_cooling_yield` | UNAVAILABLE |
| `ambient_weather_boundary_correlation` | CONDITIONALLY_COMPUTABLE |
| `blower_sensible_enthalpy_rate` | CONDITIONALLY_COMPUTABLE |
| `calibrated_absolute_pressure` | CONDITIONALLY_COMPUTABLE |
| `calibrated_scfm_mass_flow` | CONDITIONALLY_COMPUTABLE |
| `condensate_tank_inventory_tracking` | AVAILABLE |
| `documented_si_normalization_and_provenance` | AVAILABLE |
| `exact_condensate_tank_accumulation_rate` | CONDITIONALLY_COMPUTABLE |
| `gas_mixture_thermophysical_properties` | CONDITIONALLY_COMPUTABLE |
| `ice_formation_and_blockage_forecast` | UNAVAILABLE |
| `instrument_calibrated_pressure_and_wellhead_diagnostic` | CONDITIONALLY_COMPUTABLE |
| `metered_vs_blower_scfm_comparison` | CONDITIONALLY_COMPUTABLE |
| `network_wide_winter_scenario_prediction` | UNAVAILABLE |
| `observed_blower_port_temp_rise` | AVAILABLE |
| `pipe_low_point_depth_and_sump_s2_volume` | UNAVAILABLE |
| `single_point_saturation_vapour_pressure` | AVAILABLE |
| `source_quality_and_thermal_record_screening` | AVAILABLE |
| `spatial_pipe_network_hydraulics` | UNAVAILABLE |
| `spatial_pipe_wall_and_soil_thermal_profile` | UNAVAILABLE |

A structurally complete graph is necessary but not sufficient. `NetworkBridge.run` requires an explicit supporting solver binding and a complete graph. No field solver binding ships here. `NetworkBridge.fixture` checks equality to the separately registered Phase 2 fixture and LAB scope, and only then calls the regression solver with its documented synthetic closures. This does not make the incomplete field dataset computable.
