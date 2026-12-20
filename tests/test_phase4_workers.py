from phase4_support import Lab, DUTY, OWNER, WORKER, BACKUP, OTHER, PIPE, visit, utc_text, timedelta
from unittest.mock import patch
from backend.phase3.model import digest


class Inspect(Lab):
    def test_separate_worker_and_case_owner_with_human_confirmation(self):
        self.inspect()
        detail = self.call(self.task, who=OWNER)
        self.assertEqual([c['state'] for c in detail['changes']],
                         ['ASSIGNED', 'ACCEPTED', 'IN_PROGRESS', 'SUBMITTED', 'UNDER_REVIEW'])
        self.assertEqual(digest(detail['submission']), detail['task']['submission'])
        self.assertEqual(detail['submission']['provenance'], 'SIMULATED')
        self.assertEqual(detail['submission']['worker'], WORKER)
        self.assertEqual(detail['submission']['asset'], PIPE)
        self.task_op('approve', OWNER, case_version=2)
        self.assertEqual(self.s.cases[self.case_id].state, 'INSPECTED')
        self.call(self.case+'/propose', dict(expected_version=3, resolution='lab'), OWNER)
        self.assertEqual(self.s.cases[self.case_id].state, 'READY_FOR_REVIEW')
        confirmation = dict(expected_version=4, decision='HUMAN_CONFIRM_CLOSURE', safe=True)
        for actor in (DUTY, OTHER, WORKER, self.s.sessions.issue(OWNER, is_human=False)[1]):
            self.call(self.case+'/confirm', confirmation, actor, status=403)
        self.call(self.case+'/confirm', confirmation, OWNER)
        self.assertEqual(self.s.cases[self.case_id].state, 'CLOSED')
        self.assertEqual(self.s.actions[self.case_id, 5]['subject'], OWNER)
        self.assertTrue(self.s.verify_audit_chain()[0])

    def test_reassignment_invalidates_previous_worker_permission(self):
        self.alert()
        self.task_op('accept')
        self.call(self.task+'/reassign', dict(worker=BACKUP, expected_version=2, reason_ref='hand-off'), WORKER, status=403)
        self.call(self.task+'/reassign', dict(worker=BACKUP, expected_version=2, reason_ref='hand-off'))
        self.call(self.task, who=WORKER, status=403)
        self.call(self.task+'/accept', dict(expected_version=3), WORKER, status=403)
        self.task_op('accept', BACKUP)
        self.assertEqual(self.s.tasks[self.task_id]['worker'], BACKUP)
        self.assertEqual(self.call('tasks/0/10', who=WORKER)['items'], [])

    def test_validation_due_checklist_evidence_timestamp_and_owner_gate(self):
        self.alert()
        self.task_op('accept')
        self.task_op('begin')
        record = self.evidence()
        for bad in (dict(answers={}), dict(at=utc_text(self.clock()+timedelta(seconds=1))),
                    dict(measurements=['wrong']), dict(evidence=dict(record['evidence'], sha256='invalid')),
                    dict(evidence=dict(record['evidence'], bytes=20000001)), dict(readings=[{'kind':'leachate'}])):
            payload = dict(record, **bad, expected_version=3)
            self.call(self.task+'/submit', payload, WORKER, status=422)
        self.assertFalse(self.s.submissions)
        self.assertEqual(self.s.tasks[self.task_id]['state'], 'IN_PROGRESS')
        self.call(self.task+'/submit', dict(record, expected_version=3), OWNER, status=403)
        self.call(self.case+'/inspect', dict(expected_version=2, reference='shortcut', safe=True, evidence=record['measurements']), OWNER, status=409)

    def test_unsafe_and_partial_visit_escalated_and_returned(self):
        self.alert()
        self.task_op('accept')
        self.task_op('begin')
        self.task_op('submit', **visit(self.clock(), [], safe=False))
        self.assertEqual(self.s.outbox[-1]['reason'], 'UNSAFE_ACCESS')
        self.task_op('review', OWNER)
        self.call(self.task+'/approve', dict(expected_version=5, case_version=2), OWNER, status=409)
        self.task_op('return', OWNER, reason_ref='new-checks')
        self.assertEqual(self.s.tasks[self.task_id]['state'], 'RETURNED')
        self.assertEqual(self.s.cases[self.case_id].state, 'ACKNOWLEDGED')

    def test_case_reassignment_supersedes_work_not_a_review(self):
        self.inspect()
        self.call(self.case+'/reassign', dict(expected_version=2, owner=DUTY, reason_ref='cover'))
        self.assertEqual(self.s.tasks[self.task_id]['state'], 'SUPERSEDED')
        self.assertEqual(self.s.cases[self.case_id].state, 'OPEN')
        self.assertFalse(self.s.cases[self.case_id].review_snapshot)

    def test_freshness_and_inspection_revalidation_after_fault(self):
        self.inspect()
        self.inject('missing')
        self.tick()
        self.call(self.task+'/approve', dict(expected_version=5, case_version=2), OWNER, status=422)
        self.assertEqual(self.s.cases[self.case_id].state, 'ACKNOWLEDGED')
        self.assertEqual(self.s.tasks[self.task_id]['state'], 'UNDER_REVIEW')

    def test_submission_atomicity_when_audit_fails(self):
        self.alert()
        self.task_op('accept')
        self.task_op('begin')
        before = len(self.s.timeline)
        with patch.object(self.s, 'record_audit', return_value=None):
            self.call(self.task+'/submit', dict(self.evidence(), expected_version=3), WORKER, status=503)
        self.assertFalse(self.s.submissions)
        self.assertEqual(len(self.s.timeline), before)
        self.assertEqual(self.s.tasks[self.task_id]['state'], 'IN_PROGRESS')

    def test_bound_text_metadata_and_paged_submission_history(self):
        self.alert()
        self.task_op('accept')
        self.task_op('begin')
        view = self.call(self.task, who=WORKER)
        signals = view['current_evidence']
        self.assertEqual({x['id'] for x in signals}, set(self.evidence()['measurements']))
        self.assertTrue(all(x['provenance'] == 'SIMULATED' for x in signals))
        record = self.evidence()
        mismatch = dict(record, observation='different note', expected_version=3)
        self.assertEqual(self.call(self.task+'/submit', mismatch, WORKER, status=422)['code'], 'NOTE_INTEGRITY')
        self.task_op('submit', **record)
        self.task_op('review', OWNER)
        self.task_op('return', OWNER, reason_ref='more-evidence')
        page = self.call(self.task+'/3/1', who=OWNER)
        key = page['items'][0]['detail']
        self.assertEqual(page['next_offset'], 4)
        stored = self.call(self.task+'/evidence/'+key, who=OWNER)
        self.assertEqual(digest(stored['submission']), stored['hash'])
        self.assertFalse(stored['submission']['readings'][0]['usable_for_physics'])
        self.call(self.task+'/evidence/'+key, who=OTHER, status=403)

    def test_partial_evidence_cannot_be_approved_even_after_sensor_recovery(self):
        self.alert()
        self.task_op('accept')
        self.task_op('begin')
        for _ in range(3):
            self.tick()
        data = self.evidence()
        self.task_op('submit', **dict(data, measurements=data['measurements'][:1]))
        self.task_op('review', OWNER)
        r = self.call(self.task+'/approve', dict(expected_version=5, case_version=2), OWNER, status=409)
        self.assertEqual(r['code'], 'RECOVERY_SIGNALS_REQUIRED')
        self.assertEqual(self.s.cases[self.case_id].state, 'ACKNOWLEDGED')

    def test_new_arrival_invalidates_proposal_and_requires_new_visit(self):
        self.inspect()
        self.task_op('approve', OWNER, case_version=2)
        self.call(self.case+'/propose', dict(expected_version=3, resolution='proposal'), OWNER)
        self.assertIsNotNone(self.s.cases[self.case_id].review_snapshot)
        self.tick()
        case = self.s.cases[self.case_id]
        self.assertEqual(case.state, 'ACKNOWLEDGED')
        self.assertIsNone(case.inspection_ref)
        self.assertIsNone(case.review_snapshot)
        self.assertIn('REVIEW_INVALIDATED', [e['type'] for e in self.s.timeline.values()])
        self.call(self.case+'/confirm', dict(expected_version=4, safe=True, decision='HUMAN_CONFIRM_CLOSURE'), OWNER, status=409)
        self.assertEqual(self.s.cases[self.case_id].state, 'ACKNOWLEDGED')
        new = self.call('tasks', dict(case=self.case_id, worker=WORKER, due=None, expected_version=case.version))
        self.assertNotEqual(new['id'], self.task_id)

    def test_workers_see_only_current_task_updates_and_not_sector_telemetry(self):
        self.alert()
        rows = self.call('events/0/10', who=WORKER)['items']
        self.assertEqual([e['type'] for e in rows], ['TASK_CHANGED'])
        self.assertEqual(rows[0]['detail']['id'], self.task_id)
        self.call('assessment/'+PIPE, who=WORKER, status=403)
        self.call(self.task+'/reassign', dict(worker=BACKUP, expected_version=1, reason_ref='cover'))
        self.call('events/0/10', who=WORKER, status=403)
        self.call('events/'+rows[0]['id']+'/10', who=BACKUP, status=403)
        handed = self.call('events/0/10', who=BACKUP)['items']
        self.assertEqual([e['detail']['version'] for e in handed], [2])
        self.assertFalse(any('sequence' in e for e in handed))
