"""A real completed revision/delivery may parent a substantive successor.

The original native run is never rewritten or impersonated. Every inherited
claim and bilingual pair stays attached to actual saved independent exchanges.
"""
import copy
import hashlib
import json
import time
from pathlib import Path

from incremental_revision import (POLICY,CHECKS,RevisionScope,_put,_parent_files,_targets,
    _paragraph_map,canonical,file_sha,read,sha,normalized,review_errors)
from reviewforge import atomic_json,file_io_path


def parent_bindings(parent_scope,parent_delivery):
    scope=Path(parent_scope).resolve();delivery=Path(parent_delivery).resolve()
    return {'parent_scope':{'path':str(scope),'manifest_sha256':file_sha(scope/'manifest.json'),
        'result_sha256':file_sha(scope/'result.json'),'state_sha256':file_sha(scope/'autonomous_state.json')},
        'parent_delivery':{'path':str(delivery),'manifest_sha256':file_sha(delivery/'manifest.json'),
        'workflow_sha256':file_sha(delivery/'reports/bilingual_workflow/workflow.json')}}


def _positive(report):
    return (report.get('accepted') is True and report.get('issues')==[] and not report.get('evidence_requests')
            and all(report.get('checks',{}).get(k) is True for k in CHECKS))


def verified_parent_science(scope):
    from response_helpers import parse_json_response
    scope.verify();result=read(scope.directory/'result.json');source=scope.directory/'output/review_en.tex'
    if (scope.state.get('status')!='model_review_passed' or result.get('status')!='model_review_passed'
        or result.get('source_sha256')!=file_sha(source) or scope.state.get('unresolved')):
        raise ValueError('Successor requires a genuinely passed parent scientific scope')
    candidate=(scope.directory/'baseline.tex').read_text(encoding='utf-8')
    for target in sorted(scope.manifest['targets'],key=lambda t:t['start'],reverse=True):
        candidate=candidate[:target['start']]+scope.state['revision_targets'][target['id']]['candidate']+candidate[target['end']:]
    if sha(candidate)!=file_sha(source):raise ValueError('Parent integrated source differs from actual reviewed target assembly')
    clarification=None
    for identifier in [t['id'] for t in scope.manifest['targets']]+['delta_consistency']:
        record=scope.state['revision_targets'].get(identifier,{})
        binding=file_sha(source) if identifier=='delta_consistency' else record.get('candidate_sha256')
        history=[h for h in record.get('history',[]) if h.get('candidate_sha256')==binding]
        if (record.get('accepted') is not True or not history or history[-1].get('accepted') is not True
            or history[-1].get('protocol_error')):
            raise ValueError('Missing actual independent passed parent review: '+identifier)
        latest=history[-1]
        if latest.get('origin')=='explicit-single-protocol-clarification-v1':
            if clarification is None:
                from protocol_clarification import Clarification
                pointer=read(scope.directory/'protocol_clarification.json')
                if file_sha(Path(pointer['directory'])/'manifest.json')!=pointer['manifest_sha256']:raise ValueError('Parent clarification manifest changed')
                clarification=Clarification(pointer['directory'])
                response=clarification.response()
                if clarification.response_errors(response):raise ValueError('Parent actual clarification does not pass')
            if latest['binding']!=clarification.request()['binding']:raise ValueError('Actual parent clarification receipt changed')
            continue
        key=latest['binding'];request=read(scope.directory/'requests'/(key+'.json'))
        response=read(scope.directory/'responses'/(key+'.json'))
        if (request.get('role')!='reviewer' or response.get('binding')!=key
            or response.get('text_sha256')!=sha(response.get('text','')) or response.get('finish_reason')=='length'):
            raise ValueError('Parent actual raw independent response is missing or changed')
        verdict=parse_json_response(response['text'])[0]
        if identifier=='delta_consistency':
            report=verdict
            if request['payload'].get('candidate_sha256')!=binding:raise ValueError('Parent actual integration request changed')
        else:
            rows=[r for r in verdict.get('units',[]) if r.get('id')==identifier]
            sent=[r for r in request['payload'].get('units',[]) if r.get('id')==identifier]
            if len(rows)!=1 or len(sent)!=1 or sent[0].get('candidate')!=record['candidate']:
                raise ValueError('Parent actual independent target request changed')
            report=rows[0]
            if review_errors(record['candidate'],report):raise ValueError('Parent actual independent paragraph review is incomplete')
        if not _positive(report):raise ValueError('Parent actual raw independent review does not pass')
    return result


def verify_parent_translation(delivery):
    from revision_delivery import _source_snapshot_units,_pair_proofs
    from translation_workflow import document_units
    delivery.verify();old=read(delivery.workflow/'workflow.json')
    if (old.get('status')!='PASS' or old.get('unresolved') or not old.get('units')
        or any(row.get('accepted') is not True for row in old['units'].values())):
        raise ValueError('Successor requires the completed current parent translation')
    _,context=_source_snapshot_units(old)
    english=(delivery.directory/'publication_english.tex').read_text(encoding='utf-8')
    units=document_units(english,context);proofs=_pair_proofs(units,context,delivery.workflow,old)
    if len(proofs)!=len(units):raise ValueError('Current parent translation lacks actual independent pair receipts')
    return True


def _files(directory):
    root=Path(directory).resolve();physical=file_io_path(root)
    return {p.relative_to(physical).as_posix():file_sha(p) for p in physical.rglob('*')
            if p.is_file() and not p.name.endswith('.lock') and 'revision_scopes' not in p.relative_to(physical).parts}


def _parents(parent_scope,parent_delivery):
    from revision_delivery import RevisionDelivery
    scope=RevisionScope(parent_scope);verified_parent_science(scope)
    delivery=RevisionDelivery(parent_delivery)
    if Path(delivery.manifest['scope_directory']).resolve()!=scope.directory:raise ValueError('Successor parent delivery belongs to another scientific scope')
    verify_parent_translation(delivery)
    return scope,delivery


def verify_successor(manifest):
    parent=manifest.get('successor_parent')
    if not parent:return True
    if parent.get('depth',0)>32:raise ValueError('Successor lineage exceeds bounded depth')
    for label in ['scope','delivery']:
        root=Path(parent[label]['directory'])
        for name,digest in parent[label]['files'].items():
            if file_sha(root/name)!=digest:raise ValueError('Immutable successor parent '+label+' history changed: '+name)
    scope,delivery=_parents(parent['scope']['directory'],parent['delivery']['directory'])
    if (scope.manifest['scope_binding']!=parent['scope']['binding']
        or file_sha(delivery.directory/'publication_english.tex')!=manifest['baseline_source_sha256']
        or scope.manifest['transport_root']!=manifest['transport_root']):raise ValueError('Successor parent identity changed')
    return True


def delivery_parent(scope):
    """Use the immediate completed bilingual workflow, including all budgets."""
    parent=scope.manifest.get('successor_parent')
    if not parent:
        run=Path(scope.manifest['parent_run'])
        return run/'reports/bilingual_workflow',run/'autonomous_state.json',run/'output'
    verify_successor(scope.manifest)
    from revision_delivery import RevisionDelivery
    delivery=RevisionDelivery(parent['delivery']['directory'])
    return delivery.workflow,Path(parent['scope']['directory'])/'autonomous_state.json',delivery.publication


def _accepted_baseline(scope,baseline):
    from synthesis_pipeline import units
    run=Path(scope.manifest['parent_run']);record=scope.directory/'result.json'
    return {unit['id']:{'body':unit['body'],'heading':unit['heading'],
            'record':str(record.relative_to(run)),'record_sha256':file_sha(record),
            'acceptance_receipt_sha256':file_sha(record),'inheritance_eligible':True,
            'origin':'actual_accepted_revision_and_integration'} for unit in units(baseline)}


def rejected_parent_passages(scope,baseline):
    from paragraph_review import paragraph_records
    allowed={normalized(p['text']) for p in paragraph_records(baseline)}
    rejected=set(scope.manifest.get('rejected_passages',[]))
    for identifier,record in scope.state.get('revision_targets',{}).items():
        if identifier=='delta_consistency':continue
        for history in record.get('history',[]):
            if history.get('accepted') is not False or history.get('protocol_error'):continue
            request_path=scope.directory/'requests'/(history.get('binding','')+'.json')
            if not file_io_path(request_path).is_file():continue
            request=read(request_path)
            for row in request.get('payload',{}).get('units',[]):
                candidate=row.get('candidate','')
                if row.get('id')!=identifier or sha(candidate)!=history.get('candidate_sha256'):continue
                rejected.update(normalized(p['text']) for p in paragraph_records(candidate)
                                if normalized(p['text']) not in allowed)
    return sorted(rejected)


def prepare_successor(parent_scope,authorization,plan,evidence,parent_delivery):
    from autonomous_review import RunLock
    scope,delivery=_parents(parent_scope,parent_delivery)
    authorization,plan,evidence=map(lambda p:Path(p).resolve(),(authorization,plan,evidence))
    auth=read(authorization);allowed={'version','authorization','user_instruction','baseline_source_sha256',
        'plan_sha256','evidence_sha256','transport_root','window_mode','deadline_epoch','parent_scope','parent_delivery'}
    if (set(auth)-allowed or auth.get('version')!=1 or auth.get('authorization')!='explicit_user_substantive_revision'
        or not isinstance(auth.get('user_instruction'),str) or not auth['user_instruction'].strip()):
        raise ValueError('Explicit current user substantive-revision authorization required')
    if any(auth.get(k)!=v for k,v in parent_bindings(scope.directory,delivery.directory).items()):raise ValueError('Successor authorization parent hashes changed')
    baseline_path=delivery.directory/'publication_english.tex'
    if (auth.get('baseline_source_sha256')!=file_sha(baseline_path) or auth.get('plan_sha256')!=file_sha(plan)
        or auth.get('evidence_sha256')!=file_sha(evidence)):raise ValueError('Successor authorization baseline, plan or evidence changed')
    if auth.get('window_mode') not in ('until_complete','bounded'):raise ValueError('Explicit successor execution window required')
    if (auth['window_mode']=='bounded' and (type(auth.get('deadline_epoch')) not in (int,float) or auth['deadline_epoch']<=time.time())):
        raise ValueError('Successor execution deadline exhausted')
    if auth['window_mode']=='until_complete' and auth.get('deadline_epoch') is not None:raise ValueError('Until-complete successor contains finite deadline')
    transport=Path(auth.get('transport_root','')).resolve()
    if str(transport)!=scope.manifest['transport_root']:raise ValueError('Successor must retain the same cumulative physical journal')
    supplied=read(evidence)
    if not isinstance(supplied,dict) or not supplied.get('studies') or any(not r.get('citekey') for r in supplied['studies']):raise ValueError('Current primary study evidence required')
    run=Path(scope.manifest['parent_run']);signature=canonical([POLICY,'substantive_successor',str(scope.directory),file_sha(authorization),file_sha(plan),file_sha(evidence)])
    directory=run/'revision_scopes'/signature[:24]
    with RunLock(run/'revision_scopes/scope.lock'):
        if (directory/'manifest.json').is_file():return RevisionScope(directory)
        baseline=baseline_path.read_text(encoding='utf-8');accepted=_accepted_baseline(scope,baseline)
        rejected=rejected_parent_passages(scope,baseline)
        targets=_targets(read(plan),baseline,accepted,supplied,rejected,require_new_citations=False)
        fingerprints={t['target_binding'] for t in targets}
        for old in (run/'revision_scopes').glob('*/manifest.json'):
            prior=read(old)
            if prior['baseline_source_sha256']==auth['baseline_source_sha256'] and (
                fingerprints & {t['target_binding'] for t in prior['targets']} or any(a['unit_id']==b['unit_id'] and a['source_region'][0]<b['source_region'][1] and a['source_region'][1]>b['source_region'][0] for a in targets for b in prior['targets'])):
                raise ValueError('An identical parent passage is already scoped; resume that ledger instead')
        for name,source in [('authorization.json',authorization),('plan.json',plan),('evidence.json',evidence)]:_put(directory/name,source.read_bytes())
        _put(directory/'baseline.tex',baseline_path.read_bytes())
        parent=copy.deepcopy(scope.state);journal=transport/'requests.jsonl';raw=journal.read_bytes() if journal.is_file() else b''
        lineage={'depth':scope.manifest.get('successor_parent',{}).get('depth',0)+1,
            'scope':{'directory':str(scope.directory),'binding':scope.manifest['scope_binding'],'files':_files(scope.directory)},
            'delivery':{'directory':str(delivery.directory),'files':_files(delivery.directory)}}
        if lineage['depth']>32:raise ValueError('Successor lineage exceeds bounded depth')
        manifest={'version':1,'policy':POLICY,'revision_kind':'substantive_successor','scope_binding':signature,
            'parent_run':str(run),'successor_parent':lineage,'baseline_source_sha256':auth['baseline_source_sha256'],
            'parent_files':_parent_files(run),'authorization_sha256':file_sha(authorization),'plan_sha256':file_sha(plan),
            'evidence_sha256':file_sha(evidence),'targets':targets,'accepted_units':accepted,
            'paragraph_map':_paragraph_map(baseline,accepted,targets),'rejected_passages':rejected,
            'transport_root':str(transport),'journal_prefix_bytes':len(raw),'journal_prefix_sha256':hashlib.sha256(raw).hexdigest(),
            'old_transport_files':{p.relative_to(transport).as_posix():file_sha(p) for p in (transport/'transport_attempts').glob('*.json')},
            'baseline_accounting':{k:copy.deepcopy(parent.get(k)) for k in ('calls','requests_attempted','observed_token_usage','strict_resume_budget','coherence_rounds')},
            'parent_revision_state_sha256':file_sha(scope.path)}
        _put(directory/'manifest.json',json.dumps(manifest,ensure_ascii=False,indent=2).encode())
        _put(directory/'parent_revision_state.json',scope.path.read_bytes())
        started=time.time();deadline=auth.get('deadline_epoch')
        state={'phase':'revision','status':'prepared','started':started,'session_started':started,'deadline':deadline,
            'calls':parent.get('calls',0),'requests_attempted':parent.get('requests_attempted',0),
            'observed_token_usage':copy.deepcopy(parent.get('observed_token_usage',{})),
            'revision_scope':{'directory':str(directory),'binding':signature,'manifest_sha256':file_sha(directory/'manifest.json')},
            'revision_requests':{},'revision_targets':{t['id']:{'candidate':t['after'],'candidate_sha256':sha(t['after']),
                'history':[],'accepted':False,'drafts':[],'reviews':[]} for t in targets},
            'active_execution_lease':{'manifest_sha256':file_sha(authorization),'started_epoch':started,
                'work_deadline_epoch':deadline,'deadline_epoch':deadline,'window_mode':auth['window_mode']}}
        atomic_json(directory/'autonomous_state.json',state)
    return RevisionScope(directory)
