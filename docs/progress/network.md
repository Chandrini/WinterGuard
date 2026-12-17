# network progress

Owner and backup to assign. Append one entry per milestone.

- Date, issue, branch and commit
- Contract consumed and produced
- Files changed and reason
- Tests actually run, evidence and failures
- Risks, decisions, blockers and next reproducible action

## 2026-12-17 • Member 1 • proposed facility v1

- Target feature/phase1-virtual-facility. Issue, review and commit pending.
- Added physics/network geometry, loader, synthetic fixture and handoff plus tests/test_facility.py. Reuses observation v1 names unchanged.
- Offline draft with Python 3.12.16. All 16 starter and facility tests passed. Module run found the designed low point. No deployment.
- Next check the fixture with Member 2, record sources and obtain missing boundaries. No measured site reconstruction or physical forecast. Reverse the unmodified patch to roll back.

## 2026-12-17 • Member 1 • proposed Phase 1B

- New physics/network/engineering.py and ENGINEERING.md plus tests/test_engineering.py.
  Consumes facility v1 without editing it. External research files stay outside Git.
- Python 3.12.16 offline, 29 tests passed including the 16 previous tests.
  Tested material units, flux signs, water balances, source fields and routing.
- No deployment or costs. Confirm the interface with Member 2. Missing surveys,
  winter curves and synchronised observations block physical forecasts.
  Review and commit pending. Reverse the unchanged patch to undo locally.
