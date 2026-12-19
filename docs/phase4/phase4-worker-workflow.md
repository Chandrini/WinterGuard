# Inspection assignments and human decisions

**WinterGuard · Phase 4** &nbsp; / &nbsp; Backend candidate · local only · 19 December 2026

**The worker records evidence. The assigned operator makes a decision.** The demonstration scripts those distinct roles with local sessions. It is not an actual human decision, a safe-access permit, or an instruction to enter the field.

```mermaid
stateDiagram-v2
  [*] --> ASSIGNED: duty selects eligible worker
  ASSIGNED --> ACCEPTED: worker accepts
  ACCEPTED --> IN_PROGRESS: worker begins
  IN_PROGRESS --> SUBMITTED: signed-in worker and checks
  SUBMITTED --> UNDER_REVIEW: assigned case owner
  UNDER_REVIEW --> RETURNED: reason reference
  RETURNED --> IN_PROGRESS: new visit
  UNDER_REVIEW --> COMPLETED: review approval with valid evidence
  IN_PROGRESS --> ASSIGNED: authorized handover
  IN_PROGRESS --> SUPERSEDED: parent incident transferred
```

## Authority and evidence

- First acknowledge the open v2 case as its current human owner. Duty may then create one active task per case for a registered asset form and an eligible, different worker. The worker must have a current non-supervisory assignment for that sector and be a facility member. An optional due date must be future UTC. There is no promised dispatch or deadline enforcement.
- `expected_version` on task creation is the case version. On subsequent actions it is the current task version. Approval additionally requires `case_version`. The parent must remain ACKNOWLEDGED with the original case version. Duty can reassign nonterminal work with a reason; the former worker loses permission and the new assignee has to accept and begin. Escalation or reassignment of the parent supersedes active work. Prior submissions and transitions remain traceable.
- The template is supplied by the trusted configuration, not an arbitrary client form. The test pipe requires `access`, `instrument` and `drainage`. Submissions include observation time between the current visit start and server time, nonempty text up to 400 characters, explicit safety response, and exactly the checklist keys. Answers are `OK`, `ISSUE` or `NOT_OBSERVED`. An unsafe visit raises a separate alert and enqueues an escalation; it does not authorize work or completion.
- `GET tasks/{task}` supplies current asset-scoped observation IDs, sensor, kind, time, quality and provenance for an active assignment. A worker does not need the operator’s credentials. Up to 16 unique live IDs can be cited. IDs must refer to the task asset and not postdate inspection. The authenticated subject and server submission time are stored. Up to eight manual entries are normalized under the canonical unit/basis/domain rules and explicitly kept `UNVERIFIED_MANUAL`, `usable_for_physics=false`. They never replace sensor telemetry.
- `FIELD_NOTE` metadata must contain a reference, lowercase SHA-256 and exact UTF-8 byte length matching the note. `PHOTO` or `DOCUMENT` use reference and claimed metadata only; no upload or arbitrary file read, and the external bytes are not verified. The claimed size is 1–20,000,000 bytes. The full submission itself is separately digested. The owner may return a visit for additional evidence. The earlier reference is still available through authorized paginated history and the evidence endpoint. See `backend/phase4/work.py:41:118`.

## Recovery and closure

1. Under review, only the human case owner, distinct from the worker, can approve. The service requires current ownership, matching versions, the submitted metadata digest, the current assignee, all checklist answers `OK`, `safe=true`, a recent visit and references spanning the policy’s signal kinds. Unsupported or incomplete evidence does not progress.
2. Approval invokes the inherited inspection action. `backend/phase3/monitoring.py:138:183` independently requires current nominal assessment, a continuous valid suffix after case opening for every required registered channel, bounded gaps and synchronized readings without cross-signal conflicts. The LAB example requires pressure, dry flow, wall temperature and condensate level over 120 s, maximum 60 s gap, synchronization 5 s. Not site limits. Sensor recovery has its own independent counters.
3. Task COMPLETED is **not** case CLOSED. The inspection becomes INSPECTED. `propose` with a resolution reference moves it to READY_FOR_REVIEW. `confirm` requires the current owner’s separate `HUMAN_CONFIRM_CLOSURE` decision and affirmative `safe`. The server rechecks inspection freshness and the review evidence. No measurement, alarm timeout, solver or task alone can close a case. New evidence can invalidate an inspection/proposal and require a new task. See `backend/phase4/work.py:121:189`, `backend/phase3/incidents.py` and `backend/phase4/service.py:178:237`.
4. The no-shortcut review gate applies to assets that have a form configured in this instance. Other assets retain the original v2 inspection route and its human and recovery gates. The fixture configures the example branch, not every possible facility. Configure and review all required asset forms before expanding scope. v1 review remains a separate compatibility path.

**Evidence:** `tests/test_phase4_workers.py` checks role separation, reassignment, unauthorized closure, reference integrity, return and resubmission, unsafe access, revalidation and rollback. Command 10 found a status-order defect. The gate was moved after inherited authorization, not relaxed. Commands 11, 24 and 25–29 passed. Command 38 preserves the recorded action and inspection evidence. Actual independent human approvals remain absent.

---

[Run the local demonstration](phase4-demo-runbook.md). Historical execution records are local only.
