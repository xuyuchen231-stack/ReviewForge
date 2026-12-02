"""Preserve a replaced derived publication after actual bounded pair review.

This creates no approval or allowance. Old publication trees are moved intact,
never overwritten or deleted. Hash-bound intents make interrupted rebuilding
idempotent while retaining the exact previous source and provenance.
"""
import hashlib
import json
import re
from pathlib import Path

from reviewforge import atomic_json, file_io_path


def _sha(data):
    return hashlib.sha256(data if isinstance(data, bytes) else data.encode('utf-8')).hexdigest()


def _read(path):
    return json.loads(file_io_path(path).read_text(encoding='utf-8'))


def _blob(path):
    return file_io_path(path).read_bytes()


def _snapshot(directory):
    if directory.is_symlink():
        raise ValueError('Publication paths cannot be symbolic links')
    result = {}
    for path in sorted(directory.rglob('*')):
        if path.is_symlink() or not path.resolve().is_relative_to(directory.resolve()):
            raise ValueError('Publication contains a symbolic-link dependency')
        if path.is_file():
            result[path.relative_to(directory).as_posix()] = _sha(_blob(path))
    return result


def _verified_pairs(directory, english, chinese, workflow, context, figure_pairs):
    from translation_workflow import document_units, source_contract, sha, validate_translation
    from translation_source_transition import source_binding
    from translation_receipts import load
    from translation_pipeline import (DOCUMENT_AUTHOR_NAMES, document_author_names,
                                      translate_document, translation_cache_path)
    if _sha(_blob(directory / 'publication_english.tex')) != sha(english):
        raise ValueError('Publication English differs from the immutable bound version')
    state = _read(workflow / 'workflow.json')
    units = document_units(english, context)
    if (state.get('status') != 'PASS' or state.get('unresolved')
            or set(state.get('units', {})) != {u['id'] for u in units}
            or state.get('binding') != source_binding(units, context)):
        raise ValueError('A complete current translation pass is required before publication replacement')
    token = DOCUMENT_AUTHOR_NAMES.set(document_author_names(english))
    try:
        proofs = load(units, context, workflow, current_directory=workflow,
                      history_directories=state.get('native_archives', []))
        bound = {}
        for unit in units:
            record = state['units'][unit['id']]
            candidate, receipt, proof = record.get('candidate'), record.get('receipt', {}), proofs.get(unit['id'], {})
            if (record.get('accepted') is not True or not isinstance(candidate, str)
                    or record.get('source_sha256') != source_contract(unit)
                    or record.get('candidate_sha256', sha(candidate)) != sha(candidate)
                    or receipt.get('source_sha256') != source_contract(unit)
                    or receipt.get('context_sha256') != sha(context)
                    or receipt.get('candidate_sha256') != sha(candidate)
                    or receipt.get('checks') != '1111' or receipt.get('issues') != []
                    or proof.get('candidate') != candidate
                    or proof.get('receipt_sha256') != receipt.get('receipt_sha256')
                    or not validate_translation(unit['source'], candidate)[0]):
                raise ValueError('Publication replacement lacks an exact actual independent pair receipt')
            cache = _read(translation_cache_path(directory / 'reports/translation_units', unit['key']))
            bounded_candidate = (re.match(r'\s*', unit['source']).group() + candidate.strip()
                                 + re.search(r'\s*$', unit['source']).group())
            if cache != {'source_sha256': unit['key'], 'text': bounded_candidate}:
                raise ValueError('Publication source cache differs from the actual reviewed pair')
            bound[unit['id']] = {key: receipt[key] for key in
                                ('source_sha256', 'candidate_sha256', 'receipt_sha256')}
        def forbidden(*args):
            raise ValueError('Publication replacement cannot request a new translation')
        rendered = translate_document(english, directory, forbidden, context)
        if figure_pairs:
            from revision_delivery import localize_figures
            rendered, _ = localize_figures(rendered, figure_pairs)
        if rendered != chinese:
            raise ValueError('Publication Chinese differs from the complete actually reviewed source')
    finally:
        DOCUMENT_AUTHOR_NAMES.reset(token)
    return sha(json.dumps(bound, sort_keys=True, ensure_ascii=False))


def preserve_publication(directory, english, chinese, workflow, context, scope_binding, figure_pairs=None):
    """Archive only a same-English, actually re-reviewed Chinese replacement."""
    directory = Path(directory).resolve()
    publication = directory / 'publication'
    if publication.resolve() != publication or not publication.resolve().is_relative_to(directory):
        raise ValueError('Publication path escaped its bound delivery directory')
    proof = _verified_pairs(directory, english, chinese, Path(workflow), context, figure_pairs)
    expected = {'review_en.tex': _sha(english), 'review_zh.tex': _sha(chinese)}
    intent_root = directory / 'publication_replacements'
    if intent_root.resolve() != intent_root:
        raise ValueError('Publication intent path escaped its bound delivery directory')
    resume = None
    for path in sorted(intent_root.glob('*.json')):
        intent = _read(path)
        if intent.get('kind') == 'initial_publication_build':
            continue
        if intent.get('new_source_sha256') != expected or intent.get('reviewed_pairs_sha256') != proof:
            continue
        archive = directory / intent['archive_relative']
        if archive.resolve() != archive or not archive.is_relative_to(directory / 'publication_history'):
            raise ValueError('Publication archive escaped its bound history directory')
        if archive.exists():
            if _snapshot(archive) != intent['old_files']:
                raise ValueError('Preserved publication archive changed or conflicts')
            resume = intent
    if not publication.exists() or not (publication / 'translation_provenance.json').exists():
        build = {'kind': 'initial_publication_build', 'new_source_sha256': expected,
                 'reviewed_pairs_sha256': proof, 'revision_scope_binding': scope_binding}
        build_path = intent_root / ('build_' + _sha(json.dumps(build, sort_keys=True))[:24] + '.json')
        if publication.exists():
            if not resume and (not build_path.exists() or _read(build_path) != build):
                raise ValueError('Incomplete existing publication has no verified replacement intent')
            for name, checksum in expected.items():
                if (publication / name).exists() and _sha(_blob(publication / name)) != checksum:
                    raise ValueError('Interrupted new publication contains conflicting source')
        elif not resume:
            if build_path.exists() and _read(build_path) != build:
                raise ValueError('Initial publication build intent changed')
            if not build_path.exists():atomic_json(build_path, build)
        return {'status': 'RESUME_REBUILD' if resume or publication.exists() else 'NEW_PUBLICATION',
                'archive': str(directory / resume['archive_relative']) if resume else None,
                'approval_created': False, 'new_review_allowances': 0, 'budgets_reset': False}
    provenance = _read(publication / 'translation_provenance.json')
    old_files = _snapshot(publication)
    if (old_files.get('review_en.tex') != expected['review_en.tex']
            or provenance.get('english_sha256') != old_files.get('review_en.tex')
            or provenance.get('chinese_sha256') != old_files.get('review_zh.tex')
            or provenance.get('revision_scope_binding') != scope_binding):
        raise ValueError('Existing publication source or provenance does not match its bound English version')
    if old_files['review_zh.tex'] == expected['review_zh.tex']:
        return {'status': 'UNCHANGED', 'approval_created': False,
                'new_review_allowances': 0, 'budgets_reset': False}
    binding = _sha(json.dumps(old_files, sort_keys=True, ensure_ascii=False))
    archive = directory / 'publication_history' / binding[:24]
    intent = {'version': 1, 'old_files': old_files, 'old_tree_sha256': binding,
              'archive_relative': archive.relative_to(directory).as_posix(),
              'new_source_sha256': expected, 'reviewed_pairs_sha256': proof,
              'approval_created': False, 'new_review_allowances': 0, 'budgets_reset': False}
    path = intent_root / (binding[:24] + '.json')
    if path.exists() and _read(path) != intent:
        raise ValueError('Publication replacement intent conflicts with preserved history')
    if archive.exists():
        raise ValueError('Publication archive already exists; no overwrite is allowed')
    if not path.exists():
        atomic_json(path, intent)
    archive.parent.mkdir(parents=True, exist_ok=True)
    # Both fully resolved targets are checked before this directory-only rename.
    if archive.resolve() != archive or not archive.is_relative_to(directory):
        raise ValueError('Publication history target escaped its delivery directory')
    file_io_path(publication).rename(file_io_path(archive))
    if _snapshot(archive) != old_files:
        raise ValueError('Preserved publication failed its exact file-hash verification')
    return dict(intent, status='PRESERVED', archive=str(archive))
