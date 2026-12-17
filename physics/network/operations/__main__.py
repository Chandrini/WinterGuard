"""Run with python -m physics.network.operations from the repository root."""
from . import Demo


def run():
    d = Demo()
    times = [f'2026-01-01T00:0{i}:00Z' for i in range(6)]
    print('SYNTHETIC | local outbox only | no physical forecast')
    print('Ordinary shift | twin OFF')
    d.ingest('header-pressure_gauge_pa', times[0], -300)
    key = d.ingest('header-pressure_gauge_pa', times[1], -180, simulated_alarm=True)
    print('Header gauge pressure change:', d.history[-1]['delta'], 'Pa in 60 s')
    print('Lead:', d.incidents[key]['owner'], '| recipients:', *d.outbox[-1]['recipients'])
    d.acknowledge(key, 'demo-gas-A')
    d.ingest('branch-b-wall_c', times[1], None)
    print('Missing wall reading:', *d.outbox[-1]['recipients'])
    d.weather('demo-duty', 'storm-1', 'declare', times[2])
    print('Extreme event | scenario eligible:', d.scenario('winter_pump_loss'))
    d.ingest('trap-a-pump_running', times[2], False, simulated_alarm=True)
    print('Pump fault:', *d.outbox[-1]['recipients'])
    d.weather('demo-duty', 'storm-1', 'clear', times[3])
    print('Weather cleared | twin OFF | header:', d.incidents[key]['state'])
    for field, value in [('wall_c', 1), ('pressure_gauge_pa', -300),
                         ('dry_flow_actual_m3h', 60), ('pool_depth_m', 0.02)]:
        d.ingest('header-'+field, times[4], value)
    d.review(key, 'demo-gas-A', 'demo-inspection-1', times[4],
             safe=True, stable=True, fresh=True, consistent=True)
    print('Simulated evidence accepted:', d.incidents[key]['state'])
    print('Human sign-off pending. Cases closed: 0')


if __name__ == '__main__':
    run()
