"""Crash-recoverable, source-bound application of actual coherence clearance.

The journal is durable before any native acceptance record changes. Replay makes
no model calls and changes only the three selected task outcome fields.
"""
import base64
import copy
import hashlib
import json
from pathlib import Path

from reviewforge import atomic_json


def _canonical(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                     separators=(',', ':')).encode('utf-8')).hexdigest()


def _read(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def _sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _path(run, relative):
    path = (run / relative).resolve()
    if not path.is_relative_to(run):
        raise ValueError('Coherence commit path escaped this run')
    return path


def _manifest(value):
    return _read(value) if isinstance(value, (str, Path)) else copy.deepcopy(value)


def _journal_path(run, manifest):
    return run / 'reports/coherence_commit' / (_canonical(manifest) + '.json')


def _source_binding(run, prepared, old_bytes):
    from synthesis_pipeline import digest, units, contract_digest, matrix_for_unit, unit_evidence
    from reviewforge_v4 import gate_block
    from manuscript_integrity import unique_label_targets
    manifest = prepared['manifest']
    old = json.loads(old_bytes.decode('utf-8'))
    if (prepared['binding_sha256'] != _canonical(manifest) or
            hashlib.sha256(old_bytes).hexdigest() != manifest['accepted_record_sha256'] or
            old != prepared['record']):
        raise ValueError('Exact original accepted bytes or prepared record changed')
    key = manifest['unit_id']
    source = (run / 'review_en.tex').read_text(encoding='utf-8')
    unit = next((u for u in units(source) if u['id'] == key), None)
    if unit is None:
        raise ValueError('Coherence commit source unit disappeared')
    candidate = (run / 'synthesis_candidates/accepted' / (key + '.tex')).read_text(encoding='utf-8')
    working = (run / 'synthesis_candidates' / (key + '.tex')).read_text(encoding='utf-8')
    plan = _read(run / 'synthesis_plan.json')
    argument = next(u for u in plan['units'] if u['id'] == key)
    expected = {'source_sha256': digest(source), 'unit_source_sha256': unit['source_sha256'],
                'candidate_sha256': digest(candidate),
                'contract_sha256': contract_digest(plan, matrix_for_unit(run, key), unit_evidence(run, unit, argument), key)}
    if (working != candidate or prepared['packet']['text'] != candidate or
            any(manifest.get(k) != v or old.get(k) != v for k, v in expected.items()) or
            old.get('status') != 'needs_revision' or old.get('open_major_issues') != [manifest['issue_id']] or
            not gate_block(unit['body'], candidate, known_reference_targets=unique_label_targets(source))[0]):
        raise ValueError('Source, candidate, contract or original rejection changed')
    negative = run / 'reports/coherence_cache' / (manifest['negative_input_sha256'] + '.json')
    prior = _path(run, manifest['prior_review_response']['path'])
    if (_sha(negative) != manifest['negative_cache_sha256'] or
            _sha(prior) != manifest['prior_review_response']['sha256']):
        raise ValueError('Immutable negative or prior independent response changed')


def _expected_restoration(prepared, proof):
    record = copy.deepcopy(prepared['record'])
    record['history'].append({'stage': 'coherence_resolution',
                              'resolved_issue_ids': [proof['resolved_issue_id']], 'evidence': proof})
    record.update(status='model_review_passed', open_major_issues=[], coherence_resolution=proof)
    return {'candidate_record': record, 'accepted_record': copy.deepcopy(record),
            'task_update': {'status': 'completed', 'open_major_issues': [], 'last_result': 'model_review_passed'},
            'resolution_record': proof}


def _snapshot(run, prepared, restoration, native=False):
    from autonomous_review import current_accepted_candidate
    from synthesis_pipeline import units, digest
    from figure_adaptation import adapt_coherence_packets
    source = (run / 'review_en.tex').read_text(encoding='utf-8')
    packets = []
    for unit in units(source):
        current = current_accepted_candidate(run, unit, source)
        if current is None and not native:
            from coherence_recovery import pending_revalidation_candidate
            current=pending_revalidation_candidate(run,unit,source,prepared)
        if unit['id'] == prepared['manifest']['unit_id'] and not native:
            current = prepared['packet']['text']
        if unit['id'] == prepared['manifest']['unit_id'] and current is None:
            raise ValueError('Restored native candidate failed the acceptance gate')
        packets.append({'unit_id': unit['id'], 'heading': unit['heading'],
                        'text': current if current is not None else unit['body'],
                        'review_status': 'model_review_passed' if current is not None else 'unreviewed_original'})
    return digest(json.dumps(adapt_coherence_packets(packets, run), sort_keys=True))


def _guard_state(current, baseline, key, update):
    for field in ('deadline', 'work_deadline', 'session_started', 'started',
                  'active_execution_lease', 'execution_lease_history'):
        if current.get(field) != baseline.get(field):
            raise ValueError('Coherence commit cannot change original clocks or execution lease')
    def guard(old, new, location=''):
        if isinstance(old, dict):
            if not isinstance(new, dict) or any(k not in new for k in old):
                raise ValueError('Coherence commit lost accounting state')
            for field, value in old.items():
                guard(value, new[field], location + '/' + field)
        elif isinstance(old, list):
            if not isinstance(new, list) or new[:len(old)] != old:
                raise ValueError('Coherence commit rewrote reservation/accounting history')
        elif isinstance(old, (int, float)) and not isinstance(old, bool):
            if not isinstance(new, (int, float)) or new < old:
                raise ValueError('Coherence commit refunded a cumulative counter')
        elif old != new:
            raise ValueError('Coherence commit changed model budget policy')
    for field, value in baseline.items():
        if 'budget' in field:
            # Caps, initial usage and policy remain exact; only histories append.
            def budget_guard(old, new):
                if isinstance(old, dict):
                    if not isinstance(new, dict) or any(k not in new for k in old):
                        raise ValueError('Model budget fields disappeared')
                    for k, v in old.items(): budget_guard(v, new[k])
                elif isinstance(old, list):
                    if not isinstance(new, list) or new[:len(old)] != old:
                        raise ValueError('Raw model reservations were rewritten')
                elif old != new: raise ValueError('Model caps or charged calls changed')
            budget_guard(value, current.get(field))
        elif any(word in field for word in ('calls', 'requests', 'counter', 'attempt', 'rounds')):
            guard(value, current.get(field), field)
    for unit_id, task in baseline.get('tasks', {}).items():
        present = current.get('tasks', {}).get(unit_id, {})
        for field, value in task.items():
            if any(word in field for word in ('visits', 'calls', 'failures', 'counter', 'attempt')):
                guard(value, present.get(field), unit_id + '/' + field)
    old_task = baseline['tasks'][key]
    task = current['tasks'][key]
    for field, value in update.items():
        if task.get(field) != old_task.get(field) and task.get(field) != value:
            raise ValueError('Selected task has an unknown concurrent outcome edit')


def _entry(run, path, new):
    path = _path(run, path)
    old = _read(path) if path.exists() else None
    return {'path': str(path.relative_to(run)), 'old_sha256': _canonical(old),
            'new_sha256': _canonical(new), 'new': copy.deepcopy(new), 'old_exists': path.exists()}


def _validate(run, state, journal, manifest):
    from coherence_recovery import validate_revalidation_evidence
    if (journal.get('version') != 1 or journal.get('status') not in ('pending', 'committed') or
            journal.get('binding_sha256') != _canonical(manifest) or journal['prepared']['manifest'] != manifest):
        raise ValueError('Coherence transaction journal binding changed')
    payload = {k: v for k, v in journal.items() if k not in ('status', 'payload_sha256')}
    if _canonical(payload) != journal.get('payload_sha256'):
        raise ValueError('Coherence transaction journal payload changed')
    old_bytes = base64.b64decode(journal['old_accepted_bytes_base64'], validate=True)
    prepared, restoration = journal['prepared'], journal['restoration']
    _source_binding(run, prepared, old_bytes)
    proof = validate_revalidation_evidence(run, prepared, _path(run, journal['first_cache_path']),
                                           _path(run, journal['complete_report_path']))
    if restoration != _expected_restoration(prepared, proof):
        raise ValueError('Restoration differs from exact original record plus actual clearance proof')
    key = manifest['unit_id']
    _guard_state(state, journal['state_guard'], key, restoration['task_update'])
    round_number = journal['state_guard'].get('coherence_rounds', 1)
    if (_path(run, journal['target_path']) != run / 'reports' / ('coherence_%02d.json' % round_number) or
            _path(run, journal['resolution_path']) != run / 'reports' / ('coherence_revalidation_%02d.json' % round_number) or
            _path(run, journal['complete_report_path']) == _path(run, journal['target_path'])):
        raise ValueError('Canonical transaction destinations changed')
    if (journal['final_report'].get('status') != 'complete' or
            journal['final_report'].get('revalidation') != proof or
            journal['final_report'].get('manuscript_snapshot_sha256') != _snapshot(run, prepared, restoration)):
        raise ValueError('Final coherence report is not derived from actual cleared native candidates')
    expected_paths = [str(Path('synthesis_candidates') / (key + '.json')),
                      str(Path('synthesis_candidates/accepted') / (key + '.json')),
                      journal['target_path'], journal['resolution_path']]
    expected_values = [restoration['candidate_record'], restoration['accepted_record'],
                       journal['final_report'], proof]
    if len(journal['files']) != 4:
        raise ValueError('Coherence transaction file inventory changed')
    for entry, relative, expected in zip(journal['files'], expected_paths, expected_values):
        path = _path(run, entry['path'])
        if path != _path(run, relative) or entry['new'] != expected or entry['new_sha256'] != _canonical(expected):
            raise ValueError('Coherence transaction write binding changed')
        current = _read(path) if path.exists() else None
        if _canonical(current) not in (entry['old_sha256'], entry['new_sha256']):
            raise ValueError('Refusing to overwrite unknown native coherence edits')
        if not path.exists() and entry['old_exists']:
            raise ValueError('Native coherence record disappeared')
    old_hash = _canonical(prepared['record'])
    if any(entry['old_sha256'] != old_hash for entry in journal['files'][:2]):
        raise ValueError('Original native records do not equal exact accepted snapshot')


def check_commit(run, state, manifest):
    """Validate an existing journal without changing a file or invoking a model."""
    run, manifest = Path(run).resolve(), _manifest(manifest)
    path = _journal_path(run, manifest)
    if not path.exists(): return {'exists': False, 'status': 'absent', 'path': str(path)}
    journal = _read(path)
    _validate(run, state, journal, manifest)
    return {'exists': True, 'status': journal['status'], 'path': str(path),
            'unit_id': manifest['unit_id'], 'binding_sha256': journal['binding_sha256']}


def recover_commit(run, state, manifest):
    """Idempotently finish a pending/committed valid transaction, without HTTP."""
    run, manifest = Path(run).resolve(), _manifest(manifest)
    path = _journal_path(run, manifest)
    if not path.exists(): return False
    journal = _read(path)
    _validate(run, state, journal, manifest)
    for index, entry in enumerate(journal['files']):
        if index == 2 and _snapshot(run, journal['prepared'], journal['restoration'], native=True) != journal['final_report']['manuscript_snapshot_sha256']:
            raise ValueError('Actual restored native snapshot differs from final report')
        target = _path(run, entry['path'])
        current_hash = _canonical(_read(target) if target.exists() else None)
        if current_hash not in (entry['old_sha256'], entry['new_sha256']):
            raise ValueError('Native coherence record changed during commit')
        if not target.exists() or _canonical(_read(target)) != entry['new_sha256']:
            atomic_json(target, entry['new'])
    state['tasks'][manifest['unit_id']].update(journal['restoration']['task_update'])
    atomic_json(run / 'autonomous_state.json', state)
    if journal['status'] != 'committed':
        journal['status'] = 'committed'
        atomic_json(path, journal)
    return True


def prepare_and_apply_commit(run, state, prepared, restoration, final_report, target):
    """Persist the write-ahead journal, then apply only validated native results."""
    run = Path(run).resolve()
    manifest = prepared['manifest']
    path = _journal_path(run, manifest)
    if path.exists():
        journal = _read(path)
        if (journal['prepared'] != prepared or journal['restoration'] != restoration or
                journal['final_report'] != final_report or _path(run, journal['target_path']) != _path(run, target)):
            raise ValueError('Existing coherence transaction cannot be replaced')
        recover_commit(run, state, manifest)
        return
    key, proof = manifest['unit_id'], restoration['resolution_record']
    accepted = run / 'synthesis_candidates/accepted' / (key + '.json')
    old_bytes = accepted.read_bytes()
    first_cache = 'reports/coherence_cache/' + proof['actual_coherence_input_sha256'] + '.json'
    complete_report = proof.get('complete_report_path') or proof.get('complete_report', {}).get('path')
    if not complete_report: raise ValueError('Immutable pre-resolution report path is required')
    target = _path(run, target)
    expected_target = run / 'reports' / ('coherence_%02d.json' % state.get('coherence_rounds', 1))
    if target != expected_target or target == _path(run, complete_report):
        raise ValueError('Canonical and immutable pre-resolution report paths must remain distinct')
    resolution = run / 'reports' / ('coherence_revalidation_%02d.json' % state.get('coherence_rounds', 1))
    if resolution.exists() and _read(resolution) != proof:
        raise ValueError('Resolution proof already has unknown edits')
    journal = {'version': 1, 'status': 'pending', 'binding_sha256': prepared['binding_sha256'],
               'prepared': copy.deepcopy(prepared), 'restoration': copy.deepcopy(restoration),
               'old_accepted_bytes_base64': base64.b64encode(old_bytes).decode('ascii'),
               'state_guard': copy.deepcopy(state), 'first_cache_path': first_cache,
               'complete_report_path': complete_report, 'target_path': str(target.relative_to(run)),
               'resolution_path': str(resolution.relative_to(run)), 'final_report': copy.deepcopy(final_report)}
    journal['files'] = [_entry(run, run / 'synthesis_candidates' / (key + '.json'), restoration['candidate_record']),
                        _entry(run, accepted, restoration['accepted_record']),
                        _entry(run, target, final_report), _entry(run, resolution, proof)]
    journal['payload_sha256'] = _canonical({k: v for k, v in journal.items() if k != 'status'})
    _validate(run, state, journal, manifest)
    atomic_json(path, journal)
    recover_commit(run, state, manifest)
