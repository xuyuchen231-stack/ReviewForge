"""Reuse actual changed-body reviews when assessing a new concise abstract."""
import re


def current_body_context(scope,abstract_id):
    from incremental_revision import CHECKS,read,file_sha,sha,target_contains_abstract
    from response_helpers import parse_json_response
    receipts=[]
    for target in scope.manifest['targets']:
        owner=scope.manifest['accepted_units'][target['unit_id']]
        if target_contains_abstract(owner,target):continue
        row=scope.state['revision_targets'][target['id']]
        history=[h for h in row['history'] if h.get('candidate_sha256')==row['candidate_sha256']]
        if row.get('accepted') is not True or not history or history[-1].get('accepted') is not True:
            raise ValueError('Current changed body must pass before its abstract is reviewed')
        key=history[-1]['binding'];path=scope.directory/'responses'/(key+'.json');response=read(path)
        request=read(scope.directory/'requests'/(key+'.json'))
        reports=parse_json_response(response['text'])[0].get('units',[])
        sent=[r for r in request['payload'].get('units',[]) if r.get('id')==target['id']]
        actual=[r for r in reports if r.get('id')==target['id']]
        if (response.get('text_sha256')!=sha(response['text']) or response.get('finish_reason')=='length'
            or len(sent)!=1 or sent[0].get('candidate')!=row['candidate'] or len(actual)!=1
            or actual[0].get('accepted') is not True or actual[0].get('issues')!=[]
            or actual[0].get('evidence_requests') or not all(actual[0].get('checks',{}).get(k) is True for k in CHECKS)):
            raise ValueError('Current changed-body independent receipt does not verify')
        receipts.append({'id':target['id'],'candidate_sha256':row['candidate_sha256'],
                         'request_binding':key,'response_sha256':file_sha(path)})
    text=(scope.directory/'baseline.tex').read_text(encoding='utf-8')
    for target in sorted(scope.manifest['targets'],key=lambda t:t['start'],reverse=True):
        text=text[:target['start']]+scope.state['revision_targets'][target['id']]['candidate']+text[target['end']:]
    headings=list(re.finditer(r'\\(?:section|subsection|subsubsection)\*?(?:\[[^\]]*\])?\{([^{}]+)\}',text))
    for index,match in enumerate(headings):
        if match.group(1).strip().lower()=='abstract':
            stop=headings[index+1].start() if index+1<len(headings) else len(text)
            text=text[:match.start()]+text[stop:];break
    text=text.split(r'\begin{document}',1)[-1].split(r'\begin{thebibliography}',1)[0]
    return {'text':text,'sha256':sha(text),'baseline_source_sha256':scope.manifest['baseline_source_sha256'],
        'actual_changed_body_review_receipts':receipts,
        'same_request_unaccepted_composite_target':abstract_id,
        'instruction':'This is the exact current assembled body. Other changed body targets have the actual independent receipts listed; inherited context remains immutable. If this same abstract target also changes an Introduction because of a legacy inline heading, that portion is NOT inherited approval: independently review it in this request along with the abstract. Assess whether the abstract faithfully synthesizes the current body. Reuse other actual reviews; do not repeat their source review or infer expert approval.'}
