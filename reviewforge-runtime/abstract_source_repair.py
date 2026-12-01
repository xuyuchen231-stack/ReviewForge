"""One source-backed Abstract correction using its last original reviewer slot.

The old conclusion review remains historical. A changed Abstract requires its
own actual source resolution; old text, reviews and source findings are retained.
"""
import base64
import copy
import hashlib
import json
from pathlib import Path

from reviewforge import atomic_json, extract_json
import scoped_coherence_delta as delta


def sha_text(text): return hashlib.sha256(text.encode('utf-8')).hexdigest()
def _read(path): return json.loads(Path(path).read_text(encoding='utf-8'))
def _raw(row): return base64.b64decode(row, validate=True)
def _enc(raw): return base64.b64encode(raw).decode('ascii')
def _lf(value): return json.dumps(value, ensure_ascii=False, indent=2).encode('utf-8')
def _directory(run, prepared): return Path(run) / 'reports/abstract_source_repair' / prepared['binding_sha256']


REVIEW_SUFFIX = ''' This review resolves one actual source attribution finding in the Abstract.
Read the full candidate, exact primary quotations and current_conclusion. The only changed phrase replaces
methanol overestimation with biomass-profile adjustment during retraining after offline samples.
Keep all five existing criteria and explicitly resolve or retain the exact supplied source issue.
Also return source_correction_check:{status:pass|fail,issue_id:exact source issue,explanation,
source_quote_ids:[exact_primary_quotes IDs],candidate_passage_ids:[review_passage_options IDs],
conclusion_passage_ids:[current_conclusion_passage_options IDs]}. Quote the corrected phrase via its passage IDs,
and assess its source support and consistency with the actual conclusion. A scientific negative is valid.
No new writer, visit or global review round is authorized; do not force acceptance.'''


def validate_abstract_review(verdict, prepared, require_pass=False):
    from synthesis_pipeline import validate_review_response, review_verdict, review_passage_options
    candidate_options={row['id']:row['passage'] for row in review_passage_options(prepared['candidate'])}
    conclusion_options={row['id']:row['passage'] for row in review_passage_options(prepared['conclusion'])}
    # A resolution may cite both supplied units. Keep its candidate evidence in
    # the existing schema, retaining separately every actual conclusion quote.
    # The durable raw response is unchanged; no opinion or evidence is added.
    for row in verdict.get('resolutions',[]):
        if not isinstance(row,dict) or 'passage_ids' not in row:continue
        ids=row['passage_ids']
        if not isinstance(ids,list) or not ids or any(not isinstance(key,str) or key not in candidate_options and key not in conclusion_options for key in ids):
            raise ValueError('Resolution selects an unknown supplied passage')
        if any(key in candidate_options and key in conclusion_options and candidate_options[key]!=conclusion_options[key] for key in ids):
            raise ValueError('Resolution passage identity is ambiguous across supplied units')
        candidate_ids=[key for key in ids if key in candidate_options]
        conclusion_ids=[key for key in ids if key not in candidate_options]
        if not candidate_ids:raise ValueError('Resolution must retain actual candidate evidence')
        row['passage_ids']=candidate_ids
        if conclusion_ids and 'conclusion_passage_ids' in row and row['conclusion_passage_ids']!=conclusion_ids:
            raise ValueError('Resolution conclusion passage IDs conflict')
        if conclusion_ids:row['conclusion_passage_ids']=conclusion_ids
        if 'conclusion_passage_ids' in row:
            selected=row['conclusion_passage_ids']
            if not isinstance(selected,list) or not selected or any(not isinstance(key,str) or key not in conclusion_options for key in selected):
                raise ValueError('Resolution selects an unknown conclusion passage')
            passages=[conclusion_options[key] for key in selected]
            if 'conclusion_passages' in row and row['conclusion_passages']!=passages:
                raise ValueError('Resolution conclusion quotations conflict')
            row['conclusion_passages']=passages
    if not validate_review_response(verdict, prepared['candidate']):
        raise ValueError('Actual Abstract review does not satisfy the existing five-criterion schema')
    check = verdict.get('source_correction_check', {})
    quotes = {row['id'] for row in prepared['context']['exact_primary_quotes']}
    selected = check.get('source_quote_ids')
    if (check.get('status') not in ('pass', 'fail') or check.get('issue_id') != prepared['issue_id'] or
            not check.get('explanation') or not isinstance(selected, list) or not selected or set(selected) - quotes):
        raise ValueError('Actual source correction check is missing or names invented evidence')
    for field, target, text in [('candidate_passage_ids', 'candidate_passages', prepared['candidate']),
                                ('conclusion_passage_ids', 'conclusion_passages', prepared['conclusion'])]:
        options = {row['id']: row['passage'] for row in review_passage_options(text)}
        ids = check.get(field)
        if not isinstance(ids, list) or not ids or any(key not in options for key in ids):
            raise ValueError('Source correction check must select actual immutable passages')
        passages = [options[key] for key in ids]
        if target in check and check[target] != passages: raise ValueError('Source correction passage identity conflicts')
        check[target] = passages
    if require_pass:
        accepted, problems = review_verdict(verdict, prepared['candidate'], [prepared['issue_id']])
        start = prepared['candidate'].index(prepared['after'])
        grounded = any(min(prepared['candidate'].find(q) + len(q), start + len(prepared['after'])) -
                       max(prepared['candidate'].find(q), start) >= 12 for q in check['candidate_passages'])
        resolution_grounded=any(min(prepared['candidate'].find(q)+len(q),start+len(prepared['after']))-
            max(prepared['candidate'].find(q),start)>=12 for row in verdict.get('resolutions',[])
            if row.get('issue_id')==prepared['issue_id'] for q in row.get('passages',[]))
        if not accepted or check['status'] != 'pass' or not grounded or not resolution_grounded:
            raise ValueError('Actual source attribution finding remains unresolved: ' + ','.join(problems))
    return True


def prepare_abstract_repair(run, state, artifact_binding_path, delta_prepared, delta_result):
    """Read-only source/budget preparation; no approval or native staging."""
    from repair_resume import _inputs, _remaining
    from synthesis_pipeline import role_prompts
    run = Path(run).resolve()
    binding_file = Path(artifact_binding_path).resolve()
    binding = _read(binding_file)
    old_record_row = delta_prepared['records'][str(Path('synthesis_candidates/accepted/unit_001.json'))]
    old_text_row = delta_prepared['records'][str(Path('synthesis_candidates/accepted/unit_001.tex'))]
    old = _raw(old_text_row['bytes_base64']).decode('utf-8').replace('\r\n', '\n')
    if (_remaining(state, 'unit_001', 'writer') != 0 or _remaining(state, 'unit_001', 'reviewer') != 1 or
            state['tasks']['unit_001']['visits'] != 2 or delta_result.get('status') != 'ACTUAL_SCOPED_DELTA_PASS' or
            binding['contract_sha256'] != delta_result['proof']['abstract_context']['new_contract_sha256']):
        raise ValueError('Abstract correction must use exactly its last original reviewer slot and current body contract')
    candidate, context, unit, findings = _inputs(run, 'unit_001', binding, old, expected_contract=binding['contract_sha256'])
    if len(findings) != 1 or len(binding['authorized_issue_ids']) != 1: raise ValueError('Exactly one actual source finding is authorized')
    root = Path(binding['artifact_root']).resolve()
    bundle = _read(root / binding['evidence_bundle']['path'])
    before, after = findings[0]['passage'], bundle['issues'][0]['candidate_exact_correction']
    from manuscript_integrity import citekeys
    delta.apply_exact_replacements(old, candidate, [{'before': before, 'after': after}], citekeys(old))
    record = json.loads(_raw(old_record_row['bytes_base64']).decode('utf-8'))
    issue = {'id': findings[0]['id'], 'severity': 'major', 'locator': findings[0]['locator'],
             'reason': findings[0]['problem'], 'required_evidence_or_change': findings[0]['targeted_change']}
    invalid = copy.deepcopy(record)
    invalid['history'].append({'stage': 'source_audit', 'accepted': False, 'candidate_sha256': binding['base_candidate_sha256'],
                               'previous_contract_sha256': record['contract_sha256'],
                               'review': {'accept': False, 'issues': [issue]}, 'evidence': binding['source_audit']})
    invalid.update(status='needs_revision', open_major_issues=[issue['id']], contract_sha256=binding['contract_sha256'])
    manifest = {'version': 1, 'unit_id': 'unit_001', 'issue_id': issue['id'],
                'artifact_binding': {'path': str(binding_file), 'sha256': delta._file_sha(binding_file)},
                'delta_binding_sha256': delta_prepared['binding_sha256'], 'delta_result_sha256': delta._canonical(delta_result),
                'original_record_sha256': old_record_row['sha256'], 'original_text_sha256': old_text_row['sha256'],
                'candidate_sha256': binding['candidate_sha256'], 'contract_sha256': binding['contract_sha256'],
                'state_guard_sha256': delta._canonical(state),
                'raw_responses': [{'path': str(path.relative_to(run)), 'sha256': delta._file_sha(path)}
                                  for path in sorted((run/'api_responses').glob('*')) if path.is_file()]}
    return {'binding_sha256': delta._canonical(manifest), 'manifest': manifest, 'binding': binding,
            'candidate': candidate, 'base_candidate': old, 'before': before, 'after': after, 'issue_id': issue['id'],
            'issue': issue, 'context': context, 'conclusion': delta_prepared['candidate'],
            'system': role_prompts(unit['heading'])[1] + REVIEW_SUFFIX,
            'delta_prepared': delta_prepared, 'delta_result': delta_result,
            'original_record_base64': old_record_row['bytes_base64'], 'original_text_base64': old_text_row['bytes_base64'],
            'invalidated_record': invalid, 'state_guard': copy.deepcopy(state)}


def _validate_artifacts(run, prepared):
    """Pure provenance checks; no current-body lookup (avoids receipt recursion)."""
    from repair_resume import _inputs
    manifest, binding = prepared['manifest'], prepared['binding']
    if delta._canonical(manifest) != prepared['binding_sha256']:
        raise ValueError('Abstract source correction manifest changed')
    path = Path(manifest['artifact_binding']['path'])
    if delta._file_sha(path) != manifest['artifact_binding']['sha256'] or _read(path) != binding:
        raise ValueError('Abstract source artifact binding changed')
    candidate, context, _, _ = _inputs(Path(run), 'unit_001', binding, prepared['base_candidate'], expected_contract=manifest['contract_sha256'])
    if candidate != prepared['candidate'] or context != prepared['context']:
        raise ValueError('Abstract correction or exact source quotation changed')
    if delta._canonical(prepared['state_guard']) != manifest['state_guard_sha256']:
        raise ValueError('Original Abstract correction budget snapshot changed')
    root = Path(binding['artifact_root'])
    finding = _read(root / binding['source_audit']['path'])['findings'][0]
    correction = _read(root / binding['evidence_bundle']['path'])['issues'][0]['candidate_exact_correction']
    original = json.loads(_raw(prepared['original_record_base64']).decode('utf-8'))
    if (hashlib.sha256(_raw(prepared['original_record_base64'])).hexdigest() != manifest['original_record_sha256'] or
            hashlib.sha256(_raw(prepared['original_text_base64'])).hexdigest() != manifest['original_text_sha256'] or
            manifest['original_record_sha256'] != prepared['delta_prepared']['records'][str(Path('synthesis_candidates/accepted/unit_001.json'))]['sha256'] or
            manifest['original_text_sha256'] != prepared['delta_prepared']['records'][str(Path('synthesis_candidates/accepted/unit_001.tex'))]['sha256'] or
            finding['passage'] != prepared['before'] or correction != prepared['after']):
        raise ValueError('Original Abstract receipt or exact authorized correction changed')
    expected_issue = {'id': finding['id'], 'severity': 'major', 'locator': finding['locator'], 'reason': finding['problem'],
                      'required_evidence_or_change': finding['targeted_change']}
    expected = copy.deepcopy(original)
    expected['history'].append({'stage': 'source_audit', 'accepted': False, 'candidate_sha256': binding['base_candidate_sha256'],
        'previous_contract_sha256': original['contract_sha256'], 'review': {'accept': False, 'issues': [expected_issue]}, 'evidence': binding['source_audit']})
    expected.update(status='needs_revision', open_major_issues=[finding['id']], contract_sha256=binding['contract_sha256'])
    if expected != prepared['invalidated_record'] or expected_issue != prepared['issue']:
        raise ValueError('Source invalidation differs from the actual audited original')
    delta_result = prepared['delta_result']
    if delta._canonical(delta_result) != manifest['delta_result_sha256']:
        raise ValueError('Historical conclusion result changed')
    response = Path(run) / delta_result['actual_response']['path']
    if delta._file_sha(response) != delta_result['actual_response']['sha256']:
        raise ValueError('Historical actual conclusion response changed')
    actual = extract_json(response.read_text(encoding='utf-8'))
    delta.validate_response(actual, prepared['delta_prepared'], require_pass=True)
    if (actual != delta_result['verdict'] or delta_result['proof'] != delta._proof(Path(run), prepared['delta_prepared'], delta_result['actual_response'], actual) or
            manifest['contract_sha256'] != delta_result['proof']['abstract_context']['new_contract_sha256']):
        raise ValueError('Historical conclusion/body evidence does not support this source correction transition')


def _load(run):
    pointer = _read(Path(run) / 'reports/abstract_source_repair.json')
    path = Path(run) / pointer['prepared']['path']
    if not path.resolve().is_relative_to(Path(run).resolve()) or delta._file_sha(path) != pointer['prepared']['sha256']:
        raise ValueError('Abstract source correction preparation changed')
    prepared = _read(path)
    if pointer['binding_sha256'] != prepared['binding_sha256']: raise ValueError('Abstract correction identity changed')
    _validate_artifacts(run, prepared)
    return prepared


def _stage_files(run, prepared):
    """Expected bytes of the existing stage_selected_repair operation."""
    from repair_resume import _json_sha
    run = Path(run)
    directory = _directory(run, prepared)
    archive = run / 'selected_repair_archive' / ('unit_001_' + prepared['binding']['candidate_sha256'][:16])
    invalid_bytes = delta._json_bytes(prepared['invalidated_record'])
    task = copy.deepcopy(prepared['state_guard']['tasks']['unit_001'])
    task.update(status='retry', open_major_issues=[prepared['issue_id']], last_result='source_audit_requires_revision', in_flight=False)
    receipt = {'status': 'UNACCEPTED_PENDING_INDEPENDENT_REVIEW', 'artifact_binding': prepared['binding'], 'unit_id': 'unit_001',
               'archive_directory': str(archive), 'archived_candidate_file_sha256': prepared['manifest']['original_text_sha256'],
               'archived_record_file_sha256': hashlib.sha256(invalid_bytes).hexdigest(),
               'review_evidence_sha256': _json_sha(prepared['context']), 'writer_remaining': 0, 'review_remaining': 1,
               'visits_retained': 2, 'budget_sha256_retained': _json_sha(prepared['state_guard']['strict_resume_budget']),
               'model_calls': 0, 'approval_granted': False}
    receipt_path = archive / 'selected_repair_receipt.json'
    receipt_sha = hashlib.sha256(_lf(receipt)).hexdigest()
    pending = {**prepared['invalidated_record'], 'status': 'review_pending', 'candidate_sha256': prepared['binding']['candidate_sha256'],
               'selected_repair': {'receipt_file': str(receipt_path), 'receipt_sha256': receipt_sha,
                                   'review_evidence_sha256': _json_sha(prepared['context'])}}
    prepared_path = directory / 'prepared.json'
    pointer = {'binding_sha256': prepared['binding_sha256'],
               'prepared': {'path': str(prepared_path.relative_to(run)), 'sha256': hashlib.sha256(delta._json_bytes(prepared)).hexdigest()}}
    files = {str(prepared_path.relative_to(run)): delta._json_bytes(prepared),
             str((directory / 'original_record.json').relative_to(run)): _raw(prepared['original_record_base64']),
             str((directory / 'original_candidate.tex').relative_to(run)): _raw(prepared['original_text_base64']),
             'reports/abstract_source_repair.json': delta._json_bytes(pointer),
             str((archive / 'prior_candidate.tex').relative_to(run)): _raw(prepared['original_text_base64']),
             str((archive / 'prior_candidate.json').relative_to(run)): invalid_bytes,
             str((archive / 'prior_accepted_record.json').relative_to(run)): invalid_bytes,
             str((archive / 'prior_accepted_candidate.tex').relative_to(run)): _raw(prepared['original_text_base64']),
             str((archive / 'prior_task.json').relative_to(run)): _lf(task),
             str(receipt_path.relative_to(run)): _lf(receipt),
             'selected_repair_bindings/unit_001.json': _lf({'receipt_file': str(receipt_path), 'receipt_sha256': receipt_sha}),
             'synthesis_candidates/accepted/unit_001.json': invalid_bytes,
             'synthesis_candidates/unit_001.json': _lf(pending),
             'synthesis_candidates/unit_001.tex': prepared['candidate'].encode('utf-8')}
    baseline_report = delta._effective_report(run, prepared['delta_prepared'], prepared['delta_result']['proof'])
    blocked = {**baseline_report, 'status': 'incomplete', 'abstract_source_audit': {'binding_sha256': prepared['binding_sha256'],
                'issue': prepared['issue'], 'status': 'ACTUAL_SOURCE_ISSUE_OPEN'},
               'verdict': {'issues': baseline_report['verdict']['issues'] + [{'unit_id': 'unit_001', **prepared['issue']}]}}
    files['reports/coherence_02.json'] = delta._json_bytes(blocked)
    files[str((directory / 'coherence_before_source_audit.json').relative_to(run))] = delta._json_bytes(baseline_report)
    return files


def _guard(state, prepared):
    copy_state = copy.deepcopy(state)
    baseline = prepared['state_guard']
    copy_state['tasks']['unit_001'].update({k: baseline['tasks']['unit_001'].get(k) for k in ('status', 'open_major_issues', 'last_result')})
    delta._guard_state(copy_state, baseline, 'unit_001', {k: baseline['tasks']['unit_001'].get(k) for k in ('status', 'open_major_issues', 'last_result')})
    if state.get('coherence_rounds') != 2 or any(state['tasks'][key].get('visits') != row.get('visits') for key, row in baseline['tasks'].items()):
        raise ValueError('Abstract source correction cannot change any visit or global round')


def _write_rows(run, rows):
    for row in rows:
        target = Path(run) / row['path']
        current = target.read_bytes() if target.exists() else None
        allowed = [_raw(row['new'])] + [_raw(raw) if raw is not None else None for raw in row['old']]
        if current not in allowed: raise ValueError('Unknown edit blocks Abstract repair transaction: ' + row['path'])
        if current != _raw(row['new']): delta._atomic_bytes(target, _raw(row['new']))


def register_abstract_repair(run, state, prepared):
    """Durably block export before any conclusion/Abstract native transition."""
    run = Path(run).resolve()
    _validate_artifacts(run, prepared); _guard(state, prepared)
    directory = _directory(run, prepared)
    files = _stage_files(run, prepared)
    journal_path = directory / 'stage.json'
    if not journal_path.exists():
        rows = []
        for relative, new in files.items():
            path = run / relative
            old = path.read_bytes() if path.exists() else None
            allowed = [_enc(old) if old is not None else None]
            if relative == 'synthesis_candidates/unit_001.json': allowed.append(_enc(delta._json_bytes(prepared['invalidated_record'])))
            if relative == 'reports/coherence_02.json':
                allowed.append(_enc(delta._json_bytes(delta._effective_report(run, prepared['delta_prepared'], prepared['delta_result']['proof']))))
            rows.append({'path': relative, 'old': allowed, 'new': _enc(new)})
        journal = {'status': 'registered', 'prepared_sha256': delta._canonical(prepared), 'files': rows}
        atomic_json(journal_path, journal)
    journal = _read(journal_path)
    if journal['prepared_sha256'] != delta._canonical(prepared) or {r['path']: _raw(r['new']) for r in journal['files']} != files:
        raise ValueError('Abstract staging journal changed')
    _write_rows(run, journal['files'][:4])


def stage_abstract_repair(run, state, prepared):
    """Invalidate the actual source finding, then reuse native selected staging."""
    from repair_resume import stage_selected_repair
    run = Path(run).resolve()
    register_abstract_repair(run, state, prepared)
    directory = _directory(run, prepared)
    journal_path = directory / 'stage.json'
    journal = _read(journal_path)
    if journal['status'] == 'registered':
        journal['status'] = 'pending'
        atomic_json(journal_path, journal)
        invalid = delta._json_bytes(prepared['invalidated_record'])
        delta._atomic_bytes(run / 'synthesis_candidates/unit_001.json', invalid)
        delta._atomic_bytes(run / 'synthesis_candidates/accepted/unit_001.json', invalid)
        state['tasks']['unit_001'].update(status='retry', open_major_issues=[prepared['issue_id']], last_result='source_audit_requires_revision', in_flight=False)
        atomic_json(run / 'autonomous_state.json', state)
        stage_selected_repair(run, state, 'unit_001', prepared['binding'])
    _write_rows(run, journal['files'])
    state['tasks']['unit_001'].update(status='retry', open_major_issues=[prepared['issue_id']], last_result='selected_source_correction_pending_independent_review', in_flight=False)
    atomic_json(run / 'autonomous_state.json', state)
    if journal['status'] != 'staged': journal['status'] = 'staged'; atomic_json(journal_path, journal)
    return {'candidate_text': prepared['candidate'], 'review_context': prepared['context']}


def _expected_record(run, prepared, verdict, run_id):
    from synthesis_pipeline import review_verdict, grounded_resolutions
    old = prepared['invalidated_record']
    accepted, problems = review_verdict(verdict, prepared['candidate'], [prepared['issue_id']])
    history = copy.deepcopy(old['history'])
    history.append({'run_id': run_id, 'attempt': 1, 'candidate_sha256': prepared['binding']['candidate_sha256'],
                    'accepted': accepted, 'problems': problems, 'review': verdict})
    issues = {prepared['issue_id']} - grounded_resolutions(verdict, prepared['candidate'])
    issues.update(i['id'] for i in verdict.get('issues', []) if i.get('severity') == 'major')
    return {'status': 'model_review_passed' if accepted else 'needs_revision', 'unit_id': 'unit_001', 'run_id': run_id,
            'source_sha256': prepared['binding']['source_sha256'], 'unit_source_sha256': old['unit_source_sha256'],
            'candidate_sha256': prepared['binding']['candidate_sha256'], 'contract_sha256': prepared['binding']['contract_sha256'],
            'expert_verified': False, 'style_approved_by_user': False, 'open_major_issues': [] if accepted else sorted(issues), 'history': history}


def _review_result(run, prepared):
    path = _directory(run, prepared) / 'review_result.json'
    result = _read(path)
    attempt_path = _directory(run, prepared) / 'review_attempt.json'
    if delta._file_sha(attempt_path) != result.get('attempt_sha256'):
        raise ValueError('Actual Abstract response lost its exact bound review request')
    attempt = _read(attempt_path)
    _validate_attempt(prepared, attempt)
    journal = Path(result['journal_prefix']['path'])
    raw = journal.read_bytes()[:result['journal_prefix']['bytes']]
    if hashlib.sha256(raw).hexdigest() != result['journal_prefix']['sha256']:
        raise ValueError('Actual Abstract returned transport evidence changed')
    response = Path(run) / result['actual_response']['path']
    if delta._file_sha(response) != result['actual_response']['sha256'] or result.get('finish_reason') == 'length':
        raise ValueError('Actual Abstract source review response changed or truncated')
    verdict = extract_json(response.read_text(encoding='utf-8'))
    validate_abstract_review(verdict, prepared)
    if verdict != result['verdict'] or result['record'] != _expected_record(run, prepared, verdict, result['record']['run_id']):
        raise ValueError('Native Abstract receipt differs from the actual independent review')
    return result


def _wire_binding(system, payload):
    from autonomous_review import compact_evidence_payload
    from model_input import compact_study_tables
    from evidence_transport import encode_context_payload
    encoded = encode_context_payload(compact_study_tables(compact_evidence_payload(payload)))
    return sha_text(json.dumps([system, encoded, 'reviewer'], ensure_ascii=False, separators=(',', ':')))


def _validate_attempt(prepared, attempt):
    payload = attempt['payload']
    expected_marker = {'binding_sha256': prepared['binding_sha256'], 'unit_id': 'unit_001', 'issue_id': prepared['issue_id']}
    if (attempt.get('system') != prepared['system'] or attempt.get('request_binding') != _wire_binding(attempt['system'], payload) or
            payload.get('candidate') != prepared['candidate'] or payload.get('abstract_source_repair') != expected_marker or
            payload.get('selected_source_corrections') != prepared['context'] or
            payload.get('current_conclusion') != prepared['conclusion'] or not attempt.get('pending_run_id')):
        raise ValueError('Actual Abstract source review request changed')


def _account_actual_return(run, state, prepared, attempt):
    _validate_attempt(prepared, attempt)
    baseline = prepared['state_guard']
    old = baseline['strict_resume_budget']['reservations']
    new = state['strict_resume_budget']['reservations']
    if (new[:len(old)] != old or len(new) != len(old)+1 or new[-1].get('unit_id') != 'unit_001' or
            new[-1].get('role') != 'reviewer' or new[-1].get('sequence') != len(old)+1 or state['calls'] != baseline['calls']+1 or
            state.get('last_request_binding') != attempt['request_binding'] or state.get('last_request_role') != 'reviewer'):
        raise ValueError('Actual Abstract review must consume exactly the final original reviewer slot')
    original_files = {str(Path(r['path'])): r['sha256'] for r in prepared['manifest']['raw_responses']}
    current_files = {str(path.relative_to(run)): delta._file_sha(path) for path in (Path(run)/'api_responses').glob('*') if path.is_file()}
    new_files = set(current_files)-set(original_files)
    response_relative = str(Path(state['last_response_file']))
    if any(current_files.get(k) != v for k, v in original_files.items()) or new_files != {response_relative}:
        raise ValueError('Abstract response inventory is not one new actual reviewer response')
    journal = Path(run).parents[2] / 'logs/physical_requests/requests.jsonl'
    raw = journal.read_bytes()
    if not raw.endswith(b'\n'): raise ValueError('Actual Abstract transport journal is incomplete')
    rows = [json.loads(line) for line in raw.splitlines() if line.strip()]
    matching = [r for r in rows if r.get('binding') == attempt['request_binding']]
    returned = []
    for scope in ('logical', 'transport'):
        selected = [r for r in matching if r.get('scope') == scope]
        for request_id in {r['request_id'] for r in selected}:
            group = [r for r in selected if r['request_id'] == request_id]
            if len(group) != 2 or group[0].get('status') != 'STARTED' or any(r.get('role') != 'reviewer' for r in group):
                raise ValueError('Abstract review transport is open or mismatched')
            terminal = group[1]
            if terminal.get('status') == 'RETURNED': returned.append(scope)
            elif scope == 'transport' and (terminal.get('status'), terminal.get('error_type'), terminal.get('charge_unknown'), terminal.get('usage')) != ('REFUSED', 'HTTP 429', False, {}):
                raise ValueError('Unknown Abstract review transport outcome')
            elif scope == 'logical' and (terminal.get('status'), terminal.get('error_type')) != ('FAILED', 'ProviderCooldown'):
                raise ValueError('Unknown Abstract logical request outcome')
    if sorted(returned) != ['logical', 'transport']:
        raise ValueError('Exactly one actual returned Abstract review must be proved')
    return {'path': str(journal), 'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()}


def _save_actual_review(run, state, prepared, raw):
    directory = _directory(run, prepared)
    attempt_path = directory / 'review_attempt.json'
    attempt = _read(attempt_path)
    journal_prefix = _account_actual_return(Path(run), state, prepared, attempt)
    if state.get('last_finish_reason') == 'length': raise ValueError('Actual Abstract review was truncated; no new call or approval')
    verdict = extract_json(raw)
    validate_abstract_review(verdict, prepared)
    accepted = False
    try: validate_abstract_review(copy.deepcopy(verdict), prepared, require_pass=True); accepted = True
    except ValueError: pass
    record = _expected_record(run, prepared, verdict, attempt['pending_run_id'])
    if not accepted and record['status'] == 'model_review_passed':
        raise ValueError('Actual source correction failed despite broader acceptance; no approval granted')
    response = Path(run) / state['last_response_file']
    review = {'status': 'ACTUAL_SOURCE_REPAIR_PASS' if accepted else 'SCIENTIFIC_REVISION_REQUIRED',
              'finish_reason': state.get('last_finish_reason'), 'attempt_sha256': delta._file_sha(attempt_path), 'journal_prefix': journal_prefix,
              'actual_response': {'path': str(response.relative_to(run)), 'sha256': delta._file_sha(response)}, 'verdict': verdict, 'record': record}
    result_path = directory / 'review_result.json'
    if result_path.exists() and _read(result_path) != review: raise ValueError('Actual Abstract result already differs')
    if not result_path.exists(): atomic_json(result_path, review)
    if accepted:
        files = {'synthesis_candidates/unit_001.json': delta._json_bytes(record),
                 'synthesis_candidates/accepted/unit_001.json': delta._json_bytes(record),
                 'synthesis_candidates/accepted/unit_001.tex': prepared['candidate'].encode('utf-8'),
                 'reports/coherence_02.json': delta._json_bytes(_final_report(run, prepared, review))}
        rows = [{'path': relative, 'old': [_enc((Path(run) / relative).read_bytes())], 'new': _enc(value)} for relative, value in files.items()]
        approval_path = directory / 'approval.json'
        if not approval_path.exists(): atomic_json(approval_path, {'status': 'pending', 'files': rows})
    return review


def recover_actual_abstract_review(run, state, prepared):
    """Recover durable response/state with no additional reviewer callback."""
    run = Path(run).resolve()
    _validate_artifacts(run, prepared); _guard(state, prepared)
    raw = (run / state['last_response_file']).read_text(encoding='utf-8')
    review = _save_actual_review(run, state, prepared, raw)
    if review['status'] != 'ACTUAL_SOURCE_REPAIR_PASS': raise ValueError('Recovered actual source review did not pass')
    return recover_abstract_approval(run, state, prepared)


def _final_report(run, prepared, review):
    from synthesis_pipeline import units, digest
    from figure_adaptation import adapt_coherence_packets
    validate_abstract_review(copy.deepcopy(review['verdict']), prepared, require_pass=True)
    report = delta._effective_report(Path(run), prepared['delta_prepared'], prepared['delta_result']['proof'])
    source = (Path(run) / 'review_en.tex').read_text(encoding='utf-8')
    packets = []
    for unit in units(source):
        candidate = prepared['candidate'] if unit['id'] == 'unit_001' else (prepared['conclusion'] if unit['id'] == 'unit_011' else
            _raw(prepared['delta_prepared']['records'][str(Path('synthesis_candidates/accepted') / (unit['id'] + '.tex'))]['bytes_base64']).decode('utf-8').replace('\r\n', '\n'))
        packets.append({'unit_id': unit['id'], 'heading': unit['heading'], 'text': candidate, 'review_status': 'model_review_passed'})
    report['manuscript_snapshot_sha256'] = digest(json.dumps(adapt_coherence_packets(packets, run), sort_keys=True))
    report['abstract_source_repair'] = {'binding_sha256': prepared['binding_sha256'], 'resolved_issue_id': prepared['issue_id'],
        'actual_response': review['actual_response'], 'candidate_sha256': prepared['binding']['candidate_sha256'],
        'record_sha256': hashlib.sha256(delta._json_bytes(review['record'])).hexdigest(),
        'scope': 'Actual new Abstract source correction review; original conclusion response remains historical and did not review this new Abstract'}
    return report


def allowed_successor_files(run, delta_prepared):
    """Exact source-bound successor states only; never a local scientific approval."""
    prepared = _load(run)
    if prepared['delta_prepared'] != delta_prepared: raise ValueError('Abstract successor belongs to another historical manuscript')
    stage = _stage_files(run, prepared)
    paths = ('synthesis_candidates/unit_001.json', 'synthesis_candidates/accepted/unit_001.json',
             'synthesis_candidates/unit_001.tex', 'synthesis_candidates/accepted/unit_001.tex', 'reports/coherence_02.json')
    allowed = {path: [] for path in paths}
    invalid = delta._json_bytes(prepared['invalidated_record'])
    for path in paths:
        if path in stage: allowed[path].append(stage[path])
        if path.endswith('unit_001.json'): allowed[path].append(invalid)
        if path.endswith('unit_001.tex'): allowed[path].append(prepared['candidate'].encode('utf-8'))
    working = Path(run) / 'synthesis_candidates/unit_001.json'
    current = _read(working)
    if (set(current) == {'status', 'run_id', 'candidate_sha256', 'source_sha256', 'contract_sha256', 'open_major_issues', 'history'} and
            current.get('status') == 'review_pending' and current.get('candidate_sha256') == prepared['binding']['candidate_sha256'] and
            current.get('source_sha256') == prepared['binding']['source_sha256'] and current.get('contract_sha256') == prepared['binding']['contract_sha256'] and
            current.get('open_major_issues') == [prepared['issue_id']] and current.get('history') == prepared['invalidated_record']['history']):
        allowed[paths[0]].append(working.read_bytes())
    if (_directory(run, prepared) / 'review_result.json').exists():
        review = _review_result(run, prepared)
        allowed[paths[0]].append(delta._json_bytes(review['record']))
        if review['status'] == 'ACTUAL_SOURCE_REPAIR_PASS':
            validate_abstract_review(copy.deepcopy(review['verdict']), prepared, require_pass=True)
            allowed[paths[1]].append(delta._json_bytes(review['record']))
            allowed[paths[4]].append(delta._json_bytes(_final_report(run, prepared, review)))
    return allowed


def current_abstract_source_clearance(run, record, candidate):
    prepared = _load(run)
    path = _directory(run, prepared) / 'review_result.json'
    if not path.exists(): return False
    review = _review_result(run, prepared)
    if review['status'] != 'ACTUAL_SOURCE_REPAIR_PASS': return False
    validate_abstract_review(copy.deepcopy(review['verdict']), prepared, require_pass=True)
    return record == review['record'] and candidate == prepared['candidate']


def historical_pending_abstract(run):
    """Historical verification input only; the durable pointer still vetoes export."""
    prepared = _load(run)
    if (_directory(run, prepared) / 'review_result.json').exists():
        raise ValueError('A reviewed Abstract successor cannot be replaced with its historical text')
    return prepared['base_candidate']


def require_actual_source_clearance(run):
    report = _read(Path(run) / 'reports/coherence_02.json')
    if not report.get('abstract_source_repair'):
        raise ValueError('Known Abstract source finding is pending independent correction review')
    delta.verify_effective_coherence(run, report)
    prepared = _load(run)
    record = _read(Path(run) / 'synthesis_candidates/accepted/unit_001.json')
    text = (Path(run) / 'synthesis_candidates/accepted/unit_001.tex').read_text(encoding='utf-8')
    if not current_abstract_source_clearance(run, record, text):
        raise ValueError('Current Abstract lacks actual source correction clearance')


def validate_abstract_admission(run, old_binding):
    """Same applied lease may retain this exact source-backed unit1 transition."""
    prepared = _load(run)
    if (prepared['manifest']['original_record_sha256'] != old_binding['review_json_sha256'] or
            prepared['manifest']['original_text_sha256'] != old_binding['tex_sha256']): return False
    allowed = allowed_successor_files(run, prepared['delta_prepared'])
    for relative in ('synthesis_candidates/accepted/unit_001.json', 'synthesis_candidates/accepted/unit_001.tex'):
        original = _raw(prepared['original_record_base64'] if relative.endswith('.json') else prepared['original_text_base64'])
        if (Path(run)/relative).read_bytes() not in [original] + allowed.get(relative, []): return False
    return True


def recover_abstract_approval(run, state, prepared):
    run = Path(run).resolve()
    _validate_artifacts(run, prepared); _guard(state, prepared)
    review = _review_result(run, prepared)
    if review['status'] != 'ACTUAL_SOURCE_REPAIR_PASS': raise ValueError('Actual source correction review did not pass')
    validate_abstract_review(copy.deepcopy(review['verdict']), prepared, require_pass=True)
    journal = _read(_directory(run, prepared) / 'approval.json')
    expected = {'synthesis_candidates/unit_001.json': delta._json_bytes(review['record']),
                'synthesis_candidates/accepted/unit_001.json': delta._json_bytes(review['record']),
                'synthesis_candidates/accepted/unit_001.tex': prepared['candidate'].encode('utf-8'),
                'reports/coherence_02.json': delta._json_bytes(_final_report(run, prepared, review))}
    if {r['path']: _raw(r['new']) for r in journal['files']} != expected:
        raise ValueError('Abstract approval journal differs from actual scientific review')
    _write_rows(run, journal['files'])
    delta._verify_native_snapshot(run)
    state['tasks']['unit_001'].update(status='completed', open_major_issues=[], last_result='model_review_passed', in_flight=False)
    state['abstract_source_repair'] = {'binding_sha256': prepared['binding_sha256'], 'status': 'committed'}
    atomic_json(run / 'autonomous_state.json', state)
    if journal['status'] != 'committed': journal['status'] = 'committed'; atomic_json(_directory(run, prepared) / 'approval.json', journal)
    return _read(run / 'reports/coherence_02.json')


def review_abstract_repair(run, state, api, prepared):
    """Reuse native unit review, with no writer call, visit, or formatting retry."""
    from autonomous_review import checkpoint_call
    from synthesis_pipeline import revise_unit, review_passage_options, review_verdict
    run = Path(run).resolve()
    _validate_artifacts(run, prepared); _guard(state, prepared)
    directory = _directory(run, prepared)
    if (directory / 'review_result.json').exists(): return recover_abstract_approval(run, state, prepared)
    if (directory / 'review_attempt.json').exists(): return recover_actual_abstract_review(run, state, prepared)
    calls = 0
    def chat(system, payload, role):
        nonlocal calls
        if role == 'writer': return prepared['candidate']
        calls += 1
        if calls != 1: raise ValueError('Only the final original Abstract reviewer slot is authorized')
        payload = {**payload, 'abstract_source_repair': {'binding_sha256': prepared['binding_sha256'], 'unit_id': 'unit_001', 'issue_id': prepared['issue_id']},
                   'current_conclusion': prepared['conclusion'],
                   'current_conclusion_passage_options': review_passage_options(prepared['conclusion'])}
        if payload['candidate'] != prepared['candidate']: raise ValueError('Native Abstract review target changed')
        system += REVIEW_SUFFIX
        if system != prepared['system']: raise ValueError('Native Abstract reviewer system changed')
        pending = _read(run / 'synthesis_candidates/unit_001.json')
        atomic_json(directory / 'review_attempt.json', {'system': system, 'payload': payload, 'request_binding': _wire_binding(system,payload), 'pending_run_id': pending['run_id']})
        state.update(phase='reviewing', active_unit='unit_001')
        raw = checkpoint_call(api, state, run / 'autonomous_state.json', system, payload, role='reviewer')
        review = _save_actual_review(run, state, prepared, raw)
        return json.dumps(review['verdict'], ensure_ascii=False)
    result = revise_unit(run, 'unit_001', chat, max_rounds=1, require_calibration=False)
    if result['status'] != 'model_review_passed':
        state['tasks']['unit_001'].update(status='blocked_revision', open_major_issues=result['open_major_issues'], last_result='needs_revision', in_flight=False)
        atomic_json(run / 'autonomous_state.json', state)
        raise ValueError('Actual Abstract source review retained a scientific finding; original reviewer capacity exhausted')
    return recover_abstract_approval(run, state, prepared)


def verify_current_aggregate(run, report):
    prepared = _load(run)
    review = _review_result(run, prepared)
    if report != _final_report(run, prepared, review): raise ValueError('Current aggregate differs from actual Abstract source repair proof')
    return review
