# 3E | retrospective evaluation and pilot safety

**COMPLETE** for the local replay framework and safety checklist. **UNAVAILABLE** for a real pilot. The readiness report does not authorize operation.

## Replay protocol

Import an archived dataset under a non-live name and retain the original timestamps, calibration context and clock basis. Use duty `backtest` with one asset, explicit step size, parameter-set version and a separate reference event log or null labels. The replay uses the current revision of each point, ordered by observation time. It excludes later observations from each reconstruction but is **not** an as-known-at-the-time database: later corrections can revise earlier history. There is no interpolation, simulator truth or fabricated replacement. Historical replay never sends live alerts or declarations.

The study is bounded to 2–96 unique instants and 512 observations. Each eligible component state yields a one-step conditional prediction with wall temperature held, compared only with a single eligible ice-mass observation at the exact target time. Incomplete boundaries and unavailable targets are explicit. Multiple later records can use the same earlier inputs while within their freshness budgets. Overlap and temporal autocorrelation preclude treating these as independent field trials.

Name a sensor, a log reference, complete coverage and up to 32 time-ordered, nonoverlapping inclusive event intervals. Score WATCH **onsets of that sensor**, not unrelated alarms. First sampled onsets within intervals yield delays. Outside onsets are listed as false positives; labelled windows with observed points but no onset are misses. Windows with no eligible target sample are unscored. This onset convention is not a duration score; an alarm already active on entry may not retrigger. Null labels disable event scoring. Logged coverage is an attestation to check, not proof. The recorded LAB example has one delay of 60 seconds, one missed interval and one false positive by design (execution 28). It is not a measure of real-world sensitivity.

## Scenario matrix | LAB exercises, not field validation

| Challenge | Exercise | Field evidence |
|---|---|---|
| normal winter | S0 | UNAVAILABLE |
| extreme cold | S2 | UNAVAILABLE |
| high humidity | S1 saturated gas boundary | UNAVAILABLE |
| condensate accumulation | S1 | UNAVAILABLE |
| freezing | cold / S3 | UNAVAILABLE |
| hydraulic restriction | S3 | UNAVAILABLE |
| blower failure | S4 | UNAVAILABLE |
| sensor failure | S5 / sensor_loss | UNAVAILABLE |
| missing observations | freshness sweep | UNAVAILABLE |
| conflicting observations | quarantine and consistency | UNAVAILABLE |
| recovery and thawing | thaw and separate human hold workflow | UNAVAILABLE |

S1 is saturated **gas**, not a calibrated local-weather humidity forecast. Test controls include `tests/test_phase3e_pilot.py`, `tests/test_phase3d_operations.py` and inherited `tests/test_eng02_05.py`.

## Safety plan for an operator-controlled shadow exercise

1. **Before starting**: require named operator, shift supervisor and safety lead; written scope, data permissions, training, approved sensor list/limits, escalation roster and a tested fallback to existing procedures. Physically and logically separate read-only telemetry from control. No field work authorized here.
2. **During operation**: an operator checks timestamps, units, source, uncertainty and alternative causes against independent instrumentation. Acknowledge receipt separately from any intervention. Duty prioritizes alarms under existing rules. If accounts, communications or routing fail, use the site's manual escalation chain and retain records outside the app.
3. **Model/sensor/data failure**: identify affected channels, mark outputs unavailable or uncertain, suspend reliance on affected advice, retain unknowns, record outages, use independent monitoring and investigate calibration. Do not infer safe conditions from silence or a recovered sample.
4. **Unsafe access, bad advice or emergency**: stop using the advisory view. Keep the case open and escalate through approved site channels. An authorized person can override or reject the advice; record reasons and independent evidence. Emergency, gas safety and permit-to-work procedures take precedence. This is not a safety interlock or emergency alarm service.
5. **Rollback**: isolate the read-only feed, stop projections, preserve the evidence and job ledger before stopping a volatile process, reconcile sensor and action records, and return to existing manual operations. Do not restore a stale review as closed. Before resuming, independently verify identity, audit history, calibration, last accepted positions, outstanding cases and fresh readings; require supervisor approval.
6. **After**: archive key versions, incidents, rejected data, recommendations, operator decisions and discrepancies with approved access and retention controls. Review misses, delays and unwanted alerts before any expansion. No external audit retention or restore drill occurred here.

See `docs/phase3/field-data-requirements.md` and `docs/phase3/pilot-readiness-assessment.md`. Source `backend/phase3/pilot.py`.
