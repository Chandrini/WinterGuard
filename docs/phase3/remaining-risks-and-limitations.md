# Open risks and decisions

| Decision owner | Open item | Default until resolved |
|---|---|---|
| Phase 2 owner | Two independent human reviews and formal disposition are still absent. | Phase 2 remains conditional; this branch is not acceptance. |
| Operator | No verified live feed, sector roster, alarm bands, hold duration, escalation schedule or authorization. | LAB only, outbox capture, no physical or live operator decisions. |
| Survey / engineering | No complete site topology, gas evidence, flow reference or certified thermal/liquid data. | Field hydraulic/thermal coupling and network predictions unavailable. Cycle reporting is not hydraulic validation. |
| Physics reviewer | Closed well-mixed pool, imposed constant wall, equilibrium water, fixed conductance and controlled removal do not model continuous inflow, ice chemistry, slugs or full field feedback. Pure ice startup is excluded from the component trial. | No field blockage time, heating, absolute risk reduction or cost claim. Preserve Phase 2 uncertainty limits. |
| Validation lead | The single empirical pressure-loss fit is regime specific. Event-time reconstruction uses current revisions; archive labels, independence and temporal representativeness are unverified. | No quantitative site accuracy claim or automatic calibration activation. |
| Security and IT | In-process issuer, client trust at gateway boundary, no persistent replay, crash recovery, protected external audit, deployed transport or workload validation. | Keep private and local. No deployment. |
| Integrator | Single-site/single-lead operations, host-triggered sweeps, serial solver work and local-only history. No GUI integration, background alarm delivery, storage migration or production gateway. | Verify consumer compatibility and independent safety review before broadening. |
| Independent reviewers | Subset schemas, authored fixtures and automated regression are not independent acceptance or proof of exhaustiveness. | Review direct code, repeat tests, demand complete site and approval records. |

**Remediation boundary:** if a blocker is found, preserve the evaluated candidate and evidence and create a separate authorized development cycle. Avoid modifying the prior review snapshots. No migration or cloud rollback is needed for this offline exercise: stop the local process, preserve review artifacts and use the untouched Phase 2 source copy if necessary. Stopping an in-memory server loses live local records. Neither original acceptance nor earlier unsuccessful executions have been replaced.
