"""Explicit inventory, separate gas, drainage and instrumentation relationships."""
from collections import Counter
from dataclasses import dataclass
from math import isclose
from types import MappingProxyType

from backend.store import to_json_safe
from physics.network.partial import assess_capabilities, build_hansville_partial_facility
from .model import identifier, number

KINDS = frozenset(('well', 'collector', 'junction', 'blower', 'trap', 'sump', 'valve',
                   'monitor', 'discharge', 'treatment', 'tank', 'category', 'trench', 'liquid_outlet'))
PIPES = frozenset(('lateral', 'header', 'main'))
GAS_NODES = frozenset(('well', 'collector', 'trench', 'junction', 'blower', 'valve', 'discharge', 'treatment'))


@dataclass(frozen=True)
class Asset:
    id: str
    kind: str
    sector: str | None
    provenance: str
    source: str
    elevation_m: float | None = None
    status: str = 'ACTIVE'
    specification: str | None = None
    capacity_m3: float | None = None
    original_category: str | None = None


@dataclass(frozen=True)
class Link:
    id: str
    kind: str
    start: str | None
    end: str | None
    source: str
    directed: bool = False
    length_m: float | None = None  # developed, not horizontal
    diameter_m: float | None = None
    material: str | None = None
    roughness_m: float | None = None
    insulation_m: float | None = None
    burial_m: float | None = None
    rise_per_length: float | None = None
    status: str = 'ACTIVE'
    thermal_spec: str | None = None
    profile_ref: str | None = None
    sector: str | None = None
    provenance: str | None = None


@dataclass(frozen=True)
class Graph:
    facility: str
    assets: tuple[Asset, ...]
    links: tuple[Link, ...]
    datum: str | None = None

    def __post_init__(self):
        if (not identifier(self.facility) or type(self.assets) is not tuple or type(self.links) is not tuple
                or len(self.assets) > 512 or len(self.links) > 1024):
            raise ValueError('invalid or oversized graph')

    @property
    def index(self):
        return MappingProxyType({a.id: a for a in self.assets})

    @property
    def targets(self):
        # Instruments can bind to an entire pipe, not just point equipment.
        targets = dict(self.index)
        targets.update((link.id, link) for link in self.links if link.kind in PIPES)
        return MappingProxyType(targets)

    def potentially_connected(self, key):
        """Conservative incidence envelope, not a pressure, fault or transport solution."""
        targets = self.targets
        if key not in targets or targets[key].status != 'ACTIVE':
            return []
        adjacency = {name: set() for name, node in targets.items() if node.status == 'ACTIVE'}
        for link in self.links:
            if link.kind not in PIPES or not {link.id, link.start, link.end} <= adjacency.keys():
                continue
            for node in (link.start, link.end):
                adjacency[node].add(link.id)
                adjacency[link.id].add(node)
        seen, queue = {key}, [key]
        while queue:
            for neighbor in adjacency[queue.pop()] - seen:
                seen.add(neighbor)
                queue.append(neighbor)
        return sorted(seen - {key})

    def inspect(self):
        errors, gaps, cycles = [], [], []
        nodes = self.index
        ids = [x.id for x in (*self.assets, *self.links)]
        if len(ids) != len(set(ids)) or not all(map(identifier, ids)):
            errors.append('duplicate or invalid identifiers')
        if not self.datum:
            gaps.append('survey datum')
        active = {a.id for a in self.assets if a.kind in GAS_NODES and a.status == 'ACTIVE'}
        parents = {k: k for k in active}
        reverse = {k: set() for k in active}

        def find(item):
            while parents[item] != item:
                item = parents[item]
            return item

        for obj in (*self.assets, *self.links):
            if obj.status not in ('ACTIVE', 'CLOSED', 'DECOMMISSIONED') or not obj.source:
                errors.append(f'{obj.id}: status/source')
        for a in self.assets:
            if a.kind not in KINDS or a.provenance not in ('REAL', 'SIMULATED'):
                errors.append(f'{a.id}: type/provenance')
            if a.elevation_m is not None and not number(a.elevation_m):
                errors.append(f'{a.id}: elevation')
            if a.capacity_m3 is not None and (not number(a.capacity_m3) or a.capacity_m3 <= 0):
                errors.append(f'{a.id}: capacity')
            if a.status != 'ACTIVE':
                continue
            if a.id in active and a.elevation_m is None:
                gaps.append(f'{a.id}: elevation')
            if not a.sector:
                gaps.append(f'{a.id}: sector')
            if a.kind in ('valve', 'blower', 'discharge', 'trap', 'treatment') and not a.specification:
                gaps.append(f'{a.id}: equipment specification')
            if a.kind in ('tank', 'sump') and a.capacity_m3 is None:
                gaps.append(f'{a.id}: capacity')
        referenced_pipes = {e.id for e in self.links if e.kind in PIPES}
        for e in self.links:
            name = e.id + ': '
            if e.kind not in PIPES | {'drain', 'monitors'} or type(e.directed) is not bool:
                errors.append(name + 'link class or direction')
                continue
            if e.provenance not in ('SIMULATED', 'REAL'):
                errors.append(name + 'provenance')
            if e.kind in PIPES:
                if not e.sector:
                    gaps.append(name + 'sector')
                for field in ('length_m', 'diameter_m', 'roughness_m', 'insulation_m', 'burial_m', 'rise_per_length'):
                    v = getattr(e, field)
                    if v is None:
                        gaps.append(name + field)
                    elif (not number(v) or (field == 'rise_per_length' and abs(v) > 1)
                          or (field != 'rise_per_length' and v < 0) or (field in ('length_m', 'diameter_m') and v == 0)):
                        errors.append(name + field)
                if number(e.diameter_m) and number(e.roughness_m) and e.roughness_m >= e.diameter_m:
                    errors.append(name + 'roughness >= bore')
                for field in ('profile_ref', 'thermal_spec', 'material'):
                    if not getattr(e, field):
                        gaps.append(name + field)
            if e.start is None or e.end is None:
                gaps.append(name + 'endpoints')
                if any(k is not None and k not in nodes and k not in referenced_pipes for k in (e.start, e.end)):
                    errors.append(name + 'unknown reference')
                continue
            if e.start == e.end:
                errors.append(name + 'self link')
                continue
            if e.kind == 'monitors':
                if (not e.directed or e.start not in nodes or nodes[e.start].kind != 'monitor'
                        or e.end not in nodes and e.end not in referenced_pipes):
                    errors.append(name + 'instrument relationship')
                continue
            if e.kind == 'drain':
                if (not e.directed or (e.start not in referenced_pipes and
                        (e.start not in nodes or nodes[e.start].kind not in ('trap', 'sump')))
                        or e.end not in nodes or nodes[e.end].kind not in ('tank', 'trap', 'sump', 'liquid_outlet')):
                    errors.append(name + 'drain relationship')
                continue
            if not {e.start, e.end} <= nodes.keys() or any(nodes[i].kind not in GAS_NODES for i in (e.start, e.end)):
                errors.append(name + 'gas endpoints')
                continue
            a, b = nodes[e.start], nodes[e.end]
            if all(number(x) for x in (a.elevation_m, b.elevation_m, e.length_m)):
                rise = b.elevation_m - a.elevation_m
                if abs(rise) > e.length_m or (number(e.rise_per_length) and not isclose(
                        e.length_m * e.rise_per_length, rise, abs_tol=1e-6)):
                    errors.append(name + 'inconsistent elevation/length/slope')
            if e.status != 'ACTIVE':
                continue
            if not {e.start, e.end} <= active:
                errors.append(name + 'inactive endpoint')
                continue
            left, right = find(e.start), find(e.end)
            if left == right:
                cycles.append(e.id)
            parents[left] = right
            reverse[e.end].add(e.start)
            if not e.directed:
                reverse[e.start].add(e.end)
        groups = {}
        for key in sorted(active):
            groups.setdefault(find(key), []).append(key)
        accessible = {k for k in active if nodes[k].kind == 'blower'}
        queue = list(accessible)
        while queue:
            for neighbor in reverse[queue.pop()] - accessible:
                accessible.add(neighbor)
                queue.append(neighbor)
        if not referenced_pipes or len(groups) != 1 or not accessible:
            gaps.append('connected active gas network and pressure boundary')
        if not any(nodes[k].kind in ('well', 'collector', 'trench') for k in active):
            gaps.append('production boundary')
        unreachable = sorted(active - accessible)
        if unreachable:
            gaps.append('directional path to extraction')
        return dict(state='INVALID' if errors else 'INCOMPLETE' if gaps else 'COMPLETE',
                    errors=errors, missing=gaps, components=list(groups.values()),
                    cycle_edges=cycles, no_extraction_path=unreachable,
                    inventory=dict(Counter(a.kind for a in self.assets if a.status == 'ACTIVE')),
                    network_prediction='UNAVAILABLE')


HANSVILLE_TYPES = {
    'vertical_extraction_well': 'well', 'horizontal_trench_collector': 'collector',
    'horizontal_extraction_trench': 'trench', 'blower_station': 'blower',
    'gas_treatment_biofilter': 'treatment', 'condensate_storage_tank': 'tank',
    'condensate_sump': 'sump',
}


def hansville_graph(partial=None):
    site = partial or build_hansville_partial_facility()
    assets = tuple(Asset(x.asset_id, HANSVILLE_TYPES.get(x.asset_category, 'category'), None,
                         'REAL', f'{x.citation.source_report}:{x.citation.source_pdf_page}',
                         x.elevation_m_navd88.value, x.status, capacity_m3=x.capacity_m3.value,
                         original_category=x.asset_category) for x in site.dataset.inventory)
    return Graph(site.facility_id, assets, (), 'NAVD88')


def completeness(partial=None):
    site = partial or build_hansville_partial_facility()
    matrix = assess_capabilities(site)
    graph = hansville_graph(site)
    return dict(facility=site.facility_id, graph=graph.inspect(), inventory=to_json_safe(graph.assets),
                points=len(site.monitoring_points), provenance='REAL', inferred_edges=0,
                capabilities={k: dict(status=v.status.value, missing=list(v.missing_inputs),
                                      required_documents=list(v.required_documents))
                              for k, v in matrix.entries_by_id.items()})


class NetworkBridge:
    """Do not convert a field graph into a SyntheticRegressionFacility."""
    def __init__(self, graph):
        self.graph = graph

    def fixture(self, store, scenario, dt, steps):
        """Only the exact Phase 2 LAB binding may use that engine's synthetic closures."""
        from .forecast import regression_scenario
        if store.site.scope != 'LAB' or self.graph != fixture_graph(store):
            return {'status': 'UNAVAILABLE', 'reason': 'not the separately registered LAB network'}
        return regression_scenario(store, scenario, dt, steps)

    def run(self, boundary, engine=None):
        inspection = self.graph.inspect()
        if inspection['state'] != 'COMPLETE':
            return {'status': 'UNAVAILABLE', 'reason': inspection['state'], 'detail': inspection}
        # Field binding would require a reviewed survey-specific implementation of both steps.
        if not engine or not engine.supports(self.graph, boundary):
            return {'status': 'UNAVAILABLE', 'reason': 'no verified hydraulic and thermal engine binding'}
        return engine.solve(self.graph, boundary)


def fixture_graph(store):
    """Registered Phase 2 fixture; do not copy its physical properties to field assets."""
    fixture = store.synthetic
    raw = fixture.raw_facility
    ops = store.ops_config['asset_registry']
    source = fixture.facility_id
    elevations = {}
    links = []
    for p in raw['pipes']:
        pid = p['id']
        elevations[p['start']] = p['profile_m'][0][1]
        elevations[p['end']] = p['profile_m'][-1][1]
        length = fixture.validation_report['geometry'][pid]['length_m']
        rise = elevations[p['end']] - elevations[p['start']]
        links.append(Link(pid, 'header' if pid == 'header' else 'lateral', p['start'], p['end'], source,
                          length_m=length, diameter_m=p['id_m'], rise_per_length=rise / length,
                          burial_m=p['cover_m'], profile_ref=pid, sector=p['lead'], provenance='SIMULATED'))
    nodes = [Asset(a['id'], a['kind'], ops[a['id']]['lead'], 'SIMULATED', source, elevations[a['id']])
             for a in raw['nodes']]
    for outlet in raw['liquid_outlets']:
        nodes.append(Asset(outlet, 'liquid_outlet', ops[outlet]['lead'], 'SIMULATED', source))
    for drain in raw['drains']:
        key = drain['id']
        nodes.append(Asset(key, 'trap', ops[key]['lead'], 'SIMULATED', source))
        for label, start, end in (('in', drain['pipe'], key), ('out', key, drain['destination'])):
            links.append(Link(key + '-' + label, 'drain', start, end, source, True, provenance='SIMULATED'))
    return Graph(source, tuple(nodes), tuple(links), 'fixture-local')


def reference_screen(partial=None):
    """Actual point records: display raw evidence; do not assign UTC, instrument or dry basis."""
    site = partial or build_hansville_partial_facility()
    points = []
    for row in site.dataset.wells:
        points.append(dict(asset=row.asset_id, period=row.quarter, source_local=row.measurement_datetime,
                           observed_at_utc=None, source=to_json_safe(row.citation), quality=list(row.quality_flags),
                           raw_temperature_f=row.wellhead_temp_c.raw_value, scfm=row.flow_rate_scfm.value,
                           flow_status=row.flow_rate_scfm.status.value, provenance='REAL',
                           eligible=False, missing=['verified UTC basis', 'calibration', 'standard conditions']))
    return dict(facility=site.facility_id, scope='ARCHIVAL_ONLY', points=points, field_fit='UNAVAILABLE')
