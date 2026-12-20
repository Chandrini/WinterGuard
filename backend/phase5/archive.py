"""Read-only projections of the Hansville dataset. No telemetry writes."""
import csv
import hashlib
import io
import json
from collections import Counter
from pathlib import Path
from types import MappingProxyType

from backend.phase3.topology import hansville_graph
from physics.data.hansville import DATA_DIR, load_hansville
from physics.condensate.model import hansville_condensate_inventory_summary
from physics.freezing.model import hansville_freeze_margin_diagnostics
from physics.network.partial import (build_hansville_partial_facility, assess_capabilities,
                                     parse_citations)

SITE = 'hansville-landfill'
FILES = {'inventory': 'network-inventory.csv', 'wells': 'wells.csv', 'blower': 'blower.csv',
         'condensate': 'condensate.csv', 'history': 'monitoring-history.csv'}
COUNTS = dict(zip(FILES, (33, 84, 8, 10, 15)))
SUPPORT = ('assumptions.md', 'data-sources.md')


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(',', ':'))


def fingerprint(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def registry(site):
    graph = hansville_graph(site)
    if (site.facility_id != SITE or site.is_synthetic or site.connectivity_known or
            graph.links or site.edges or len(graph.assets) != COUNTS['inventory']):
        raise ValueError('expected the 2024 partial Hansville registry')
    aliases = {key: key for key in site.assets_by_id}
    assets = {}
    for node, raw in zip(graph.assets, site.dataset.inventory, strict=True):
        item = site.assets_by_id[node.id]
        alias = item.alt_id_on_map
        if node.id != raw.asset_id or (alias and aliases.setdefault(alias, node.id) != node.id):
            raise ValueError('inconsistent asset or alias collision')
        group = 'aggregate' if item.is_aggregate_or_category else 'individual'
        if node.id.startswith('PIPE-'):
            group = 'category'
        assets[node.id] = dict(asset_id=node.id, facility=SITE, category_raw=item.asset_category,
                               graph_kind=node.kind, group_kind='horizontal' if node.id.startswith(
                                   ('TR-', 'TD-')) else node.kind, granularity=group,
                               map_aliases=[alias] if alias and alias != node.id else [],
                               location_text=item.location_zone, status_as_recorded=node.status,
                               orifice=raw.orifice_plate_installed, missing=list(item.missing_attributes),
                               notes=item.notes, sector=None, coordinates=None, provenance='REAL',
                               source_refs=[node.source])
    for point in site.dataset.wells:
        if aliases.get(point.map_id) != point.asset_id:
            raise ValueError('unresolved monitoring point')
    if any(item.asset_id not in assets for item in site.dataset.condensate):
        raise ValueError('unresolved condensate asset')
    return assets


QUANTITIES = {
    'nominal_diameter_in': 'nominal_diameter_m', 'length_ft': 'length_m',
    'elevation_ft_NAVD88': 'elevation_m_navd88', 'capacity_gal': 'capacity_m3',
    'observed_volume_gal': 'observed_volume_m3', 'observed_fill_fraction': 'observed_fill_fraction',
    'ch4_pct_vol': 'ch4_fraction', 'co2_pct_vol': 'co2_fraction', 'o2_pct_vol': 'o2_fraction',
    'balance_pct_vol': 'balance_gas_fraction', 'system_pressure_inH2O': 'system_pressure_pa',
    'static_pressure_inH2O': 'static_pressure_pa', 'flow_rate_scfm': 'flow_rate_scfm',
    'wellhead_temp_F': 'wellhead_temp_k', 'gas_temp_F': 'gas_temp_k',
    'derived_temp_rise_F': 'observed_temp_rise_k', 'active_blowers_count': 'active_blowers_count'}


def read_table(content, family):
    reader = csv.reader(io.StringIO(content), strict=True)
    columns = next(reader)
    rows = [dict(zip(columns, row, strict=True)) for row in reader if any(x.strip() for x in row)]
    if len(rows) != COUNTS[family] or len(set(columns)) != len(columns):
        raise ValueError('unexpected dataset dimensions: ' + family)
    return rows


def identity(family, row):
    return fingerprint([SITE, family, row.get('asset_id'), row.get('port'),
                        row.get('measurement_datetime'), row.get('observation_date'),
                        row.get('quarter') if family == 'condensate' else None,
                        row.get('date'), row.get('event_type'), row.get('subsystem')])


def quantity(row_id, name, token, record, flags):
    q = getattr(record, QUANTITIES[name])
    key = fingerprint([row_id, name])
    if name == 'active_blowers_count':
        status = 'AVAILABLE' if q is not None else 'NOT_AVAILABLE'
        value, interval, original, unit, basis, method = q, None, 'count', 'count', None, None
    else:
        status, value, interval = q.status.value, q.value, q.interval
        original, unit = q.raw_unit or q.unit, q.unit
        basis, method = q.conversion_basis, q.formula_id or q.method_id
    # The CSV row can contain both measured parents and a calculated fraction.
    derived_fill = name == 'observed_fill_fraction' and q.data_class.value == 'DERIVED'
    source = 'DERIVED' if derived_fill or name == 'derived_temp_rise_F' else 'REAL'
    inputs = [key + ':raw'] if method else []
    if derived_fill:
        inputs = [fingerprint([row_id, parent]) for parent in ('observed_volume_gal', 'capacity_gal')]
    missing = status == 'NOT_AVAILABLE'
    conflicts = ('CONFLICT', 'ANOMALY', 'DUPLICATE', 'STATIC_DEEPER')
    eligible = status == 'AVAILABLE' and not any(f.startswith(conflicts) for f in flags)
    return dict(field_id=key, kind=name, raw_value=token, raw_unit=original, status=status,
                value=value, interval=interval, unit=unit, basis=basis, method_id=method,
                source_class='UNAVAILABLE' if missing else source,
                value_class='UNAVAILABLE' if missing else ('DERIVED' if method else source),
                quality_flags=flags, uncertainty='unquantified', eligible=eligible,
                source_refs=[row_id, name], input_ids=inputs)


def project(family, rows, typed, revision, manifest, assets):
    keys = Counter(identity(family, row) for row in rows)
    for index, (row, record) in enumerate(zip(rows, typed, strict=True), 1):
        key = identity(family, row)
        asset = 'BLOWER-COMP' if family == 'blower' else row.get('asset_id')
        citation = parse_citations(record.citation)
        if not row['source_report'] or not row['source_pdf_page']:
            raise ValueError('missing source locator')
        ref = dict(manifest_id=manifest[FILES[family]], family=family, logical_record=index,
                   report=row['source_report'], page=row['source_pdf_page'],
                   paired=citation.paired_exact, note=citation.mismatch_note,
                   citations=[[c.source_report, c.source_pdf_page] for c in citation.entries])
        rid = fingerprint([revision, family, index, row])
        flags = [f for f in row.get('quality_flag', '').split(';') if f and f != 'OK']
        if keys[key] > 1:
            flags.append('DUPLICATE_KEY_HELD')
        if '=' in ref['page']:
            flags.append('LOCATOR_REVIEW')
        if family == 'condensate' and row['observed_fill_fraction'] != 'NOT_AVAILABLE':
            flags.append('APPROXIMATE')
        if family == 'wells' and row['asset_type'] != assets[asset]['category_raw']:
            flags.append('CATEGORY_DISCREPANCY')
        stamp = row.get('measurement_datetime') or row.get('observation_date') or row.get('date')
        day = stamp[:10] if stamp and stamp != 'NOT_AVAILABLE' else None
        precision = ('minute' if day and len(stamp) > 10 else 'day' if day else
                     'quarter' if row.get('quarter') else 'unknown')
        if asset == 'S-1' and family == 'condensate':
            precision, day = 'year', None
        fields = {k: quantity(rid, k, v, record, flags) for k, v in row.items() if k in QUANTITIES}
        result = dict(row_id=rid, semantic_key=key, content_hash=fingerprint(row), facility=SITE,
                      revision=revision, family=family, asset_id=asset, quarter=row.get('quarter'),
                      port=row.get('port', 'point' if family == 'wells' else None), fields=fields,
                      time=dict(source_text=stamp, precision=precision, local_date=day, utc=None),
                      flags=flags, raw=row, raw_data_type=row['data_type'], source_refs=[ref])
        if family == 'inventory':
            result['asset'] = dict(assets[asset], attributes=list(fields), source_refs=[rid])
        yield result


class Archive:
    """One revision per instance. Export copies; never mutate the engineering dataset."""
    def __init__(self, directory=DATA_DIR):
        paths = {p: Path(directory) / p for p in (*FILES.values(), *SUPPORT)}
        raw = {p: path.read_bytes() for p, path in paths.items()}
        normalized = {p: b.decode('utf-8-sig').replace('\r\n', '\n') for p, b in raw.items()}
        tables = {k: read_table(normalized[p], k) for k, p in FILES.items()}
        data = load_hansville(directory)
        if any(path.read_bytes() != raw[p] for p, path in paths.items()):
            raise ValueError('source changed during import')
        self.site = build_hansville_partial_facility(data)
        assets = registry(self.site)
        self.matrix = assess_capabilities(self.site)
        manifest = {p: hashlib.sha256(b).hexdigest() for p, b in raw.items()}
        self.revision = fingerprint(['archive-v1', tables, [normalized[p] for p in SUPPORT]])
        groups = {k: list(project(k, rows, getattr(data, 'blowers' if k == 'blower' else k),
                                  self.revision, manifest, assets)) for k, rows in tables.items()}
        for outlet in groups['blower']:
            rise = outlet['fields']['derived_temp_rise_F']
            if rise['status'] == 'AVAILABLE':
                pair = [r for r in groups['blower'] if r['quarter'] == outlet['quarter']]
                if len(pair) != 2 or {r['port'] for r in pair} != {'Blower Inlet', 'Blower Outlet'}:
                    raise ValueError('ambiguous blower pair')
                rise['input_ids'] = [r['fields']['gas_temp_F']['field_id'] for r in pair]
        margins, _ = hansville_freeze_margin_diagnostics(self.site, self.matrix)
        by_point = {(r.asset_id, r.measurement_datetime): r.margin_above_freezing_k.value for r in margins}
        for row in groups['wells']:
            field = row['fields']['wellhead_temp_F']
            key = row['asset_id'], row['time']['source_text']
            if field['eligible'] and key in by_point:
                row['diagnostics'] = {'gas_freeze_margin': dict(
                    value=by_point[key], unit='K', provenance='DERIVED', input_ids=[field['field_id']],
                    method='gas_K_minus_273.15', limitation='Not an ice observation')}
        summary = hansville_condensate_inventory_summary(self.site, self.matrix)
        tanks = [r for r in groups['condensate'] if r['asset_id'] == 'COND-TANK-1']
        for row, record in zip(tanks, summary.tank_records, strict=True):
            capacity = record['capacity_m3'].value
            level = record['observed_volume_m3'].value
            if capacity and level is not None and all(row['fields'][key]['eligible']
                                                    for key in ('observed_volume_gal', 'capacity_gal')):
                inputs = [row['fields'][k]['field_id'] for k in ('observed_volume_gal', 'capacity_gal')]
                row['diagnostics'] = dict(headroom=dict(
                    value=capacity - level, unit='m3', input_ids=inputs, method='capacity_minus_volume',
                    provenance='DERIVED', limitation='Approximate reported inventory'))
        self._rows = MappingProxyType({k: tuple((r['asset_id'], canonical(r)) for r in rows)
                                       for k, rows in groups.items()})
        self._fields = MappingProxyType({f['field_id']: (k, i, name)
                                         for k, rows in groups.items() for i, r in enumerate(rows)
                                         for name, f in r['fields'].items()})
        self.ids = frozenset(assets)
        self._summary = canonical(self._describe(groups, manifest))

    def _describe(self, groups, manifest):
        associations = []
        for rows in groups.values():
            for r in rows:
                aliases = r.get('asset', {}).get('map_aliases', [])
                sources = aliases if r['family'] == 'inventory' else [r['row_id']]
                for source in sources if r['asset_id'] else []:
                    associations.append({'from': source, 'to': r['asset_id'],
                                         'kind': 'alias_of' if aliases else 'observed_at',
                                         'evidence_state': 'DOCUMENTED', 'source_refs': [r['row_id']],
                                         'eligible_for_solver': False})
        topology = dict(connectivity_known=False, state='INCOMPLETE', solver_edges=[],
                        associations=associations, network_prediction='UNAVAILABLE',
                        missing_survey=['routes', 'profiles', 'bores', 'pressure boundary'])
        capabilities = [dict(id=k, status=v.status.value, missing_inputs=v.missing_inputs,
                             required_documents=v.required_documents, limitations=v.limitations)
                        for k, v in self.matrix.entries_by_id.items()]
        return dict(facility=SITE, scope='ARCHIVE', dataset_scope=self.site.dataset_scope,
                    revision=self.revision, source_manifest=manifest, counts_by_family=COUNTS,
                    rounds={q: sorted({r['time']['local_date'] for r in groups['wells']
                                       if r['quarter'] == q}) for q in sorted(
                                           {r['quarter'] for r in groups['wells']})},
                    topology=topology, capabilities=capabilities,
                    quality=dict(Counter(f for rows in groups.values() for r in rows for f in r['flags'])),
                    licenses_or_review_notes='Historical only; PDF, rights, calibration and UTC not verified')

    def summary(self):
        return json.loads(self._summary)

    def page(self, family, selector='all', offset=0, limit=50):
        if family not in FILES or (selector != 'all' and selector not in self.ids):
            raise ValueError('unknown family or asset')
        if not 0 <= offset <= 999999 or not 1 <= limit <= 50:
            raise ValueError('invalid page')
        rows = [s for asset, s in self._rows[family] if selector == 'all' or selector == asset]
        end = offset + limit
        return dict(facility=SITE, revision=self.revision, family=family,
                    items=[json.loads(s) for s in rows[offset:end]],
                    next_offset=end if end < len(rows) else None)

    def evidence(self, field_id):
        if field_id not in self._fields:
            raise ValueError('unknown archive field')
        family, i, name = self._fields[field_id]
        row = json.loads(self._rows[family][i][1])
        fields = row.pop('fields')
        row.pop('raw')
        row.pop('diagnostics', None)
        return dict(row, field=fields[name])
