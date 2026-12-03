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
    assembled_sha256=sha(text)
    headings=list(re.finditer(r'\\(?:section|subsection|subsubsection)\*?(?:\[[^\]]*\])?\{([^{}]+)\}',text))
    for index,match in enumerate(headings):
        if match.group(1).strip().lower()=='abstract':
            stop=headings[index+1].start() if index+1<len(headings) else len(text)
            text=text[:match.start()]+text[stop:];break
    text=text.split(r'\begin{document}',1)[-1].split(r'\begin{thebibliography}',1)[0]

    # A legacy abstract target can also contain changed Introduction prose.
    # That prose is already present in the same request's candidate, so remove
    # only that exact, hash-bound substring from the comparison context. The
    # complete candidate remains in the reviewer row and is still independently
    # reviewed; no prose or source evidence is truncated.
    if not any(t['id']==abstract_id for t in scope.manifest['targets']):
        raise ValueError('Abstract target is not present in the immutable scope manifest')
    candidate=scope.state['revision_targets'][abstract_id]['candidate']
    candidate_headings=list(re.finditer(r'\\(?:section|subsection|subsubsection)\*?(?:\[[^\]]*\])?\{([^{}]+)\}',candidate))
    abstract_index=next((i for i,m in enumerate(candidate_headings)
                         if m.group(1).strip().lower()=='abstract'),None)
    same_request_tail=''
    if abstract_index is not None:
        next_heading=next((m for m in candidate_headings[abstract_index+1:]
                           if m.group(1).strip().lower()!='abstract'),None)
        if next_heading is not None:
            same_request_tail=candidate[next_heading.start():]
            occurrences=text.count(same_request_tail)
            if occurrences!=1:
                raise ValueError('Same-request composite passage is not uniquely bound in current-body context')
            text=text.replace(same_request_tail,'',1)

    return {'text':text,'sha256':sha(text),'assembled_current_body_sha256':assembled_sha256,
        'same_request_nonabstract_sha256':sha(same_request_tail) if same_request_tail else None,
        'same_request_nonabstract_chars':len(same_request_tail),
        'baseline_source_sha256':scope.manifest['baseline_source_sha256'],
        # These four values are locally verified before serialization. Keep
        # the wire representation positional so each receipt remains complete
        # without repeating long JSON property names dozens of times.
        'receipt_fields':['target_id','candidate_sha256','request_binding','response_sha256'],
        'actual_changed_body_review_receipts':[
            [r['id'],r['candidate_sha256'],r['request_binding'],r['response_sha256']]
            for r in receipts],
        'same_request_unaccepted_composite_target':abstract_id,
        'instruction':'Exact assembled article excluding the Abstract and this target’s changed non-abstract text; its complete candidate is supplied in this request and is unaccepted, so review it independently. Receipt rows use receipt_fields and are actual verified reviews; reuse them without repeating source review. Check the abstract against the article and candidate; do not infer expert approval.'}
