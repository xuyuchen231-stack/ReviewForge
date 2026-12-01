"""Exact Abstract context binding after an actual scoped conclusion review.

The original Abstract candidate and review receipt remain byte-for-byte intact.
An independent delta-review receipt may establish its consistency with changed
body text; this module never manufactures a new local five-criterion review.
"""
import hashlib
import json
import re
from pathlib import Path


def canonical_sha(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                     separators=(',', ':')).encode('utf-8')).hexdigest()


def _sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _read(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def _checked(run, entry):
    path = (run / entry['path']).resolve()
    if not path.is_relative_to(run) or not path.is_file() or _sha(path) != entry['sha256']:
        raise ValueError('Scoped Abstract context evidence changed')
    return path


def virtual_body_context(run, overrides=None, budget=12000):
    """Build the ordinary body-context schema from exact provisional overrides.

    Overrides are review input only. The caller must independently validate the
    supplied candidate and stable actual-review receipt identity before using
    the resulting context to accept anything.
    """
    from autonomous_review import current_accepted_candidate
    from synthesis_pipeline import (units, is_abstract_heading, citekeys, digest,
                                    _local_acceptance_record_sha256)
    run = Path(run).resolve()
    source = (run / 'review_en.tex').read_text(encoding='utf-8')
    body_units = [u for u in units(source) if not is_abstract_heading(u['heading'])]
    overrides = overrides or {}
    if set(overrides) - {u['id'] for u in body_units}:
        raise ValueError('Virtual body context overrides an unknown or Abstract unit')
    limit = max(1, int(budget) // max(1, len(body_units)))
    result, missing = [], []
    for unit in body_units:
        path = run / 'synthesis_candidates/accepted' / (unit['id'] + '.json')
        if unit['id'] in overrides:
            row = overrides[unit['id']]
            candidate, receipt_sha = row['candidate'], row['review_record_sha256']
            if (not isinstance(candidate, str) or not candidate.strip() or
                    not isinstance(receipt_sha, str) or re.fullmatch('[0-9a-f]{64}', receipt_sha) is None):
                raise ValueError('Virtual body context needs exact candidate and receipt identity')
        else:
            candidate = current_accepted_candidate(run, unit, source)
            if candidate is None or not path.is_file():
                missing.append(unit['id'])
                continue
            try:
                receipt_sha = _local_acceptance_record_sha256(path, candidate)
            except (ValueError, TypeError, KeyError, AttributeError):
                missing.append(unit['id'])
                continue
        windows = [(0, len(candidate))] if len(candidate) <= limit else [(0, limit // 2), (len(candidate) - (limit - limit // 2), len(candidate))]
        result.append({'unit_id': unit['id'], 'heading': unit['heading'], 'candidate_sha256': digest(candidate),
                       'review_record_sha256': receipt_sha, 'candidate_citekeys': sorted(citekeys(candidate)),
                       'inspection_coverage': 'complete_accepted_unit' if len(candidate) <= limit else 'opening_and_conclusion_windows',
                       'excerpts': [{'start': start, 'end': end, 'text': candidate[start:end]} for start, end in windows]})
    return {'ready': bool(body_units) and not missing, 'units': result, 'unaccepted_body_units': missing,
            'coverage': 'bounded accepted-body context; not a new primary-source review',
            'text_character_budget': int(budget),
            'primary_source_inspection': 'No new inspection is claimed; original source anchors are supplied separately.'}


def abstract_context_binding(run, overrides, abstract_snapshot=None):
    """Describe the unchanged Abstract and exact provisional new body context."""
    from synthesis_pipeline import units, is_abstract_heading, digest, contract_digest, matrix_for_unit, unit_evidence
    run = Path(run).resolve()
    source = (run / 'review_en.tex').read_text(encoding='utf-8')
    abstracts = [u for u in units(source) if is_abstract_heading(u['heading'])]
    if len(abstracts) != 1:
        raise ValueError('Scoped conclusion review requires exactly one unchanged Abstract')
    unit = abstracts[0]
    path = run / 'synthesis_candidates/accepted' / (unit['id'] + '.json')
    record, candidate = (_read(path), path.with_suffix('.tex').read_text(encoding='utf-8')) if abstract_snapshot is None else (abstract_snapshot['record'], abstract_snapshot['candidate'])
    if (record.get('status') != 'model_review_passed' or record.get('open_major_issues') or
            record.get('candidate_sha256') != digest(candidate) or record.get('source_sha256') != digest(source) or
            record.get('unit_source_sha256') != unit['source_sha256']):
        raise ValueError('Original Abstract receipt or text is not a retained local pass')
    context = virtual_body_context(run, overrides)
    if not context['ready']:
        raise ValueError('Provisional Abstract context has an unaccepted body unit')
    plan = _read(run / 'synthesis_plan.json')
    argument = next(row for row in plan['units'] if row['id'] == unit['id'])
    new_contract = contract_digest(plan, matrix_for_unit(run, unit['id']),
                                   unit_evidence(run, unit, argument, body_context_override=context), unit['id'])
    return {'unit_id': unit['id'], 'source_sha256': digest(source),
            'abstract_record_sha256': _sha(path) if abstract_snapshot is None else abstract_snapshot['record_sha256'],
            'abstract_text_file_sha256': _sha(path.with_suffix('.tex')) if abstract_snapshot is None else abstract_snapshot['text_file_sha256'],
            'abstract_candidate_sha256': digest(candidate), 'old_contract_sha256': record['contract_sha256'],
            'new_contract_sha256': new_contract, 'new_body_context_sha256': canonical_sha(context)}


def validate_abstract_context(run, unit, source, record, candidate, expected_contract):
    """Accept a context mismatch only through actual bound independent clearance."""
    from synthesis_pipeline import accepted_body_context, digest, is_abstract_heading
    run = Path(run).resolve()
    sidecar_path = run / 'reports/coherence_delta_context.json'
    if not is_abstract_heading(unit['heading']) or not sidecar_path.is_file():
        return False
    from scoped_coherence_delta import validate_saved_delta
    sidecar = _read(sidecar_path)
    binding = sidecar['binding']
    _checked(run, sidecar['delta_receipt'])
    proof = validate_saved_delta(run, sidecar['delta_receipt'])
    if proof.get('abstract_context') != binding:
        raise ValueError('Abstract context sidecar differs from actual independent review')
    path = run / 'synthesis_candidates/accepted' / (unit['id'] + '.json')
    if (binding.get('unit_id') != unit['id'] or binding.get('source_sha256') != digest(source) or
            binding.get('abstract_record_sha256') != _sha(path) or
            binding.get('abstract_text_file_sha256') != _sha(path.with_suffix('.tex')) or
            binding.get('abstract_candidate_sha256') != digest(candidate) or
            binding.get('old_contract_sha256') != record.get('contract_sha256') or
            binding.get('new_contract_sha256') != expected_contract):
        raise ValueError('Unchanged Abstract text, receipt or reviewed contract changed')
    context = accepted_body_context(run)
    if not context['ready'] or canonical_sha(context) != binding.get('new_body_context_sha256'):
        raise ValueError('Current body differs from independently cleared Abstract context')
    return True
