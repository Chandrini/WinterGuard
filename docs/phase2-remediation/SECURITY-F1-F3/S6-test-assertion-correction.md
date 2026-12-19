# S6 — Whole-stream diagnostic test

**Status: RESOLVED** (local Phase 2 scope only).

## Original problem and root cause
The line 124 assertion tested membership of a constant in a tuple containing itself. It could not establish that the reported mass ledger was in tolerance.

## Change and rationale
Replace just that assertion with a check of the reported maximum gas residual in kg/s against its reported tolerance. The maximum includes global, dry-junction and whole-stream residuals. Keep the separate failed_checks assertion and independent ledger unchanged. A test-only replacement of one returned diagnostic doubles the tolerance as residual while retaining empty failure flags. Running the original method must now raise the specific comparison assertion.

## Implementation and contract files
- `tests/test_phase2_remediation_physics.py`
- `tests/test_security_remediation.py`

`tests/test_phase2_remediation_physics.py:116–126` test_single_branch_multiple_branches_and_repeated_condensation; unchanged physics/network/coupled.py, gas_mass_res calculation.

## Regression evidence
- `tests/test_security_remediation.py:364–380` test_original_assertion_detects_excess_residual_with_empty_failure_flags

All listed methods passed on CPython 3.12.6. The dedicated security suite passed 23/23; both full runs passed 214/214. See evidence/run.json, final command stdout/stderr and file manifests. These are local regression checks, not deployment certification.

## Limits
The maximum covers more than the stream term. The independent ledger still checks branch and system mass. No physical tolerance or scenario changed.
