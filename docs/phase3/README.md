# WinterGuard | Phase 3 handoff

**Offline engineering candidate. No pilot, field validation, deployment or product approval.** Phase 2 remains **CONDITIONALLY ACCEPTED — INDEPENDENT HUMAN ACCEPTANCE PENDING**. Its sealed workspaces and review evidence are not superseded.

Start with the [architecture](phase3-architecture.md). WinterGuard helps a gas-system operator and duty supervisor screen site observations, inspect abnormal conditions, and compare winter sensitivities. It does not control a valve, switch, pump or blower. Reported recovery is never an instruction to close a case.

**Try locally:** use CPython 3.12.6, Git and the same time-zone data as Phase 2. From a clean shell without a different Python path:

```powershell
# Run from the repository root
$env:GIT_OPTIONAL_LOCKS = '0'
$env:PYTHONDONTWRITEBYTECODE = '1'
$env:PYTHONUTF8 = '1'
python --version
python tools/check.py
python -m unittest discover -s tests -v
python -m unittest discover -s tests -p 'test_phase3*.py' -v
python -m backend.demo
python -m backend.phase3.demo
```

The first demo uses the existing reference facility and separately labelled simulation. The second uses only a disposable in-memory LAB instance and fixed demonstration clock. Expect `READY_FOR_REVIEW`, not a field action. No secrets, cloud access, real personnel, external broker or newly installed packages are required. For a new machine confirm access to the IANA timezone database before checking the inherited tests. The frontend remains separate.

## Navigation

2. [phase3 architecture](phase3-architecture.md) — `docs/phase3/phase3-architecture.md`
3. [phase3a data ingestion](phase3a-data-ingestion.md) — `docs/phase3/phase3a-data-ingestion.md`
4. [phase3b facility digital twin](phase3b-facility-digital-twin.md) — `docs/phase3/phase3b-facility-digital-twin.md`
5. [phase3c physics calibration](phase3c-physics-calibration.md) — `docs/phase3/phase3c-physics-calibration.md`
6. [phase3d operational intelligence](phase3d-operational-intelligence.md) — `docs/phase3/phase3d-operational-intelligence.md`
7. [phase3e field validation](phase3e-field-validation.md) — `docs/phase3/phase3e-field-validation.md`
8. [measurement and unit registry](measurement-and-unit-registry.md) — `docs/phase3/measurement-and-unit-registry.md`
9. [data provenance and quality](data-provenance-and-quality.md) — `docs/phase3/data-provenance-and-quality.md`
10. [asset topology specification](asset-topology-specification.md) — `docs/phase3/asset-topology-specification.md`
11. [calibration and validation methodology](calibration-and-validation-methodology.md) — `docs/phase3/calibration-and-validation-methodology.md`
12. [risk and intervention framework](risk-and-intervention-framework.md) — `docs/phase3/risk-and-intervention-framework.md`
13. [API contracts](API-contracts.md) — `docs/phase3/API-contracts.md`
14. [security and reliability](security-and-reliability.md) — `docs/phase3/security-and-reliability.md`
15. [field data requirements](field-data-requirements.md) — `docs/phase3/field-data-requirements.md`
16. [pilot readiness assessment](pilot-readiness-assessment.md) — `docs/phase3/pilot-readiness-assessment.md`
17. [remaining risks and limitations](remaining-risks-and-limitations.md) — `docs/phase3/remaining-risks-and-limitations.md`

See the [integrated backend handoff](../frontend-handoff.md). Historical execution records are not part of this checkout.
