"""Pure, source-bound withdrawal of one global issue after actual revalidation.

Preparation does not approve or alter anything. Restoration requires the actual
independent response plus completion of the existing full coherence round.
"""
import copy
import hashlib
import json
import re
from pathlib import Path


def _sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _canonical(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                     separators=(',', ':')).encode('utf-8')).hexdigest()


def _read(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def _checked(run, item):
    path = (run / item['path']).resolve()
    if not path.is_relative_to(run) or not path.is_file() or _sha(path) != item['sha256']:
        raise ValueError('Coherence recovery evidence binding changed')
    return path


def prepare_revalidation(run, manifest):
    from reviewforge import extract_json
    from synthesis_pipeline import (digest, units, contract_digest, matrix_for_unit,
                                    unit_evidence, validate_review_response, review_verdict)
    from reviewforge_v4 import gate_block
    from manuscript_integrity import unique_label_targets
    run = Path(run).resolve()
    manifest = _read(manifest) if isinstance(manifest, (str, Path)) else copy.deepcopy(manifest)
    if manifest.get('version') != 1:
        raise ValueError('Unknown coherence recovery manifest version')
    key, issue_id = manifest['unit_id'], manifest['issue_id']
    source = (run / 'review_en.tex').read_text(encoding='utf-8')
    unit = next(u for u in units(source) if u['id'] == key)
    accepted_path = run / 'synthesis_candidates/accepted' / (key + '.json')
    record = _read(accepted_path)
    working = _read(run / 'synthesis_candidates' / (key + '.json'))
    candidate = (accepted_path.with_suffix('.tex')).read_text(encoding='utf-8')
    if working != record or (run / 'synthesis_candidates' / (key + '.tex')).read_text(encoding='utf-8') != candidate:
        raise ValueError('Native working and accepted candidates differ')
    plan = _read(run / 'synthesis_plan.json')
    argument = next(u for u in plan['units'] if u['id'] == key)
    expected = {'source_sha256': digest(source), 'unit_source_sha256': unit['source_sha256'],
                'candidate_sha256': digest(candidate),
                'contract_sha256': contract_digest(plan, matrix_for_unit(run, key), unit_evidence(run, unit, argument), key)}
    if (_sha(accepted_path) != manifest['accepted_record_sha256'] or
            any(record.get(k) != value or manifest.get(k) != value for k, value in expected.items()) or
            record.get('status') != 'needs_revision' or record.get('open_major_issues') != [issue_id] or
            not gate_block(unit['body'], candidate, known_reference_targets=unique_label_targets(source))[0]):
        raise ValueError('Pending global issue source/candidate/contract binding changed')
    negative_key = manifest['negative_input_sha256']
    negative_path = run / 'reports/coherence_cache' / (negative_key + '.json')
    negative = _read(negative_path)
    majors = [i for i in negative.get('verdict', {}).get('issues', []) if i.get('severity') == 'major']
    if (_sha(negative_path) != manifest['negative_cache_sha256'] or negative.get('input_sha256') != negative_key or
            len(majors) != 1 or majors[0].get('unit_id') != key or
            issue_id != 'global:' + negative_key[:12] + ':' + majors[0].get('id', '')):
        raise ValueError('Exact prior global negative binding changed')
    history = record.get('history', [])
    if (not history or history[-1].get('stage') != 'coherence' or
            [i.get('id') for i in history[-1].get('review', {}).get('issues', []) if i.get('severity') == 'major'] != [issue_id]):
        raise ValueError('Latest native rejection is not the sole scoped global issue')
    prior_path = _checked(run, manifest['prior_review_response'])
    prior = extract_json(prior_path.read_text(encoding='utf-8'))
    if not validate_review_response(prior, candidate) or not review_verdict(prior, candidate)[0]:
        raise ValueError('Prior independent five-criterion response is not a valid pass')
    positives = [h for h in history[:-1] if h.get('accepted') is True and h.get('candidate_sha256') == expected['candidate_sha256']]
    if not any(h.get('review') == prior for h in positives):
        raise ValueError('Prior actual independent response does not match native passing history')
    return {'manifest': manifest, 'binding_sha256': _canonical(manifest), 'record': record,
            'packet': {'unit_id': key, 'heading': unit['heading'], 'text': candidate,
                       'review_status': 'prior_unit_pass_pending_global_revalidation'},
            'prior_negative': majors[0],
            'failed_figure_ids': [r['figure_id'] for r in negative.get('verdict', {}).get('figure_checks', []) if r.get('status') == 'fail'],
            'prior_passing_figure_checks': [copy.deepcopy(r) for r in negative.get('verdict', {}).get('figure_checks', []) if r.get('status') == 'pass'],
            'scope': 'One global issue only; unchanged prior five-criterion pass remains provisional'}


def placement_options(placements):
    options={}
    for row in placements:
        key=row['figure_id']+':environment'
        options[key]={'id':key,'figure_id':row['figure_id'],'passage':row['figure_environment']}
        for number,reference in enumerate(row.get('reference_passages',[])):
            key=row['figure_id']+':reference:'+str(number)
            options[key]={'id':key,'figure_id':row['figure_id'],'passage':reference['passage']}
    return options


def augment_revalidation_batch(batch, prepared, placements):
    request = {**batch, 'global_revalidation': {
        'revalidation_sha256': prepared['binding_sha256'],
        'issue_id': prepared['manifest']['issue_id'], 'prior_negative': prepared['prior_negative'],
        'inherited_source_checks': {'negative_cache_sha256': prepared['manifest']['negative_cache_sha256'], 'passing_figures': prepared.get('prior_passing_figure_checks', [])},
        'placements': placements, 'placement_passage_options':list(placement_options(placements).values()), 'scope': prepared['scope']}}
    suffix = ''' Independently adjudicate global_revalidation against the COMPLETE supplied figure placement inventory.
The prior unit text is unchanged and has a prior five-criterion pass, but its global issue remains OPEN.
Do not approve unchanged prose again. Retain any real conflict; a figure absent from this partial batch
can be present in the complete placement inventory. Return revalidation_sha256 exactly as supplied,
resolved_global_issue_ids:[exact issue ID] ONLY if that issue is withdrawn; otherwise return
resolved_global_issue_ids:[] and retained_global_issue_ids:[exact issue ID]. Return
global_resolutions:[{"issue_id":exact ID,"explanation":specific reason,"placement_figure_ids":[IDs],
"placement_passage_ids":[exact IDs from placement_passage_options]}].
Explicitly resolve or retain the prior failed figure integration finding; preserve supported prior
figure checks. Inherit the supplied passing source checks for unchanged figures; do not repeat those scientific reviews. Assess only the previously failed integration, its complete placement inventory, and genuinely new contradictions. Return all figure checks for coverage, identifying inherited checks as inherited. Do not force withdrawal or invent passages.'''
    return request, suffix


def validate_revalidation(verdict, prepared, placements, require_withdrawal=False):
    """Validate response shape; scientific rejection is valid protocol.

    Only the restoration gate requests require_withdrawal. A retained issue or
    new scientific negative must never become a formatting retry.
    """
    issue_id = prepared['manifest']['issue_id']
    if verdict.get('revalidation_sha256') != prepared['binding_sha256']:
        raise ValueError('Actual global resolution is not source-bound')
    issues = verdict.get('issues')
    if not isinstance(issues, list) or any(not isinstance(i, dict) or i.get('severity') not in ('major', 'minor') for i in issues):
        raise ValueError('Invalid revalidation issue list')
    major = any(i['severity'] == 'major' for i in issues)
    by_id = {p['figure_id']: p for p in placements}
    checks = verdict.get('figure_checks')
    if (not isinstance(checks, list) or not checks or len(checks) != len(by_id) or
            any(not isinstance(r, dict) for r in checks) or
            {r.get('figure_id') for r in checks} != set(by_id) or
            any(r.get('status') not in ('pass', 'fail') or not isinstance(r.get('issues'), list) or
                any(not isinstance(i, str) or not i.strip() for i in r['issues']) or
                (r['status'] == 'pass' and r['issues']) for r in checks)):
        raise ValueError('Invalid complete figure check coverage')
    figure_failure = any(r['status'] == 'fail' for r in checks)
    resolved, retained = verdict.get('resolved_global_issue_ids'), verdict.get('retained_global_issue_ids', [])
    if resolved not in ([], [issue_id]) or retained not in ([], [issue_id]) or (resolved and retained):
        raise ValueError('Invalid resolved or retained global issue identity')
    if not resolved and not retained and not (major or figure_failure):
        raise ValueError('Explicitly resolve or retain the scoped global issue')
    resolutions = verdict.get('global_resolutions')
    if not isinstance(resolutions, list) or len(resolutions) != (1 if resolved else 0):
        raise ValueError('Global resolution evidence must match the explicit withdrawal')
    if require_withdrawal and (resolved != [issue_id] or major or figure_failure):
        raise ValueError('Actual revalidation has not withdrawn every blocking scientific finding')
    if not resolved:
        return True
    row = resolutions[0]
    if not isinstance(row, dict):raise ValueError('Invalid global resolution row')
    identifiers = row.get('placement_figure_ids', [])
    if (row.get('issue_id') != issue_id or not isinstance(row.get('explanation'), str) or
            not row['explanation'].strip() or not isinstance(identifiers, list) or not identifiers or
            len(identifiers) != len(set(identifiers)) or any(i not in by_id for i in identifiers) or
            not set(prepared.get('failed_figure_ids', [])).issubset(identifiers)):
        raise ValueError('Global resolution has invalid issue/placement identity')
    selected=row.get('placement_passage_ids')
    if selected is not None:
        options=placement_options(placements)
        if not isinstance(selected,list) or not selected or len(selected)!=len(set(selected)) or any(not isinstance(i,str) or i not in options for i in selected):
            raise ValueError('Select immutable placement passage IDs')
        if not set(prepared.get('failed_figure_ids',[])).issubset({options[i]['figure_id'] for i in selected}):
            raise ValueError('Placement evidence omits the previously failed figure')
        if any(options[i]['figure_id'] not in identifiers for i in selected):raise ValueError('Placement ID is outside selected figures')
        exact=[options[i]['passage'] for i in selected]
        if 'passages' in row and row['passages']!=exact:raise ValueError('Retyped placement conflicts with selected ID')
        row['passages']=exact
    passages = row.get('passages')
    allowed = {p.get('figure_environment') for i in identifiers for p in [by_id[i]]}
    allowed.update(r.get('passage') for i in identifiers for r in by_id[i].get('reference_passages', []))
    if not isinstance(passages, list) or not passages or any(not isinstance(p, str) or not p.strip() or p not in allowed for p in passages):
        raise ValueError('Global resolution must quote exact complete placement evidence')
    return True


def _pending_body_candidate(run,prepared):
    """Validate old/new native receipt states without rejecting a partial durable commit."""
    from coherence_commit import _source_binding
    from reviewforge import extract_json
    from synthesis_pipeline import validate_review_response,review_verdict,digest
    run=Path(run);manifest=prepared['manifest'];record=prepared['record']
    if prepared['binding_sha256']!=_canonical(manifest):raise ValueError('Pending body binding changed')
    encoded=json.dumps(record,ensure_ascii=False,indent=2)
    candidates=[encoded.encode('utf-8'),encoded.replace('\n','\r\n').encode('utf-8')]
    old_bytes=next((raw for raw in candidates if hashlib.sha256(raw).hexdigest()==manifest['accepted_record_sha256']),None)
    if old_bytes is None:raise ValueError('Pending body receipt bytes changed')
    _source_binding(run,prepared,old_bytes)
    candidate=prepared['packet']['text'];history=record.get('history',[])
    if (not history or history[-1].get('stage')!='coherence' or
            [i.get('id') for i in history[-1].get('review',{}).get('issues',[]) if i.get('severity')=='major']!=[manifest['issue_id']]):
        raise ValueError('Pending body is not the sole scoped global issue')
    prior=extract_json(_checked(run,manifest['prior_review_response']).read_text(encoding='utf-8'))
    if (not validate_review_response(prior,candidate) or not review_verdict(prior,candidate)[0] or
            not any(h.get('accepted') is True and h.get('candidate_sha256')==digest(candidate) and h.get('review')==prior for h in history[:-1])):
        raise ValueError('Pending body prior local pass changed')
    negative=_read(run/'reports/coherence_cache'/(manifest['negative_input_sha256']+'.json'))
    majors=[i for i in negative.get('verdict',{}).get('issues',[]) if i.get('severity')=='major']
    if (negative.get('input_sha256')!=manifest['negative_input_sha256'] or len(majors)!=1 or
            majors[0].get('unit_id')!=manifest['unit_id'] or
            manifest['issue_id']!='global:'+manifest['negative_input_sha256'][:12]+':'+majors[0].get('id','')):
        raise ValueError('Pending body exact negative binding changed')
    for path in (run/'synthesis_candidates'/(manifest['unit_id']+'.json'),run/'synthesis_candidates/accepted'/(manifest['unit_id']+'.json')):
        current=_read(path)
        if current==record:continue
        appended=current.get('history',[])
        resolution=current.get('coherence_resolution')
        expected=copy.deepcopy(record)
        expected['history'].append({'stage':'coherence_resolution','resolved_issue_ids':[manifest['issue_id']],'evidence':resolution})
        expected.update(status='model_review_passed',open_major_issues=[],coherence_resolution=resolution)
        if (not isinstance(resolution,dict) or resolution.get('revalidation_sha256')!=prepared['binding_sha256'] or current!=expected):
            raise ValueError('Pending body native record is neither old nor scoped restoration')
    return candidate


def pending_revalidation_candidate(run,unit,source,prepared):
    """Return a prior Abstract pass only against the exact conditional complete body.

    This supplies global-review context; it never approves native records or tasks.
    """
    from synthesis_pipeline import (is_abstract_heading,accepted_body_context,unit_evidence,
                                    contract_digest,matrix_for_unit,digest,validate_review_response,review_verdict)
    from reviewforge_v4 import gate_block
    from manuscript_integrity import unique_label_targets
    if not is_abstract_heading(unit['heading']):return None
    try:
        run=Path(run)
        if prepared['binding_sha256']!=_canonical(prepared['manifest']):return None
        summary=accepted_body_context(run,pending_overrides={prepared['manifest']['unit_id']:prepared})
        if not summary['ready']:return None
        path=run/'synthesis_candidates/accepted'/(unit['id']+'.tex')
        candidate=path.read_text(encoding='utf-8');record=_read(path.with_suffix('.json'))
        plan=_read(run/'synthesis_plan.json');argument=next(u for u in plan['units'] if u['id']==unit['id'])
        expected=contract_digest(plan,matrix_for_unit(run,unit['id']),unit_evidence(run,unit,argument,body_context_override=summary),unit['id'])
        if (record.get('status')!='model_review_passed' or record.get('open_major_issues') or
                record.get('source_sha256')!=digest(source) or record.get('unit_source_sha256')!=unit['source_sha256'] or
                record.get('candidate_sha256')!=digest(candidate) or record.get('contract_sha256')!=expected or
                not gate_block(unit['body'],candidate,known_reference_targets=unique_label_targets(source))[0]):return None
        positive=record.get('history',[])[-1]
        verdict=copy.deepcopy(positive.get('review',{}))
        if (positive.get('accepted') is not True or positive.get('candidate_sha256')!=digest(candidate) or
                not validate_review_response(verdict,candidate) or not review_verdict(verdict,candidate)[0]):return None
        return candidate
    except (OSError,ValueError,TypeError,KeyError,AttributeError,IndexError,StopIteration):return None


def _expected_revalidation_packets(run, prepared):
    """Rebuild the exact pending adapted packet set, including all other units."""
    from autonomous_review import current_accepted_candidate
    from synthesis_pipeline import digest, units
    from figure_adaptation import adapt_coherence_packets
    run = Path(run).resolve()
    source = (run / 'review_en.tex').read_text(encoding='utf-8')
    pending = prepared['packet']
    manifest = prepared['manifest']
    if digest(source) != manifest['source_sha256'] or digest(pending['text']) != manifest['candidate_sha256']:
        raise ValueError('Pending revalidation manuscript binding changed')
    packets, found = [], False
    for unit in units(source):
        if unit['id'] == manifest['unit_id']:
            if pending['unit_id'] != unit['id'] or unit['source_sha256'] != manifest['unit_source_sha256']:
                raise ValueError('Pending revalidation unit binding changed')
            body, status, found = pending['text'], 'prior_unit_pass_pending_global_revalidation', True
        else:
            body = current_accepted_candidate(run, unit, source)
            status = 'model_review_passed' if body is not None else 'unreviewed_original'
            if body is None:
                body=pending_revalidation_candidate(run,unit,source,prepared)
                if body is not None:status='prior_unit_pass_pending_global_revalidation'
            if body is None:body = unit['body']
        packets.append({'unit_id': unit['id'], 'heading': unit['heading'], 'text': body, 'review_status': status})
    if not found:raise ValueError('Pending revalidation unit is absent')
    return adapt_coherence_packets(packets, run)


def expected_revalidation_snapshot(run, prepared):
    from synthesis_pipeline import digest
    return digest(json.dumps(_expected_revalidation_packets(run, prepared), sort_keys=True))


def validate_revalidation_evidence(run, prepared, first_cache_path, complete_report_path, placements=None):
    """Validate actual responses and the full round without requiring old records.

    This gate also supports an interrupted native commit: records may already be
    restored, while the same original pending packet snapshot remains binding.
    """
    from reviewforge import extract_json
    run = Path(run).resolve()
    if _canonical(prepared['manifest']) != prepared['binding_sha256']:
        raise ValueError('Prepared revalidation binding changed')
    manifest = prepared['manifest']
    _checked(run, {'path': 'reports/coherence_cache/' + manifest['negative_input_sha256'] + '.json',
                   'sha256': manifest['negative_cache_sha256']})
    _checked(run, manifest['prior_review_response'])
    cache_path = Path(first_cache_path)
    cache_path = cache_path if cache_path.is_absolute() else run / cache_path
    report_path = Path(complete_report_path)
    report_path = report_path if report_path.is_absolute() else run / report_path
    if not cache_path.resolve().is_relative_to(run) or not report_path.resolve().is_relative_to(run):raise ValueError('Global revalidation records escaped this run')
    cache, report = _read(cache_path), _read(report_path)
    batches = report.get('batches', [])
    total = report.get('total_batches')
    if (report.get('status') != 'complete' or type(total) is not int or total < 1 or
            report.get('completed_batches') != total or not isinstance(batches, list) or len(batches) != total or
            any(not isinstance(b, dict) or not isinstance(b.get('input_sha256'), str) or
                re.fullmatch(r'[0-9a-f]{64}', b['input_sha256']) is None for b in batches) or
            len({b['input_sha256'] for b in batches}) != total or
            cache.get('input_sha256') != batches[0]['input_sha256'] or
            any(i.get('severity') == 'major' for i in report.get('verdict', {}).get('issues', []))):
        raise ValueError('Full existing coherence round must complete without a major issue')
    if report.get('manuscript_snapshot_sha256') != expected_revalidation_snapshot(run, prepared):
        raise ValueError('Full coherence report is not bound to the pending adapted manuscript')
    from autonomous_review import coherence_batches
    if total != len(coherence_batches(_expected_revalidation_packets(run, prepared))):
        raise ValueError('Complete report does not cover every expected coherence batch')
    for batch in batches:
        batch_path = run / 'reports/coherence_cache' / (batch['input_sha256'] + '.json')
        saved = _read(batch_path)
        issues = saved.get('verdict', {}).get('issues')
        if (saved.get('input_sha256') != batch['input_sha256'] or not isinstance(issues, list) or
                any(not isinstance(i, dict) or i.get('severity') not in ('major', 'minor') for i in issues) or
                any(i['severity'] == 'major' for i in issues)):
            raise ValueError('A complete bound coherence batch is missing or retains a major issue')
        if batch_path.resolve() == cache_path.resolve() and saved != cache:
            raise ValueError('First coherence cache changed during evidence validation')
    if cache_path.resolve() != (run / 'reports/coherence_cache' / (batches[0]['input_sha256'] + '.json')).resolve():
        raise ValueError('Actual first cache path does not match the complete round')
    if cache.get('revalidation_sha256') != prepared['binding_sha256']:
        raise ValueError('Actual coherence cache is not bound to this revalidation')
    response = _checked(run, {'path': cache['response_file'], 'sha256': cache['response_sha256']})
    actual = extract_json(response.read_text(encoding='utf-8'))
    placements = placements if placements is not None else cache.get('revalidation_placements', [])
    if placements != cache.get('revalidation_placements'):
        raise ValueError('Selected placement inventory differs from the actual coherence cache')
    from figure_adaptation import load_manifest, figure_placements
    figure_manifest = load_manifest(run)
    if figure_manifest is not None and placements != figure_placements(_expected_revalidation_packets(run, prepared), figure_manifest):
        raise ValueError('Actual coherence placement inventory differs from the pending manuscript')
    validate_revalidation(actual, prepared, placements, require_withdrawal=True)
    validate_revalidation(cache.get('verdict', {}), prepared, placements, require_withdrawal=True)
    for key in ('revalidation_sha256', 'resolved_global_issue_ids', 'retained_global_issue_ids', 'global_resolutions', 'figure_checks'):
        if cache['verdict'].get(key) != actual.get(key):
            raise ValueError('Saved global resolution differs from actual independent response')
    proof = {'revalidation_sha256': prepared['binding_sha256'],
             'resolved_issue_id': prepared['manifest']['issue_id'],
             'negative_input_sha256': prepared['manifest']['negative_input_sha256'],
             'actual_coherence_input_sha256': cache['input_sha256'],
             'actual_response': {'path': cache['response_file'], 'sha256': cache['response_sha256']},
             'coherence_cache_sha256': _sha(cache_path), 'complete_report_sha256': _sha(report_path),
             'first_cache': {'path': str(cache_path.resolve().relative_to(run)), 'sha256': _sha(cache_path)},
             'complete_report': {'path': str(report_path.resolve().relative_to(run)), 'sha256': _sha(report_path)},
             'resolutions': actual['global_resolutions'], 'candidate_sha256': prepared['manifest']['candidate_sha256'],
             'scope': 'Actual scoped withdrawal; prior unchanged five-criterion pass inherited; no new unit review',
             'expert_verified': False}
    return proof


def commit_revalidation(run, prepared, first_cache_path, complete_report_path, placements=None):
    """Return native record updates only; caller persists them after this gate."""
    fresh = prepare_revalidation(run, prepared['manifest'])
    if fresh['binding_sha256'] != prepared['binding_sha256']:
        raise ValueError('Prepared revalidation binding changed')
    proof = validate_revalidation_evidence(run, prepared, first_cache_path, complete_report_path, placements)
    record = copy.deepcopy(fresh['record'])
    record['history'].append({'stage': 'coherence_resolution', 'resolved_issue_ids': [proof['resolved_issue_id']], 'evidence': proof})
    record.update(status='model_review_passed', open_major_issues=[], coherence_resolution=proof)
    return {'candidate_record': record, 'accepted_record': copy.deepcopy(record),
            'task_update': {'status': 'completed', 'open_major_issues': [], 'last_result': 'model_review_passed'},
            'resolution_record': proof}
