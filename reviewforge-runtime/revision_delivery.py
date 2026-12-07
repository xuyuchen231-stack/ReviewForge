"""Deliver an authorized accepted-manuscript revision without a fresh writing run.

The scientific parent and its bilingual history remain immutable. Only genuine
new/changed English receives a new bounded translation allowance. Exact retained
pairs are reused from their saved independent exchange; later negatives win.
Neither structural audits nor compilation create scientific/visual approval.
"""
import copy
import hashlib
import json
import os
import re
import shutil
import stat
from pathlib import Path, PureWindowsPath

from reviewforge import atomic_json
from manuscript_integrity import MANUAL, citekeys, tex_integrity
from translation_pipeline import TOKEN
from translation_workflow import (document_units, sha, source_contract,
                                  translate_tex, budget_used)

POLICY = 'authorized-incremental-bilingual-delivery-v1'


def io_path(path):
    value = str(Path(path).resolve())
    if os.name == 'nt' and not value.startswith('\\\\?\\'):
        return Path('\\\\?\\' + value)
    return Path(value)


def read(path):
    return json.loads(io_path(path).read_text(encoding='utf-8'))


def digest(path):
    return hashlib.sha256(io_path(path).read_bytes()).hexdigest()


def immutable(path, blob):
    path = io_path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        if path.read_bytes() != blob:
            raise ValueError('Immutable revision delivery artifact changed')
        return
    with path.open('xb') as stream:
        stream.write(blob)



def _asset_relative_path(name):
    """An asset names one portable path, never a drive, escape or ADS alias."""
    if not isinstance(name, str):
        raise ValueError('Unsafe revision asset path')
    parts = name.replace('\\', '/').split('/')
    windows = PureWindowsPath(name)
    if (windows.drive or windows.root or not parts or
            any(part in ('', '.', '..') or ':' in part or '\x00' in part
                or part.rstrip(' .') != part or PureWindowsPath(part).is_reserved()
                for part in parts)):
        raise ValueError('Unsafe revision asset path')
    return Path(*parts)


def _reject_asset_links(path):
    """Check lexical ancestors before any resolve() can hide a link/junction."""
    absolute = Path(os.path.abspath(path))
    for component in [*reversed(absolute.parents), absolute]:
        raw = str(component)
        if os.name == 'nt' and not raw.startswith('\\\\?\\'):
            raw = '\\\\?\\' + raw
        try:
            metadata = os.lstat(raw)
        except FileNotFoundError:
            continue
        if (stat.S_ISLNK(metadata.st_mode) or
                getattr(metadata, 'st_file_attributes', 0) & 0x400):
            raise ValueError('Revision asset symlink/reparse paths are forbidden')


def actual(unit):
    return TOKEN.sub(lambda m: unit['saved'][int(m.group()[9:15])], unit['source'])


def bibliography(tex, replacement, literature):
    """Replace only the inline bibliography; science prose remains byte-exact."""
    pattern = re.compile(r'\\begin\{thebibliography\}(?:\{[^{}]*\})?.*?\\end\{thebibliography\}', re.S)
    if len(pattern.findall(tex)) != 1:
        raise ValueError('One complete inline bibliography is required')
    replacement = replacement.strip()
    if not pattern.fullmatch(replacement):
        raise ValueError('Replacement must contain only one inline bibliography')
    cited = citekeys(pattern.sub('', tex))
    keys = MANUAL.findall(replacement)
    known = {row.get('key') for row in literature if isinstance(row, dict)}
    if len(keys) != len(set(keys)) or cited - set(keys) or set(keys) - known:
        raise ValueError('Bibliography identity mismatch, duplicate or missing cited entry')
    result = pattern.sub(lambda _: replacement, tex)
    if tex_integrity(result):
        raise ValueError('Bibliography replacement introduced TeX integrity defects')
    return result


def _source_snapshot_units(state):
    from translation_source_transition import _snapshot_units
    units, context = _snapshot_units(state.get('source_manifest'))
    if len(units) != len(state.get('units', {})):
        raise ValueError('Parent bilingual source ledger is incomplete')
    return units, context


def _translation_files(directory):
    result = {}
    # Include all negative as well as positive exchanges; no history laundering.
    for name in ('workflow.json', 'approved_units.json'):
        path = directory / name
        if io_path(path).is_file():
            result[name] = digest(path)
    for subdir in ('requests', 'responses', 'source_archives', 'authorized_review_grants'):
        root = io_path(directory / subdir)
        if not root.is_dir():
            continue
        for path in root.rglob('*'):
            if path.is_file() and not path.name.endswith('.lock'):
                result[str(path.relative_to(io_path(directory))).replace('\\', '/')] = digest(path)
    return result


def _pair_proofs(units, context, parent, workflow):
    from translation_receipts import load
    roots = [io_path(parent)] + [io_path(path) for path in workflow.get('native_archives', [])]
    proofs = {}
    for root in roots:
        for key, proof in load(units, context, root, history_directories=roots).items():
            prior = proofs.get(key)
            if prior is None or proof['evidence']['epoch'] > prior['evidence']['epoch']:
                proofs[key] = proof
            elif proof['evidence']['epoch'] == prior['evidence']['epoch'] and proof['candidate'] != prior['candidate']:
                raise ValueError('Conflicting equally recent native translation proofs')
    return proofs


def _historical_sources(parent, workflow):
    """Every saved source prevents reopening a renamed old translation task."""
    found = set()
    roots = [io_path(parent)] + [io_path(path) for path in workflow.get('native_archives', [])]
    for root in roots:
        path = root / 'workflow.json'
        if path.is_file():
            state = read(path)
            if state.get('source_manifest'):
                units, _ = _source_snapshot_units(state)
                found.update(actual(unit) for unit in units)
        index = root / 'approved_units.json'
        if index.is_file():
            found.update(row['en'] for row in read(index).get('units', {}).values()
                         if isinstance(row, dict) and isinstance(row.get('en'), str))
        for request_path in (root / 'requests').glob('*.json'):
            request = read(request_path)
            if request.get('role') == 'reviewer':
                found.update(row['en'] for row in request.get('payload', {}).get('units', [])
                             if isinstance(row, dict) and isinstance(row.get('en'), str))
    return found


def _classification(units, parent_units, proofs, workflow, historical_sources=()):
    rows = []
    old_by_text = {}
    for unit in parent_units:
        old_by_text.setdefault(actual(unit), []).append(unit['id'])
    old_trimmed = {value.strip(): ids for value, ids in old_by_text.items()}
    for unit in units:
        text = actual(unit)
        predecessors = old_by_text.get(text, [])
        proof = proofs.get(unit['id'])
        if proof is None and text in historical_sources and not predecessors:
            raise ValueError('Historical English has prior translation expenditure but no current independent pass; '
                             'retain its budget instead of reopening it as a new unit: ' + unit['id'])
        if predecessors and proof is None:
            raise ValueError('Retained English has no current exact independent translation pass; '
                             'do not rename/re-review or refresh its allowance: ' + unit['id'])
        if not predecessors and proof is None and text.strip() in old_trimmed:
            raise ValueError('Only translation boundary whitespace changed; restore the accepted '
                             'fragment boundaries instead of retranslating retained prose: ' + unit['id'])
        rows.append({'id': unit['id'], 'source_sha256': source_contract(unit),
                     'actual_source_sha256': sha(text), 'retained_parent_ids': predecessors,
                     'disposition': 'reuse_actual_independent_pair' if proof else 'genuine_revision_translation',
                     'old_budget_records': {i: copy.deepcopy(workflow['units'][i]) for i in predecessors},
                     'new_normal_limits': None if proof else {'writer': 2, 'reviewer': 2}})
    return rows


def restore_float_boundary_spacing(english, context, parent_units):
    """Restore surplus blank lines after a closed float to reuse exact receipts."""
    current = [actual(unit) for unit in document_units(english, context)]
    predecessors = {}
    for unit in parent_units:
        text = actual(unit)
        predecessors.setdefault(text.rstrip('\n'), set()).add(text)
    updated, expected = english, list(current)
    for index, text in enumerate(current):
        core = text.rstrip('\n')
        matches = predecessors.get(core, set())
        if text in matches or len(matches) != 1 or not re.search(r'\\end\{(?:figure|table)\*?\}$', core):
            continue
        previous = next(iter(matches))
        if min(len(text), len(previous)) - len(core) < 2 or updated.count(text) != 1:
            continue
        updated = updated.replace(text, previous, 1)
        expected[index] = previous
    if updated != english and [actual(unit) for unit in document_units(updated, context)] != expected:
        raise ValueError('Restoring accepted float spacing changed other translation boundaries')
    return updated


def prepare_delivery(scope_directory, bibliography_path, literature_path, directory=None,
                     requirements=None, assets=None, figure_pairs=None):
    """Offline immutable preparation. Does not create a provider or issue requests.

    ``assets`` explicitly maps portable relative dependency names to source files.
    Scientific prose comes only from the independently passed revision scope;
    this function cannot accept a different English candidate or an old preview.
    """
    from incremental_revision import RevisionScope
    from manuscript_requirements import DEFAULT, audit
    scope = RevisionScope(scope_directory)
    result_path = scope.directory / 'result.json'
    result = read(result_path)
    science = scope.directory / 'output/review_en.tex'
    if (scope.state.get('status') != 'model_review_passed' or result.get('status') != 'model_review_passed'
            or result.get('source_sha256') != digest(science)
            or any(scope.state['revision_targets'][t['id']].get('accepted') is not True for t in scope.manifest['targets'])
            or scope.state['revision_targets'].get('delta_consistency', {}).get('accepted_source_sha256') != digest(science)):
        raise ValueError('A current independent scientific delta and consistency pass is required')
    run = Path(scope.manifest['parent_run'])
    from revision_successor import delivery_parent
    parent,parent_state,parent_publication = delivery_parent(scope)
    old = read(parent / 'workflow.json')
    parent_units, context = _source_snapshot_units(old)
    if any(row.get('accepted') is not True for row in old.get('units', {}).values()):
        raise ValueError('Finish/preserve unresolved parent translation before a new revision delivery')
    literature = read(literature_path)
    if not isinstance(literature, list):
        raise ValueError('A source-bound bibliographic library is required')
    english = bibliography(io_path(science).read_text(encoding='utf-8'),
                           io_path(bibliography_path).read_text(encoding='utf-8'), literature)
    english = restore_float_boundary_spacing(english, context, parent_units)
    policy = dict(DEFAULT, **(requirements or {}))
    audit_result = audit(english, policy, literature, 'en')
    if audit_result['status'] != 'PASS':
        raise ValueError('English publication requirements are unmet: ' + ','.join(audit_result['failures']))
    units = document_units(english, context)
    proofs = _pair_proofs(units, context, parent, old)
    classification = _classification(units, parent_units, proofs, old, _historical_sources(parent, old))
    asset_map = {}
    for name, source in (assets or {}).items():
        relative = _asset_relative_path(name)
        _reject_asset_links(source)
        path = Path(source).resolve()
        if not path.is_file():
            raise ValueError('Invalid portable revision asset')
        asset_map[relative.as_posix()] = {'source': str(path), 'sha256': digest(path)}
    pairs = dict(figure_pairs or {})
    referenced = set(re.findall(r'\\includegraphics(?:\[[^\]]*\])?\{([^{}]+)\}', english))
    for english_name, chinese_name in pairs.items():
        if (english_name not in referenced or english_name not in asset_map or chinese_name not in asset_map
                or english_name == chinese_name):
            raise ValueError('Figure localization needs two explicit hashed assets and an actual English reference')
    # Keep request names below Windows' legacy path length by using a short,
    # hash-bound sibling workspace rather than nesting below the long parent run.
    target = Path(directory or run.parents[2] / 'revision_delivery' / scope.manifest['scope_binding'][:24]).resolve()
    manifest = {'version': 1, 'policy': POLICY, 'directory': str(target),
                'scope_directory': str(scope.directory), 'scope_binding': scope.manifest['scope_binding'],
                'scope_manifest_sha256': digest(scope.directory / 'manifest.json'),
                'scientific_result_sha256': digest(result_path), 'scientific_source_sha256': digest(science),
                'publication_english_sha256': sha(english), 'bibliography_sha256': digest(bibliography_path),
                'literature_sha256': digest(literature_path), 'requirements': policy,
                'parent_translation_directory': str(parent), 'parent_translation_files': _translation_files(parent),
                'parent_translation_context': context, 'parent_autonomous_state_sha256': digest(parent_state),
                'parent_publication_directory': str(parent_publication),
                'parent_run': str(run), 'translation_units': classification, 'assets': asset_map,
                'figure_pairs': pairs,
                'ordinary_translation_limits': {'writer': 2, 'reviewer': 2},
                'transport_root': scope.manifest['transport_root'],
                'parent_history_preserved': True, 'old_budgets_reset': False,
                'expert_verified': False, 'visual_status': 'PENDING'}
    manifest['binding'] = sha(json.dumps(manifest, ensure_ascii=False, sort_keys=True))
    immutable(target / 'manifest.json', json.dumps(manifest, ensure_ascii=False, indent=2).encode('utf-8'))
    immutable(target / 'approved_science.tex', io_path(science).read_bytes())
    immutable(target / 'bibliography.tex', io_path(bibliography_path).read_bytes())
    immutable(target / 'literature.json', io_path(literature_path).read_bytes())
    immutable(target / 'publication_english.tex', english.encode('utf-8'))
    immutable(target / 'parent_translation_history.json', io_path(parent / 'workflow.json').read_bytes())
    immutable(target / 'parent_autonomous_state.json', io_path(parent_state).read_bytes())
    immutable(target / 'requirements.json', json.dumps(policy, ensure_ascii=False, indent=2).encode('utf-8'))
    return RevisionDelivery(target)


class RevisionDelivery:
    def __init__(self, directory):
        self.directory = Path(directory).resolve()
        self.manifest = read(self.directory / 'manifest.json')
        self.workflow = self.directory / 'reports/bilingual_workflow'
        self.publication = self.directory / 'publication'
        self.verify()

    def verify(self):
        from incremental_revision import RevisionScope
        manifest = self.manifest
        unsigned = {key: value for key, value in manifest.items() if key != 'binding'}
        if (manifest.get('policy') != POLICY or manifest.get('directory') != str(self.directory)
                or manifest.get('binding') != sha(json.dumps(unsigned, ensure_ascii=False, sort_keys=True))):
            raise ValueError('Revision delivery binding changed')
        scope = RevisionScope(manifest['scope_directory'])
        if (scope.manifest['scope_binding'] != manifest['scope_binding']
                or digest(scope.directory / 'manifest.json') != manifest['scope_manifest_sha256']
                or digest(scope.directory / 'result.json') != manifest['scientific_result_sha256']
                or digest(scope.directory / 'output/review_en.tex') != manifest['scientific_source_sha256']):
            raise ValueError('Approved scientific revision changed during delivery')
        for name, key in (('approved_science.tex', 'scientific_source_sha256'),
                          ('publication_english.tex', 'publication_english_sha256'),
                          ('bibliography.tex', 'bibliography_sha256'), ('literature.json', 'literature_sha256'),
                          ('parent_autonomous_state.json', 'parent_autonomous_state_sha256')):
            if digest(self.directory / name) != manifest[key]:
                raise ValueError('Immutable revision delivery input changed: ' + name)
        parent = Path(manifest['parent_translation_directory'])
        for name, expected in manifest['parent_translation_files'].items():
            if digest(parent / name) != expected:
                raise ValueError('Parent translation history changed: ' + name)
        if digest(parent / 'workflow.json') != digest(self.directory / 'parent_translation_history.json'):
            raise ValueError('Preserved parent translation ledger changed')
        for name, row in manifest['assets'].items():
            self._resolve_asset(name, row)
        return scope

    def _resolve_asset(self, name, row):
        """Use only the declared source or this delivery's exact frozen asset."""
        relative = _asset_relative_path(name)
        source = Path(row['source'])
        frozen = self.publication / relative
        if not source.is_absolute() or not re.fullmatch(r'[0-9a-f]{64}', row['sha256']):
            raise ValueError('Unsafe revision asset source or digest')
        # Check the destination too, even when the original source is valid:
        # translation must never copy through a linked publication directory.
        for candidate in (source, frozen):
            _reject_asset_links(candidate)
        for candidate in (source, frozen):
            if candidate.is_file() and digest(candidate) == row['sha256']:
                return candidate
        raise ValueError('Source-bound revision figure/dependency changed')

    def units_and_priors(self):
        from translation_receipts import copy_evidence
        english = io_path(self.directory / 'publication_english.tex').read_text(encoding='utf-8')
        old = read(self.directory / 'parent_translation_history.json')
        context = self.manifest['parent_translation_context']
        units = document_units(english, context)
        proofs = _pair_proofs(units, context, Path(self.manifest['parent_translation_directory']), old)
        parent_units, _ = _source_snapshot_units(old)
        current = _classification(units, parent_units, proofs, old,
                                  _historical_sources(Path(self.manifest['parent_translation_directory']), old))
        if current != self.manifest['translation_units']:
            raise ValueError('Revision translation reuse classification changed')
        priors = {key: copy_evidence(proof, self.workflow) for key, proof in proofs.items()}
        # Old expenditures are retained for exact reused units. Genuine new
        # sources have separate normal scope allowance; the old entire ledger is
        # hash-bound above and is also included in cumulative reporting below.
        historical = {}
        for row in current:
            if row['retained_parent_ids']:
                historical[row['id']] = {'retained_parent_records': row['old_budget_records']}
        return units, priors, historical

    def sender(self, api):
        """Native checkpoint and cumulative free-provider physical send adapter."""
        if Path(getattr(api, 'transport_retry_root', '')).resolve() != Path(self.manifest['transport_root']).resolve():
            raise ValueError('Revision delivery must preserve the physical transport ledger')
        from autonomous_review import checkpoint_call
        from evidence_transport import encode_context_payload
        def call(system, payload, role):
            scope = self.verify()
            key = sha(json.dumps([system, payload, role], ensure_ascii=False, sort_keys=True))
            request = read(self.workflow / 'requests' / (key + '.json'))
            workflow = read(self.workflow / 'workflow.json')
            if (request.get('binding') != key or request.get('system') != system or request.get('payload') != payload
                    or workflow.get('requests', {}).get(key, {}).get('status') != 'RESERVED'):
                raise ValueError('Translation request was not natively reserved exactly once')
            scope.state['phase'] = 'delivery'
            scope.state['active_revision_delivery_request'] = {
                'directory': str(self.directory), 'manifest_sha256': digest(self.directory / 'manifest.json'),
                'binding': self.manifest['binding'], 'request_binding': key}
            scope.save()
            wire = _translation_wire(payload, role)
            text = checkpoint_call(api, scope.state, scope.path, system, wire, role)
            response = {'binding': key, 'text': text, 'finish_reason': getattr(api, 'last_finish_reason', None)}
            # Save immediately at the transport boundary, before returning to the
            # translator, so reconnecting cannot silently repeat a returned call.
            immutable(self.workflow / 'responses' / (key + '.json'),
                      json.dumps(response, ensure_ascii=False, indent=2).encode('utf-8'))
            workflow = read(self.workflow / 'workflow.json')
            workflow['requests'][key]['status'] = 'RETURNED'
            atomic_json(self.workflow / 'workflow.json', workflow)
            scope.state.pop('active_revision_delivery_request', None)
            scope.save()
            return response
        return call

    def pending_transport_recovery(self):
        """Prove a closed failed send for the same reservation, never buy a try.

        The native verifier rejects returned responses, open connections,
        uncertain charges at their existing cap and any changed request. A
        refusal/cooldown is not treated as a fresh weekly allowance.
        """
        if not (self.workflow / 'workflow.json').is_file():
            return None
        state = read(self.workflow / 'workflow.json')
        pending = {key: row for key, row in state.get('requests', {}).items()
                   if row.get('status') == 'RESERVED' and not row.get('applied')
                   and not (self.workflow / 'responses' / (key + '.json')).is_file()}
        if not pending:
            return None
        from translation_transport_recovery import translation_wire_binding, validate_reserved_transport
        root = Path(self.manifest['transport_root'])
        journal = io_path(root / 'requests.jsonl').read_bytes()
        proof = {'workflow_binding': state['binding'], 'journal_root': str(root),
                 'journal_prefix_bytes': len(journal),
                 'journal_prefix_sha256': hashlib.sha256(journal).hexdigest(), 'requests': {}}
        for key, row in pending.items():
            path = self.workflow / 'requests' / (key + '.json')
            request = read(path)
            proof['requests'][key] = {'request_sha256': digest(path),
                'wire_binding': translation_wire_binding(request['system'], request['payload'], request['role'])}
        for key in pending:
            request = read(self.workflow / 'requests' / (key + '.json'))
            validate_reserved_transport(self.workflow, state, key, request['system'], request['payload'],
                                        request['role'], request['ids'], {'pending_transport': proof})
        return proof

    def translate(self, call):
        """Run only unresolved new translation units through the formal repair path."""
        self.verify()
        _, priors, historical = self.units_and_priors()
        english = io_path(self.directory / 'publication_english.tex').read_text(encoding='utf-8')
        context = self.manifest['parent_translation_context']
        parent = Path(self.manifest['parent_translation_directory'])
        old = read(self.directory / 'parent_translation_history.json')
        recovery = {'native_archives': [str(io_path(parent))] + old.get('native_archives', [])}
        try:
            pending = self.pending_transport_recovery()
            if pending is not None:
                recovery['pending_transport'] = pending
            from evidence_conflicts import evidence_records
            from study_registry import load_registry
            evidence = evidence_records(load_registry(self.manifest['parent_run']))
            chinese = translate_tex(english, self.directory, call, context=context, evidence=evidence,
                                    priors=priors, historical=historical,
                                    state_directory=self.workflow, recovery=recovery)
        except Exception as exc:
            report = self.accounting()
            report.update(status='INCOMPLETE', exception_error_type=type(exc).__name__,
                          unresolved=read(self.workflow / 'workflow.json').get('unresolved', [])
                          if (self.workflow / 'workflow.json').is_file() else [],
                          preview_or_completion_published=False)
            atomic_json(self.directory / 'delivery_translation_result.json', report)
            raise
        # The translator keeps figure path atoms unchanged. After the actual
        # pair review, switch only those path arguments to the separately bound
        # Chinese figures; captions and scientific prose remain byte-exact.
        chinese, localized = localize_figures(chinese, self.manifest.get('figure_pairs', {}))
        from manuscript_requirements import audit
        literature = read(self.directory / 'literature.json')
        checks = {lang: audit(text, self.manifest['requirements'], literature, lang)
                  for lang, text in [('en', english), ('zh', chinese)]}
        if any(row['status'] != 'PASS' for row in checks.values()):
            atomic_json(self.directory / 'requirements_check.json', checks)
            raise ValueError('Complete bilingual translation failed explicit publication requirements')
        from publication_versions import preserve_publication
        preservation = preserve_publication(self.directory, english, chinese, self.workflow, context,
                                             self.manifest['scope_binding'], self.manifest.get('figure_pairs'))
        atomic_json(self.directory / 'publication_preservation.json', preservation)
        self.publication.mkdir(parents=True, exist_ok=True)
        # Copy only original referenced dependencies, then explicit revision
        # assets. Packaging later independently discovers actual final references.
        from portable_export import copy_dependencies
        source_root=Path(self.manifest.get('parent_publication_directory',str(Path(self.manifest['parent_run'])/'output')))
        original = io_path(source_root / 'review_en.tex').read_text(encoding='utf-8')
        copy_dependencies(source_root, self.publication,
                          {'review_en.tex': original})
        for name, row in self.manifest['assets'].items():
            source = self._resolve_asset(name, row)
            target = self.publication / _asset_relative_path(name)
            target.parent.mkdir(parents=True, exist_ok=True)
            if target.is_file() and digest(target) != row['sha256']:
                raise ValueError('Explicit revision dependency conflicts with an accepted parent asset')
            if not target.is_file() or not os.path.samefile(io_path(source), io_path(target)):
                shutil.copyfile(io_path(source), target)
        for lang, text in [('en', english), ('zh', chinese)]:
            immutable(self.publication / ('review_' + lang + '.tex'), text.encode('utf-8'))
        immutable(self.publication / 'literature.json', io_path(self.directory / 'literature.json').read_bytes())
        atomic_json(self.publication / 'translation_provenance.json', {
            'english_sha256': sha(english), 'chinese_sha256': sha(chinese),
            'revision_scope_binding': self.manifest['scope_binding'],
            'bilingual_workflow_sha256': digest(self.workflow / 'workflow.json'),
            'exact_reused_units': len(priors), 'total_units': len(self.manifest['translation_units']),
            'figure_localization': localized,
            'expert_verified': False, 'scientific_approval_created': False})
        atomic_json(self.directory / 'requirements_check.json', checks)
        report = self.accounting()
        atomic_json(self.directory / 'delivery_translation_result.json', report)
        scope = self.verify()
        cap = scope.state.get('active_revision_delivery_request', {})
        if cap.get('binding') == self.manifest['binding']:
            key = cap.get('request_binding')
            if not (self.workflow / 'responses' / (str(key) + '.json')).is_file():
                raise ValueError('Completed translation still has an unreturned transport reservation')
            scope.state.pop('active_revision_delivery_request', None)
            scope.save()
        return report

    def accounting(self):
        old = read(self.directory / 'parent_translation_history.json')
        current = read(self.workflow / 'workflow.json') if (self.workflow / 'workflow.json').is_file() else {'units': {}, 'requests': {}}
        scopes = {}
        for label, state in [('parent_preserved', old), ('current_revision', current)]:
            scopes[label] = {'units': len(state['units']),
                'accepted': sum(r.get('accepted') is True for r in state['units'].values()),
                'writer_reservations': sum(len(set(r.get('drafts', []) + r.get('recovery_drafts', []) + r.get('authorized_drafts', []))) for r in state['units'].values()),
                'reviewer_reservations': sum(len(set(r.get('reviews', []) + r.get('recovery_reviews', []) + r.get('authorized_reviews', []))) for r in state['units'].values()),
                'logical_requests': len(state.get('requests', {}))}
            scopes[label]['bound_writer_expenditure'] = sum(budget_used(r, 'writer') for r in state['units'].values())
            scopes[label]['bound_reviewer_expenditure'] = sum(budget_used(r, 'reviewer') for r in state['units'].values())
        return {'status': current.get('status', 'NOT_RUN'), 'directory': str(self.directory),
                'publication': str(self.publication), 'scope_counts': scopes,
                'new_units': sum(r['disposition'] == 'genuine_revision_translation' for r in self.manifest['translation_units']),
                'reused_units': sum(r['disposition'] == 'reuse_actual_independent_pair' for r in self.manifest['translation_units']),
                'new_requests': len(current.get('requests', {})), 'parent_ledger_unchanged': True,
                'tokens_source': 'Cumulative native physical_requests/requests.jsonl; do not infer from estimated text lengths.',
                'scientific_approval_created': False, 'expert_verified': False, 'visual_status': 'PENDING'}

    def export(self, output=None, font_root=None):
        """Clean actual bilingual compilation, portable source; visual review remains."""
        self.verify()
        state = read(self.workflow / 'workflow.json')
        if state.get('status') != 'PASS' or any(r.get('accepted') is not True for r in state.get('units', {}).values()):
            raise ValueError('All current bilingual units must independently pass before export')
        from portable_export import package_bilingual
        extras={name:row['sha256'] for name,row in self.manifest['assets'].items()
                if name.startswith('figure_sources/')}
        return package_bilingual(self.publication, output=output or self.directory / 'portable_exports', font_root=font_root,extras=extras)


def localize_figures(tex, pairs):
    pattern = re.compile(r'(\\includegraphics(?:\[[^\]]*\])?\{)([^{}]+)(\})')
    changes = []
    def replace(match):
        before = match.group(2)
        if before not in pairs:
            return match.group()
        changes.append({'english_asset': before, 'chinese_asset': pairs[before]})
        return match.group(1) + pairs[before] + match.group(3)
    localized = pattern.sub(replace, tex)
    if set(pairs) - {row['english_asset'] for row in changes}:
        raise ValueError('A declared bilingual figure is absent from translated source')
    return localized, {'status': 'PASS' if changes else 'NOT_CONFIGURED', 'changes': changes,
                       'operation': 'Only declared protected graphic path arguments replaced.',
                       'scientific_approval_created': False}


def _translation_wire(payload, role):
    from evidence_transport import encode_context_payload
    wire = {'translation_request': encode_context_payload(
        payload, revised_field='after' if role == 'reviewer' else None)}
    evidence = payload.get('primary_evidence')
    if evidence:
        if role != 'reviewer' or not payload.get('authorized_translation_review'):
            raise ValueError('Evidence image requires a reserved authorized review')
        wire['translation_evidence_image'] = {k: evidence[k] for k in ('root', 'images', 'model')}
    return wire


def validate_checkpoint_delivery(state, path, payload, role, transport_root=None):
    """Admission proof for an already-reserved native translation exchange."""
    cap = state.get('active_revision_delivery_request', {})
    delivery = RevisionDelivery(cap.get('directory', ''))
    scope = delivery.verify()
    key = cap.get('request_binding')
    request = read(delivery.workflow / 'requests' / (str(key) + '.json'))
    workflow = read(delivery.workflow / 'workflow.json')
    from evidence_transport import encode_context_payload
    expected = sha(json.dumps([request.get('system'), request.get('payload'), request.get('role')],
                              ensure_ascii=False, sort_keys=True))
    if (Path(path).resolve() != scope.path or state.get('revision_scope') != scope.state.get('revision_scope')
            or cap.get('manifest_sha256') != digest(delivery.directory / 'manifest.json')
            or cap.get('binding') != delivery.manifest['binding'] or key != expected
            or request.get('binding') != key or request.get('role') != role
            or workflow.get('requests', {}).get(key, {}).get('status') != 'RESERVED'
            or workflow['requests'][key].get('ids') != request.get('ids')
            or payload != _translation_wire(request['payload'], role)):
        raise ValueError('Native send requires the exact bound reserved revision translation request')
    if transport_root is not None and Path(transport_root).resolve() != Path(delivery.manifest['transport_root']).resolve():
        raise ValueError('Revision delivery physical transport root changed')
    return True
