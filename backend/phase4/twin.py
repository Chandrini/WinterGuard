"""Frozen as-known observations, evidence gates and managed runs of inherited solvers."""
from types import SimpleNamespace
from simulation.engine import LabExperiment
from uuid import uuid4

from backend.limits import encoded_size
from backend.store import to_json_safe, utc_text
from backend.phase3.forecast import component, regression_scenario, FORCINGS
from backend.phase3.model import digest, identifier, moment
from backend.phase3.incidents import require
from backend.phase3.monitoring import assess, signals
from backend.phase3.topology import fixture_graph
from .diagnostics import as_known, channel_rows
from .events import emit
from .advisory import evaluate


def view(store, snap):
    # Keep decisions insulated from measurements arriving during computation or replay.
    return SimpleNamespace(site=store.site, graph=store.graph, sensors=snap['sensors'],
                           diagnostic_hold=lambda sid, now: sid in snap['holds'])


def capture(store, target, at):
    network = target == 'network'
    require(network or target in store.graph.targets, 403, 'UNAVAILABLE_RESOURCE')
    timestamp = utc_text(at)
    assets = sorted(store.graph.targets) if network else [target]
    require(len(assets) <= 128, 422, 'SCOPE_TOO_LARGE')
    sensors = {sid:s for sid, s in store.sensors.items() if s.asset in assets
               and (sid not in store.virtual or store.virtual[sid]['registered'] <= timestamp)}
    require(len(sensors) <= 128, 422, 'SCOPE_TOO_LARGE')
    by_slot = {}
    for r in store.observations.values():
        if r.stream == 'live' and r.sensor in sensors and r.ingested_at <= timestamp:
            by_slot[r.sensor, r.observed_at] = r
    groups = {sid:[] for sid in sensors}
    for row in by_slot.values():
        groups[row.sensor].append(row)
    previous = {d['sensor']:d for d in store.diagnostic_history.values()
                if d['sensor'] in sensors and d['at'] <= timestamp}
    recent, diag = {}, {}
    for sid, samples in groups.items():
        rows = channel_rows(sorted(samples, key=lambda r:r.observed_at))
        if rows:
            recent[sid] = rows[-1]
        diag[sid] = as_known(store, sid, at, rows, previous.get(sid, {}))
    holds = [sid for sid in sensors if diag[sid]['status'] != 'HEALTHY']
    snap = dict(target=target, facility=store.site.id, scope=store.site.scope, at=timestamp,
                config=store.binding, sensors=sensors, observations=recent, diagnostics=diag, holds=holds,
                generated={r.id:store.generated[r.id] for r in recent.values() if r.id in store.generated},
                topology=store.graph.inspect(), operating={},
                network_binding=('SEPARATE_REGRESSION_NETWORK' if store.site.scope == 'LAB'
                                 and store.graph == fixture_graph(store) else 'UNAVAILABLE'),
                parameter_versions=[to_json_safe(p) for p in store.parameters if p.asset in assets],
                limitation='As known by UTC second. No inferred site boundary, pipeline or missing reading.')
    frozen = view(store, snap)
    for key in assets:
        rows = [r for r in recent.values() if r.asset == key]
        summary = assess(frozen, key, at, history=rows)
        snap['operating'][key] = dict(asset=to_json_safe(store.graph.targets[key]), assessment=summary)
    snap['id'] = digest(to_json_safe(snap))
    return snap


def checkpoint(store, target, now):
    state = capture(store, target, now)
    require(len(store.snapshots) < 128 or state['id'] in store.snapshots, 507, 'SNAPSHOT_CAPACITY')
    require(encoded_size(to_json_safe(state)) <= 524288, 507, 'SNAPSHOT_CAPACITY')
    store.snapshots[state['id']] = state
    return state['id']


def _trace(result):
    def sequence(steps, mask):
        series = []
        for step in steps:
            state = step.state
            wall = dict(state.thermal.pipe_wall_temp_k)
            for asset, channel in mask:
                if channel == 'wall_c':
                    wall[asset] = None
            diag = step.conservation_diagnostics
            series.append(to_json_safe(dict(time_s=state.time_s, iterations=step.iterations,
                converged=step.converged, gas_converged=state.gas.converged,
                hydraulic_iterations=state.gas.iterations, wall_k=wall, gas_out_k=state.thermal.pipe_gas_out_k,
                pressure_absolute_pa=state.gas.node_pressures_pa, flow_kg_s=state.gas.edge_mass_flows_kg_s,
                condensed_kg=state.condensate.pipe_condensed_kg, liquid_kg=state.freezing.liquid_mass_kg,
                retained_ice_kg=state.freezing.ice_mass_kg, effective_area_m2=state.freezing.effective_flow_area_m2,
                drain_kg=state.condensate.drain_mass_kg, energy_loss_j=state.cumulative_energy_loss_j,
                conservation=dict(passed=diag.passed, gas_kg_s=diag.gas_mass_residual_kg_s,
                                   water_kg=diag.system_mass_residual_kg, energy_j=diag.system_energy_residual_j,
                                   water_limit_kg=diag.system_mass_tolerance_kg, energy_limit_j=diag.system_energy_tolerance_j,
                                   gas_limit_kg_s=diag.gas_mass_tolerance_kg_s))))
        return series
    return dict(baseline=sequence(result.baseline_steps, ()), trial=sequence(result.disrupted_steps, result.masked_measurements))


def physics(api, run):
    s = api.store
    snap = s.snapshots[run['snapshot']]
    frozen = view(s, snap)
    at = moment(snap['at'])
    target = snap['target']
    c = run['configuration']
    dt, steps = c['dt_s'], c['steps']
    if target == 'network':
        if s.site.scope != 'LAB' or s.graph != fixture_graph(s) or s.site.id != s.synthetic.facility_id:
            return dict(status='UNAVAILABLE', reason='no surveyed and supported network engine binding',
                        topology=snap['topology']['state'])
        pressures = {}
        inputs = []
        for node in s.synthetic.raw_facility['nodes']:
            key = node['id']
            if any(sensor.asset == key and sensor.kind == 'atmosphere' for sensor in snap['sensors'].values()):
                rows = [r for r in snap['observations'].values() if r.asset == key]
                valid = signals(frozen, key, at, history=rows)[2]
                if 'atmosphere' not in valid:
                    return dict(status='UNAVAILABLE', reason='registered station pressure unavailable', asset=key)
                pressures[key] = valid['atmosphere'].value
                inputs.append(valid['atmosphere'].id)
        result = regression_scenario(s, c['scenario'], dt, steps, station_pressures=pressures or None, trace=_trace)
        result.update(inputs=inputs, station_pressures_pa=pressures,
                      input_evidence=[to_json_safe(row) for row in snap['observations'].values() if row.id in inputs],
                      fixture_hash=digest(to_json_safe(s.synthetic.raw_facility)),
                      input_scope='Phase 2 LAB forcing; only registered node atmosphere is imported. '
                      'No fitted gas, thermal or hydraulic state substitution.',
                      unsupported=['field network projection', 'time to blockage'])
        return result
    rows = list(snap['observations'].values())
    parameters = api.parameters.get((target, c['parameter_version']))
    options = api.options.get(target, ())
    result = component(frozen, target, at, parameters, options, c['scenario'], dt, steps, rows=rows)
    result['unsupported'] = ['network pressures and flows', 'time to blockage']
    if result['status'] == 'SIMULATED':
        series = []
        for i in range(1, steps+1):
            sample = result if i == steps else component(frozen, target, at, parameters, (), c['scenario'], dt, i, rows=rows)
            if sample['status'] != 'SIMULATED':
                return dict(status='UNAVAILABLE', reason='component interval declined')
            series.append(dict(time_s=dt*i, trial=sample['result'], baseline=sample['baseline']))
        result['series'] = series
        for alt in result['alternatives']:
            delta = alt['ice_reduction_proxy_kg']
            alt['effect_on_modelled_ice'] = ('UNAVAILABLE' if delta is None else 'LESS' if delta > 0
                                            else 'MORE' if delta < 0 else 'UNCHANGED')
    return result


def active(store, weather, now):
    event = store.weather_episodes.get(weather)
    return bool(event and store.active_weather_id == weather and not event['end']
                and event['declared_by'] in store.site.members and moment(event['start']) <= now)


def summary(r):
    return {k:r[k] for k in ('id', 'version', 'state', 'snapshot', 'replay_of')}


def _archive_run(run):
    return run['configuration'].get('kind') == 'archive_experiment'


def _check_archive(api, run):
    adapter = api.archive_adapter
    require(adapter is not None and api.store.site.scope == 'ARCHIVE'
            and run['model'] == adapter.model, 409, 'ARCHIVE_UNAVAILABLE')
    try:
        adapter.verify(run['configuration'])
    except ValueError:
        require(False, 409, 'ARCHIVE_REVISION')


def create(api, actor, data, now, previous=None, *, archive=False):
    store = api.store
    require(len(store.runs) < 128, 507, 'RUN_CAPACITY')
    if previous:
        require(previous['state'] in ('COMPLETED', 'FAILED', 'INTERRUPTED', 'UNAVAILABLE'), 409, 'INVALID_STATE')
        config = previous['configuration']
        snap_id = previous['snapshot']
        archive = _archive_run(previous)
        if archive:
            _check_archive(api, previous)
    elif archive:
        config = api.archive_adapter.prepare(data)
        snap_id = checkpoint(store, config['target'], now)
    else:
        fields = {'target', 'initial', 'parameter_version', 'scenario', 'steps', 'dt_s', 'weather_id'}
        require(set(data) == fields|{'operation_id'} and all(identifier(data[k]) for k in fields-{'steps', 'dt_s'}))
        config = {k:data[k] for k in sorted(fields)}
        network = config['target'] == 'network'
        require(type(config['dt_s']) is int and config['dt_s'] in (30, 60, 120)
                and type(config['steps']) is int and 1 <= config['steps'] <= (10 if network else 40))
        if network:
            require(config['parameter_version'] == 'phase2-ENG01-05')
            if config['scenario'] == LabExperiment.SHUTDOWN.value:
                require(store.site.scope == 'LAB', 403, 'LAB_ONLY')
                require(config['steps'] >= 2)
            else:
                require(config['scenario'] in ('S0', 'S1', 'S2', 'S3', 'S4', 'S5'))
        else:
            require(config['scenario'] in FORCINGS)
        snap_id = config['initial']
        if snap_id == 'current':
            snap_id = checkpoint(store, config['target'], now)
        require(snap_id in store.snapshots and store.snapshots[snap_id]['target'] == config['target'], 422, 'INITIAL_STATE')
    require(active(store, config['weather_id'], now), 403, 'NO_EXTREME_WEATHER')
    run = dict(id=uuid4().hex, owner=actor.subject, version=1, state='PREPARED', created_at=utc_text(now),
               configuration=config, snapshot=snap_id, replay_of=previous['id'] if previous else None,
               model=api.archive_adapter.model if archive else
               'phase2-coupled-ENG01-05' if config['target'] == 'network' else 'phase2-enthalpy-component-v1',
               provenance='SIMULATED', scope=store.site.scope)
    store.runs[run['id']] = run
    emit(store, 'SIMULATION_CREATED', None, 'twin', summary(run))
    return summary(run)


def change(api, actor, run, action, data, now):
    store = api.store
    require(set(data) == {'operation_id', 'expected_version'} and type(data['expected_version']) is int)
    require(data['expected_version'] == run['version'], 409, 'STALE_VERSION')
    if action == 'replay':
        return create(api, actor, data, now, run)
    if action == 'start':
        require(run['state'] == 'PREPARED', 409, 'INVALID_STATE')
        require(not store.runner.locked(), 409, 'SIMULATION_RUNNING')
        require(active(store, run['configuration']['weather_id'], now), 403, 'NO_EXTREME_WEATHER')
        api._rate(actor, 'studies', now, api.max_simulations_per_window)
        if _archive_run(run):
            _check_archive(api, run)
        if not run['replay_of']:
            snap = store.snapshots[run['snapshot']]
            current = capture(store, snap['target'], now)
            require(snap['holds'] == current['holds'] and snap['observations'] == current['observations']
                    and snap['sensors'] == current['sensors'] and all(not r.stale(snap['sensors'][sid], now)
                    for sid, r in snap['observations'].items() if sid not in snap['holds']), 409, 'REFRESH_SNAPSHOT')
        changed = dict(run, state='RUNNING', started_at=utc_text(now), version=run['version']+1)
        kind = 'SIMULATION_STARTED'
    else:
        require(run['state'] in ('PREPARED', 'RUNNING'), 409, 'INVALID_STATE')
        changed = dict(run, state='CANCELLED', ended_at=utc_text(now), version=run['version']+1)
        kind = 'SIMULATION_CANCELLED'
    store.runs[run['id']] = changed
    emit(store, kind, None, 'twin', summary(changed))
    return summary(changed)


def execute(api, actor, key):
    """Claim has committed. Compute outside the writer; cancellation discards unpublished work."""
    store = api.store
    with store.lock:
        job = store.runs[key]
    try:
        result = api.archive_adapter.execute(job) if _archive_run(job) else physics(api, job)
        # Even an unavailable execution retains a link to the exact as-known inputs.
        result.update(snapshot=job['snapshot'], provenance='SIMULATED', model=job['model'])
        if encoded_size(result) > 524288:
            raise ValueError('report bound')
        state = 'COMPLETED' if result['status'] == 'SIMULATED' else 'UNAVAILABLE'
    except Exception:
        state, result = 'FAILED', dict(status='UNAVAILABLE', snapshot=job['snapshot'],
                                    provenance='SIMULATED', reason='solver execution or output check failed')
    with store.transaction(*store.maps):
        if store.runs[key]['state'] != 'RUNNING':
            return
        now = store.now()
        if (not active(store, job['configuration']['weather_id'], now) or not api._duty(actor)
                or store.sessions.check(actor) != 'ok'):
            state, result = 'FAILED', dict(status='UNAVAILABLE', snapshot=job['snapshot'],
                                        provenance='SIMULATED', reason='weather or authority changed')
        if state == 'FAILED' and _archive_run(job):
            # No publishable scientific result on a failed solve or lost authority.
            result['aggregate_status'] = 'FAILED'
        # Join on actual asset-scoped observation IDs, never proximity or the
        # scenario label. Analytical evidence must not mutate the incident.
        links = {}
        target = job['configuration']['target']
        if state == 'COMPLETED' and target != 'network' and not _archive_run(job):
            used = {r['id'] for r in result['inputs']}
            for case in store.cases.values():
                if case.asset_id != target:
                    continue
                opening = store.actions[case.incident_id, 1]['detail']
                shared = used.intersection(opening['inputs'])
                if shared:
                    links[case.incident_id] = sorted(shared)
        updated = dict(job, state=state, version=job['version']+1, ended_at=utc_text(now), case_links=links,
                       result=result, result_digest=digest(result))
        store.runs[key] = updated
        event = 'SIMULATION_COMPLETED' if state == 'COMPLETED' else 'SIMULATION_FAILED'
        emit(store, event, None, 'twin', summary(updated))
        store.audit(event, actor.subject, dict(id=key, state=state, hash=updated['result_digest'], links=digest(links)))


def compare(first, second):
    require(not (_archive_run(first) or _archive_run(second)), 409, 'INCOMPARABLE_RUNS')
    c, d = first['configuration'], second['configuration']
    require(first['state'] == second['state'] == 'COMPLETED' and first['snapshot'] == second['snapshot']
            and c['dt_s']*c['steps'] == d['dt_s']*d['steps'], 409, 'INCOMPARABLE_RUNS')
    a, b = first['result'], second['result']
    if c['target'] == 'network':
        left, right = a['series']['trial'][-1], b['series']['trial'][-1]
        left_ice, right_ice = sum(left['retained_ice_kg'].values()), sum(right['retained_ice_kg'].values())
    else:
        left, right = a['result'], b['result']
        left_ice, right_ice = left['ice_kg'], right['ice_kg']
    return dict(snapshot=first['snapshot'], before=first['id'], after=second['id'],
                configuration_changes={k:[c[k], d[k]] for k in c if c[k] != d[k]},
                baseline=left, trial=right, delta_ice_kg=right_ice-left_ice,
                effect='LESS_ICE' if right_ice < left_ice else 'MORE_ICE' if right_ice > left_ice else 'UNCHANGED',
                provenance='SIMULATED', uncertainty='Conditional on registered model and forcing; not an approval or safety claim.')


def interventions(run, store, now):
    """Show only counterfactuals actually evaluated by an inherited solver."""
    require(not _archive_run(run), 409, 'UNSUPPORTED_ANALYSIS')
    require(run['state'] == 'COMPLETED', 409, 'RUN_INCOMPLETE')
    result = run['result']
    root = dict(run=run['id'], snapshot=run['snapshot'], provenance='SIMULATED',
                configuration=run['configuration'], inputs=result['inputs'],
                limitations=result['limitations'], uncertainty=result['uncertainty'],
                human_approval_required=True, approval='NOT_GRANTED')
    original = store.snapshots[run['snapshot']]
    current = capture(store, original['target'], now)
    weather = active(store, run['configuration']['weather_id'], now)
    root.update(evaluate(run, original, current, weather, now))
    expired = bool(root['invalidation_reasons'])
    if run['configuration']['target'] == 'network':
        # Ranking is qualitative. Never present the intact branch as the result of a repair.
        return dict(root, baseline=result['series']['trial'][-1], options=[
            dict(option=(dict(o, feasible=False, withheld_reason='Expired: refresh inputs and replan.')
                         if expired else o), changed_inputs=None, comparison=None, effect='UNAVAILABLE',
                 reason='Phase 2 advisory only; no intervention-specific network solve.')
            for o in result['alternatives']['options']])
    options = []
    for option in result['alternatives']:
        after = option['comparison']
        changes = None
        if after is not None:
            changes = dict(removed_kg=after['removed_kg'], removed_enthalpy_j=after['removed_enthalpy_j'])
        options.append(dict(option=option['option'], changed_inputs=changes, comparison=after,
                            effect=option['effect_on_modelled_ice'], priority=None if expired else option['priority'],
                            ice_reduction_proxy_kg=option['ice_reduction_proxy_kg'],
                            reason=option['uncertainty']))
    return dict(root, baseline=result['result'], options=options)
