"""Revoke defective cached prose locally, preserving every original allowance.

An old receipt authenticates the old pair; it never approves a corrected pair.
All corrections remain pending the existing independent reviewer budget.
"""
import copy
import time


def audit_cached_candidates(units,state,context):
    from translation_workflow import budget_used,sha,source_contract,validate_translation
    from translation_surface_repair import detect_residual_prose,repair_surface_prose
    result=copy.deepcopy(state)
    audit={'kind':'automatic_cached_surface_audit','epoch':time.time(),'staged':[],
           'unresolved':[],'blocked_review_budget':[],'new_api_calls':0,
           'new_review_allowances':0,'budgets_reset':False}
    for unit in units:
        key=unit['id'];record=result['units'][key]
        if record.get('accepted') is not True:continue
        candidate=record.get('candidate','');proof=record.get('receipt',{})
        if (record.get('source_sha256')!=source_contract(unit)
                or proof.get('source_sha256')!=source_contract(unit)
                or proof.get('context_sha256')!=sha(context)
                or proof.get('candidate_sha256')!=sha(candidate)
                or record.get('candidate_sha256',sha(candidate))!=sha(candidate)
                or proof.get('checks')!='1111' or proof.get('issues')
                or not proof.get('receipt_sha256')
                or not validate_translation(unit['source'],candidate)[0]):
            raise ValueError('Cached surface audit requires an authentic unchanged prior pair')
        defects=detect_residual_prose(unit['source'],candidate)
        if not defects:continue
        corrected,edits=repair_surface_prose(unit,candidate)
        if not validate_translation(unit['source'],corrected)[0]:
            raise ValueError('Source-bound cached surface repair changed protected content')
        remaining=detect_residual_prose(unit['source'],corrected)
        spent={role:budget_used(record,role) for role in ('writer','reviewer')}
        record.setdefault('history',[]).append({'automatic_cached_surface_correction':edits,
            'surface_defects':defects,'source_sha256':source_contract(unit),
            'before_sha256':sha(candidate),'before_candidate':candidate,
            'candidate_sha256':sha(corrected),'prior_receipt':record.pop('receipt'),
            'accepted':False,'budget_used':spent,'epoch':audit['epoch']})
        record.update(candidate=corrected,candidate_sha256=sha(corrected),accepted=False,
            rejected_candidate_sha256=sha(candidate.strip()),
            needs_review=bool(edits) and not remaining and spent['reviewer']<2,
            reason='Cached untranslated prose detected; original-budget independent review required')
        if edits:audit['staged'].append(key)
        if remaining:record['reason']='Untranslated cached prose requires repair within its original writer budget'
        if spent['reviewer']>=2:
            record['reason']='Cached surface correction unaccepted: original review allowance exhausted'
            audit['blocked_review_budget'].append(key)
        audit['unresolved'].append(key)
        if spent!={role:budget_used(record,role) for role in spent}:
            raise ValueError('Cached surface audit changed an original attempt counter')
    if audit['unresolved']:
        result.update(status='PENDING_TRANSLATION_REPAIR',
                      unresolved=[k for k,v in result['units'].items() if not v.get('accepted')])
    return result,audit
