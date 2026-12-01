"""Stage explicit local edits for independent review without granting attempts.

These edits are not provider writer responses or approval receipts. The caller
must hold the workflow lock, persist the returned state atomically and retain
the proposal/audit. Actual native independent review is still the authority.
"""
import copy
import time

from translation_workflow import budget_used, sha, source_contract, validate_translation


def stage_candidates(units, state, context, proposal):
    if (not isinstance(proposal, dict) or proposal.get('context_sha256') != sha(context)
            or proposal.get('workflow_binding') != state.get('binding')):
        raise ValueError('Local translation proposal source context changed')
    provenance = proposal.get('provenance', {})
    if (provenance.get('kind') != 'app_local_correction'
            or not isinstance(provenance.get('author'), str) or not provenance['author'].strip()
            or not isinstance(provenance.get('reason'), str) or not provenance['reason'].strip()):
        raise ValueError('Explicit local correction provenance required')
    rows = proposal.get('units')
    mapping = {unit['id']: unit for unit in units}
    if not isinstance(rows, dict) or not rows or not set(rows) <= set(mapping):
        raise ValueError('Unknown or empty local correction identities')
    result = copy.deepcopy(state)
    audit = {'kind': 'local_translation_candidates_staged', 'epoch': time.time(),
             'provenance': copy.deepcopy(provenance), 'new_api_calls': 0,
             'new_review_allowances': 0, 'budgets_reset': False,
             'staged': [], 'blocked_review_budget': []}
    for key, edit in rows.items():
        unit = mapping[key]
        record = result['units'][key]
        candidate = edit.get('candidate')
        before = record.get('candidate', '')
        contract = source_contract(unit)
        if (record.get('accepted') is True or edit.get('source_sha256') != contract
                or record.get('source_sha256') != contract
                or edit.get('before_sha256') != sha(before)
                or not isinstance(candidate, str) or edit.get('candidate_sha256') != sha(candidate)):
            raise ValueError('Local translation edit no longer matches its exact checkpoint')
        if (candidate == before or sha(candidate.strip()) == record.get('rejected_candidate_sha256')
                or not validate_translation(unit['source'], candidate)[0]):
            raise ValueError('Local edit is unchanged, rejected, or structurally invalid')
        spent = {role: budget_used(record, role) for role in ('writer', 'reviewer')}
        event = {'local_correction': copy.deepcopy(provenance), 'epoch': audit['epoch'],
                 'source_sha256': contract, 'before_sha256': sha(before),
                 'before_candidate': before, 'candidate_sha256': sha(candidate),
                 'accepted': False, 'budget_used': spent}
        record.setdefault('history', []).append(event)
        record.update(candidate=candidate, candidate_sha256=sha(candidate), accepted=False,
                      needs_review=spent['reviewer'] < 2,
                      reason='Explicit local correction; independent review required')
        # Retain old failures and partial responses as evidence; they cannot
        # supply a pass for this distinct corrected candidate.
        if 'receipt' in record:
            record['history'][-1]['prior_receipt'] = record.pop('receipt')
        if spent['reviewer'] >= 2:
            record['reason'] = 'Local correction unaccepted: original review allowance exhausted'
            audit['blocked_review_budget'].append(key)
        if spent != {role: budget_used(record, role) for role in spent}:
            raise ValueError('Local correction changed a cumulative attempt counter')
        audit['staged'].append(key)
    return result, audit
