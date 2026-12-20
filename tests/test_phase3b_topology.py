from phase3_support import Lab, channel, DUTY
from dataclasses import replace
from unittest.mock import Mock

from backend.phase3.topology import (Graph, Asset, Link, NetworkBridge, hansville_graph, completeness,
                                     reference_screen, fixture_graph)
from backend.phase3.ingestion import DevelopmentStore
from backend.phase3.service import Phase3API


def network():
    nodes = (Asset('one','well','A','SIMULATED','test',1),
             Asset('two','blower','A','SIMULATED','test',0,specification='test-curve'))
    line = Link('leg','lateral','one','two','test',True,10,.2,'test',.0001,0,0,-.1,
                thermal_spec='wall',profile_ref='profile',sector='A',provenance='SIMULATED')
    return Graph('lab', nodes, (line,), 'local')


class Topology(Lab):
    def test_inventory_categories_no_manufactured_routes(self):
        graph = hansville_graph()
        report = completeness()
        self.assertEqual(report['graph']['inventory']['well'], 13)
        self.assertEqual(report['graph']['inventory']['collector'], 7)
        self.assertEqual(graph.index['TR-4'].kind, 'trench')
        self.assertEqual(graph.index['S-1'].status, 'DECOMMISSIONED')
        self.assertIsNone(graph.index['S-2'].capacity_m3)
        self.assertAlmostEqual(graph.index['COND-TANK-1'].capacity_m3, 7.570823568)
        self.assertIsNone(graph.index['PIPE-4IN'].elevation_m)
        self.assertEqual(graph.links, ())
        self.assertEqual(report['graph']['state'], 'INCOMPLETE')
        self.assertEqual(report['capabilities']['network_wide_winter_scenario_prediction']['status'], 'UNAVAILABLE')
        self.assertEqual(report['points'], 21)
        self.assertEqual(NetworkBridge(graph).run({})['status'], 'UNAVAILABLE')

    def test_real_archive_round_trip_never_invents_timestamps_or_flow(self):
        graph = hansville_graph()
        site = replace(self.s.site, id=graph.facility, scope='ARCHIVE')
        api = Phase3API(DevelopmentStore(site, graph, ()))
        _, actor = api.store.sessions.issue(DUTY)
        reference = api.v2(actor, 'GET', api.base + 'reference').body
        self.assertEqual(reference, reference_screen())
        self.assertEqual(len(reference['points']), 84)
        first, second = reference['points'][:2]
        self.assertEqual((first['raw_temperature_f'], first['source']['source_pdf_page']), ('55.3', '27'))
        self.assertEqual(first['provenance'], 'REAL')
        self.assertIsNone(second['scfm'])
        self.assertTrue(all(x['observed_at_utc'] is None and not x['eligible'] for x in reference['points']))
        self.assertFalse(api.store.observations)
        self.call('reference', status=403)

    def test_impossible_dimensions_duplicate_ids_and_bad_elevations(self):
        graph = network()
        for kw in (dict(start='not_a_node'), dict(end='one'), dict(id='one'), dict(length_m=.1),
                   dict(diameter_m=-2), dict(rise_per_length=.8), dict(roughness_m=.3), dict(insulation_m=-.2)):
            broken = replace(graph, links=(replace(graph.links[0], **kw),))
            self.assertEqual(broken.inspect()['state'], 'INVALID', kw)
        for bad in (float('nan'), float('inf'), True):
            bad_node = replace(graph.assets[0], elevation_m=bad)
            self.assertEqual(replace(graph, assets=(bad_node, graph.assets[1])).inspect()['state'], 'INVALID')

    def test_incomplete_is_not_invalid(self):
        graph = network()
        for field in ('end', 'diameter_m', 'roughness_m', 'material', 'thermal_spec'):
            edge = replace(graph.links[0], **{field: None})
            result = replace(graph, links=(edge,)).inspect()
            self.assertEqual(result['state'], 'INCOMPLETE', field)
            self.assertFalse(result['errors'])
        node = replace(graph.assets[1], specification=None)
        self.assertEqual(replace(graph, assets=(graph.assets[0], node)).inspect()['state'], 'INCOMPLETE')

    def test_connectivity_direction_and_cycles(self):
        graph = network()
        edge = replace(graph.links[0], start='two', end='one', rise_per_length=.1)
        self.assertEqual(replace(graph, links=(edge,)).inspect()['no_extraction_path'], ['one'])
        self.assertEqual(replace(graph, links=(replace(edge,directed=False),)).inspect()['state'], 'COMPLETE')
        loop = replace(graph, links=graph.links + (replace(edge, id='return'),))
        self.assertEqual(loop.inspect()['cycle_edges'], ['return'])
        self.assertEqual(len(replace(graph, links=()).inspect()['components']), 2)
        wrong = replace(graph.links[0], kind='drain')
        self.assertEqual(replace(graph, links=(wrong,)).inspect()['state'], 'INVALID')

    def test_scope_check_before_engine_and_pipe_sensor_registration(self):
        graph = network()
        store = DevelopmentStore(self.s.site, graph, [channel('pressure', asset='leg')])
        self.assertEqual(store.sensors['pressure'].asset, 'leg')
        adapter = Mock()
        adapter.supports.return_value = False
        self.assertEqual(NetworkBridge(graph).run({}, adapter)['status'], 'UNAVAILABLE')
        adapter.solve.assert_not_called()
        self.assertEqual(NetworkBridge(graph).fixture(store, 'S0', 60, 1)['status'], 'UNAVAILABLE')
        with self.assertRaises(ValueError):
            DevelopmentStore(self.s.site, graph, [channel('pressure', asset='other')])
        self.assertEqual(fixture_graph(store).inspect()['no_extraction_path'], [])
        self.assertEqual(len(fixture_graph(store).links), 5)

    def test_potential_exposure_never_jumps_a_closed_link(self):
        graph = network()
        self.assertEqual(graph.potentially_connected('one'), ['leg','two'])
        closed = replace(graph, links=(replace(graph.links[0],status='CLOSED'),))
        self.assertEqual(closed.potentially_connected('one'), [])
        self.assertEqual(closed.inspect()['state'], 'INCOMPLETE')
        self.assertNotIn('connectivity_review',self.call('assessment/station',actor=self.owner))
