# WinterGuard • Member 1 operational configuration v1

Run from repository root with Python 3.11+ using the standard library.

    python tools/check.py
    python -m physics.network.operations

## Preserve after context compaction

Ordinary monitoring is the primary workflow. A recorded extreme episode alone
allows a separate advisory scenario. Clearing it stops eligibility and keeps
unresolved cases open. Never use hidden simulated state as sensor evidence.
This local acceptance harness cannot authenticate, dispatch, forecast or close
an incident. Do not use it to operate equipment or authorize field access.

## How the ten files fit together

- sectors and departments define the synthetic organization.
- asset_registry links the nine existing facility assets to one lead sector
  and affected sectors. Compare pipe ownership against facility v1.
- sensor_registry maps each replay channel to one asset and measurement.
  The five original mappings remain intact. Extra channels are demo fixtures,
  not an extension of the observation v1 wire format. Assets without channels
  are topology or destination records, not instrumented equipment.
- monitoring_rules gives units and responsible departments. Site limits are null.
  Changes and rates are logged per sensor. A change alone proves no fault.
  A missing value opens a quality case. A scripted alarm is an explicit test
  input. Never accept the fixture alarm flag from an MQTT client.
- operator_roles is a fixed one-shift test roster, not a list of credentials.
  alert_routing sends local copies to affected sectors. Only the primary owner
  can acknowledge. An unassigned slot falls back to demo-duty.
- weather_events and scenario_registry gate the simulated pump-loss scenario.
  Only the duty role can declare or clear a synthetic event. A scenario has
  no forecast attached. The local demo has no historical measurements.
- recovery_rules lists four required pipe readings. The demo uses synchronized
  timestamps and explicit simulated evidence predicates, with no real hold,
  safety or freshness limits. An invalid or missing related reading blocks
  readiness. New evidence invalidates readiness. Non-pipe cases stay open
  until appropriate procedures exist. No automatic or manual close API here.

## Handoff

Member 2 can consume geometry independently. Never feed forecasts into the
observation stream. Member 3 must authenticate each login, resolve the active
shift and role server-side, enforce asset and action authorization and bind
devices to topics. Implement durable deduplication, shift-change routing,
audit, timeout escalation, real delivery, inspection and transactional human
sign-off separately. Replace fixture flags with approved site rules and
fresh time-series validation. This harness uses sensor plus timestamp within
one replay. Production v1 deduplication follows contracts/README.md.
Member 4 can prototype distinct owner and affected-sector views using the
captured outbox and incidents. Label simulated data and missing readings.
Never display an eligibility flag as a computed prediction.

No external packages, network or AWS resources. Existing facility, shared
contracts and security policies remain unchanged. Review the patch before
committing. With no subsequent edits, git apply -R --check followed by
git apply -R on the same patch undoes an unstaged application.
