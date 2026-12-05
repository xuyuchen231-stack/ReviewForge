"""One explicitly authorized review per exact pair; original attempts stay intact.

This entry point is opt-in. It cannot relax normal workflow limits or create an
approval: the actual saved independent response remains the receipt authority.
"""
import copy
import json
import math
import time
from pathlib import Path

from reviewforge import atomic_json
from translation_pipeline import TOKEN
from translation_workflow import (REVIEW_SYSTEM, budget_used, parse_reviews, sha,
                                 source_contract, validate_translation)

SYSTEM = REVIEW_SYSTEM + '''
Review only the IDs in units. Some units are intentional windows whose English
and Chinese start or end mid-sentence. Use read_only_boundary_context to check
the continuation; do not demand a translation of text outside that window.
Context neighbors are not review targets and must not receive verdicts. A
neutral connective or established metric term is not an additional claim.
Still reject any actual missing claim, changed attribution, number, unit or
qualification. The authorization metadata is accounting data, not a verdict.
'''


def _canonical(value):
    return sha(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':')))


def _restore(unit, text):
    return TOKEN.sub(lambda m: unit['saved'][int(m.group()[9:15])], text)

def source_adjudication_already_reserved(directory, state, unit_id):
    for grant_sha, reservation in state.get('authorized_review_grants', {}).items():
        if unit_id in reservation.get('ids', []):
            path = Path(directory) / 'authorized_review_grants' / (grant_sha + '.json')
            saved = json.loads(path.read_text(encoding='utf-8'))
            if _canonical(saved['authorization']) != grant_sha or saved['reservation'] != reservation:
                raise ValueError('Existing authorized review grant changed')
            if saved['authorization'].get('primary_evidence'):
                return True
    return False


def _payload(units, state, context, grant, grant_sha):
    rows, neighbors = [], {}
    for n, unit in enumerate(units):
        if unit['id'] not in grant['units']:
            continue
        record = state['units'][unit['id']]
        row = {'id': unit['id'], 'en': _restore(unit, unit['source']),
               'zh': _restore(unit, record['candidate']), 'boundary_context': {}}
        preceding = n > 0 and not units[n-1]['source'].endswith('\n\n')
        following = n+1 < len(units) and not unit['source'].endswith('\n\n')
        for direction, index, needed in (('previous', n-1, preceding), ('next', n+1, following)):
            if not needed:
                continue
            other = units[index]
            saved = state['units'][other['id']]
            if not validate_translation(other['source'], saved.get('candidate'))[0]:
                raise ValueError('Invalid source-bound boundary context')
            row['boundary_context'][direction] = other['id']
            neighbors[other['id']] = {'en': _restore(other, other['source']),
                'zh': _restore(other, saved['candidate']),
                'source_sha256': source_contract(other), 'candidate_sha256': sha(saved['candidate']),
                'scope': 'Read-only boundary context; no separate verdict requested'}
        rows.append(row)
    return {'context': context, 'units': rows, 'read_only_boundary_context': neighbors,
            'authorized_translation_review': grant_sha}


def review_authorized(units, context, directory, grant, call, recovery=None):
    """Caller holds the workflow lock. Reserve once, cache, parse and publish."""
    from translation_receipts import publish
    directory = Path(directory)
    path = directory/'workflow.json'
    state = json.loads(path.read_text(encoding='utf-8'))
    mapping = {u['id']: u for u in units}
    if (not isinstance(grant, dict) or grant.get('status') != 'AUTHORIZED_BY_USER'
            or not isinstance(grant.get('user_instruction'), str) or not grant['user_instruction'].strip()
            or type(grant.get('authorized_epoch')) not in (int, float)
            or not math.isfinite(grant['authorized_epoch'])
            or grant['authorized_epoch'] <= 0 or grant.get('workflow_binding') != state['binding']
            or grant.get('context_sha256') != sha(context)):
        raise ValueError('Explicit source-bound user authorization required')
    scope = grant.get('units')
    if not isinstance(scope, dict) or not 1 <= len(scope) <= 3 or not set(scope) <= set(mapping):
        raise ValueError('Invalid authorized review scope')
    grant_sha = _canonical(grant)
    evidence = grant.get('primary_evidence')
    if evidence:
        from multimodal_request import build_content, VISION_MODELS
        if (len(scope) != 1 or evidence.get('model') not in VISION_MODELS
                or len(evidence.get('images', [])) != 1 or not evidence.get('excerpt')):
            raise ValueError('Source adjudication requires one unit and one evidence page')
        build_content(evidence['root'], evidence['images'], 'Validate exact source page bytes')
    grant_path = directory/'authorized_review_grants'/(grant_sha+'.json')
    known = state.get('authorized_review_grants', {}).get(grant_sha)
    for key, bound in scope.items():
        unit, record = mapping[key], state['units'][key]
        if (bound.get('extra_reviews') != 1 or bound.get('original_review_used') != 2
                or bound.get('source_sha256') != source_contract(unit)
                or record.get('source_sha256') != source_contract(unit)
                or bound.get('candidate_sha256') != sha(record.get('candidate', ''))
                or record.get('candidate_sha256') != bound['candidate_sha256']
                or not validate_translation(unit['source'], record.get('candidate'))[0]):
            raise ValueError('Authorized pair or original allowance changed')
        if known is None:
            old_extra = record.get('authorized_reviews', [])
            if record.get('accepted') or budget_used(record, 'reviewer') != 2 + (len(old_extra) if evidence else 0):
                raise ValueError('Only an exact exhausted unaccepted pair may receive this one review')
            if evidence:
                prior_binding = evidence['prior_rejection_binding']
                normal_ids = record.get('reviews', []) + record.get('recovery_reviews', [])
                if (source_adjudication_already_reserved(directory, state, key)
                        or (old_extra != [prior_binding] if old_extra else prior_binding not in normal_ids) or not any(
                        row.get('review') == prior_binding and row.get('accepted') is False
                        and row.get('candidate_sha256') == bound['candidate_sha256']
                        for row in record['history'])):
                    raise ValueError('Source adjudication requires the exact saved rejection')
            elif old_extra:
                raise ValueError('An ordinary supplemental review was already reserved')
    if known is None:
        payload = _payload(units, state, context, grant, grant_sha)
        if evidence:
            payload['primary_evidence'] = evidence
            payload['source_task'] = ('Adjudicate this one pair using the attached original Table 4 and Figure 6. '
                                      'Match the biomass errors to the switch times in the original table. '
                                      'Return the standard per-unit verdict.')
        ids = [row['id'] for row in payload['units']]
        key = sha(json.dumps([SYSTEM, payload, 'reviewer'], ensure_ascii=False, sort_keys=True))
        kept = {i: _canonical(r) for i,r in state['units'].items() if i not in scope}
        if key in state['requests']:
            raise ValueError('Review binding already belongs to another reservation')
        known = {'request': key, 'ids': ids, 'preserved_records': kept,
                 'original_records': {i:copy.deepcopy(state['units'][i]) for i in ids},
                 'original_review_lists': {i: copy.deepcopy({name:state['units'][i].get(name, [])
                     for name in ('reviews','recovery_reviews')}) for i in ids}}
        atomic_json(grant_path, {'authorization': grant, 'reservation': known})
        epoch = time.time()
        atomic_json(directory/'requests'/(key+'.json'), {'binding': key, 'system': SYSTEM,
            'payload': payload, 'role': 'reviewer', 'ids': ids, 'epoch': epoch})
        state.setdefault('authorized_review_grants', {})[grant_sha] = known
        state['requests'][key] = {'role': 'reviewer', 'ids': ids, 'status': 'RESERVED',
            'applied': False, 'epoch': epoch, 'authorization_sha256': grant_sha}
        for i in ids:
            state['units'][i].setdefault('authorized_reviews', []).append(key)
        atomic_json(path, state)
    else:
        saved = json.loads(grant_path.read_text(encoding='utf-8'))
        if saved != {'authorization': grant, 'reservation': known}:
            raise ValueError('Saved explicit review authorization changed')
    key, ids = known['request'], known['ids']
    request = json.loads((directory/'requests'/(key+'.json')).read_text(encoding='utf-8'))
    if (request['binding'] != key or request['role'] != 'reviewer' or request['ids'] != ids
            or request['payload'].get('authorized_translation_review') != grant_sha
            or key != sha(json.dumps([request['system'], request['payload'], 'reviewer'], ensure_ascii=False, sort_keys=True))):
        raise ValueError('Saved authorized request binding changed')
    for i, bound in known['preserved_records'].items():
        if _canonical(state['units'][i]) != bound:
            raise ValueError('Previously accepted or out-of-scope translation changed')
    for i in ids:
        r = state['units'][i]
        original=known['original_records'][i]
        mutable={'history','accepted','needs_review','reason','receipt','authorized_reviews','rejected_candidate_sha256'}
        for field in set(original)|set(r):
            if field not in mutable and (field in original)!=(field in r):
                raise ValueError('Original translation accounting field removed or added')
            if field not in mutable and original.get(field)!=r.get(field):
                raise ValueError('Original translation accounting or candidate changed')
        prefix=original.get('history',[])
        if r.get('history',[])[:len(prefix)]!=prefix:
            raise ValueError('Original translation rejection history changed')
        if not state['requests'][key].get('applied') and r.get('rejected_candidate_sha256')!=original.get('rejected_candidate_sha256'):
            raise ValueError('Original rejected pair binding changed')
        if r.get('authorized_reviews') != original.get('authorized_reviews', []) + [key] or any(r.get(name, []) != value for name,value in known['original_review_lists'][i].items()):
            raise ValueError('Original or supplemental review accounting changed')
        row = next(row for row in request['payload']['units'] if row['id'] == i)
        if row['en'] != _restore(mapping[i],mapping[i]['source']) or row['zh'] != _restore(mapping[i],r['candidate']):
            raise ValueError('Saved authorized bilingual pair changed')
    cache = directory/'responses'/(key+'.json')
    if state['requests'][key].get('applied'):
        if not cache.exists():raise ValueError('Applied authorized review has no saved response')
        publish(units,state,context,directory)
        return state
    if cache.exists():
        response = json.loads(cache.read_text(encoding='utf-8'))
    else:
        # A fresh reservation is sent only in this invocation. A prior unknown
        # failure needs the same explicit physical recovery proof as normal work.
        if known is not state.get('authorized_review_grants',{}).get(grant_sha):
            raise ValueError('Authorized review reservation identity changed')
        fresh = state['requests'][key].get('epoch') == request.get('epoch') and not state['requests'][key].get('dispatch_started')
        if not fresh:
            from translation_transport_recovery import validate_reserved_transport
            receipt=validate_reserved_transport(directory,state,key,request['system'],request['payload'],'reviewer',ids,recovery)
            if not receipt:raise ValueError('Reserved authorized review has no response; no blind resend')
            state['requests'][key].setdefault('transport_continuations',[]).append(receipt)
        state['requests'][key]['dispatch_started']=True;atomic_json(path,state)
        answer=call(request['system'],request['payload'],'reviewer')
        response={'binding':key,'text':answer['text'] if isinstance(answer,dict) else answer,
                  'finish_reason':answer.get('finish_reason') if isinstance(answer,dict) else None}
        atomic_json(cache,response)
    if response.get('binding') != key or not isinstance(response.get('text'),str):
        raise ValueError('Authorized review response changed')
    state['requests'][key]['status']='RETURNED'
    try:
        if response.get('finish_reason')=='length':raise ValueError('Truncated independent response')
        decisions=parse_reviews(response['text'],ids)
    except ValueError as exc:
        decisions={i:{'accepted':False,'checks':None,'reason':'Independent verdict unverified: '+str(exc)} for i in ids}
    for i in ids:
        r=state['units'][i];decision=decisions[i]
        r.setdefault('history',[]).append({'review':key,'authorization_sha256':grant_sha,
            'authorized_additional_review':True,'candidate_sha256':r['candidate_sha256'],**decision})
        r.update(accepted=decision['accepted'],needs_review=False,reason=decision['reason'])
        if decision['accepted']:
            r['receipt']={'source_sha256':r['source_sha256'],'context_sha256':sha(context),
                'candidate_sha256':r['candidate_sha256'],'checks':'1111','issues':[],
                'receipt_sha256':key,'authorization_sha256':grant_sha}
        else:
            r['rejected_candidate_sha256']=sha(r['candidate'].strip())
    state['requests'][key]['applied']=True
    failed=[i for i,r in state['units'].items() if not r.get('accepted')]
    state.update(status='PASS' if not failed else 'UNRESOLVED',unresolved=failed,finished_epoch=time.time())
    atomic_json(path,state);publish(units,state,context,directory)
    return state
