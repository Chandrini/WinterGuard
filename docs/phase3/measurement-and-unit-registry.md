# Measurement and unit registry

A channel is the combination of registered kind, canonical unit, mandatory basis and physical domain. A sensor reports one kind. A client may not rename the kind or supply a calibration, status limit, owner or provenance override. Domain checks do not establish site safety. Exact entries below were read from `CHANNELS` in `backend/phase3/model.py` by execution 28 of `docs/phase3/evidence/run.json`.

| Kind | Stored unit | Required basis | Accepted source units | Domain |
|---|---|---|---|---|
| `absolute_pressure` | `Pa` | `absolute` | `Pa`, `kPa` | positive |
| `atmosphere` | `Pa` | `local_station` | `Pa`, `hPa`, `kPa` | positive |
| `carbon_dioxide` | `fraction` | `dry_mole` | `%`, `fraction` | fraction |
| `flow` | `m3/s` | `dry_actual` | `m3/h`, `m3/s` | signed |
| `gas_humidity` | `fraction` | `relative_gas` | `%`, `fraction` | fraction |
| `gas_mass_flow` | `kg/s` | `wet_inlet` | `kg/s` | signed |
| `humidity` | `fraction` | `relative_air` | `%`, `fraction` | fraction |
| `ice_mass` | `kg` | `retained_ice` | `kg` | nonnegative |
| `level` | `m` | `condensate_invert` | `m`, `mm` | nonnegative |
| `liquid_mass` | `kg` | `condensate` | `kg` | nonnegative |
| `methane` | `fraction` | `dry_mole` | `%`, `fraction` | fraction |
| `oxygen` | `fraction` | `dry_mole` | `%`, `fraction` | fraction |
| `pool_temperature` | `K` | `liquid` | `K`, `degC`, `degF` | positive |
| `pressure` | `Pa` | `gauge_local` | `Pa`, `inH2O_4C`, `kPa` | signed |
| `pressure_drop` | `Pa` | `friction_drop` | `Pa`, `kPa` | signed |
| `soil` | `K` | `burial_depth` | `K`, `degC`, `degF` | positive |
| `standard_flow` | `SCFM` | `standard_unconfirmed` | `SCFM` | signed |
| `temperature` | `K` | `gas` | `K`, `degC`, `degF` | positive |
| `volume` | `m3` | `condensate` | `L`, `USgal`, `m3` | nonnegative |
| `wall` | `K` | `pipe_wall` | `K`, `degC`, `degF` | positive |
| `weather` | `K` | `air` | `K`, `degC`, `degF` | positive |
| `wind` | `m/s` | `speed` | `km/h`, `m/s` | nonnegative |

Fractions lie in \([0,1]\). Absolute temperatures and absolute pressures must be positive; negative gauge pressure can be suction. Negative signed flow represents an oriented reading, not an automatically accepted forward-flow calibration sample. There is no implicit SCFM conversion or gauge/absolute substitution. Condensate depth is relative to the registered local invert, not well leachate level. Relative humidity of air and inlet gas are different. Wind speed is supported, not wind direction.

Conversions use declared units: \(T_K=T_C+273.15=(T_F-32)5/9+273.15\); percent divides by 100; kPa and hPa multiply by 1000 and 100; millimetres and litres divide by 1000 for metres and cubic metres; hourly volumetric flow divides by 3600 to give flow per second; \(1\,\mathrm{km/h}=1/3.6\,\mathrm{m/s}\). `USgal` and `inH2O_4C` use the Phase 2 conventional factors in `physics/data/units.py`. Require explicit 4 °C convention; it is not inferred from Hansville instruments. Extremely large finite values above absolute canonical magnitude \(10^{30}\) are quarantined as numerical-capacity exceptions, not as a plant alarm threshold. A calibrated instrument envelope and a site-approved abnormal band must be provided separately.

Time: second-resolution `YYYY-MM-DDTHH:MM:SSZ`, canonical UTC, independent receipt clock. Fractional, local or unresolved timestamp bases must be reconciled upstream. Sensor freshness, collection synchronization, hold and permissible gap come from referenced configuration, not a location guess. LAB-only examples are defined in `backend/phase3/demo.py`. Evidence: `tests/test_phase3a_ingestion.py`.
