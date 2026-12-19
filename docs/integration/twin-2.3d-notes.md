# Digital twin 2.3D: conventions, evidence and limitations

## 1. Coordinates and datum (unchanged from 2.3B, documented only)

* Engineering: horizontal station x and ordinate y in metres from `physics/network/facility.synthetic.json`
  (`profile_m`). Branch A knots x = 0, 4, 8 m, y = 1, 0, 1 m. Developed low point s = √17 = 4.123 m.
  121 uniform cells, centres at (i + ½)·Δs. Cell 61 (index 60) is the low point.
* Datum: profile ordinates are used as authored. Whether they are invert or centreline is **unresolved**
  (Vector gate 1). No radius offset is added or removed.
* Display: Three.js Y-up metres, exploded routes for visibility (`site.ts`, `layout.ts`). Display OD is
  enlarged; physical ID 200 mm / OD 220 mm stay in the solver.
* 2.3C.1 GLBs: local +X axial, rotated once onto the display tangent. The service flange is scaled
  uniformly to the displayed OD and placed only at the existing procedural flange seats (segment
  midpoints), in close inspection only. The neck collar sits 0.265 m below the `trap-a` origin with
  +X onto +Y, per the manifest. Both are **illustrative**, not surveyed equipment. The fusion seam is not
  placed (no documented joint).

## 2. The Severe minute-180 "109 %" value

* Quantity: local inventory volume (iceKg/ρice + waterKg/ρwater) / Δs, divided by bore area.
  Severe restriction (feed 0.0026 kg/s), minute 180, cell 61: **1.0906** (109.06 %).
* Meaning: the solver keeps mass (conservation holds) but the cell holds more ice + water than its bore
  volume. `hydraulics()` clamps open area to 0, fraction to 1 and flow to 0. The geometry is therefore
  saturated; the extra 9 % has no physical place in a rigid pipe.
* Twin behaviour: the raw ratio is shown for diagnostics, the cell is marked "Inventory conflict", no
  cross-section geometry and no passage are drawn. The solver is unchanged.
* The landfill twin's Cold snap run peaks at 61.0 % (cell 61, minute 180) and never conflicts.

## 3. Novelty presets: what is shown

| Preset | Evidence | Shown | Not shown |
|---|---|---|---|
| Adaptive automation | COMPUTED | Scheduled heater + drainage response from the existing solver | Adaptive re-selection or feedback when an intervention fails |
| Fault-tolerant conservative heating | ILLUSTRATIVE | Missing data override: every reading Unavailable, nothing substituted | Conservative heating decision under sensor loss |
| Shutdown-induced freeze cascade | ILLUSTRATIVE | Flow set to zero by override | Thermal re-simulation after shutdown; spread across the network |
| False recovery detection | COMPUTED | At 240 min the four recovery signals (flow 99.7 %, low-point wall 6 °C, pressure, pool 0 mm) pass while the simulated inventory still holds 0.167 kg ice at cell 59 | Gas-composition (CH₄) check; any real sensor data |

No preset uses REPLAYED evidence: the twin has no replayed field data. Thresholds (flow ≥ 95 % of
pre-event, wall > 0.5 °C, pool < 1 mm, ice < 1e-6 kg) are display assumptions, not calibrated. The
residual ice is model state, not a measurable signal.

## 4. Known limitations

* Detailed view is still a straightened local window; the sloped 3D cutaway is deferred (P1).
* No physical sensor coordinates: the marker rail is a DOM list, not 3D pins (gate 4).
* Software-GL browser tests only; hardware performance is not measured (gate 8).
* Four-well preview unchanged (gate 7).

## 5. Renderer switch

* Default: enhanced 2.3D renderer (2.3C.1 hardware in close inspection, cross-section, marker rail, storyline).
* `?twin=legacy` (or the `renderer="legacy"` prop) restores the verified 2.3B renderer with no 2.3C.1 hardware.
* Patch 5 alone flips the default. Reverting only patch 5 returns to opt-in via `?twin=enhanced`.
