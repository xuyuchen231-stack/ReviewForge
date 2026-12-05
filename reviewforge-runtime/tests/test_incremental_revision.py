import copy
import hashlib
import json
import tempfile
import time
import unittest
from pathlib import Path

from reviewforge import atomic_json
from synthesis_pipeline import contract_digest, initialize, unit_evidence, units
from incremental_revision import RevisionScope, prepare_revision, file_sha


class IncrementalRevisionTests(unittest.TestCase):
    def fixture(self, root, abstract=False):
        run = root / 'run'
        run.mkdir()
        source = ('\\documentclass{article}\n\\begin{document}\n'
                  '\\section{Mechanism}\nAccepted mechanism \\cite{old}.\n\n'
                  'Accepted qualification.\n\n'
                  'Retained mechanistic assumptions define a limited operating domain.\n\n'
                  '\\section{Validation}\nAccepted validation retains independent batches, measured inputs and an explicit operating domain.\n\\end{document}\n')
        if abstract:
            source = source.replace('\\section{Mechanism}', '\\section{Abstract}')
        (run / 'review_en.tex').write_text(source, encoding='utf-8')
        atomic_json(run / 'evidence_ledger.json', {'entries': []})
        initialize(run)
        plan = json.loads((run / 'synthesis_plan.json').read_text())
        matrix = json.loads((run / 'study_comparisons.json').read_text())
        accepted = run / 'synthesis_candidates/accepted'
        accepted.mkdir(parents=True)
        for unit, argument in zip(units(source), plan['units']):
            (accepted / (unit['id'] + '.tex')).write_text(unit['body'], encoding='utf-8')
            atomic_json(accepted / (unit['id'] + '.json'), {
                'status': 'model_review_passed', 'candidate_sha256': hashlib.sha256(unit['body'].encode()).hexdigest(),
                'source_sha256': hashlib.sha256(source.encode()).hexdigest(),
                'unit_source_sha256': unit['source_sha256'], 'open_major_issues': [],
                'contract_sha256': contract_digest(plan, matrix, unit_evidence(run, unit, argument), unit['id']),
                'history': [{'accepted': True, 'review': {'accept': True}}]})
        (run / 'output').mkdir()
        (run / 'output/review_en.tex').write_text(source, encoding='utf-8')
        old = {'calls': 204, 'requests_attempted': 275, 'coherence_rounds': 2,
               'status': 'finished_model_review', 'phase': 'finished',
               'deadline': 1, 'started': 1, 'session_started': 1,
               'tasks': {u['id']: {'status': 'completed', 'visits': 2} for u in units(source)},
               'strict_resume_budget': {'units': {u['id']: {'writer': 2, 'reviewer': 4} for u in units(source)}, 'reservations': []}}
        atomic_json(run / 'autonomous_state.json', old)
        transport = root / 'transport'
        transport.mkdir()
        (transport / 'requests.jsonl').write_bytes(b'{"scope":"transport","status":"FAILED"}\n')
        plan_path = root / 'plan.json'
        atomic_json(plan_path, {'version': 1, 'targets': [{
            'id': 'expansion', 'unit_id': 'unit_001',
            'before': 'Accepted mechanism \\cite{old}.',
            'after': 'Expanded comparison \\cite{old,new}.',
            'scope_reason': 'New primary evidence changes the comparison.', 'new_evidence_keys': ['new']}]})
        evidence = root / 'evidence.json'
        atomic_json(evidence, {'studies': [{'citekey': 'new', 'doi': '10.1/new',
                                          'facts': [{'excerpt': 'New reported result.', 'locator': 'Results'}]}]})
        auth_path = root / 'authorization.json'
        auth = {'version': 1, 'authorization': 'explicit_user_revision_expansion',
                'user_instruction': 'Expand with substantial new scientific content and at least 60 actual citations.',
                'baseline_source_sha256': file_sha(run / 'output/review_en.tex'),
                'plan_sha256': file_sha(plan_path), 'evidence_sha256': file_sha(evidence),
                'transport_root': str(transport), 'window_mode': 'until_complete'}
        atomic_json(auth_path, auth)
        return run, auth_path, plan_path, evidence

    def prepare(self, root):
        return prepare_revision(*self.fixture(root))

    def review(self, system, payload, role):
        self.assertEqual(role, 'reviewer')
        if payload.get('review_kind') == 'delta_consistency':
            return json.dumps({'accepted': True, 'issues': [], 'checks': {
                key: True for key in ('facts_consistent', 'integration_consistent', 'scope_preserved', 'no_unsupported_claims')}})
        return json.dumps({'units': [{'id': row['id'], 'accepted': True, 'issues': [],
            'checks': {key: True for key in ('facts_consistent', 'integration_consistent', 'scope_preserved', 'no_unsupported_claims')},
            'paragraph_review': [{'paragraph_id': p['id'], 'function': 'comparison', 'message': 'Compares evidence.',
                                  'adds': 'A supported comparison.', 'decision': 'keep', 'destination': 'main',
                                  'reason': 'Relevant new evidence.'} for p in row['paragraph_options']]}
            for row in payload['units']]})

    def test_expansion_preserves_parent_and_reuses_unchanged_paragraph_receipt(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            run, auth, plan, evidence = self.fixture(root)
            old = (run / 'autonomous_state.json').read_bytes()
            scope = prepare_revision(run, auth, plan, evidence)
            self.assertEqual((run / 'autonomous_state.json').read_bytes(), old)
            self.assertEqual(scope.state['calls'], 204)
            self.assertNotIn('strict_resume_budget', scope.state)
            inherited = [r for r in scope.manifest['paragraph_map'] if r['status'] == 'inherited_accepted']
            self.assertTrue(any(r['text'] == 'Accepted qualification.' for r in inherited))
            seen = []
            def call(system, payload, role):
                seen.append(payload)
                return self.review(system, payload, role)
            result = scope.run(call)
            self.assertEqual(len(seen), 2)  # changed paragraph and delta consistency only
            self.assertEqual(result['status'], 'model_review_passed')
            output = Path(result['english']).read_text(encoding='utf-8')
            self.assertIn('Expanded comparison \\cite{old,new}.', output)
            self.assertIn('Accepted qualification.', output)
            self.assertEqual((run / 'autonomous_state.json').read_bytes(), old)
            self.assertEqual(scope.used('expansion', 'reviewer'), 1)

    def test_changed_scope_cannot_reset_exhausted_target_by_renaming_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            scope = self.prepare(root)
            def invalid(*args):
                return 'invalid'
            scope.run(invalid)
            self.assertEqual(scope.used('expansion', 'reviewer'), 2)
            reopened = RevisionScope(scope.directory)
            reopened.run(lambda *args: self.fail('An exhausted target was resent'))
            plan = json.loads((root / 'plan.json').read_text())
            plan['targets'][0]['id'] = 'renamed'
            atomic_json(root / 'renamed.json', plan)
            auth = json.loads((root / 'authorization.json').read_text())
            auth['plan_sha256'] = file_sha(root / 'renamed.json')
            atomic_json(root / 'renamed-auth.json', auth)
            with self.assertRaisesRegex(ValueError, 'already scoped'):
                prepare_revision(root / 'run', root / 'renamed-auth.json', root / 'renamed.json', root / 'evidence.json')

    def test_actual_negative_is_not_reviewed_again_unchanged(self):
        with tempfile.TemporaryDirectory() as tmp:
            scope = self.prepare(Path(tmp))
            seen = []
            def reject(system, payload, role):
                seen.append(role)
                result = json.loads(self.review(system, payload, role))
                for row in result['units']:
                    row.update(accepted=False, issues=['Wrong experimental split.'])
                return json.dumps(result)
            scope.run(reject, repair=False)
            RevisionScope(scope.directory).run(lambda *args: self.fail('Unchanged rejected candidate was rerolled'), repair=False)
            self.assertEqual(seen, ['reviewer'])

    def test_positive_flag_cannot_override_unresolved_scientific_issue(self):
        with tempfile.TemporaryDirectory() as tmp:
            scope = self.prepare(Path(tmp))
            def contradictory(system, payload, role):
                result = json.loads(self.review(system, payload, role))
                for row in result['units']:
                    row['issues'] = ['The experimental validation split is unsupported.']
                return json.dumps(result)
            result = scope.run(contradictory, repair=False)
            self.assertEqual(result['status'], 'needs_attention')
            self.assertFalse(scope.state['revision_targets']['expansion']['accepted'])

    def test_global_positive_flag_cannot_override_unresolved_issue(self):
        with tempfile.TemporaryDirectory() as tmp:
            scope = self.prepare(Path(tmp))
            def contradictory(system, payload, role):
                result = json.loads(self.review(system, payload, role))
                if payload.get('review_kind') == 'delta_consistency':
                    result['issues'] = ['Conclusion contradicts the new evidence.']
                return json.dumps(result)
            result = scope.run(contradictory)
            self.assertEqual(result['status'], 'needs_attention')

    def test_global_issue_repairs_only_exact_changed_target_within_original_caps(self):
        with tempfile.TemporaryDirectory() as tmp:
            scope = self.prepare(Path(tmp))
            seen = []
            global_calls = []
            def call(system, payload, role):
                seen.append(role)
                if role == 'writer':
                    return json.dumps({'text': 'Expanded qualified comparison \\cite{old,new}.'})
                result = json.loads(self.review(system, payload, role))
                if payload.get('review_kind') == 'delta_consistency':
                    global_calls.append(payload['candidate_sha256'])
                    if len(global_calls) == 1:
                        result.update(accepted=False, issues=['Missing qualification.'],
                            repair_targets=[{'id': 'expansion', 'quoted_text': 'Expanded comparison',
                                             'issue': 'Add the actual source qualification.'},
                                            {'id':'expansion','quoted_text':'comparison',
                                             'issue':'Clarify this same comparison in the same repair.'}])
                        result['checks']['integration_consistent'] = False
                    else:
                        self.assertNotIn('format_retry',payload)
                return json.dumps(result)
            result = scope.run(call)
            self.assertEqual(result['status'], 'model_review_passed')
            self.assertEqual(scope.used('expansion', 'writer'), 1)
            self.assertEqual(scope.used('expansion', 'reviewer'), 2)
            self.assertEqual(scope.used('delta_consistency', 'reviewer'), 2)
            self.assertNotEqual(*global_calls)

    def test_contradictory_global_flag_is_protocol_error_never_inferred_pass(self):
        with tempfile.TemporaryDirectory() as tmp:
            scope=self.prepare(Path(tmp))
            def contradictory(system,payload,role):
                data=json.loads(self.review(system,payload,role))
                if payload.get('review_kind')=='delta_consistency':
                    data.update(accepted=False,issues=['Every check passes. No blocking issue.'],repair_targets=[])
                return json.dumps(data)
            result=scope.run(contradictory)
            record=scope.state['revision_targets']['delta_consistency']
            self.assertEqual(result['status'],'needs_attention')
            self.assertFalse(record['accepted'])
            self.assertTrue(record['history'][-1]['protocol_error'])
            self.assertEqual(scope.used('delta_consistency','reviewer'),2)

    def test_global_payload_contains_exact_retained_context_and_shares_evidence(self):
        with tempfile.TemporaryDirectory() as tmp:
            scope = self.prepare(Path(tmp))
            seen = []
            def call(system, payload, role):
                if payload.get('review_kind') == 'delta_consistency':
                    seen.append(payload)
                return self.review(system, payload, role)
            scope.run(call)
            payload = seen[0]
            self.assertTrue(any(row['text'] == 'Accepted qualification.' for row in payload['retained_context']))
            table = {row[0]: dict(zip(payload['shared_study_schemas'][row[1]], row[2:]))
                     for row in payload['shared_studies']}
            self.assertEqual(table['new']['facts'][0]['excerpt'], 'New reported result.')
            self.assertEqual(payload['changed_units'][0]['evidence_refs'], ['new'])

    def test_long_windows_checkpoint_paths_work_without_changing_logical_identity(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / ('nested_' + 'a' * 70) / ('checkpoint_' + 'b' * 60)
            root.mkdir(parents=True)
            scope = self.prepare(root)
            self.assertGreater(len(str(scope.directory / 'requests' / ('f'*64+'.json'))), 260)
            result = scope.run(self.review)
            self.assertEqual(result['status'], 'model_review_passed')
            self.assertEqual(str(scope.directory), scope.state['revision_scope']['directory'])
            # Python 3.10's TemporaryDirectory cleanup also needs extended I/O
            # paths on Windows; constrain deletion to this generated temp root.
            from reviewforge import file_io_path
            import shutil
            self.assertTrue(root.resolve().is_relative_to(Path(tmp).resolve()))
            shutil.rmtree(file_io_path(root))

    def test_missing_review_fields_retry_format_without_manuscript_repair(self):
        with tempfile.TemporaryDirectory() as tmp:
            scope = self.prepare(Path(tmp))
            seen = []
            def missing(system, payload, role):
                seen.append(role)
                if len(seen) == 1:
                    result = json.loads(self.review(system, payload, role))
                    result['units'][0].pop('checks')
                    return json.dumps(result)
                return self.review(system, payload, role)
            result = scope.run(missing)
            self.assertEqual(result['status'], 'model_review_passed')
            self.assertNotIn('writer', seen)
            self.assertEqual(scope.used('expansion', 'reviewer'), 2)

    def test_pending_request_without_saved_response_is_not_blindly_resent(self):
        with tempfile.TemporaryDirectory() as tmp:
            scope = self.prepare(Path(tmp))
            def fail(*args):
                raise ConnectionError('Connection failed after reservation')
            with self.assertRaises(ConnectionError):
                scope.run(fail)
            with self.assertRaisesRegex(ValueError, 'no blind resend'):
                RevisionScope(scope.directory).run(lambda *args: self.fail('Reserved request resent'))

    def test_native_saved_response_is_recovered_without_duplicate_api_send(self):
        with tempfile.TemporaryDirectory() as tmp:
            scope = self.prepare(Path(tmp))
            def durable_then_disconnect(system, payload, role):
                key = scope.state['active_revision_request']
                text = self.review(system, payload, role)
                raw = scope.directory / 'api_responses' / '000276.txt'
                raw.parent.mkdir()
                raw.write_text(text, encoding='utf-8')
                scope.state['last_revision_response'] = {'request_binding': key,
                    'file': str(raw.relative_to(scope.directory)), 'sha256': hashlib.sha256(text.encode()).hexdigest(),
                    'finish_reason': 'stop'}
                scope.save()
                raise ConnectionAbortedError('Client connection ended after durable native response')
            with self.assertRaises(ConnectionAbortedError):
                scope.run(durable_then_disconnect)
            restored = RevisionScope(scope.directory)
            seen = []
            def only_consistency(system, payload, role):
                seen.append(payload['review_kind'])
                return self.review(system, payload, role)
            result = restored.run(only_consistency)
            self.assertEqual(result['status'], 'model_review_passed')
            self.assertEqual(seen, ['delta_consistency'])

    def test_native_scientific_admission_requires_exact_reserved_payload(self):
        from incremental_revision import validate_checkpoint_scope
        with tempfile.TemporaryDirectory() as tmp:
            scope=self.prepare(Path(tmp))
            def fail(*args):raise ConnectionError('Before response')
            with self.assertRaises(ConnectionError):scope.run(fail)
            key=scope.state['active_revision_request']
            request=json.loads((scope.directory/'requests'/(key+'.json')).read_text())
            payload=dict(request['payload'],revision_scope_binding=scope.manifest['scope_binding'],revision_request_binding=key)
            self.assertTrue(validate_checkpoint_scope(scope.state,scope.path,payload,'reviewer'))
            payload['units'][0]['candidate']='Unreserved replacement.'
            with self.assertRaisesRegex(ValueError,'exact reserved'):
                validate_checkpoint_scope(scope.state,scope.path,payload,'reviewer')

    def test_pure_figure_review_has_zero_prose_options_and_needs_no_format_retry(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);run,auth,plan_path,evidence=self.fixture(root)
            plan=json.loads(plan_path.read_text())
            plan['targets'][0]['after']=r'\begin{figure}\includegraphics{new.pdf}\caption{Sourced comparison \cite{new}.}\label{fig:new}\end{figure}'
            atomic_json(plan_path,plan);authorization=json.loads(auth.read_text());authorization['plan_sha256']=file_sha(plan_path);atomic_json(auth,authorization)
            scope=prepare_revision(run,auth,plan_path,evidence)
            result=scope.run(self.review)
            self.assertEqual(result['status'],'model_review_passed')
            self.assertEqual(scope.used('expansion','reviewer'),1)

    def test_saved_positive_figure_parser_recovery_preserves_two_spent_reviews(self):
        from unittest.mock import patch
        for scientific_pass in (True,False):
            with self.subTest(scientific_pass=scientific_pass),tempfile.TemporaryDirectory() as tmp:
                root=Path(tmp);run,auth,plan_path,evidence=self.fixture(root)
                plan=json.loads(plan_path.read_text());plan['targets'][0]['after']=r'\begin{figure}\caption{Comparison \cite{new}.}\end{figure}'
                atomic_json(plan_path,plan);authorization=json.loads(auth.read_text());authorization['plan_sha256']=file_sha(plan_path);atomic_json(auth,authorization)
                scope=prepare_revision(run,auth,plan_path,evidence)
                def original(system,payload,role):
                    data=json.loads(self.review(system,payload,role))
                    if not scientific_pass:
                        data['units'][0].update(accepted=False,issues=['Unsupported curve.'])
                    return json.dumps(data)
                with patch('incremental_revision.review_errors',side_effect=ValueError('Paragraph review mapping required')):
                    scope.run(original)
                before=copy.deepcopy(scope.state['revision_targets']['expansion'])
                seen=[]
                def only_global(system,payload,role):
                    seen.append(payload['review_kind']);return self.review(system,payload,role)
                result=RevisionScope(scope.directory).run(only_global)
                restored=RevisionScope(scope.directory)
                self.assertEqual(restored.used('expansion','reviewer'),2)
                self.assertEqual(restored.state['revision_targets']['expansion']['history'][:2],before['history'])
                if scientific_pass:
                    self.assertEqual(result['status'],'model_review_passed');self.assertEqual(seen,['delta_consistency'])
                else:
                    self.assertEqual(result['status'],'needs_attention');self.assertEqual(seen,[])

    def test_actual_positive_synthesis_label_can_replay_without_buying_a_review(self):
        from unittest.mock import patch
        for function in ('synthesis','unrecognised_function'):
            with self.subTest(function=function),tempfile.TemporaryDirectory() as tmp:
                scope=self.prepare(Path(tmp))
                def actual(system,payload,role):
                    data=json.loads(self.review(system,payload,role))
                    for row in data['units']:
                        row['paragraph_review'][0]['function']=function
                    return json.dumps(data)
                with patch('incremental_revision.review_errors',side_effect=ValueError('Invalid paragraph function or placement decision')):
                    scope.run(actual)
                seen=[]
                def only_global(system,payload,role):
                    seen.append(payload['review_kind']);return self.review(system,payload,role)
                result=RevisionScope(scope.directory).run(only_global)
                self.assertEqual(RevisionScope(scope.directory).used('expansion','reviewer'),2)
                if function=='synthesis':
                    self.assertEqual(result['status'],'model_review_passed');self.assertEqual(seen,['delta_consistency'])
                else:
                    self.assertEqual(result['status'],'needs_attention');self.assertEqual(seen,[])

    def test_parent_tamper_is_refused_before_any_callback(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            scope = self.prepare(root)
            state = json.loads((root / 'run/autonomous_state.json').read_text())
            state['strict_resume_budget']['units']['unit_001']['writer'] = 0
            atomic_json(root / 'run/autonomous_state.json', state)
            with self.assertRaisesRegex(ValueError, 'Parent artifact changed'):
                scope.run(lambda *args: self.fail('Tampered parent sent a request'))

    def test_previously_rejected_text_cannot_be_inserted_as_new_content(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            run, auth_path, plan_path, evidence = self.fixture(root)
            rejected = run / 'synthesis_candidates/runs/old'
            rejected.mkdir(parents=True)
            (rejected / 'unit_001.attempt_01.tex').write_text('Old rejected empirical allegation.', encoding='utf-8')
            atomic_json(rejected / 'unit_001.attempt_01.json', {'status': 'needs_revision', 'history': [{'accepted': False}]})
            plan = json.loads(plan_path.read_text())
            plan['targets'][0]['after'] = 'Old rejected empirical allegation.'
            atomic_json(plan_path, plan)
            auth = json.loads(auth_path.read_text())
            auth['plan_sha256'] = file_sha(plan_path)
            atomic_json(auth_path, auth)
            with self.assertRaisesRegex(ValueError, 'rejected'):
                prepare_revision(run, auth_path, plan_path, evidence)

    def test_unaccepted_parent_unit_does_not_get_a_new_scope_allowance(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            run, auth, plan, evidence = self.fixture(root)
            record = run / 'synthesis_candidates/accepted/unit_001.json'
            value = json.loads(record.read_text())
            value['status'] = 'needs_revision'
            atomic_json(record, value)
            with self.assertRaisesRegex(ValueError, 'accepted'):
                prepare_revision(run, auth, plan, evidence)

    def test_obsolete_accepted_abstract_is_predecessor_only_and_must_be_fully_replaced(self):
        from unittest.mock import patch
        import autonomous_review
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            run, auth, plan, evidence = self.fixture(root, abstract=True)
            original = autonomous_review.current_accepted_candidate
            def changed_context(run, unit, source):
                return None if unit['id'] == 'unit_001' else original(run, unit, source)
            with patch('autonomous_review.current_accepted_candidate', side_effect=changed_context):
                with self.assertRaisesRegex(ValueError, 'fully replace'):
                    prepare_revision(run, auth, plan, evidence)
                data = json.loads(plan.read_text())
                data['targets'][0]['before'] = (run / 'synthesis_candidates/accepted/unit_001.tex').read_text().strip()
                atomic_json(plan, data)
                authorization = json.loads(auth.read_text())
                authorization['plan_sha256'] = file_sha(plan)
                atomic_json(auth, authorization)
                scope = prepare_revision(run, auth, plan, evidence)
                self.assertFalse(scope.manifest['accepted_units']['unit_001']['inheritance_eligible'])
                self.assertFalse(any(p['status'] == 'inherited_accepted' and 'Accepted qualification.' in p['text']
                                     for p in scope.manifest['paragraph_map']))

    def test_caps_cannot_be_overridden_in_authorization(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            run, auth_path, plan, evidence = self.fixture(root)
            auth = json.loads(auth_path.read_text())
            auth['review_cap'] = 5
            atomic_json(auth_path, auth)
            with self.assertRaisesRegex(ValueError, 'override|Unknown'):
                prepare_revision(run, auth_path, plan, evidence)

    def test_publication_figure_change_requires_actual_bound_parent_figure_gate(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            run, auth_path, plan_path, evidence = self.fixture(root)
            figure = '\\begin{figure}\\includegraphics{old.pdf}\\caption{Old caption.}\\label{fig:test}\\end{figure}'
            baseline = run / 'output/review_en.tex'
            baseline.write_text(baseline.read_text().replace('\\end{document}', figure+'\n\\end{document}'))
            atomic_json(run / 'figure_adaptation.json', {'test_only': True})
            atomic_json(run / 'reports/figure_adaptation_review.json', {'status': 'MODEL_FIGURE_PASS'})
            plan = json.loads(plan_path.read_text())
            plan['targets'].append({'id': 'compact_figure', 'unit_id': 'publication_test', 'before': figure,
                'after': figure.replace('old.pdf', 'compact.pdf'), 'scope_reason': 'Compact source-preserving layout.',
                'new_evidence_keys': ['new']})
            atomic_json(plan_path, plan)
            auth = json.loads(auth_path.read_text())
            auth.update(plan_sha256=file_sha(plan_path), baseline_source_sha256=file_sha(baseline))
            atomic_json(auth_path, auth)
            with patch('figure_adaptation.require_figure_review', side_effect=ValueError('No real bound figure review')):
                with self.assertRaisesRegex(ValueError, 'real bound figure'):
                    prepare_revision(run, auth_path, plan_path, evidence)
            with patch('figure_adaptation.require_figure_review', return_value={'status': 'MODEL_FIGURE_PASS'}), \
                 patch('figure_adaptation.load_manifest', return_value={'replacements': [{'id': 'test', 'label': 'fig:test'}]}), \
                 patch('figure_adaptation.checked_figure_environment', return_value=True):
                scope = prepare_revision(run, auth_path, plan_path, evidence)
            self.assertEqual(scope.manifest['accepted_units']['publication_test']['body'], figure)

    def test_child_counter_rewrite_cannot_refund_immutable_reservations(self):
        with tempfile.TemporaryDirectory() as tmp:
            scope = self.prepare(Path(tmp))
            scope.run(lambda *args: 'invalid')
            state = json.loads(scope.path.read_text())
            state['revision_targets']['expansion']['reviews'] = []
            atomic_json(scope.path, state)
            with self.assertRaisesRegex(ValueError, 'reservation'):
                RevisionScope(scope.directory)

    def test_subspan_cannot_relabel_previously_scoped_parent_paragraph(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            scope = self.prepare(root)
            plan = json.loads((root / 'plan.json').read_text())
            plan['targets'][0].update(id='renamed', before='mechanism', after='mechanism and new evidence \\cite{new}')
            atomic_json(root / 'changed-plan.json', plan)
            auth = json.loads((root / 'authorization.json').read_text())
            auth['plan_sha256'] = file_sha(root / 'changed-plan.json')
            atomic_json(root / 'changed-auth.json', auth)
            with self.assertRaisesRegex(ValueError, 'already scoped'):
                prepare_revision(root / 'run', root / 'changed-auth.json', root / 'changed-plan.json', root / 'evidence.json')

    def test_truncated_cached_response_cannot_be_accepted_after_restart(self):
        with tempfile.TemporaryDirectory() as tmp:
            scope = self.prepare(Path(tmp))
            def truncated(system, payload, role):
                return {'text': self.review(system, payload, role), 'finish_reason': 'length'}
            with self.assertRaisesRegex(ValueError, 'Truncated'):
                scope.run(truncated)
            with self.assertRaisesRegex(ValueError, 'Truncated'):
                RevisionScope(scope.directory).run(lambda *args: self.fail('Truncated request resent'))

    def test_native_checkpoint_appends_physical_journal_and_preserves_parent_counts(self):
        from reviewforge import CompatibleAPI
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            scope = self.prepare(root)
            testcase = self
            class LocalAPI(CompatibleAPI):
                def __init__(self):
                    self.max_tokens = 4000
                    self.model = self.reviewer_model = self.fallback_model = 'deepseek-v4.1-flash:free'
                    self.base = 'https://tokenharbor.ai/api/v1'
                    self.providers = []
                    self.transport_retry_cap = 24
                    self.transport_retry_root = root / 'transport'
                def refresh_allowance_metadata(self, **kwargs):
                    return []
                def transport_admission(self):
                    return None
                def chat(self, system, user, role='writer'):
                    token = self.transport_tracker.reserve(self.model, 1, 'primary')
                    self.transport_tracker.finish(token, 'RETURNED', {'prompt_tokens': 1, 'completion_tokens': 1, 'total_tokens': 2})
                    # Native wire projection is reversible, but this fixture's
                    # review callback reads the saved, complete request instead.
                    key = scope.state['active_revision_request']
                    request = json.loads((scope.directory / 'requests' / (key + '.json')).read_text())
                    return testcase.review(system, request['payload'], role)
            result = scope.run(scope.checkpoint_sender(LocalAPI()))
            self.assertEqual(result['status'], 'model_review_passed')
            self.assertEqual(result['cumulative_calls'], 206)
            self.assertEqual(result['cumulative_requests_attempted'], 277)
            self.assertEqual(json.loads((root / 'run/autonomous_state.json').read_text())['calls'], 204)
            rows = [json.loads(line) for line in (root / 'transport/requests.jsonl').read_text().splitlines()]
            self.assertEqual(sum(r.get('scope') == 'transport' and r.get('status') == 'STARTED' for r in rows), 2)


if __name__ == '__main__':
    unittest.main()
