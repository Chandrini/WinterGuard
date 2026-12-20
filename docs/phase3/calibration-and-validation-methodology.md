# Calibration and validation methodology

## Observation pairs

Align only like-for-like SI channels, current revisions and a common dataset, facility and asset. Enforce the declared time tolerance; never fill gaps. The empirical friction fit assumes a fixed regime with positive dry actual volumetric flow \(Q_i\) and friction-only loss \(y_i\) in pascals. It is a conditional engineering approximation, not a replacement for Darcy–Weisbach or the gas solver. A loss coefficient, not a physical constant, is estimated by origin-constrained least squares:

\[
\widehat K=\frac{\sum Q_i^2y_i}{\sum Q_i^4},\quad \hat y_i=\widehat K Q_i^2,\quad e_i=\hat y_i-y_i,
\quad s_K=\sqrt{\frac{\sum e_i^2}{(n-1)\sum Q_i^4}}.
\]

The standard error is meaningful only conditional on exact input flow and independent equal-variance errors. It is not a field confidence band. `predict` rejects extrapolation and mismatched regime or basis. No machine learning or automatic parameter activation. Report \(\mathrm{MAE}=n^{-1}\sum|e_i|\), \(\mathrm{RMSE}=\sqrt{n^{-1}\sum e_i^2}\), bias \(n^{-1}\sum e_i\), maximum absolute error, median, sorted distribution and timestamped errors. No pairs means UNAVAILABLE. Enforce a later, disjoint holdout. Verify independence, uncertainty and model suitability separately.

## Closed-pool component check

A measured, positive retained liquid mass, measured ice inventory (including measured zero), measured liquid temperature and wall temperature must agree in time. The selected set must provide `pool_ua` (W/K), `retained_capacity` (kg), `minimum_wall`, `maximum_wall` (K). Use a documented conservative mass capacity valid for both phases and the full temperature interval; geometry and density expansion are not inferred. Cold/thaw require explicit `cold_wall` or `warm_wall` (K) in the envelope. These are hypothetical imposed wall boundaries, not site weather predictions. The calibration of conductance, pure-water assumption and constant wetted area must be independently supported before use. Positive liquid and coexisting ice require melting-point equilibrium; supercooled water and dry all-ice startup are not represented.

With ice at melting as zero enthalpy, \(T_m=273.15\,\mathrm{K}\), \(L_f=334000\,\mathrm{J/kg}\), \(c_p=4184\,\mathrm{J/(kg\,K)}\) per `physics/thermal/model.py`, the start and implicit update are:

\[
h_l=L_f+c_p(T_l-T_m),\quad H_0=m_l h_l,\quad H'_0=H_0-m_{out}h_l,
\quad H_{j+1}-H_j=UA\,\Delta t\,(T_w-T_{j+1}).
\]

The existing piecewise enthalpy solver partitions liquid and ice. Retain only trials satisfying the inherited scale-aware water and energy policies, checking remaining plus removed mass and stored plus removed energy against initial inventory plus cumulative wall heat. No solver tolerances changed. `refinement` compares equal horizons at 30, 60 and 120 seconds and explicitly declines unmatched horizons. A comparison is not proof of convergence. The plateau test independently checks the latent mass from 12 kJ removed at fixed melting temperature; a deliberately incorrect solver result must fail.

## Independent-of-this-change regression replay

The 14 inherited hypothetical weather cases, each 20 steps, all converged with radiation and moving film enabled. Executions 26–27 matched their prior recorded output bytes. Maximum magnitudes over 280 steps: system energy \(3.2188836485\times10^{-8}\,\mathrm{J}\), water \(9.7144514655\times10^{-17}\,\mathrm{kg}\), stream \(1.4210160826\times10^{-13}\,\mathrm{kg/s}\), cumulative stored-minus-ledger \(1.6391277313\times10^{-7}\,\mathrm{J}\). One step reached iteration 25 (276 K, 0.95 inlet RH, zero-based step 18) and passed the existing round-off and conservation gates. At 1200 seconds the 30/60/120 second branch ice inventories were 0.2425526742, 0.2423831712 and 0.2420533467 kg. No claim of independent experimental verification.

Source/tests: `backend/phase3/calibration.py`, `backend/phase3/forecast.py`, `physics/network/coupled.py:35:63`, `tests/test_phase3c_calibration.py`, `tests/test_eng01_convergence.py`, `tests/test_eng02_05.py`. See `docs/phase3/evidence/run.json`, records 18–28.
