"""Finalize an actual incremental revision after every bound native gate.

No fresh run, approval flag, budget reset or additional scientific review is
created here. All-page image review keeps its original two-attempt batch ledger.
"""
import json
import re
from pathlib import Path

from reviewforge import atomic_json
from incremental_revision import RevisionScope, canonical, file_sha, read, sha


class GateError(ValueError):
    def __init__(self, stage, error):
        self.stage = stage
        super().__init__(str(error))


def _gate(stage, operation):
    try:
        return operation()
    except (ValueError, OSError, KeyError, TypeError) as exc:
        raise GateError(stage, exc) from exc


def _approved_chinese(english, context, proofs):
    """Read-only assembly from already verified complete-unit candidates."""
    from translation_pipeline import mask_tex, prose_units, TOKEN, group_end
    def fragment(text):
        masked, saved = mask_tex(text); result = []
        for unit in prose_units(masked):
            if re.search(r'[A-Za-z]{2}', TOKEN.sub('', unit)):
                key = sha(context + '\0' + unit)[:16]
                candidate = proofs[key]['candidate']
                unit = re.match(r'\s*', unit).group() + candidate.strip() + re.search(r'\s*$', unit).group()
            result.append(unit)
        return TOKEN.sub(lambda m: saved[int(m.group()[9:15])], ''.join(result))
    start = english.index(r'\begin{document}'); end = english.rindex(r'\end{document}')
    preamble = english[:start]
    title = re.search(r'\\title(?:\[[^]]*\])?\{', preamble)
    if title:
        stop = group_end(preamble, title.end() - 1)
        preamble = preamble[:title.end()] + fragment(preamble[title.end():stop - 1]) + preamble[stop - 1:]
    if not re.search(r'\\(?:usepackage(?:\[[^]]*\])?\{[^}]*ctex|documentclass(?:\[[^]]*\])?\{ctex)', preamble):
        preamble += '\\usepackage[UTF8]{ctex}\n'
    return preamble + fragment(english[start:end]) + english[end:]


def _science(scope, delivery):
    from revision_successor import verified_parent_science
    if (delivery.manifest['scope_binding'] != scope.manifest['scope_binding'] or
            Path(delivery.manifest['scope_directory']).resolve() != scope.directory):
        raise ValueError('Final delivery belongs to another actual scientific scope')
    verified_parent_science(scope)
    return {'scientific_status': 'ALL_NATIVE_MODEL_GATES_PASSED',
            'approval_kind': 'actual_incremental_changed_passages_and_delta_consistency',
            'scope_binding': scope.manifest['scope_binding'],
            'scope_manifest_sha256': file_sha(scope.directory / 'manifest.json'),
            'scientific_result_sha256': file_sha(scope.directory / 'result.json'),
            'source_sha256': file_sha(scope.directory / 'output/review_en.tex'),
            'expert_verified': False}


def _translation(delivery):
    from revision_successor import verify_parent_translation
    from revision_delivery import _pair_proofs, _source_snapshot_units
    from translation_workflow import document_units, source_contract
    verify_parent_translation(delivery)
    state = read(delivery.workflow / 'workflow.json')
    _, context = _source_snapshot_units(state)
    if context != delivery.manifest['parent_translation_context']:
        raise ValueError('Current translation context differs from its bound delivery')
    english = (delivery.directory / 'publication_english.tex').read_text(encoding='utf-8')
    units = document_units(english, context)
    proofs = _pair_proofs(units, context, delivery.workflow, state)
    bound = {}
    for unit in units:
        record = state['units'][unit['id']]; proof = proofs[unit['id']]
        if (record.get('candidate') != proof['candidate'] or record.get('source_sha256') != source_contract(unit)
                or record.get('receipt', {}).get('receipt_sha256') != proof['receipt_sha256']):
            raise ValueError('Current translation candidate differs from its actual independent receipt')
        bound[unit['id']] = {'source_sha256': source_contract(unit),
            'candidate_sha256': sha(proof['candidate']), 'receipt_sha256': proof['receipt_sha256']}
    report = {'status': 'PASS', 'units': len(units), 'accepted': len(proofs),
              'workflow_sha256': file_sha(delivery.workflow / 'workflow.json'),
              'actual_pair_receipts_sha256': canonical(bound)}
    return report, english, context, proofs


def _publication(delivery, english, context, proofs):
    from revision_delivery import localize_figures, _asset_relative_path
    texts = {lang: (delivery.publication / ('review_' + lang + '.tex')).read_text(encoding='utf-8')
             for lang in ['en', 'zh']}
    if (texts['en'] != english or file_sha(delivery.publication / 'review_en.tex') !=
            delivery.manifest['publication_english_sha256']):
        raise ValueError('Actual English publication differs from the immutable reviewed version')
    chinese, _ = localize_figures(_approved_chinese(english, context, proofs), delivery.manifest.get('figure_pairs', {}))
    if texts['zh'] != chinese:
        raise ValueError('Actual Chinese publication differs from its complete reviewed pair assembly')
    for name, asset in delivery.manifest['assets'].items():
        delivery._resolve_asset(name, asset)
        if file_sha(delivery.publication / _asset_relative_path(name)) != asset['sha256']:
            raise ValueError('Actual publication scientific asset differs from its bound source: ' + name)
    hashes = {lang: file_sha(delivery.publication / ('review_' + lang + '.tex')) for lang in ['en', 'zh']}
    provenance = read(delivery.publication / 'translation_provenance.json')
    if (provenance.get('english_sha256') != hashes['en'] or provenance.get('chinese_sha256') != hashes['zh']
            or provenance.get('revision_scope_binding') != delivery.manifest['scope_binding']
            or provenance.get('bilingual_workflow_sha256') != file_sha(delivery.workflow / 'workflow.json')):
        raise ValueError('Actual publication provenance differs from its reviewed bilingual sources')
    return texts, hashes


def _requirements(delivery, texts):
    from manuscript_requirements import audit
    library = read(delivery.directory / 'literature.json')
    checks = {lang: audit(text, delivery.manifest['requirements'], library, lang) for lang, text in texts.items()}
    if any(row['status'] != 'PASS' for row in checks.values()):
        raise ValueError('Actual bilingual publication requirements failed')
    return checks


def _export(export, hashes):
    from portable_export import verified_cache
    actual = verified_cache(export['directory'], export['binding'])
    if actual.get('native_source_sha256') != hashes:
        raise ValueError('Portable export belongs to different actual bilingual source files')
    return actual


def _visual_receipts(export, directory, result):
    """Verify real raw decisions for every actual page, including cache replay."""
    from visual_review import prepare, SYSTEM, _validate_pages
    from response_helpers import parse_json_response
    if not (directory / 'workflow.json').is_file() or not (directory / 'manifest.json').is_file():
        raise ValueError('Missing actual all-page visual review ledger')
    manifest = prepare(export, directory); state = read(directory / 'workflow.json')
    expected = {canonical([manifest['binding'], [p['id'] for p in batch]]): batch for batch in manifest['batches']}
    if state.get('binding') != manifest['binding'] or set(state.get('batches', {})) != set(expected):
        raise ValueError('Actual visual page batch coverage changed')
    covered = []
    for batch_key, pages in expected.items():
        record = state['batches'][batch_key]; history = record.get('history', [])
        if (record.get('status') != 'PASS' or record.get('pages') != [p['id'] for p in pages]
                or not history or history[-1].get('accepted') is not True
                or history[-1].get('protocol_error') or not 1 <= len(record.get('attempts', [])) <= 2):
            raise ValueError('Visual batch lacks its original bounded actual independent pass')
        receipt = history[-1]; key = receipt.get('binding', '')
        if not re.fullmatch(r'[0-9a-f]{64}', key) or record['attempts'][-1] != key:
            raise ValueError('Actual visual review reservation changed')
        request = read(directory / 'requests' / (key + '.json'))
        payload = request['payload']
        core = {'visual_request': {'root': manifest['root'], 'images': [p['image'] for p in pages],
                'model': manifest['model'], 'manifest_sha256': file_sha(directory / 'manifest.json')},
                'pages': [{k: v for k, v in p.items() if k != 'image'} for p in pages],
                'visual_scope_binding': manifest['binding'], 'visual_directory': str(directory)}
        if 'format_retry' in payload:
            if not any(h.get('protocol_error') and h.get('error') == payload['format_retry'] for h in history[:-1]):
                raise ValueError('Visual retry has no original format-error reservation')
            core['format_retry'] = payload['format_retry']
        if (payload != core or request.get('system') != SYSTEM or request.get('role') != 'reviewer'
                or request.get('batch') != batch_key or request.get('binding') != key
                or key != canonical([manifest['binding'], SYSTEM, payload, 'reviewer'])
                or state['requests'].get(key, {}).get('status') != 'RETURNED'
                or state['requests'][key].get('batch') != batch_key):
            raise ValueError('Actual visual request is not bound to these exact page images')
        response_path = directory / 'responses' / (key + '.json'); response = read(response_path)
        if (file_sha(response_path) != receipt.get('response_sha256') or response.get('binding') != key
                or response.get('text_sha256') != sha(response.get('text', '')) or response.get('finish_reason') == 'length'):
            raise ValueError('Actual visual response receipt changed')
        verdict = parse_json_response(response['text'])[0]
        if verdict != receipt.get('verdict') or not _validate_pages(verdict, pages):
            raise ValueError('Actual visual raw response does not independently pass every page')
        covered.extend(record['pages'])
    expected_pages = [p['id'] for p in manifest['pages']]
    if (sorted(covered) != sorted(expected_pages) or result.get('status') != 'MODEL_VISUAL_PASS'
            or result.get('all_actual_page_images_inspected') is not True
            or result.get('reviewed_pages') != len(expected_pages) or result.get('total_pages') != len(expected_pages)
            or result.get('pdfs') != manifest['pdfs'] or result.get('binding') != manifest['binding']
            or result.get('manifest_sha256') != file_sha(directory / 'manifest.json')
            or result.get('workflow_sha256') != file_sha(directory / 'workflow.json')):
        raise ValueError('Complete exact all-page visual receipt is missing or stale')
    return True


def _final_files(outcome, directory, export):
    expected = {'Review_' + lang.upper() + '_Final.pdf': row['pdf_sha256']
                for lang, row in export['clean_builds'].items()}
    expected['Overleaf_EN_ZH_Final.zip'] = export['archive_sha256']
    if set(outcome.get('files', {})) != set(expected):
        raise ValueError('Final scoped artifact inventory changed')
    for name, digest in expected.items():
        row = outcome['files'][name]; target = directory / 'final' / name
        if Path(row['path']).resolve() != target.resolve() or row.get('sha256') != digest or file_sha(target) != digest:
            raise ValueError('Final scoped artifact differs from its exact checked export')
    if read(directory / 'final/final_delivery_record.json') != outcome:
        raise ValueError('Final scoped delivery record changed')


def finish(scope, delivery, export, api):
    """Called under the original job lock; only native visual sends may occur."""
    directory = delivery.directory / 'scoped_final_delivery'; path = directory / 'result.json'
    prior = read(path) if path.is_file() else None
    outcome = {'workflow_kind': 'incremental_revision', 'scope_binding': scope.manifest['scope_binding'],
               'scope_directory': str(scope.directory), 'delivery_directory': str(delivery.directory),
               'status': 'NEEDS_ATTENTION', 'final_delivery_complete': False, 'expert_verified': False}
    try:
        # Translation/native calls update a separately loaded scope. Never save
        # the pre-translation object's old counters through the visual sender.
        scope = _gate('SCIENTIFIC_REVIEW', lambda: RevisionScope(scope.directory))
        outcome['science'] = _gate('SCIENTIFIC_REVIEW', lambda: _science(scope, delivery))
        translation, english, context, proofs = _gate('TRANSLATION', lambda: _translation(delivery))
        outcome['translation'] = translation
        texts, hashes = _gate('PUBLICATION', lambda: _publication(delivery, english, context, proofs))
        outcome['publication_source_sha256'] = hashes
        outcome['requirements'] = _gate('PUBLICATION_REQUIREMENTS', lambda: _requirements(delivery, texts))
        outcome['export'] = _gate('EXPORT', lambda: _export(export, hashes))
        visual_directory = delivery.directory / 'visual_review'
        outcome['visual_directory'] = str(visual_directory)
        if prior and prior.get('status') == 'FINAL_ARTIFACTS_VERIFIED':
            for field in ['workflow_kind', 'scope_binding', 'science', 'translation', 'publication_source_sha256', 'requirements']:
                if prior.get(field) != outcome[field]:
                    raise GateError('FINAL_REPLAY', 'Completed scoped gate binding changed: ' + field)
            _gate('VISUAL_REVIEW', lambda: _visual_receipts(outcome['export'], visual_directory, prior['visual']))
            _gate('FINAL_REPLAY', lambda: _final_files(prior, directory, outcome['export']))
            return prior
        from visual_review import review_export, sender
        try:
            visual = review_export(outcome['export'], visual_directory,
                sender(api, scope.state, scope.path, visual_directory), scope.state, scope.path)
        except Exception as exc:
            # Never serialize a provider error body or reroll an unknown send.
            raise GateError('VISUAL_REVIEW', 'Actual page-image review has no verified return: ' + type(exc).__name__) from exc
        outcome.update(visual=visual, visual_status=visual['status'], actual_visual_review_required=True)
        if visual['status'] != 'MODEL_VISUAL_PASS':
            outcome.update(blocking_stage='VISUAL_REVIEW', reason=visual['status'])
        else:
            _gate('VISUAL_REVIEW', lambda: _visual_receipts(outcome['export'], visual_directory, visual))
            from fresh_delivery import finalize_export
            outcome = _gate('FINAL_EXPORT', lambda: finalize_export(outcome, directory))
    except GateError as exc:
        outcome.update(status='NEEDS_ATTENTION', final_delivery_complete=False,
                       blocking_stage=exc.stage, reason=str(exc))
    # Keep a previously completed final record intact if later files are stale.
    target = directory / 'verification_failure.json' if prior and prior.get('final_delivery_complete') else path
    atomic_json(target, outcome)
    return outcome


def completed(scope, delivery):
    """Verify a completed replay without constructing an API or rerunning work."""
    path = delivery.directory / 'scoped_final_delivery/result.json'
    if not path.is_file(): return None
    prior = read(path)
    if prior.get('status') != 'FINAL_ARTIFACTS_VERIFIED': return None
    return finish(scope, delivery, prior['export'], None)
