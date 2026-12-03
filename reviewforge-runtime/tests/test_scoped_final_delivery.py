import importlib
import json
import tempfile
import unittest
import zipfile
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

from reviewforge import atomic_json, CompatibleAPI
from incremental_revision import RevisionScope, prepare_revision, file_sha, sha, read
from revision_delivery import prepare_delivery
from synthesis_pipeline import initialize, units, unit_evidence, contract_digest, is_abstract_heading
from tests import test_incremental_revision as revision_fixture
from tests import test_revision_delivery as delivery_fixture
from tests import test_multimodal_review as visual_fixture


class ScopedFinalDeliveryTests(unittest.TestCase):
    def module(self):
        try:
            return importlib.import_module('scoped_final_delivery')
        except ModuleNotFoundError:
            self.fail('Scoped final delivery is not connected to actual incremental gates')

    def fixture(self, root):
        run, _, bib, literature, source = delivery_fixture.RevisionDeliveryTests().fixture(root)
        source = source.replace('A measured fermentation model describes growth.',
            'A measured fermentation model describes growth. The coupled balance and learned rates retain separate roles in process prediction.')
        source = source.replace(r'The model conserves biomass \cite{a}.',
            r'The model conserves biomass \cite{a}. Its material balance separates measured feed inputs from an inferred reaction rate.')
        (run / 'output/review_en.tex').write_text(source, encoding='utf-8')
        from translation_workflow import document_units, source_contract
        from translation_source_transition import source_binding, source_snapshot
        from translation_receipts import publish
        from revision_delivery import actual
        context = 'Faithful scientific EN/ZH translation; MSE and RMSE are distinct.'
        bilingual_units = document_units(source, context)
        native = run / 'reports/bilingual_workflow'
        bilingual = {'units': {}, 'requests': {}, 'binding': source_binding(bilingual_units, context),
                     'source_manifest': source_snapshot(bilingual_units, context), 'started_epoch': 1, 'status': 'PASS'}
        for n, unit in enumerate(bilingual_units):
            candidate = unit['source']
            for old, new in [('Abstract', '摘要'), ('Introduction', '引言'),
                ('A measured fermentation model describes growth. The coupled balance and learned rates retain separate roles in process prediction.',
                 '经测量的发酵模型描述生长，耦合衡算与学习速率在过程预测中具有不同作用。'),
                ('The model conserves biomass ', '模型保持生物量守恒'),
                (' Its material balance separates measured feed inputs from an inferred reaction rate.',
                 '其物料衡算区分实测进料输入与推断的反应速率。')]: candidate = candidate.replace(old, new)
            payload = {'context': context, 'units': [{'id': unit['id'], 'en': actual(unit),
                       'zh': actual(dict(unit, source=candidate))}]}
            system = 'Independent translation review'; key = sha(json.dumps([system, payload, 'reviewer'], ensure_ascii=False, sort_keys=True))
            atomic_json(native / 'requests' / (key + '.json'), {'binding': key, 'system': system,
                'payload': payload, 'role': 'reviewer', 'ids': [unit['id']], 'epoch': n + 100})
            atomic_json(native / 'responses' / (key + '.json'), {'binding': key, 'text': unit['id'] + '\t1111\t-', 'finish_reason': 'stop'})
            receipt = {'source_sha256': source_contract(unit), 'context_sha256': sha(context), 'candidate_sha256': sha(candidate),
                       'checks': '1111', 'issues': [], 'receipt_sha256': key}
            bilingual['units'][unit['id']] = {'source_sha256': source_contract(unit), 'accepted': True,
                'candidate': candidate, 'candidate_sha256': sha(candidate), 'receipt': receipt,
                'drafts': ['prior-writer-' + str(n)], 'reviews': [key], 'history': []}
            bilingual['requests'][key] = {'status': 'RETURNED', 'role': 'reviewer', 'ids': [unit['id']], 'epoch': n + 100}
        atomic_json(native / 'workflow.json', bilingual); publish(bilingual_units, bilingual, context, native)
        (run / 'review_en.tex').write_text(source, encoding='utf-8')
        atomic_json(run / 'evidence_ledger.json', {'entries': []})
        initialize(run)
        native_units = units(source)
        state = {'calls': 204, 'requests_attempted': 275, 'coherence_rounds': 2,
                 'status': 'finished_model_review', 'phase': 'finished',
                 'tasks': {u['id']: {'status': 'completed', 'visits': 2} for u in native_units}}
        atomic_json(run / 'autonomous_state.json', state)
        plan = read(run / 'synthesis_plan.json')
        matrix = read(run / 'study_comparisons.json')
        accepted = run / 'synthesis_candidates/accepted'; accepted.mkdir(parents=True)
        for unit in sorted(native_units, key=lambda u: is_abstract_heading(u['heading'])):
            argument = next(a for a in plan['units'] if a['id'] == unit['id'])
            (accepted / (unit['id'] + '.tex')).write_text(unit['body'], encoding='utf-8')
            atomic_json(accepted / (unit['id'] + '.json'), {
                'status': 'model_review_passed', 'candidate_sha256': sha(unit['body']),
                'source_sha256': sha(source), 'unit_source_sha256': unit['source_sha256'],
                'open_major_issues': [], 'contract_sha256': contract_digest(
                    plan, matrix, unit_evidence(run, unit, argument), unit['id']),
                'history': [{'accepted': True, 'review': {'accept': True}}]})
        target = next(u for u in native_units if 'The model conserves biomass' in u['body'])
        before = (r'The model conserves biomass \cite{a}.'
                  ' Its material balance separates measured feed inputs from an inferred reaction rate.')
        after = before + '\n\n' + r'New independent evidence supports the rate comparison \cite{b}.'
        plan_file = root / 'revision_plan.json'
        atomic_json(plan_file, {'version': 1, 'targets': [{'id': 'expansion', 'unit_id': target['id'],
            'before': before, 'after': after, 'scope_reason': 'Compare an actual new reported rate.',
            'new_evidence_keys': ['b']}]})
        evidence = root / 'evidence.json'
        atomic_json(evidence, {'studies': [{'citekey': 'b', 'doi': '10.1234/b',
            'facts': [{'excerpt': 'New reported rate comparison.', 'locator': 'Results'}]}]})
        transport = root / 'physical_requests'; transport.mkdir()
        authorization = root / 'revision_authorization.json'
        atomic_json(authorization, {'version': 1, 'authorization': 'explicit_user_revision_expansion',
            'user_instruction': 'Revise this existing manuscript with actual independent checks.',
            'baseline_source_sha256': file_sha(run / 'output/review_en.tex'),
            'plan_sha256': file_sha(plan_file), 'evidence_sha256': file_sha(evidence),
            'transport_root': str(transport), 'window_mode': 'until_complete'})
        scope = prepare_revision(run, authorization, plan_file, evidence)
        scope.run(revision_fixture.IncrementalRevisionTests().review)
        asset = root / 'plot.py'; asset.write_bytes(b'original reproducible plotting source\n')
        delivery = prepare_delivery(scope.directory, bib, literature, root / 'actual_delivery',
            requirements={'minimum_cited': 2}, assets={'figure_sources/plot.py': asset})
        delivery.translate(delivery_fixture.RevisionDeliveryTests.asset_translation_response)
        export_root = root / 'export'; export_root.mkdir()
        export = visual_fixture.MultimodalTests().export(export_root)
        project = export_root / 'overleaf'; project.mkdir()
        for language in ['en', 'zh']:
            path = delivery.publication / ('review_' + language + '.tex')
            (project / path.name).write_bytes(path.read_bytes())
        archive = export_root / 'Overleaf_EN_ZH.zip'
        with zipfile.ZipFile(archive, 'w') as z:
            for path in project.iterdir(): z.write(path, path.name)
        export.update(zip=str(archive), archive_sha256=file_sha(archive), project=str(project),
            status='CLEAN_COMPILE_PASS_VISUAL_REVIEW_REQUIRED',
            native_source_sha256={lang: file_sha(delivery.publication / ('review_' + lang + '.tex'))
                                  for lang in ['en', 'zh']},
            outputs={p.relative_to(export_root).as_posix(): file_sha(p)
                     for p in export_root.rglob('*') if p.is_file()})
        atomic_json(export_root / 'packaging_verification.json', export)
        api = CompatibleAPI({'RF_BASE_URL': 'https://tokenharbor.ai/v1', 'RF_API_KEY': 'fixture',
            'RF_WRITER_MODEL': 'deepseek-v4.1-flash:free',
            'RF_REVIEWER_MODEL': 'deepseek-v4.1-flash:free',
            'RF_FALLBACK_MODEL': 'deepseek-v4.1-flash:free'})
        api.weekly_accounts = None; api.transport_retry_root = transport; api.transport_retry_cap = 24
        api.health_path = root / 'health.json'
        return scope, delivery, export, api

    def http(self, seen, negative=False, malformed=False):
        from visual_review import CHECKS
        def response(request, timeout):
            payload = json.loads(request.data); seen.append(payload)
            content = payload['messages'][1]['content']
            self.assertIsInstance(content, list)
            self.assertEqual(content[1]['type'], 'image_url')
            wire = json.loads(content[0]['text'])
            text = 'not a verdict' if malformed else json.dumps({'pages': [
                {'id': p['id'], 'checks': dict.fromkeys(CHECKS, not negative),
                 'issues': ['Unreadable figure labels.'] if negative else []} for p in wire['pages']]})
            return BytesIO(json.dumps({'choices': [{'message': {'content': text}, 'finish_reason': 'stop'}],
                'usage': {'prompt_tokens': 11, 'completion_tokens': 2, 'total_tokens': 13}}).encode())
        return response

    def native(self, api, callback):
        from contextlib import ExitStack
        stack = ExitStack()
        stack.enter_context(patch('reviewforge.open_chat_response', side_effect=callback))
        stack.enter_context(patch.object(api, 'transport_admission'))
        stack.enter_context(patch.object(api, 'refresh_allowance_metadata'))
        return stack

    def test_actual_gates_publish_and_resume_without_any_new_request(self):
        module = self.module()
        with tempfile.TemporaryDirectory() as tmp:
            scope, delivery, export, api = self.fixture(Path(tmp)); seen = []
            parent_bytes = (Path(scope.manifest['parent_run']) / 'autonomous_state.json').read_bytes()
            current = RevisionScope(scope.directory)
            current.state['calls'] += 7; current.save()  # Emulate newer native translation accounting.
            prior_calls = current.state['calls']
            with self.native(api, self.http(seen)):
                result = module.finish(scope, delivery, export, api)
            self.assertEqual(result['status'], 'FINAL_ARTIFACTS_VERIFIED')
            self.assertEqual(result['workflow_kind'], 'incremental_revision')
            self.assertEqual(result['scope_binding'], scope.manifest['scope_binding'])
            self.assertEqual(result['science']['scientific_status'], 'ALL_NATIVE_MODEL_GATES_PASSED')
            self.assertEqual(result['visual']['reviewed_pages'], 2)
            self.assertTrue(result['visual']['all_actual_page_images_inspected'])
            self.assertEqual(len(result['files']), 3)
            self.assertEqual(len(seen), 1)
            self.assertEqual(RevisionScope(scope.directory).state['calls'], prior_calls + 1)
            journal = (Path(scope.manifest['transport_root']) / 'requests.jsonl').read_text().splitlines()
            self.assertEqual(sum(json.loads(x)['scope'] == 'transport' and json.loads(x)['status'] == 'STARTED'
                                 for x in journal), 1)
            record = Path(result['files']['Review_EN_Final.pdf']['path']).parent / 'final_delivery_record.json'
            record_bytes = record.read_bytes()
            with self.native(api, lambda *args: self.fail('Completed page review was sent again')):
                again = module.finish(scope, delivery, export, api)
            self.assertEqual(again, result)
            self.assertEqual(record.read_bytes(), record_bytes)
            self.assertEqual((Path(scope.manifest['parent_run']) / 'autonomous_state.json').read_bytes(), parent_bytes)

    def test_raw_scientific_negative_blocks_even_when_pass_flags_remain(self):
        module = self.module()
        with tempfile.TemporaryDirectory() as tmp:
            scope, delivery, export, api = self.fixture(Path(tmp))
            history = scope.state['revision_targets']['expansion']['history'][-1]
            path = scope.directory / 'responses' / (history['binding'] + '.json')
            response = read(path); verdict = json.loads(response['text']); verdict['units'][0]['accepted'] = False
            response['text'] = json.dumps(verdict); response['text_sha256'] = sha(response['text']); atomic_json(path, response)
            result = module.finish(scope, delivery, export, api)
            self.assertEqual(result['status'], 'NEEDS_ATTENTION')
            self.assertEqual(result['blocking_stage'], 'SCIENTIFIC_REVIEW')
            self.assertFalse(result['final_delivery_complete'])

    def test_raw_translation_rejection_cannot_be_overridden_by_workflow_pass(self):
        module = self.module()
        with tempfile.TemporaryDirectory() as tmp:
            scope, delivery, export, api = self.fixture(Path(tmp))
            state = read(delivery.workflow / 'workflow.json')
            row = next(v for v in state['units'].values() if v.get('reviews'))
            path = delivery.workflow / 'responses' / (row['reviews'][-1] + '.json')
            response = read(path); response['text'] = response['text'].replace('1111', '0000'); atomic_json(path, response)
            result = module.finish(scope, delivery, export, api)
            self.assertEqual(result['status'], 'NEEDS_ATTENTION')
            self.assertEqual(result['blocking_stage'], 'TRANSLATION')

    def test_actual_publication_or_asset_changes_are_not_hidden_by_export_cache(self):
        module = self.module()
        for name in ['review_en.tex', 'review_zh.tex', 'figure_sources/plot.py']:
            with self.subTest(name=name), tempfile.TemporaryDirectory() as tmp:
                scope, delivery, export, api = self.fixture(Path(tmp))
                path = delivery.publication / name; path.write_bytes(path.read_bytes() + b'changed current asset')
                result = module.finish(scope, delivery, export, api)
                self.assertEqual(result['status'], 'NEEDS_ATTENTION')
                self.assertEqual(result['blocking_stage'], 'PUBLICATION')

    def test_visual_negative_and_protocol_cap_never_reroll_on_resume(self):
        module = self.module()
        for malformed, expected_calls, expected_status in [(False, 1, 'VISUAL_REVISION_REQUIRED'),
                                                            (True, 2, 'VISUAL_PROTOCOL_BLOCKED')]:
            with self.subTest(malformed=malformed), tempfile.TemporaryDirectory() as tmp:
                scope, delivery, export, api = self.fixture(Path(tmp)); seen = []
                with self.native(api, self.http(seen, negative=True, malformed=malformed)):
                    result = module.finish(scope, delivery, export, api)
                self.assertEqual(result['status'], 'NEEDS_ATTENTION')
                self.assertEqual(result['visual_status'], expected_status)
                self.assertEqual(len(seen), expected_calls)
                with self.native(api, lambda *args: self.fail('Negative/exhausted visual request rerolled')):
                    again = module.finish(scope, delivery, export, api)
                self.assertEqual(again['status'], 'NEEDS_ATTENTION')
                self.assertFalse((delivery.directory / 'scoped_final_delivery/final').exists())

    def test_changed_visual_raw_receipt_invalidates_completed_replay(self):
        module = self.module()
        with tempfile.TemporaryDirectory() as tmp:
            scope, delivery, export, api = self.fixture(Path(tmp)); seen = []
            with self.native(api, self.http(seen)): result = module.finish(scope, delivery, export, api)
            visual = Path(result['visual_directory']); path = next((visual / 'responses').glob('*.json'))
            response = read(path); response['text'] = 'forged result'; response['text_sha256'] = sha(response['text'])
            atomic_json(path, response)
            with self.native(api, lambda *args: self.fail('Changed visual receipt caused another request')):
                again = module.finish(scope, delivery, export, api)
            self.assertEqual(again['status'], 'NEEDS_ATTENTION')
            self.assertEqual(again['blocking_stage'], 'VISUAL_REVIEW')


    def test_formal_job_finishes_and_completed_replay_skips_translation_and_export(self):
        from incremental_workflow import execute_job, runtime_fingerprint
        import incremental_workflow
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); scope, delivery, export, api = self.fixture(root)
            job = root / 'job'; job.mkdir()
            atomic_json(job / 'job.json', {
                'runtime_files': runtime_fingerprint(Path(incremental_workflow.__file__).parent),
                'inputs': {}, 'scope_directory': str(scope.directory),
                'scope_binding': scope.manifest['scope_binding'],
                'scope_manifest_sha256': file_sha(scope.directory / 'manifest.json'),
                'env_file': 'unused', 'existing_delivery_directory': str(delivery.directory),
                'existing_delivery_manifest_sha256': file_sha(delivery.directory / 'manifest.json')})
            seen = []
            with self.native(api, self.http(seen)), \
                 patch('incremental_workflow.configure_free_api', return_value=api), \
                 patch('revision_delivery.RevisionDelivery.export', return_value=export):
                result = execute_job(job)
            self.assertEqual(result['status'], 'FINAL_ARTIFACTS_VERIFIED')
            self.assertEqual(len(seen), 1)
            with patch('incremental_workflow.configure_free_api', side_effect=AssertionError('Completed job created a client')), \
                 patch('revision_delivery.RevisionDelivery.translate', side_effect=AssertionError('Completed job translated again')), \
                 patch('revision_delivery.RevisionDelivery.export', side_effect=AssertionError('Completed job rebuilt export')):
                again = execute_job(job)
            self.assertEqual(again, result)
            self.assertEqual(read(job / 'status.json')['status'], 'FINAL_ARTIFACTS_VERIFIED')


if __name__ == '__main__':
    unittest.main()
