from phase3_support import Lab, OWNER, DUTY, reading, channel, batch, forecast_config
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection
from threading import Thread
from unittest.mock import patch
from copy import deepcopy
import json

from backend import create_http_server
from backend.phase3.ingestion import Retention


class Integration(Lab):
    def test_end_to_end_http_v1_compatibility_and_v2_json_envelopes(self):
        server = create_http_server(self.api)
        worker = Thread(target=server.serve_forever, kwargs={'poll_interval': .01})
        worker.start()
        try:
            def http(method, path, expected, data=None, *, authenticated=True):
                connection = HTTPConnection(*server.server_address, timeout=4)
                try:
                    headers = dict(Authorization='Bearer ' + self.token) if authenticated else {}
                    headers['Content-Type'] = 'application/json'
                    connection.request(method,'/'+path,body=json.dumps(data) if data is not None else None,headers=headers)
                    r = connection.getresponse()
                    raw = r.read()
                    self.assertEqual(r.status,expected,raw[:150])
                    self.assertEqual(r.getheader('Content-Type'),'application/json')
                    self.assertEqual(int(r.getheader('Content-Length')),len(raw))
                    self.assertEqual(r.getheader('Cache-Control'),'no-store')
                    return json.loads(raw)
                finally:
                    connection.close()
            self.assertIn('facility_id',http('GET','v1/facilities/hansville',200))
            self.assertIn('assets',http('GET','v2/lab/registry',200))
            body = dict(operation_id='r',row=reading('pressure',-400.))
            http('POST','v2/lab/measurements',401,body,authenticated=False)
            http('POST','v2/lab/registry',405,body)
            http('POST','v2/lab/measurements',413,{'test':'x'*65536})
            self.assertFalse(self.s.imports)
            self.assertEqual(http('POST','v2/lab/measurements',201,body)['accepted'],1)
            self.assertEqual(http('GET','v2/lab/history/station/live/0/1',200)['items'][0]['value'],-400.)
        finally:
            server.shutdown()
            server.server_close()
            worker.join()

    def test_concurrent_batched_dedup_and_versioned_owner_action(self):
        data = batch('same',self.clock(),pressure=1)
        def submit(_):
            return self.api.v2(self.duty,'POST',self.api.base+'batches',data)
        with ThreadPoolExecutor(max_workers=6) as pool:
            replies = list(pool.map(submit,range(12)))
        self.assertEqual([r.status_code for r in replies].count(201),1)
        self.assertEqual([r.status_code for r in replies].count(200),11)
        self.assertTrue(all(r.body==replies[0].body for r in replies))
        self.assertEqual(len(self.s.observations),len(data['rows']))
        self.assertEqual(len(self.s.cases),1)
        self.assertEqual(len(self.s.outbox),1)
        case = replies[0].body['incidents'][0]
        def ack(i):
            data = dict(expected_version=1,operation_id='op'+str(i))
            return self.api.v2(self.owner,'POST',self.api.base+f'cases/{case}/ack',data).status_code
        with ThreadPoolExecutor(max_workers=4) as pool:
            self.assertEqual(sorted(pool.map(ack,range(4))),[201,409,409,409])
        self.assertEqual(len(self.s.actions),2)
        self.assertTrue(self.s.verify_audit_chain()[0])

    def test_atomic_rollback_includes_all_indexes_outbox_and_receipts(self):
        before = self.s.audit_log.copy()
        real = self.s.record_audit
        def fail_final(event, actor, detail):
            real(event,actor,detail)
            if event == 'V2_BATCHES':
                raise OSError('simulated final append failure')
        data = batch('reserve',self.clock(),level=.2)
        with patch.object(self.s,'record_audit',side_effect=fail_final):
            self.call('batches',data,status=503)
        self.assertEqual(self.s.audit_log,before)
        for name in self.s.maps:
            self.assertFalse(getattr(self.s,name),name)
        self.assertFalse(self.s.outbox)
        self.call('batches',data)
        self.assertEqual(len(self.s.outbox),1)
        self.assertTrue(self.s.verify_audit_chain()[0])

    def test_silent_audit_failure_during_review_and_study(self):
        case = self.review()
        self.weather()
        before = deepcopy(self.s.cases)
        with patch.object(self.s,'record_audit',return_value=None):
            self.call('forecast',forecast_config(),status=503)
            self.call(f'cases/{case}/confirm',dict(operation_id='ok',expected_version=4,
                      decision='HUMAN_CONFIRM_CLOSURE',safe=True),actor=self.owner,status=503)
        self.assertEqual(self.s.cases,before)
        self.assertNotIn((OWNER,'ok'),self.s.operation_ids)
        self.assertFalse(self.s.studies)
        self.assertTrue(self.s.verify_audit_chain()[0])

    def test_facility_sector_owner_and_publication_scopes(self):
        self.assertEqual(self.api.v2(self.owner,'GET','v2/wrong/registry').status_code,403)
        self.write('test',reading('flow',.005),actor=self.owner,status=403)
        self.assertFalse(self.s.observations)
        key = self.alarm()
        denied = self.call('cases/'+key,actor=self.other,status=403)
        self.assertEqual(denied,self.call('cases/absent',actor=self.other,status=403))
        self.assertEqual(self.call('cases/0/20',actor=self.other)['items'],[])
        self.assertEqual(len(self.call('cases/0/20',actor=self.owner)['items']),1)
        for route in ('assessment/station','sector/A','history/station/live/0/20','topology','readiness','parameters'):
            self.call(route,actor=self.other,status=403)
        self.call('fit',{},actor=self.owner,status=422)
        self.call('forecast',forecast_config(),actor=self.owner,status=403)

    def test_rate_bounds_expiration_revoke_and_payload_idempotency(self):
        self.start(retention=Retention(requests_per_minute=3))
        data = reading('flow',.03)
        result = self.write('r',data)
        self.assertEqual(self.write('r',data,status=200),result)
        self.write('r',dict(data,value=.04),status=409)
        self.write('different',data,status=429)
        self.clock.advance(60)
        self.assertEqual(self.write('after',data)['accepted'],0)
        self.s.sessions.revoke(self.duty.session_id)
        self.write('again',data,status=401)
        self.clock.advance(850)
        self.call('registry',actor=self.owner,status=403)
        self.assertTrue(self.s.verify_security_chain()[0])

    def test_mixed_scope_batch_rejected_and_registry_loss_before_retry(self):
        self.start(sensors=[channel('pressure',publisher=OWNER),channel('wall',publisher=DUTY)])
        p = reading('pressure',-200)
        data = dict(operation_id='mixed',rows=[p,reading('wall',276)])
        self.call('batches',data,actor=self.owner,status=403)
        self.assertFalse(self.s.observations)
        self.write('one',p,actor=self.owner)
        del self.s.roster['gas','A']
        self.write('one',p,actor=self.owner,status=403)

    def test_history_pagination_and_no_unbounded_strings(self):
        self.load('a')
        first = self.call('history/station/live/0/3')
        second = self.call('history/station/live/3/50')
        ids = [r['id'] for r in first['items']+second['items']]
        self.assertEqual(ids,list(self.s.observations))
        self.assertEqual(first['next_offset'],3)
        self.assertIsNone(second['next_offset'])
        self.call('history/station/live/0/51',status=422)
        self.write('a'*1025,reading('level',.02),status=422)
        self.call('batches',dict(operation_id='size',rows=[{}]*49),status=422)

    def test_forecast_failure_isolated_from_monitoring(self):
        self.weather()
        self.load('a')
        with patch('backend.phase3.service.component',side_effect=RuntimeError('sensitive debug context')):
            err = self.call('forecast',forecast_config(),status=500)
            self.assertNotIn('sensitive',str(err))
        self.assertFalse(self.s.studies)
        self.clock.advance(1)
        self.assertTrue(self.load('trigger',flow=.001)['incidents'])
        self.assertTrue(self.s.verify_audit_chain()[0])

    def test_session_expires_before_unit_of_work_finishes(self):
        before = self.s.audit_log.copy()
        original = self.s.insert
        def delayed_write(record):
            original(record)
            self.clock.advance(901)
        with patch.object(self.s,'insert',side_effect=delayed_write):
            self.write('pending',reading('pressure',-900),status=403)
        self.assertEqual(self.s.audit_log,before)
        self.assertFalse(self.s.imports or self.s.events or self.s.cases or self.s.outbox)

    def test_distinct_publishers_may_reuse_op_but_not_read_across_sectors(self):
        self.start(sensors=[channel('level',publisher=OWNER),channel('pressure',publisher='demo-gas-B',asset='control')])
        one = self.write('round',reading('level',.01),actor=self.owner)
        two = self.write('round',reading('pressure',-300),actor=self.other)
        self.assertNotEqual(one['job'],two['job'])
        self.assertEqual(len(self.s.imports),2)
        self.call('history/control/live/0/2',actor=self.owner,status=403)
        self.write('round',reading('level',.01),actor=self.other,status=403)
