# Facility v1 • Member 1 draft for Member 2

Run from the project root with Python 3.11 or later.

    python -m physics.network.facility
    python tools/check.py

## Read-only handoff

    from physics.network.facility import load, validate
    facility = load()
    report = validate(facility)
    for pipe in facility["pipes"]:
        asset = pipe["id"]
        shape = report["geometry"][asset]
        missing = report["missing_properties"][asset]
        print(asset, pipe["exposure"], shape["length_m"], missing)

Each pipe is a constant-diameter circular cylinder along straight profile reaches.
id_m and od_m mean internal and outside diameter in metres. profile_m pairs
horizontal distance along the route with invert elevation in a common local
datum, both in metres. Direction defines the sign of grade only. Grade is
rise/run. Length sums hypotenuses. Empty volume equals length times bore area.
Wall thickness is half the diameter difference. Low stations are strict interior
minima. Flat bottoms, vertical reaches and outlet hydraulics are outside v1.
Liquid area uses horizontal circular segment geometry. Never use one observed
depth times the entire length to estimate liquid inventory on a slope.

## Evidence and limits

Every number and connection in this fixture is an invented arithmetic test.
The symmetric dip exercises an interior minimum with equal endpoint elevations.
It is deliberately exaggerated. No surveyed data or staff records are included.
The two wells share a junction and blower. Branch B is a connectivity comparison,
not hydraulically independent. Blocking A leaves B connected. Pressure and
flow may still change. A drain link is a destination, not a pump simulation.
Sensor fields use the existing observation v1 names. Sector labels are synthetic
routing metadata only. Gauge pressure plus local atmospheric pressure gives
absolute pressure in pascals. Never supply a default atmosphere.

Engineering references for the design questions, not fixture dimensions

- [EPA ch. 7, header grades and settlement](https://www.epa.gov/sites/default/files/2020-03/documents/pdh_chapter7.pdf)
- [EPA ch. 8, operational effects of liquids](https://www.epa.gov/sites/default/files/2020-03/documents/pdh_chapter8.pdf)

## Before physical integration

Collect dated profile and diameter surveys, datum, exposure and drain destinations.
Obtain material conductivity in W/(m K), density in kg/m³, heat capacity in
J/(kg K) and buried crown cover in metres. Null means unknown. The missing
properties list checks only these fields. Member 2 can test the interface now.
For cooling tests separately specify documented or explicitly synthetic inlet
mass flow, temperature, composition, initial state, heat inputs and time-varying
air or soil conditions. Do not infer them from the parsing fixture.
No thermal forecast, blockage time or operational advice is available.
Review input provenance and units together before freezing this interface.
