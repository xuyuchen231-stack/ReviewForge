import copy
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from reviewforge import atomic_json
# Load the real scope binding before fixture-local RevisionScope patches.
import revision_successor
from translation_workflow import document_units, sha, source_contract
from translation_receipts import publish
from translation_source_transition import source_binding, source_snapshot
from revision_delivery import (bibliography, _classification, actual,
                               prepare_delivery, RevisionDelivery, digest,
                               validate_checkpoint_delivery, localize_figures)


class RevisionDeliveryTests(unittest.TestCase):
    def test_bibliography_replacement_does_not_touch_scientific_prose(self):
        body = r'\documentclass[twocolumn]{article}\begin{document}Alpha \cite{a,b}.\begin{thebibliography}{9}\bibitem{a}Old.\end{thebibliography}\end{document}'
        replacement = r'\begin{thebibliography}{99}\bibitem{a}Verified A.\bibitem{b}Verified B.\end{thebibliography}'
        result = bibliography(body, replacement, [{'key': 'a'}, {'key': 'b'}])
        self.assertEqual(result.split(r'\begin{thebibliography}')[0], body.split(r'\begin{thebibliography}')[0])
        for invalid in [replacement.replace(r'\bibitem{b}', r'\bibitem{a}'), replacement + 'Extra prose']:
            with self.assertRaises(ValueError):
                bibliography(body, invalid, [{'key': 'a'}, {'key': 'b'}])

    def test_localization_changes_only_declared_graphic_path_atoms(self):
        source = 'Caption mentions figures/new.en.pdf.\n' + r'\includegraphics[width=\columnwidth]{figures/new.en.pdf}'
        result, report = localize_figures(source, {'figures/new.en.pdf': 'figures/new.zh.pdf'})
        self.assertEqual(result.splitlines()[0], source.splitlines()[0])
        self.assertIn(r'\includegraphics[width=\columnwidth]{figures/new.zh.pdf}', result)
        self.assertEqual(report['status'], 'PASS')
        with self.assertRaisesRegex(ValueError, 'absent'):
            localize_figures(source, {'absent.en.pdf': 'absent.zh.pdf'})

    def test_unbound_chinese_figure_cannot_be_localized(self):
        with tempfile.TemporaryDirectory() as folder:
            _, scope, bib, library, _ = self.fixture(folder)
            with patch('incremental_revision.RevisionScope', return_value=scope), self.assertRaisesRegex(ValueError, 'two explicit hashed assets'):
                prepare_delivery(scope.directory, bib, library, Path(folder) / 'delivery', requirements={'minimum_cited': 2},
                                 figure_pairs={'figures/new.en.pdf': 'figures/new.zh.pdf'})

    def test_identical_old_rejected_source_cannot_get_new_allowance(self):
        unit = document_units(r'\documentclass{article}\begin{document}The test measures growth.\end{document}', '')[0]
        with self.assertRaisesRegex(ValueError, 'no current exact independent'):
            _classification([unit], [unit], {}, {'units': {unit['id']: {'accepted': False}}})

    def test_older_archived_source_cannot_be_renamed_to_refresh_allowance(self):
        old = document_units(r'\documentclass{article}\begin{document}The test measures growth.\end{document}', '')[0]
        current = document_units(r'\documentclass{article}\begin{document}The revised test measures uptake.\end{document}', '')[0]
        with self.assertRaisesRegex(ValueError, 'Historical English has prior translation expenditure'):
            _classification([old], [current], {}, {'units': {current['id']: {'accepted': True}}}, {actual(old)})

    def test_whitespace_only_old_source_cannot_be_retranslated(self):
        old = document_units(r'\documentclass{article}\begin{document}The test measures growth.\end{document}', '')[0]
        new = dict(old, id='new', source=old['source'] + ' ')
        with self.assertRaisesRegex(ValueError, 'boundary whitespace'):
            _classification([new], [old], {}, {'units': {old['id']: {'accepted': True}}})

    def fixture(self, folder):
        root = Path(folder)
        run = root / 'parent'
        (run / 'output').mkdir(parents=True)
        source = ('\\documentclass[twocolumn]{article}\n\\begin{document}\n'
                  '\\section*{Abstract}\nA measured fermentation model describes growth.\n\n'
                  '\\section{Introduction}\nThe model conserves biomass \\cite{a}.\n\n'
                  '\\begin{thebibliography}{9}\n\\bibitem{a}Verified old source.\n\\end{thebibliography}\n\\end{document}\n')
        (run / 'output/review_en.tex').write_text(source, encoding='utf-8')
        context = 'Faithful scientific EN/ZH translation; MSE and RMSE are distinct.'
        units = document_units(source, context)
        native = run / 'reports/bilingual_workflow'
        native.mkdir(parents=True)
        state = {'units': {}, 'requests': {}, 'binding': source_binding(units, context),
                 'source_manifest': source_snapshot(units, context), 'started_epoch': 1, 'status': 'PASS'}
        for n, unit in enumerate(units):
            candidate = unit['source']
            for old, new in [('Abstract', '摘要'), ('A measured fermentation model describes growth.', '经测量的发酵模型描述生长。'),
                             ('Introduction', '引言'), ('The model conserves biomass ', '模型保持生物量守恒')]:
                candidate = candidate.replace(old, new)
            payload = {'context': context, 'units': [{'id': unit['id'], 'en': actual(unit),
                       'zh': actual(dict(unit, source=candidate))}]}
            system = 'Independent translation review'
            key = sha(json.dumps([system, payload, 'reviewer'], ensure_ascii=False, sort_keys=True))
            atomic_json(native / 'requests' / (key + '.json'), {'binding': key, 'system': system,
                'payload': payload, 'role': 'reviewer', 'ids': [unit['id']], 'epoch': n + 1})
            atomic_json(native / 'responses' / (key + '.json'), {'binding': key,
                'text': unit['id'] + '\t1111\t-', 'finish_reason': 'stop'})
            receipt = {'source_sha256': source_contract(unit), 'context_sha256': sha(context),
                       'candidate_sha256': sha(candidate), 'checks': '1111', 'issues': [], 'receipt_sha256': key}
            state['units'][unit['id']] = {'source_sha256': source_contract(unit), 'accepted': True,
                'candidate': candidate, 'candidate_sha256': sha(candidate), 'receipt': receipt,
                'drafts': ['prior-writer-' + str(n)], 'reviews': [key], 'history': []}
            state['requests'][key] = {'status': 'RETURNED', 'role': 'reviewer', 'ids': [unit['id']], 'epoch': n + 1}
        atomic_json(native / 'workflow.json', state)
        publish(units, state, context, native)
        atomic_json(run / 'autonomous_state.json', {'calls': 204, 'requests_attempted': 275})
        scope_root = root / 'scope'
        (scope_root / 'output').mkdir(parents=True)
        revised = source.replace('The model conserves biomass \\cite{a}.',
                                'The model conserves biomass \\cite{a}.\n\nNew independent evidence supports the rate comparison \\cite{b}.')
        (scope_root / 'output/review_en.tex').write_text(revised, encoding='utf-8')
        atomic_json(scope_root / 'manifest.json', {'bound': 'scope'})
        atomic_json(scope_root / 'result.json', {'status': 'model_review_passed', 'source_sha256': digest(scope_root / 'output/review_en.tex')})
        scope = type('Scope', (), {})()
        scope.directory = scope_root
        scope.manifest = {'parent_run': str(run), 'scope_binding': 'scope-binding', 'transport_root': str(root / 'transport'),
                          'targets': [{'id': 'new'}]}
        scope.state = {'status': 'model_review_passed', 'revision_targets': {'new': {'accepted': True},
                         'delta_consistency': {'accepted_source_sha256': digest(scope_root / 'output/review_en.tex')}}}
        scope.path = scope_root / 'autonomous_state.json'
        scope.state['revision_scope'] = {'directory': str(scope_root), 'binding': 'scope-binding'}
        scope.save = lambda: atomic_json(scope.path, scope.state)
        bibliography_path = root / 'bibliography.tex'
        bibliography_path.write_text('\\begin{thebibliography}{99}\n\\bibitem{a}Verified old source.\n\\bibitem{b}Verified new source.\n\\end{thebibliography}', encoding='utf-8')
        library = root / 'literature.json'
        atomic_json(library, [{'key': 'a', 'doi': '10.1234/a'}, {'key': 'b', 'doi': '10.1234/b'}])
        return run, scope, bibliography_path, library, source

    def test_preparation_reuses_only_exact_native_pairs_without_api(self):
        with tempfile.TemporaryDirectory() as folder:
            run, scope, bib, library, _ = self.fixture(folder)
            before = digest(run / 'reports/bilingual_workflow/workflow.json')
            with patch('incremental_revision.RevisionScope', return_value=scope):
                delivery = prepare_delivery(scope.directory, bib, library, Path(folder) / 'delivery', requirements={'minimum_cited': 2})
                _, proofs, historic = delivery.units_and_priors()
                self.assertTrue(proofs)
                self.assertTrue(historic)
                self.assertEqual(sum(row['disposition'] == 'genuine_revision_translation' for row in delivery.manifest['translation_units']), 1)
                self.assertEqual(delivery.accounting()['scope_counts']['parent_preserved']['units'], len(proofs))
                self.assertEqual(before, digest(run / 'reports/bilingual_workflow/workflow.json'))

    def asset_fixture(self, folder):
        _, scope, bib, library, _ = self.fixture(folder)
        source = Path(folder) / 'plot_helper.py'
        source.write_bytes(b'original immutable plotting helper\n')
        with patch('incremental_revision.RevisionScope', return_value=scope):
            delivery = prepare_delivery(scope.directory, bib, library, Path(folder) / 'delivery',
                requirements={'minimum_cited': 2}, assets={'figure_sources/plot_helper.py': source})
        return scope, delivery, source

    @staticmethod
    def asset_translation_response(system, payload, role):
        if role == 'reviewer':
            return '\n'.join(row['id'] + '\t1111\t-' for row in payload['units'])
        return '\n'.join('<u id="' + row['id'] + '">' + row['text'].replace(
            'New independent evidence supports the rate comparison ', '新的独立证据支持速率比较') + '</u>'
            for row in payload['units'])

    def test_changed_runtime_asset_resumes_from_exact_frozen_copy_without_retranslation(self):
        with tempfile.TemporaryDirectory() as folder:
            scope, delivery, source = self.asset_fixture(folder)
            with patch('incremental_revision.RevisionScope', return_value=scope):
                self.assertEqual(delivery.translate(self.asset_translation_response)['status'], 'PASS')
                frozen = delivery.publication / 'figure_sources/plot_helper.py'
                frozen_bytes = frozen.read_bytes()
                manifest_bytes = (delivery.directory / 'manifest.json').read_bytes()
                history = json.loads((delivery.workflow / 'workflow.json').read_text(encoding='utf-8'))
                source.write_bytes(b'new runtime plotting helper\n')
                try:
                    resumed = RevisionDelivery(delivery.directory)
                    result = resumed.translate(lambda *args: self.fail('Accepted translation was repeated'))
                except (ValueError, OSError) as exc:
                    self.fail('Exact frozen asset must survive a runtime source update: ' + str(exc))
                self.assertEqual(result['status'], 'PASS')
                self.assertEqual(frozen.read_bytes(), frozen_bytes)
                self.assertEqual((delivery.directory / 'manifest.json').read_bytes(), manifest_bytes)
                resumed_history = json.loads((delivery.workflow / 'workflow.json').read_text(encoding='utf-8'))
                self.assertEqual(resumed_history['requests'], history['requests'])
                self.assertEqual(resumed_history['units'], history['units'])

    def test_missing_original_asset_accepts_its_exact_frozen_copy(self):
        with tempfile.TemporaryDirectory() as folder:
            scope, delivery, source = self.asset_fixture(folder)
            frozen = delivery.publication / 'figure_sources/plot_helper.py'
            frozen.parent.mkdir(parents=True)
            frozen.write_bytes(source.read_bytes())
            source.unlink()
            with patch('incremental_revision.RevisionScope', return_value=scope):
                try:
                    RevisionDelivery(delivery.directory)
                except (ValueError, OSError) as exc:
                    self.fail('Exact frozen copy must remain usable when the original is absent: ' + str(exc))

    def test_changed_original_cannot_use_a_missing_or_changed_frozen_asset(self):
        for frozen_bytes in [None, b'changed frozen helper\n']:
            with self.subTest(frozen_bytes=frozen_bytes), tempfile.TemporaryDirectory() as folder:
                scope, delivery, source = self.asset_fixture(folder)
                source.write_bytes(b'changed original helper\n')
                if frozen_bytes is not None:
                    frozen = delivery.publication / 'figure_sources/plot_helper.py'
                    frozen.parent.mkdir(parents=True)
                    frozen.write_bytes(frozen_bytes)
                with patch('incremental_revision.RevisionScope', return_value=scope):
                    with self.assertRaisesRegex(ValueError, 'Source-bound revision figure/dependency changed'):
                        RevisionDelivery(delivery.directory)

    def test_asset_relative_path_escape_is_rejected_even_with_matching_original(self):
        for name in ['../escape.py', '/absolute.py', 'C:\\escape.py', 'figure_sources/helper.py:stream']:
            with self.subTest(name=name), tempfile.TemporaryDirectory() as folder:
                scope, delivery, _ = self.asset_fixture(folder)
                manifest = delivery.manifest
                manifest['assets'] = {name: next(iter(manifest['assets'].values()))}
                manifest['binding'] = sha(json.dumps({k: v for k, v in manifest.items() if k != 'binding'},
                                                    ensure_ascii=False, sort_keys=True))
                atomic_json(delivery.directory / 'manifest.json', manifest)
                with patch('incremental_revision.RevisionScope', return_value=scope):
                    with self.assertRaisesRegex(ValueError, 'portable revision asset|Unsafe revision asset'):
                        RevisionDelivery(delivery.directory)

    def test_asset_source_or_frozen_directory_link_is_rejected(self):
        for location in ['source', 'frozen']:
            with self.subTest(location=location), tempfile.TemporaryDirectory() as folder:
                scope, delivery, source = self.asset_fixture(folder)
                real = Path(folder) / 'real_assets'
                real.mkdir()
                (real / 'plot_helper.py').write_bytes(source.read_bytes())
                link = Path(folder) / 'linked_assets' if location == 'source' else delivery.publication / 'figure_sources'
                link.parent.mkdir(parents=True, exist_ok=True)
                try:
                    link.symlink_to(real, target_is_directory=True)
                except OSError as exc:
                    if os.name != 'nt':
                        self.skipTest('Directory symlink unavailable: ' + str(exc))
                    made = subprocess.run(['cmd.exe', '/d', '/c', 'mklink', '/J', str(link), str(real)],
                                          capture_output=True)
                    if made.returncode:
                        self.skipTest('Directory symlink/junction unavailable')
                try:
                    if location == 'source':
                        manifest = delivery.manifest
                        manifest['assets']['figure_sources/plot_helper.py']['source'] = str(link / 'plot_helper.py')
                        manifest['binding'] = sha(json.dumps({k: v for k, v in manifest.items() if k != 'binding'},
                                                            ensure_ascii=False, sort_keys=True))
                        atomic_json(delivery.directory / 'manifest.json', manifest)
                    with patch('incremental_revision.RevisionScope', return_value=scope):
                        with self.assertRaisesRegex(ValueError, 'symlink|reparse'):
                            RevisionDelivery(delivery.directory)
                finally:
                    if link.is_symlink():
                        link.unlink()
                    else:
                        link.rmdir()

    def test_later_negative_wins_and_parent_history_is_immutable(self):
        with tempfile.TemporaryDirectory() as folder:
            run, scope, bib, library, _ = self.fixture(folder)
            with patch('incremental_revision.RevisionScope', return_value=scope):
                delivery = prepare_delivery(scope.directory, bib, library, Path(folder) / 'delivery', requirements={'minimum_cited': 2})
                old = read = json.loads((run / 'reports/bilingual_workflow/workflow.json').read_text(encoding='utf-8'))
                old['units'][next(iter(old['units']))]['accepted'] = False
                atomic_json(run / 'reports/bilingual_workflow/workflow.json', old)
                with self.assertRaisesRegex(ValueError, 'Parent translation history changed'):
                    delivery.verify()

    def test_failed_scientific_scope_cannot_start_translation(self):
        with tempfile.TemporaryDirectory() as folder:
            _, scope, bib, library, _ = self.fixture(folder)
            scope.state['revision_targets']['new']['accepted'] = False
            with patch('incremental_revision.RevisionScope', return_value=scope), self.assertRaisesRegex(ValueError, 'scientific delta'):
                prepare_delivery(scope.directory, bib, library, Path(folder) / 'delivery', requirements={'minimum_cited': 2})

    def test_requested_reference_minimum_blocks_preparation(self):
        with tempfile.TemporaryDirectory() as folder:
            _, scope, bib, library, _ = self.fixture(folder)
            with patch('incremental_revision.RevisionScope', return_value=scope), self.assertRaisesRegex(ValueError, 'minimum_cited_works'):
                prepare_delivery(scope.directory, bib, library, Path(folder) / 'delivery')

    def test_actual_translation_uses_only_new_units_and_resume_sends_nothing(self):
        with tempfile.TemporaryDirectory() as folder:
            run, scope, bib, library, _ = self.fixture(folder)
            old_hash = digest(run / 'reports/bilingual_workflow/workflow.json')
            calls = []
            def call(system, payload, role):
                calls.append((role, [row['id'] for row in payload['units']]))
                if role == 'reviewer':
                    return '\n'.join(row['id'] + '\t1111\t-' for row in payload['units'])
                return '\n'.join('<u id="' + row['id'] + '">' + row['text'].replace(
                    'New independent evidence supports the rate comparison ', '新的独立证据支持速率比较') + '</u>'
                    for row in payload['units'])
            with patch('incremental_revision.RevisionScope', return_value=scope):
                delivery = prepare_delivery(scope.directory, bib, library, Path(folder) / 'delivery', requirements={'minimum_cited': 2})
                report = delivery.translate(call)
                self.assertEqual(report['status'], 'PASS')
                self.assertEqual(len(calls), 2)
                self.assertEqual([role for role, _ in calls], ['writer', 'reviewer'])
                self.assertTrue(all(len(ids) == 1 for _, ids in calls))
                saved = (delivery.publication / 'review_zh.tex').read_bytes()
                delivery.translate(lambda *args: self.fail('Resume repeated an accepted translation'))
                self.assertEqual(saved, (delivery.publication / 'review_zh.tex').read_bytes())
                self.assertEqual(old_hash, digest(run / 'reports/bilingual_workflow/workflow.json'))

    def test_independent_rejection_stays_unaccepted_at_normal_cap(self):
        with tempfile.TemporaryDirectory() as folder:
            run, scope, bib, library, _ = self.fixture(folder)
            calls = []
            def call(system, payload, role):
                calls.append(role)
                if role == 'reviewer':
                    return '\n'.join(row['id'] + '\t0111\tScientific meaning changed' for row in payload['units'])
                suffix = '独立证据支持速率比较' if calls.count('writer') == 1 else '独立证据支持对速率的比较'
                return '\n'.join('<u id="' + row['id'] + '">' + row['text'].replace(
                    'New independent evidence supports the rate comparison ', suffix) + '</u>'
                    for row in payload['units'])
            with patch('incremental_revision.RevisionScope', return_value=scope):
                delivery = prepare_delivery(scope.directory, bib, library, Path(folder) / 'delivery', requirements={'minimum_cited': 2})
                with self.assertRaisesRegex(ValueError, 'unresolved within preserved limits'):
                    delivery.translate(call)
                current = json.loads((delivery.workflow / 'workflow.json').read_text(encoding='utf-8'))
                self.assertLessEqual(calls.count('writer'), 2)
                self.assertLessEqual(calls.count('reviewer'), 2)
                self.assertEqual(current['status'], 'UNRESOLVED')
                with self.assertRaisesRegex(ValueError, 'independently pass'):
                    delivery.export()

    def test_native_delivery_admission_binds_exact_reserved_exchange(self):
        with tempfile.TemporaryDirectory() as folder:
            _, scope, bib, library, _ = self.fixture(folder)
            api = type('API', (), {'transport_retry_root': scope.manifest['transport_root'], 'last_finish_reason': 'stop'})()
            seen = []
            def checkpoint(api, state, path, system, wire, role):
                self.assertTrue(validate_checkpoint_delivery(state, path, wire, role, api.transport_retry_root))
                bad = dict(wire, revision_delivery_request_binding='another')
                with self.assertRaisesRegex(ValueError, 'exact bound reserved'):
                    validate_checkpoint_delivery(state, path, bad, role, api.transport_retry_root)
                from evidence_transport import decode_context_payload
                payload = decode_context_payload(wire['translation_request'])
                seen.append(role)
                if role == 'reviewer':
                    return '\n'.join(row['id'] + '\t1111\t-' for row in payload['units'])
                return '\n'.join('<u id="' + row['id'] + '">' + row['text'].replace(
                    'New independent evidence supports the rate comparison ', '新的独立证据支持速率比较') + '</u>'
                    for row in payload['units'])
            with patch('incremental_revision.RevisionScope', return_value=scope), patch('autonomous_review.checkpoint_call', side_effect=checkpoint):
                delivery = prepare_delivery(scope.directory, bib, library, Path(folder) / 'delivery', requirements={'minimum_cited': 2})
                report = delivery.translate(delivery.sender(api))
                self.assertEqual(report['status'], 'PASS')
                self.assertEqual(seen, ['writer', 'reviewer'])
                self.assertNotIn('active_revision_delivery_request', scope.state)

    def test_closed_network_failure_resumes_same_translation_reservation(self):
        with tempfile.TemporaryDirectory() as folder:
            _, scope, bib, library, _ = self.fixture(folder)
            def offline(*args):
                raise ConnectionError('Synthetic closed transport failure')
            with patch('incremental_revision.RevisionScope', return_value=scope):
                delivery = prepare_delivery(scope.directory, bib, library, Path(folder) / 'delivery', requirements={'minimum_cited': 2})
                with self.assertRaises(ConnectionError):
                    delivery.translate(offline)
                state = json.loads((delivery.workflow / 'workflow.json').read_text(encoding='utf-8'))
                key = next(iter(state['requests']))
                request = json.loads((delivery.workflow / 'requests' / (key + '.json')).read_text(encoding='utf-8'))
                from translation_transport_recovery import translation_wire_binding
                wire = translation_wire_binding(request['system'], request['payload'], request['role'])
                root = Path(scope.manifest['transport_root'])
                (root / 'transport_attempts').mkdir(parents=True)
                rows = []
                for kind in ('logical', 'transport'):
                    common = {'request_id': kind, 'scope': kind, 'binding': wire, 'role': 'writer'}
                    rows += [{**common, 'status': 'STARTED'}, {**common, 'status': 'FAILED',
                        'error_type': 'ConnectionError', 'charge_unknown': True,
                        'usage': {}, 'provider': 'primary', 'model': 'synthetic:free'}]
                (root / 'requests.jsonl').write_text(''.join(json.dumps(row) + '\n' for row in rows), encoding='utf-8')
                atomic_json(root / 'transport_attempts' / (wire + '.json'), {'total': 1, 'chargeable_or_unknown': 1})
                self.assertTrue(delivery.pending_transport_recovery())
                def success(system, payload, role):
                    if role == 'reviewer':
                        return '\n'.join(row['id'] + '\t1111\t-' for row in payload['units'])
                    return '\n'.join('<u id="' + row['id'] + '">' + row['text'].replace(
                        'New independent evidence supports the rate comparison ', '新的独立证据支持速率比较') + '</u>'
                        for row in payload['units'])
                self.assertEqual(delivery.translate(success)['status'], 'PASS')
                current = json.loads((delivery.workflow / 'workflow.json').read_text(encoding='utf-8'))
                self.assertIn(key, current['requests'])
                self.assertEqual(sum(row['role'] == 'writer' for row in current['requests'].values()), 1)


if __name__ == '__main__':
    unittest.main()
