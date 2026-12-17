# Phase 1B • offline handoff

Run from repository root with python -m physics.network.engineering
and python tools/check.py. The original facility command remains unchanged.
Review the synthetic geometry first. No hardware, web requests, cloud or model inference.

## Member 2 entry point

    from physics.network.facility import load
    from physics.network.engineering import review, wall_benchmark
    f = load()
    report = review(f)
    for pipe in f["pipes"]:
        print(pipe["id"], wall_benchmark(pipe), report["missing_static"][pipe["id"]])

Do not copy the benchmark into site property fields. Member 2 can test dimensional
consistency and limiting cases now. A winter transient still needs a separate set
of justified inputs, initial states and boundary histories.

## Engineering checks

- [HDPE study, Tables 1 and 2](https://pmc.ncbi.nlm.nih.gov/articles/PMC9269369/).
  DR-720 sample. Density 0.958 g/cm³, heat capacity 1.76 J/(g K) at 25 °C,
  conductivity 0.54 W/(m K). Alpha = k/(rho cp). The published diffusivity
  and calculated conductivity are related, so agreement checks conversion only.
- [Pipe heat transfer](https://doc.comsol.com/6.3/doc/com.comsol.help.pipe/pipe_ug_heattransfer.06.17.html).
  R times length = ln(OD/ID)/(2 pi k). Multiply heat capacity per metre by length
  and divide resistance-length product by length for a uniform cylinder.
  External convection is outward positive. Supply h independently.
- [Ground freeze and thaw](https://pubs.usgs.gov/publication/tm6A63/full).
  Ground flux is downward positive. The two-point diagnostic omits storage,
  groundwater advection and latent heat. It cannot provide a freezing time.
- [EPA operations](https://www.epa.gov/sites/default/files/2020-03/documents/pdh_chapter8.pdf).
  Vertical screen submergence is the overlap of a screen interval and water
  below a measured surface. No inferred flow penalty. Condensate storage accepts
  measured mean arrival and discharge rates in kg/s for a single store with
  no phase change or evaporation. Never double-count transfers in series.
  Pump state alone is not a flow measurement. No well level becomes a pipe depth.

## Inputs

Optional --observations PATH reads a JSON list. Example for parser testing only

    [{"asset":"branch-b","field":"soil_c","depth_m":1,"unit":"degC",
      "utc":"2026-01-01T00:00:00Z","source":"unit test","locator":"case 1",
      "class":"synthetic","datum":"local ground","quality":"valid",
      "value":0,"uncertainty":null}]

Units and available signals are in engineering.UNITS. Temperature is Celsius,
pressure is local absolute in Pa. Record the pressure reference, instrument
location, measurement basis and vertical datum in the datum and locator fields.
Layer observations require positive-down depth in metres. Uncertainty is in
the same unit as the value. Unknown uncertainty is null. Use null and missing
for an unknown value. No interpolation. Each batch is an inventory only.
Signals can be stale, synthetic or for different times. No batch constitutes
permission to forecast. A trap's pump discharge field is a request for evidence,
not proof of a pump. Verify equipment type before adding a reading.
Keep all real input files outside Git. The optional --reference PATH accepts
an external dated link inventory. Its checks cover format and duplicate links,
not geographical accuracy. It cannot modify the physical graph.

## Integration limits

The supplied V1 fixture has a shared blower, one interior drain and no surveyed
terminal outlets. Coverage flags do not prove complete drainage. Obtain terminal
elevations, pump dependencies, curves and as-built surveys. Independently verify
all references and use the team's review process. No approval or deployment here.
