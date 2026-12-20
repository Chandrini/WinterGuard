# Defensive control review

Scope: local service code paths, negative controls and synthetic loopback checks for the reported issues, not an independent penetration test. All file paths below are relative to this isolated root. See individual findings for source locations and exact regression methods.

| Boundary | Control checked | Evidence |
|---|---|---|
| Session and actor | Server-held identity, expiry, revocation, generic denial, bounded failure history; successful and rejected issuance are separate | Authentication class and existing ObservationAuthorizationTests |
| Sector and ownership | Current roster, duty, no action on vacancy; action requires authorized owner; reassignment restarts acknowledgement; no close action | Transport and existing ReassignmentTests |
| Ingest and review | Synthetic v1 fields, chronology and missing markers, duplicate conflicts, newer evidence resets readiness; state/audit atomic | Transactions, ResponseContracts, existing AuditFreshnessRateAndEndpointTests |
| Forecast | Duty and weather checks, simulation lock through commit, per-subject attempt rate, authorization at cache and commit, failed runs not saved | Transactions and ENG-02–05 EvidenceTests |
| Request and response | Resource limits before domain mutation; body preflight, JSON method errors, generic failures, no server banner or access logs | Transport, ResponseContracts, API.md in contracts/api/v1 |
| Persistence | Under store lock, rows replaced and indexes checkpointed, atomic event append, separate bounded denial history | Transactions and Authentication; business and security chain probes in evidence |

The exact audit expectations include one event per accepted transition, no event on replay or rejected write, explicitly separate denial events and failed-physics diagnostics, plus bounded review invalidation records when applicable. Simulation attempt counters are deliberately not refunded. This review does not extend the analytical review to human sign-off.
