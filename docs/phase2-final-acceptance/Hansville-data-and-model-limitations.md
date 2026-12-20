# Hansville | what the evidence permits

**Hansville is a partial dataset, not the simulated regression network.** The service reports 31 active assets and 21 monitoring points in the archived monitoring inventory, not surveyed connectivity. The final demo reported five available, eight conditional and six unavailable capabilities. A 200 response indicates a successful query, not site calibration. No new Hansville measurements or claims were added.

Raw documented observations are REAL; deterministic supported conversions are DERIVED. Constructed forcing with an identified generation method is GENERATED. Controlled assumptions and model outputs are SIMULATED. UNAVAILABLE denotes missing capability/evidence, not a measurement, a fifth measured species or a zero. A missing sensor is not filled from the hidden physical state. See `physics/data/provenance.py`, `physics/network/partial.py:671–720` and `simulation/engine.py:136–399`.

`physics/gas/scenario_composition.py:10–58` keeps measured analyzer percentages and citations separate from mixture identification. The recorded Q4 inlet channel balance is not a nitrogen measurement. Site mixture calculation requires documented balance speciation, dry/wet and moisture basis and molecular-weight evidence. The historical `additional_measurements.S3_site_mixture` object in `docs/phase2-remediation/ENG-02-05/evidence/run.json` records that the site mixture is unavailable. A hypothetical recipe does not unlock it. Local timestamps and SCFM reference conditions must not be invented.

## Default capability matrix

Names and document categories below are from `docs/phase2-review/evidence/hansville_capabilities.json`. Detailed limitations and required inputs are in `docs/phase2-review/hansville-limitations.md`. Current evidence checks live in `physics/network/partial.py:931–1242`; use `release-demo` and `physics-scenarios` in `docs/phase2-final-acceptance/evidence/run.json` for the current demonstration and component tiers.

| Status | Capability | Document categories if supplied |
|---|---|---|
| AVAILABLE | `documented_si_normalization_and_provenance` | See source limitations |
| AVAILABLE | `source_quality_and_thermal_record_screening` | See source limitations |
| AVAILABLE | `observed_blower_port_temp_rise` | See source limitations |
| AVAILABLE | `single_point_saturation_vapour_pressure` | See source limitations |
| AVAILABLE | `condensate_tank_inventory_tracking` | See source limitations |
| CONDITIONALLY_COMPUTABLE | `instrument_calibrated_pressure_and_wellhead_diagnostic` | Monitoring instrument calibration / SOP sheet |
| CONDITIONALLY_COMPUTABLE | `metered_vs_blower_scfm_comparison` | Instrument SCFM standard-basis SOP, Synchronized field measurement protocol |
| CONDITIONALLY_COMPUTABLE | `gas_mixture_thermophysical_properties` | Lab gas speciation report / composition basis document |
| CONDITIONALLY_COMPUTABLE | `calibrated_scfm_mass_flow` | Instrument SCFM standard-basis SOP, Lab gas speciation & MW basis document |
| CONDITIONALLY_COMPUTABLE | `calibrated_absolute_pressure` | Monitoring instrument calibration / SOP sheet, Timestamp provenance document and NOAA/NWS barometric records |
| CONDITIONALLY_COMPUTABLE | `blower_sensible_enthalpy_rate` | Instrument SCFM SOP, Gas composition & cp basis, Blower O&M / synchronized port logs |
| CONDITIONALLY_COMPUTABLE | `ambient_weather_boundary_correlation` | Source report / SOP confirming monitoring timestamp timezone, Historical NOAA/NWS station dataset with available air_temp_c covering monitoring timestamps |
| CONDITIONALLY_COMPUTABLE | `exact_condensate_tank_accumulation_rate` | County vac-truck haul manifests with exact date, post-pump heel/removed gallons, and follow-up reading |
| UNAVAILABLE | `spatial_pipe_network_hydraulics` | As-built LFG collection system CAD/GIS drawings, As-built NAVD88 profile survey, Field flow measurements |
| UNAVAILABLE | `spatial_pipe_wall_and_soil_thermal_profile` | Pipe construction specifications, Geotechnical soil report, NOAA/NWS weather records |
| UNAVAILABLE | `actual_condensation_rate_and_cooling_yield` | Field psychrometric / RH measurements, Synchronized monitoring logs, As-built pipe survey |
| UNAVAILABLE | `pipe_low_point_depth_and_sump_s2_volume` | As-built NAVD88 pipe invert survey, Sump S-2 as-built drawings |
| UNAVAILABLE | `ice_formation_and_blockage_forecast` | As-built pipe survey, Construction specs, Geotechnical & weather records |
| UNAVAILABLE | `network_wide_winter_scenario_prediction` | As-built LFG drawings, Blower OEM curves, Surveyed profiles |

## What would change the scope

Acquire checked topology, material and dimension surveys, insulation and burial records, profiles with one elevation datum, measured low points and S-2 capacity, synchronized operating conditions, blower boundaries and curves, pressure reference and instrument calibration, lab gas identification, timestamp conventions, humidity and station weather, measured wall/soil temperature histories, actual condensation and pump/transfer records. Each must be evaluated for scope, timestamp, uncertainty, calibration and provenance. Documentation alone would not establish predictive accuracy: field comparisons and a separate validation decision are required. No modeled risk tier is a finding about facility-wide safety.
