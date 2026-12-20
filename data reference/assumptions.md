# Engineering Parameters Missing & Simulation Assumptions — Hansville Landfill

## 1. Data Classification

- **REAL**: Directly measured or explicitly documented in the 2024 monitoring reports.
- **DERIVED**: Calculated from REAL measurements using documented calculations.
- **ASSUMED**: Engineering inputs introduced because the source reports do not provide the required parameter.
- **SIMULATED**: Outputs produced by WinterGuard's physics and scenario models.

These classifications must remain distinguishable throughout the application. An assumed or simulated value must never be presented as a real facility measurement.

## 2. Missing Engineering Parameters

The following parameters are not established by the available reference reports.

### 2.1 Pipe Geometry and Hydraulics
- Individual lengths of the 2-inch, 4-inch and 6-inch pipe segments.
- Pipe invert elevations, slopes and exact low-point locations.
- Pipe material, wall thickness and internal roughness.
- Burial depth, soil cover and insulation details.
- Exact pipe-to-well, trench, valve and header connectivity.

The approximately 3,200 ft horizontal collector trench length is a documented network-level value. It must not be interpreted as the length of each trench or the entire gas pipe network.

### 2.2 Well and Trench Construction
- Individual extraction well depths and screen intervals.
- Casing diameters and construction details.
- Wellhead valve settings.
- Flow measurements unavailable at R-2, R-9, R-13, TR-2, TR-3, TR-5 and TR-6.

Unavailable flow measurements must remain explicitly unavailable in the reference dataset. They must not be interpreted as zero flow.

### 2.3 Blower and Compound Specifications
- Blower manufacturer and model.
- Blower pressure-flow performance curves.
- Motor horsepower and operating speed.
- Variable-frequency drive settings.
- Biofilter pressure-drop characteristics.
- Moisture separator efficiency.
- Heat tracing and insulation details.

The available blower measurements establish reference operating observations, not a complete blower performance curve.

### 2.4 Thermodynamic and Environmental Parameters
- Ambient temperature, wind speed and barometric pressure at historical measurement times.
- Relative humidity and water-vapour saturation of landfill gas.
- Soil and refuse temperature profiles.
- Snow cover and local ground thermal conditions.
- Actual pipe-wall and condensate temperatures.

## 3. Simulation Assumptions

The following parameters may be introduced as configurable simulation inputs. They are not confirmed properties of Hansville Landfill.

### 3.1 Gas Moisture
A 100% relative-humidity condition may be used as a baseline modelling assumption for theoretical condensate calculations.

Alternative humidity levels should be available for sensitivity analysis.

### 3.2 Pipe Material and Roughness
HDPE may be selected as a configurable reference material for simulation experiments.

Example assumed properties:
- Thermal conductivity: approximately 0.45 W/(m·K).
- Absolute roughness: approximately 0.0015 mm.

These values must not be represented as verified facility specifications.

### 3.3 Pipe Geometry
Approximate planar distances may be estimated from the site map scale where suitable.

Every estimated dimension must be labelled as map-derived and assumed. Map scale alone does not establish pipe elevation, slope, buried depth or exact connectivity.

### 3.4 Unmetered Flow
The available blower inlet measurements and individual collection-point measurements are not necessarily synchronized.

Therefore:
- Do not automatically allocate the difference between blower inlet flow and measured collection-point flows to unmetered points.
- Preserve unavailable measurements as NOT_AVAILABLE in the reference dataset.
- If a scenario requires assumed flow values, introduce them explicitly as simulation inputs.
- Record the assumptions and uncertainty associated with those inputs.

### 3.5 Winter Weather
Historical weather observations from appropriate NOAA/NWS stations may be used as external environmental boundary conditions.

Weather data must retain its source, timestamp, station and units. Historical weather observations must remain separate from landfill sensor measurements.

## 4. Simulation and Validation Boundaries

- WinterGuard uses real reference measurements to establish a facility baseline.
- Missing engineering parameters are represented explicitly rather than silently fabricated.
- Scenario inputs are controlled and labelled as ASSUMED or SIMULATED.
- Simulation outputs are engineering estimates, not verified predictions of actual facility behaviour.
- Sensitivity analysis should be used where uncertain parameters materially influence results.
- Model outputs must not be described as field-validated without independent field evidence.

## 5. Reference Facility Limitation

The available reports support a partial engineering representation of Hansville Landfill's gas collection infrastructure.

They do not provide sufficient information for a complete surveyed reconstruction of the pipe network.

WinterGuard must communicate this limitation clearly while using documented measurements, explicit assumptions and physics-based scenarios to demonstrate winter operational intelligence.